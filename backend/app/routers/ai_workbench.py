"""AI 工作台 API 路由

统一入口, 整合 6 大模块:
  - POST /keywords     AI 智能关键词推荐 + 热度分级
  - POST /analyze      产品分析 (特征/人群/风格标签)
  - POST /scenes       场景识别 (4类场景 + Prompt)
  - POST /copywriting  多语言营销文案 (中/英/俄)
  - POST /tags         商品热门标签
  - POST /generate-image 图片生成 (Opus/GPT Image 2)
  - GET  /health       健康检查 / 配置读取
"""

import json
import logging
from typing import Optional, List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.database import get_db, SessionLocal
from app.models import Settings as SettingsModel, Product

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


class GenerateImageRequest(BaseModel):
    """统一生图请求（委托 app/services/image_gen.py 唯一生图服务）

    mode:
    - "listing": 为商品生成 listing 组图（需 product_id），OSS 上传 + 落库 product.images
    - "free":    自由文生图（需 prompt），仅返回生成结果，不落库
    """
    mode: str = "listing"
    # listing 模式
    product_id: Optional[int] = None
    style_preset: str = "white_bg"
    custom_prompt: str = ""
    custom_prompts: Optional[List[str]] = None
    n_images: int = 5
    sku_id: Optional[str] = None
    # free 模式
    prompt: str = ""
    n: int = 1
    size: str = "1024x1024"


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
            title=title,
            product_desc=desc,
            keywords=req.keywords,
            style=req.style,
        )
        return {"success": True, **result}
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
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"标签生成失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/generate-image")
async def generate_image(req: GenerateImageRequest, db: Session = Depends(get_db)):
    """统一图片生成（Opus gpt-image-2 文生图）

    两种模式（全系统生图统一委托 app/services/image_gen.py）:
    - mode=listing: 为商品生成 listing 组图 → OSS → 落库 product.images（与商品库画廊同一条链路）
    - mode=free:    自由文生图, 返回原始结果（url/b64_json）, 不落库
    """
    from app.services import image_gen

    if req.mode == "free":
        return await image_gen.generate_raw(
            db, prompt=req.prompt, n=req.n, size=req.size,
            upload_to_oss=True, product_id=req.product_id,
        )

    # listing 模式（默认）
    if not req.product_id:
        return {"success": False, "error": "listing 模式需要 product_id"}
    return await image_gen.generate_for_product(
        db,
        product_id=req.product_id,
        style_key=req.style_preset,
        custom_prompt=req.custom_prompt,
        custom_prompts=req.custom_prompts,
        n_images=req.n_images,
        sku_id=req.sku_id,
    )
