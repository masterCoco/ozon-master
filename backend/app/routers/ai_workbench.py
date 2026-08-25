"""AI 工作台 API 路由

统一入口, 整合 6 大模块:
  - POST /keywords     AI 智能关键词推荐 + 热度分级
  - POST /analyze      产品分析 (特征/人群/风格标签)
  - POST /scenes       场景识别 (4类场景 + Prompt)
  - POST /copywriting  多语言营销文案 (中/英/俄)
  - POST /tags         商品热门标签
  - POST /generate-image 图片生成 (visionary 中转站, gpt-image-2 / nano-banana 系列)
  - GET  /health       健康检查 / 配置读取
"""

import json
import logging
import re
from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.database import get_db, SessionLocal
from app.models import Settings as SettingsModel, Product
from app.services.workflow_state import evaluate_product

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-workbench", tags=["AI工作台"])


# ============================================================
# 请求模型
# ============================================================

class KeywordsRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""


class AnalyzeRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""


class ScenesRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""


class CopywritingRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""
    keywords: str = ""
    style: str = ""


class TagsRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""
    count: int = 15


class SaveToProductRequest(BaseModel):
    """把 AI 工作台产出的俄语/中文/标签信息沉淀回商品表（PM: 数据沉淀，对应 P1-6）

    - copywriting: 06 营销文案返回 {title_cn, title_en, title_ru, desc_cn, desc_en, desc_ru}
    - tags:        07 热门标签返回 [{cn, ru}, ...]
    - image_analysis: 01 图片分析返回 {features, style_tags, target_audience, ...}（暂未映射 ozon_attributes）
    """
    product_id: int
    copywriting: Optional[dict] = None
    tags: Optional[List[dict]] = None
    image_analysis: Optional[dict] = None


class GenerateImageRequest(BaseModel):
    """统一生图请求（委托 app/services/image_gen.py 唯一生图服务）

    mode:
    - "listing": 为商品生成 listing 组图（需 product_id），OSS 上传 + 落库 product.images
    - "free":    自由文生图（需 prompt），仅返回生成结果，不落库

    model: gpt-image-2 / nano-banana-pro / nano-banana-pro-cl / nano-banana-2-lite
    reference_images: 可选参考图(公开 URL 或 Base64 Data URI)，传入即启用图生图
    """
    mode: str = "listing"
    # listing 模式
    product_id: Optional[int] = None
    style_preset: str = "white_bg"
    custom_prompt: str = ""
    custom_prompts: Optional[List[str]] = None
    n_images: int = 5
    sku_id: Optional[str] = None
    use_reference: bool = True          # 自动用商品采集图作参考(图生图)
    # free 模式
    prompt: str = ""
    n: int = 1
    size: str = "1024x1024"
    # 通用生图参数
    model: str = "gpt-image-2"
    resolution: str = "1K"
    optimize_chinese_text: bool = False
    reference_images: Optional[List[str]] = None
    # 真实度与一致性质检（PM 阶段2）
    fidelity: str = "balanced"   # strict=像素级还原 / balanced / creative=允许场景演绎
    verify: bool = False         # 生成后用视觉模型校验"是否同一件产品"
    min_score: int = 60          # 低于该分视为失真, listing 模式会按修正建议自动重生成
    max_retries: int = 1         # 不达标时最多重生成次数(默认1=一次重试；提高可提升通过率但增加额度)
    force: bool = False          # True=忽略本地缓存强制重新生图；False=同参数命中缓存则复用(省额度)


class VerifyImageRequest(BaseModel):
    """一致性复检: 拿真实产品图和生成图比对, 输出 0-100 分与修正建议

    reference_image 缺省时, 自动取该商品第一张非 AI 采集图作基准。
    """
    generated_image: str
    reference_image: str = ""
    product_id: Optional[int] = None
    interface: str = "default"   # default(haiku 快) / opus(更准)


class AuditImagesRequest(BaseModel):
    """图库一致性体检: 对商品所有 AI 图逐张打分并写回, 找出历史失真图"""
    product_id: int
    min_score: int = 60
    only_ai: bool = True
    force: bool = False          # 已有评分的图是否强制重检


class WorkbenchStateRequest(BaseModel):
    """AI 工作台可恢复状态，支持增量保存。"""
    completed_steps: Optional[List[str]] = None
    selected_keywords: Optional[List[dict]] = None
    image_analysis: Optional[dict] = None
    scenes: Optional[dict] = None
    copywriting: Optional[dict] = None
    tags: Optional[List[dict]] = None
    img_prompt: Optional[str] = None
    # 08 生图参数：切商品/刷新后恢复，避免重新选模型/尺寸/保真度/数量（None=未保存则不覆盖默认）
    img_model: Optional[str] = None
    img_size: Optional[str] = None
    img_fidelity: Optional[str] = None
    img_count: Optional[int] = None
    img_verify: Optional[bool] = None
    selected_scene: Optional[int] = None
    keywords: Optional[List[dict]] = None
    img_overlay_enabled: Optional[bool] = None
    img_overlay_custom: Optional[str] = None


def _default_workbench_state() -> dict:
    return {
        "completed_steps": [],
        "selected_keywords": [],
        "image_analysis": None,
        "scenes": None,
        "copywriting": None,
        "tags": [],
        "img_prompt": "",
        # 08 生图参数默认值统一为 None，只在「确实保存过」时才回载，
        # 避免新商品被默认值覆盖掉系统设置里配置的默认生图模型。
        "img_model": None,
        "img_size": None,
        "img_fidelity": None,
        "img_count": None,
        "img_verify": None,
        "selected_scene": None,
        "keywords": [],
        "img_overlay_enabled": None,
        "img_overlay_custom": "",
    }


def _merge_workbench_state(current, patch: dict) -> dict:
    state = _default_workbench_state()
    if isinstance(current, dict):
        state.update(current)
    for key, value in patch.items():
        if value is not None:
            state[key] = value
    state["updated_at"] = datetime.utcnow().isoformat()
    return state


# ============================================================
# 辅助: 加载 Opus 配置
# ============================================================

def _load_opus_config(db: Session) -> dict:
    """从 settings 表读取 opus 配置"""
    keys = ["opus_api_key", "opus_base_url"]
    result = {}
    for key in keys:
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        result[key] = s.value if s and s.value else ""
    return result


def _get_opus_client(db: Session):
    """获取 Opus 客户端实例（统一走 image_gen 的配置逻辑）"""
    from app.services.image_gen import get_opus_from_db
    return get_opus_from_db(db)


def _resolve_product(req, db: Session) -> tuple:
    """从请求中解析商品信息, 返回 (title, desc)

    如果传了 product_id 且商品存在, 优先用商品库的真实数据;
    否则用请求体中的 title/desc.
    """
    title = req.title or ""
    desc = req.desc or ""

    if getattr(req, 'product_id', None):
        product = db.query(Product).filter(Product.id == req.product_id).first()
        if product:
            title = product.title_ru or product.title_cn or title
            desc = product.description_ru or product.description_cn or desc

    return title, desc


# ============================================================
# 端点实现
# ============================================================

@router.get("/health")
async def health_check(db: Session = Depends(get_db)):
    """健康检查 + 当前配置状态"""
    client = _get_opus_client(db)
    cfg = _load_opus_config(db)
    health = await client.health_check()
    return {
        "opus": health,
        "has_api_key": bool(cfg.get("opus_api_key")),
        "base_url": cfg.get("opus_base_url", "(default)"),
    }


@router.get("/cost-report")
async def cost_report(product_id: int, db: Session = Depends(get_db)):
    """生图花费对账：区分真实生图(花钱) / 缓存复用(省钱) / 预检拦截(省下) / 失败(额度等)。"""
    from app.models import ImageGenLog
    rows = db.query(ImageGenLog).filter(ImageGenLog.product_id == product_id).order_by(ImageGenLog.created_at.asc()).all()
    gen_events = [r for r in rows if r.event_type == "generate"]
    cache_hits = [r for r in rows if r.event_type == "cache_hit"]
    precheck = [r for r in rows if r.event_type == "precheck_block"]
    failed = [r for r in rows if (not r.success) and r.event_type != "precheck_block"]
    quota = [r for r in rows if (r.error_type == "quota") or ("额度不足" in (r.error_msg or ""))]
    generate_images = sum(r.n_generated for r in gen_events)
    cache_saved = sum(r.cached_count for r in cache_hits)
    last = rows[-1] if rows else None
    last_dur = last.duration_ms if last else None
    has_spent = any(r.success for r in gen_events)
    parts = []
    if gen_events:
        parts.append(f"真实生图 {len(gen_events)} 次 / 共 {generate_images} 张")
    if cache_hits:
        parts.append(f"缓存复用 {len(cache_hits)} 次 / 省 {cache_saved} 张")
    if precheck:
        parts.append(f"预检拦截 {len(precheck)} 次(未花额度)")
    if failed:
        parts.append(f"失败 {len(failed)} 次")
    msg = "；".join(parts) if parts else "暂无生图记录"
    if quota:
        msg += f"；⚠ 检测到 {len(quota)} 次额度耗尽，请充值 visionary 后重试"
    return {
        "success": True,
        "product_id": product_id,
        "total_events": len(rows),
        "generate_events": len(gen_events),
        "generate_images": generate_images,
        "cache_hits": len(cache_hits),
        "cache_saved_images": cache_saved,
        "precheck_blocks": len(precheck),
        "failed_events": len(failed),
        "quota_exhausted_hits": len(quota),
        "last_duration_ms": last_dur,
        "last_event_at": last.created_at.isoformat() if last and last.created_at else None,
        "has_spent": has_spent,
        "message": msg,
    }


@router.get("/state/{product_id}")
def get_workbench_state(product_id: int, db: Session = Depends(get_db)):
    """Load the last AI workbench checkpoint for a product."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"success": False, "error": "商品不存在"}
    state = _default_workbench_state()
    if isinstance(product.ai_workbench_state, dict):
        state.update(product.ai_workbench_state)
    return state


@router.put("/state/{product_id}")
def save_workbench_state(
    product_id: int,
    req: WorkbenchStateRequest,
    db: Session = Depends(get_db),
):
    """Persist an incremental AI workbench checkpoint."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"success": False, "error": "商品不存在"}
    state = _merge_workbench_state(product.ai_workbench_state, req.model_dump(exclude_none=True))
    product.ai_workbench_state = state
    db.commit()
    return {
        "success": True,
        **state,
        "workflow": evaluate_product(product).to_dict(),
    }


@router.post("/keywords")
async def ai_keywords(req: KeywordsRequest, db: Session = Depends(get_db)):
    """03 - AI 智能关键词推荐 + 热度分级"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.recommend_keywords(title, desc)
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"关键词推荐失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/analyze")
async def ai_analyze(req: AnalyzeRequest, db: Session = Depends(get_db)):
    """04 - 产品分析 (特征/目标人群/风格标签)"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.analyze_product(title, desc)
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"产品分析失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/scenes")
async def ai_scenes(req: ScenesRequest, db: Session = Depends(get_db)):
    """05 - 场景识别 (4 类场景卡片 + Prompt)"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    # 允许"仅凭描述"做场景识别: 图片分析联动时只有视觉描述、无商品标题
    if not title.strip() and not desc.strip():
        return {"success": False, "error": "请提供商品标题/描述或选择商品"}

    try:
        result = await client.recognize_scenes(title, desc)
        logger.info(f"场景识别返回: scenes={len(result.get('scenes', []))}, master_prompt={bool(result.get('master_prompt'))}")
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"场景识别失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/copywriting")
async def ai_copywriting(req: CopywritingRequest, db: Session = Depends(get_db)):
    """营销文案 (中俄英三语标题+描述)"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.generate_copywriting(
            product_title=title,
            product_desc=desc,
            keywords=req.keywords,
            style=req.style,
        )
        # 俄文标题合规校验（零成本质量门）
        from app.services.title_validator import validate_title_ru
        title_check = validate_title_ru(result.get("title_ru") or "")
        logger.info(f"文案生成返回: title_cn={bool(result.get('title_cn'))}, "
                    f"desc_cn={bool(result.get('desc_cn'))}, title_ru_level={title_check['level']}")
        return {"success": True, "title_validation": title_check, **result}
    except Exception as e:
        logger.error(f"文案生成失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/tags")
async def ai_tags(req: TagsRequest, db: Session = Depends(get_db)):
    """商品热门标签 (中俄双语)"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.generate_tags(title, desc, count=req.count)
        logger.info(f"标签生成返回: tags={len(result.get('tags', []))}")
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"标签生成失败: {e}")
        return {"success": False, "error": str(e)[:300]}


def _parse_analysis_to_attributes(image_analysis: dict) -> dict:
    """从 04 图片分析结果抽取可映射到 Ozon 类目属性的候选值（纯本地、零额度）。

    image_analysis 结构:
      { features: [str...], target_audience: [str...], style_tags: [str...],
        description: str, seed_prompt: str }
    features 多为中文「材质：不锈钢」这类键值串，这里尽量解析出 material/color/size/style。
    """
    if not isinstance(image_analysis, dict):
        return {}
    out = {
        "material": None,
        "color": None,
        "size": None,
        "style": None,
        "audience": None,
        "description": image_analysis.get("description") or "",
    }
    # 键值解析：支持「材质：X」「材质:X」「材质 X」
    patterns = {
        "material": ["材质", "材料", "用料"],
        "color": ["颜色", "色彩", "配色"],
        "size": ["尺寸", "规格", "大小", "长宽高"],
        "style": ["风格", "款式"],
    }
    feats = image_analysis.get("features") or []
    if isinstance(feats, list):
        for f in feats:
            if not isinstance(f, str):
                continue
            for key, kws in patterns.items():
                if out[key]:
                    continue
                for kw in kws:
                    m = re.search(rf"{kw}\s*[:：]?\s*(.+)", f)
                    if m:
                        out[key] = m.group(1).strip().strip("。；;，,")
                        break
    # style / audience 兜底：用风格标签 / 人群列表第一条
    if not out["style"] and image_analysis.get("style_tags"):
        tags = image_analysis["style_tags"]
        if isinstance(tags, list) and tags:
            out["style"] = tags[0]
    if image_analysis.get("target_audience"):
        aud = image_analysis["target_audience"]
        if isinstance(aud, list) and aud:
            out["audience"] = aud[0]
    return out


def _merge_analysis_into_ozon_attributes(product, image_analysis) -> bool:
    """把图片分析的语义信息沉淀进 product.ozon_attributes。

    - 始终写入 oa['ai_suggested']（非破坏性合并：用户已填的 key 不覆盖），
      供上架页属性编辑器展示「AI 建议」并一键采纳。
    - 真·attr_id 映射依赖类目属性 schema（需在上架页「刷新类目属性」拉取 Ozon schema
      后才能按属性名匹配 attr_id），本函数不触发外部调用、零额度、零副作用。
    """
    candidates = _parse_analysis_to_attributes(image_analysis)
    if not candidates:
        return False
    oa = product.ozon_attributes
    if not isinstance(oa, dict):
        oa = {}
    oa = dict(oa)  # 新建引用，确保 SQLAlchemy 检测变更并落库
    suggested = oa.get("ai_suggested")
    if not isinstance(suggested, dict):
        suggested = {}
    for k, v in candidates.items():
        # 只补空位：用户已采纳/已手填的 key 不覆盖
        if v and (k not in suggested or not suggested.get(k)):
            suggested[k] = v
    oa["ai_suggested"] = suggested
    product.ozon_attributes = oa
    return True


@router.post("/save-to-product")
async def save_to_product(req: SaveToProductRequest, db: Session = Depends(get_db)):
    """把 AI 工作台结果沉淀回商品表（title_ru/description_ru + 中文审核翻译 + keywords）

    这是「AI 工作台 → 商品库」的回写链路，解决 PM 文档 P1-6 指出的
    '草稿脆弱、数据没沉淀' 问题：此前 AI 产出只停在浏览器内存，上架时商品仍为空。

    注意：ozon_attributes（Ozon 结构化类目属性，如材质/颜色/尺寸）的 AI 自动映射
    依赖类目 schema 的 attr_id 匹配，复杂度高，作为后续增强（见代码末尾 TODO）。
    """
    product = db.query(Product).filter(Product.id == req.product_id).first()
    if not product:
        return {"success": False, "error": "商品不存在"}

    written = []
    cw = req.copywriting or {}
    from app.services.text_sanitizer import (
        sanitize_listing_title,
        sanitize_description,
        sanitize_keywords,
    )
    # 若模型没返回俄语标题，用俄语描述第一句兜底，确保上架页标题不为空
    title_ru = cw.get("title_ru") or ""
    desc_ru = cw.get("desc_ru") or ""
    if not title_ru and desc_ru:
        title_ru = desc_ru.split(".")[0].split("\n")[0].strip()
        if len(title_ru) > 200:
            title_ru = title_ru[:200]
    if title_ru:
        product.title_ru = sanitize_listing_title(title_ru); written.append("title_ru")
    if desc_ru:
        product.description_ru = sanitize_description(desc_ru); written.append("description_ru")
    if cw.get("title_cn"):
        product.title_ru_cn = cw["title_cn"]; written.append("title_ru_cn")
    if cw.get("desc_cn"):
        product.description_ru_cn = cw["desc_cn"]; written.append("description_ru_cn")

    tags = req.tags or []
    if tags:
        ru = [t.get("ru", "") for t in tags if t.get("ru")]
        cn = [t.get("cn", "") for t in tags if t.get("cn")]
        if ru:
            product.keywords = sanitize_keywords(", ".join(ru)); written.append("keywords")
        if cn:
            product.keywords_cn = "; ".join(cn); written.append("keywords_cn")

    # 持久化 05 图片分析结果，供上架页「AI 一键生成标题」复用（比采集标题更准确）
    if req.image_analysis:
        product.image_analysis = req.image_analysis
        written.append("image_analysis")
        # 图片分析 → Ozon 属性建议（非破坏性写入 ozon_attributes.ai_suggested，
        # 上架页属性编辑器可一键采纳材质/颜色/尺寸/风格，避免重复录入）
        if _merge_analysis_into_ozon_attributes(product, req.image_analysis):
            written.append("ozon_attributes(ai_suggested)")

    # 注：image_analysis.features → Ozon attr_id 的精确映射依赖类目属性 schema
    # （需在上架页「刷新类目属性」拉取 Ozon schema 后，按属性名匹配 attr_id 写入 mapped）。
    # 本端点已先把解析出的材质/颜色/尺寸/风格沉淀为 oa['ai_suggested']，属持久化可用结果。

    # P1-3：保存时若缺失 Ozon 类目（type_id），自动 suggest-category 本地补全。
    # 仅补全类目，不覆盖已存在的类目；属性映射仍需 AI 补全/手动（依赖 Ozon API）。
    if not product.ozon_type_id:
        try:
            from app.services.ozon_category_mapper import suggest_categories
            sugg = suggest_categories(
                product.title_cn or product.title_ru or "",
                product.category or "",
                top_n=1,
            )
            if sugg:
                s = sugg[0]
                product.ozon_type_id = s.get("category_id") or product.ozon_type_id
                product.ozon_category_id = (
                    s.get("description_category_id") or s.get("category_id") or product.ozon_category_id
                )
                written.append("category(auto)")
        except Exception as e:
            logger.warning(f"保存时自动补全类目失败(忽略): {e}")

    # 状态门打通：AI 工作台已生成关键俄语文案(标题/标签)的商品，若类目已具备即可顺畅走到上架。
    # 仅升级不降级——已是 done 的不动；从未补全过的设 partial，让 list_product_on_ozon 的
    # ai_status 门槛通过（真正的上架校验仍由 _validate_before_listing 把关类目/属性/图片/价格）。
    # 以商品「当前实际内容」判定是否可进入已优化(跨多次保存累积)，而非仅看本次写入字段，
    # 避免分多次保存(如本次只存了图片分析)导致 status 始终不翻转、上架页卡在「需先优化」。
    # 需同时满足：已有俄语文案(标题/关键词之一) 且 已具备 Ozon 类目(type_id)，否则仍视为待优化。
    content_ready = bool((product.title_ru or product.keywords) and product.ozon_type_id)
    if written and content_ready:
        if product.ai_status not in ("done",):
            product.ai_status = "partial"
        # PM 修复：保存后商品应进入「已优化」状态，商品列表不再显示「待优化」
        if product.status not in ("optimized", "listed"):
            product.status = "optimized"

    db.commit()
    workflow = evaluate_product(product).to_dict()
    from app.services.title_validator import validate_title_ru
    title_check = validate_title_ru(title_ru) if title_ru else None
    oa_suggested = None
    if isinstance(product.ozon_attributes, dict):
        oa_suggested = product.ozon_attributes.get("ai_suggested")
    return {
        "success": True,
        "written": written,
        "title_validation": title_check,
        "ozon_attribute_suggestions": oa_suggested,
        "message": f"已写入 {len(written)} 个字段到商品 #{req.product_id}",
        "workflow": workflow,
    }


@router.post("/generate-image")
async def generate_image(req: GenerateImageRequest, db: Session = Depends(get_db)):
    """统一图片生成（visionary 中转站, gpt-image-2 / nano-banana 系列 文生图/图生图）

    两种模式（全系统生图统一委托 app/services/image_gen.py）:
    - mode=listing: 为商品生成 listing 组图 → OSS → 落库 product.images（与商品库画廊同一条链路）
    - mode=free:    自由文生图, 返回原始结果（url/b64_json）, 不落库
    """
    from app.services import image_gen

    if req.mode == "free":
        res = await image_gen.generate_raw(
            db, prompt=req.prompt, n=req.n, size=req.size,
            upload_to_oss=True, product_id=req.product_id,
            model=req.model, resolution=req.resolution,
            optimize_chinese_text=req.optimize_chinese_text,
            reference_images=req.reference_images,
            use_reference=req.use_reference,
            fidelity=req.fidelity, verify=req.verify, min_score=req.min_score,
        )
        logger.info(
            f"[生图-free] fidelity={req.fidelity} verify={req.verify} "
            f"count={res.get('count')} qc={res.get('qc')}"
        )
        return res

    # listing 模式（默认）
    if not req.product_id:
        return {"success": False, "error": "listing 模式需要 product_id"}
    res = await image_gen.generate_for_product(
        db,
        product_id=req.product_id,
        style_key=req.style_preset,
        custom_prompt=req.custom_prompt,
        custom_prompts=req.custom_prompts,
        n_images=req.n_images,
        sku_id=req.sku_id,
        model=req.model,
        use_reference=req.use_reference,
        resolution=req.resolution,
        optimize_chinese_text=req.optimize_chinese_text,
        reference_images=req.reference_images,
        size=req.size,
        fidelity=req.fidelity,
        verify=req.verify,
        min_score=req.min_score,
        max_retries=req.max_retries,
        force=req.force,
    )
    logger.info(
        f"[生图-listing] product={req.product_id} fidelity={req.fidelity} "
        f"verify={req.verify} max_retries={req.max_retries} generated={res.get('generated')}/{res.get('expected')} qc={res.get('qc')}"
    )
    return res


@router.post("/verify-image")
async def verify_image(req: VerifyImageRequest, db: Session = Depends(get_db)):
    """一致性复检: 对单张生成图重新打分（不重新生图）

    用途: 用户对某张图存疑时手动复检; 或历史图批量体检。
    reference_image 为空时自动取该商品第一张非 AI 采集图。
    """
    from app.services import image_gen

    ref = (req.reference_image or "").strip()
    title = ""
    if req.product_id:
        product = db.query(Product).filter(Product.id == req.product_id).first()
        if product:
            title = product.title_ru or product.title_cn or ""
            if not ref:
                refs = image_gen._collect_reference_images(product, max_refs=1)
                ref = refs[0] if refs else ""
    if not ref:
        return {"success": False, "error": "缺少参考图: 该商品没有可用的原始采集图，请手动指定 reference_image"}
    if not (req.generated_image or "").strip():
        return {"success": False, "error": "缺少 generated_image"}

    res = await image_gen.verify_consistency(
        db, ref, req.generated_image, product_title=title, interface=req.interface
    )
    logger.info(f"[QC复检] product={req.product_id} score={res.get('score')} verdict={res.get('verdict')}")
    return {"success": bool(res.get("ok")), **res}


@router.post("/audit-product-images")
async def audit_product_images(req: AuditImagesRequest, db: Session = Depends(get_db)):
    """图库一致性体检: 对商品图库里的 AI 图逐张打分, 结果写回 product.images

    解决存量问题: 质检功能上线前生成的 AI 图没有分数, 上架审核时才发现"不是这件商品"。
    体检后前端可直接按分数标红并剔除。
    """
    from app.services import image_gen

    res = await image_gen.audit_product_images(
        db,
        product_id=req.product_id,
        min_score=req.min_score,
        only_ai=req.only_ai,
        force=req.force,
    )
    logger.info(
        f"[图库体检] product={req.product_id} checked={res.get('checked')} "
        f"avg={res.get('avg_score')} failed={res.get('failed')}"
    )
    return res


class PreviewPromptRequest(BaseModel):
    """预览「实际发给生图模型的 prompt」——不调用生图接口，不消耗额度。

    核心用途：验证商品标题（尤其品牌名）是否已被隔离在 prompt 之外。
    实测背景：标题 "华美盾...- 阿里巴巴, премиум качество" 曾被原样拼进 prompt，
    导致模型把「华美盾」画到手套上，一致性质检仅 35~45 分。
    """
    product_id: int
    style_preset: str = "white_bg"
    custom_prompt: str = ""
    custom_prompts: Optional[List[str]] = None
    n_images: int = 5
    use_reference: bool = True
    reference_images: Optional[List[str]] = None
    fidelity: str = "balanced"
    model: str = "gpt-image-2"


@router.post("/preview-prompt")
async def preview_prompt(req: PreviewPromptRequest, db: Session = Depends(get_db)):
    """零成本预览生图 prompt + 标题泄漏自检（不消耗生图额度）"""
    from app.services import image_gen

    res = image_gen.preview_listing_prompts(
        db,
        product_id=req.product_id,
        style_key=req.style_preset,
        custom_prompt=req.custom_prompt,
        custom_prompts=req.custom_prompts,
        n_images=req.n_images,
        use_reference=req.use_reference,
        reference_images=req.reference_images,
        fidelity=req.fidelity,
        model=req.model,
    )
    logger.info(
        f"[Prompt预览] product={req.product_id} model={res.get('model')} "
        f"refs={res.get('reference_count')} title_isolated={res.get('title_isolated')}"
    )
    return res
