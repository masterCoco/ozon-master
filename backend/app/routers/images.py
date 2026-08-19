"""图片生成与OSS上传 API 路由

端点:
- POST /api/images/upload               上传图片到阿里OSS (返回公网URL)
- POST /api/images/test-oss             测试OSS连接
- POST /api/images/ai-listing-prompts   用千问根据选品生成一组生图 prompt (文生图依据)
- POST /api/images/generate-listing-v2  为商品生成 listing 组图 (Opus gpt-image-2 文生图 + OSS)

说明:
- 图片生成统一走 Opus (koozhan.com) 中转站, 模型 gpt-image-2, 仅支持文生图(text-to-image)。
- 不再依赖 apimart.ai。OSS 仅用于把生成的图托管为 Ozon 可访问的公网 URL。
"""
import json
import logging
import asyncio
import time
from typing import Optional, List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.database import get_db
from app.models import Settings as SettingsModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/images", tags=["图片生成与OSS"])


# ============================================================
# 请求/响应模型
# ============================================================
class UploadImageRequest(BaseModel):
    image_b64: Optional[str] = None  # base64编码图片 (可含 data:image/...;base64, 前缀)
    urls: Optional[List[str]] = None  # 公网图片URL列表 (后端下载后上传OSS)
    object_key: Optional[str] = None  # 不传则自动生成
    content_type: Optional[str] = "image/jpeg"


class AiListingPromptsRequest(BaseModel):
    """用千问根据选品生成一组丰富的生图 prompt

    前端「用千问生成提示词」按钮调用。入参 product_id 或 title/keywords/desc 二选一，
    优先用 product_id 读真实商品信息（俄文标题/关键词/描述更准）。
    """
    product_id: Optional[int] = None
    title: Optional[str] = ""
    keywords: Optional[str] = ""
    desc: Optional[str] = ""
    n_images: int = 5                                  # 生成几条 prompt（与生成数量对齐）


# ============================================================
# 辅助: 从数据库读配置
# ============================================================
def _load_image_config(db: Session) -> dict:
    """从 settings 库读 OSS 配置"""
    keys = [
        "oss_access_key_id", "oss_access_key_secret",
        "oss_bucket_name", "oss_endpoint",
    ]
    result = {}
    for key in keys:
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        result[key] = s.value if s and s.value else ""
    return result


def _require_config(cfg: dict, *required_keys: str) -> Optional[str]:
    """检查必填配置, 缺则返回错误信息"""
    missing = [k for k in required_keys if not cfg.get(k, "").strip()]
    if missing:
        return f"缺少配置: {', '.join(missing)}. 请先在「系统设置」中配置."
    return None


def _get_uploader(db: Session):
    """获取 OSS uploader 实例"""
    from app.services.oss_uploader import OSSUploader
    cfg = _load_image_config(db)
    err = _require_config(cfg, "oss_access_key_id", "oss_access_key_secret",
                          "oss_bucket_name", "oss_endpoint")
    if err:
        return None, err
    return OSSUploader(
        access_key_id=cfg["oss_access_key_id"],
        access_key_secret=cfg["oss_access_key_secret"],
        bucket_name=cfg["oss_bucket_name"],
        endpoint=cfg["oss_endpoint"],
    ), None


def _load_ai_config(db: Session) -> dict:
    """从 settings 库读千问 AI 配置（与 title_generator 同源）"""
    keys = ["ai_api_key", "ai_model", "ai_api_host"]
    result = {}
    for key in keys:
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        result[key] = s.value if s and s.value else ""
    return result


# ============================================================
# OSS 端点
# ============================================================
@router.get("/test-oss")
async def test_oss(db: Session = Depends(get_db)):
    """测试阿里 OSS 连接"""
    uploader, err = _get_uploader(db)
    if err:
        return {"success": False, "message": err}
    return {
        "success": True,
        "bucket": uploader.bucket_name,
        "endpoint": uploader.endpoint,
        "public_url_pattern": f"https://{uploader.bucket_name}.{uploader.endpoint}/{{object_key}}",
        "message": "OSS 连接正常"
    }


@router.post("/upload")
async def upload_image(req: UploadImageRequest, db: Session = Depends(get_db)):
    """上传图片到阿里OSS (public-read), 返回公网URL

    支持两种输入:
    - urls: 公网图片URL列表, 后端下载后上传OSS
    - image_b64: base64 编码图片字符串
    """
    from app.services.oss_uploader import make_product_object_key
    uploader, err = _get_uploader(db)
    if err:
        return {"success": False, "message": err}

    # 路径1: 公网URL列表 → 下载 → 上传OSS
    if req.urls:
        urls = [u for u in req.urls if u and str(u).strip()]
        details = []
        public_urls = []
        for u in urls:
            res = uploader.upload_from_url(u)
            details.append(res)
            if res.get("success") and res.get("url"):
                public_urls.append(res["url"])
        return {
            "success": len(public_urls) > 0,
            "uploaded_count": len(public_urls),
            "public_urls": public_urls,
            "details": details,
            "message": f"成功上传 {len(public_urls)}/{len(urls)} 张到OSS",
        }

    # 路径2: base64 字符串
    if req.image_b64:
        object_key = req.object_key
        if not object_key:
            ts = int(time.time())
            object_key = f"misc/upload_{ts}.jpg"
        try:
            result = uploader.upload_from_base64(
                req.image_b64, object_key, content_type=req.content_type
            )
            if result.get("success"):
                return {
                    "success": True,
                    "public_urls": [result["url"]],
                    "uploaded_count": 1,
                    "details": [result],
                    "message": "上传成功",
                }
            return {"success": False, "message": result.get("error", "上传失败")}
        except Exception as e:
            return {"success": False, "message": str(e)}

    return {"success": False, "message": "请提供 urls 或 image_b64"}


# ============================================================
# 千问生成 listing 提示词（PM 增强：先用 AI 写 prompt 再交给 Opus 文生图）
# ============================================================
import httpx as _httpx

async def _call_qwen_for_prompts(user_prompt: str, api_key: str, model: str, api_host: str) -> dict:
    """调千问生成结构化 JSON（自定义 system，专用于生图 prompt 生成）"""
    api_host = (api_host or "https://dashscope.aliyuncs.com/compatible-mode/v1").rstrip("/")
    url = f"{api_host}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model or "qwen-plus",
        "messages": [
            {"role": "system", "content": "You are an expert e-commerce product image prompt engineer for the Ozon marketplace (Russia). Write detailed English text-to-image prompts for AI image generation. Always reply with valid JSON only, no markdown fences."},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.8,
        "max_tokens": 3000,
    }
    async with _httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code != 200:
            raise Exception(f"AI API {resp.status_code}: {resp.text[:200]}")
        content = resp.json()["choices"][0]["message"]["content"]
    content = content.strip()
    if content.startswith("```"):
        parts = content.split("```")
        if len(parts) >= 2:
            content = parts[1]
            if content.lower().startswith("json"):
                content = content[4:]
    content = content.strip()
    import json as _json
    return _json.loads(content)


_ROLE_LABELS = ["主图", "细节图", "场景图", "包装图", "卖点图", "参数图", "特写图", "颜色款"]


@router.post("/ai-listing-prompts")
async def ai_listing_prompts(req: AiListingPromptsRequest, db: Session = Depends(get_db)):
    """用千问根据选品生成一组丰富的生图 prompt（{role,label,prompt}）

    前端「用千问生成提示词」按钮调用：先把选品信息交给千问写一组高质量英文生图提示词，
    用户可编辑后再交给 generate-listing-v2 生成 listing 图。
    """
    # 优先用 product_id 读真实商品信息
    title = req.title or ""
    keywords = req.keywords or ""
    desc = req.desc or ""
    if req.product_id:
        from app.models import Product
        p = db.query(Product).filter(Product.id == req.product_id).first()
        if p:
            title = p.title_ru or p.title_cn or title
            keywords = p.keywords or keywords
            desc = p.description_ru or p.description_cn or desc
    if not title.strip():
        return {"success": False, "error": "请先选择商品或填写标题"}

    # 千问配置
    ai = _load_ai_config(db)
    if not ai.get("ai_api_key", "").strip():
        return {"success": False, "error": "未配置千问 AI（请在「系统设置」配置 ai_api_key）"}

    n = max(1, min(req.n_images, 8))
    user_prompt = f"""Product: {title}
Selling points / keywords: {keywords}
Description: {desc}

Generate {n} distinct e-commerce product image prompts for the SAME product. Each prompt is a different angle/usage:
- cover a mix of: hero main shot (front view, clean), close-up material/texture detail, lifestyle/in-use scene, packaging/unboxing, feature highlight infographic, size/scale reference, color variants.
- professional e-commerce product photography, clean light/white background, soft studio lighting, sharp focus, high detail.
- make every prompt specific to THIS product (use its real name/material/selling points, not generic).

Return JSON ONLY (no markdown):
{{
  "prompts": [
    {{"role": "hero", "label": "主图", "prompt": "full English sentence describing the image"}},
    ...
  ]
}}
Each "prompt" must be a complete, vivid English sentence. Generate exactly {n} items."""

    try:
        result = await _call_qwen_for_prompts(
            user_prompt,
            ai["ai_api_key"],
            ai.get("ai_model") or "qwen-plus",
            ai.get("ai_api_host") or "https://dashscope.aliyuncs.com/compatible-mode/v1",
        )
    except Exception as e:
        return {"success": False, "error": f"千问调用失败: {e}"}

    raw = result.get("prompts") or []
    norm = []
    for i, p in enumerate(raw[:n]):
        if isinstance(p, dict):
            norm.append({
                "role": (p.get("role") or f"img{i+1}"),
                "label": (p.get("label") or _ROLE_LABELS[i % len(_ROLE_LABELS)]),
                "prompt": (p.get("prompt") or "").strip(),
            })
        elif isinstance(p, str):
            norm.append({"role": f"img{i+1}", "label": _ROLE_LABELS[i % len(_ROLE_LABELS)], "prompt": p.strip()})

    if not norm:
        return {"success": False, "error": "千问返回的提示词无法解析，请重试"}
    return {"success": True, "prompts": norm, "count": len(norm)}


# ============================================================
# 风格预设 + 专业电商 Listing 图角色定义（Opus 文生图版）
# Opus gpt-image-2 仅支持文生图, 故每张图都基于角色提示词 + 商品标题生成
# ============================================================

# 6 种风格预设（仅作为追加到提示词结尾的风格后缀）
STYLE_PRESETS = {
    "white_bg": {
        "name": "纯白底电商图（高保真）",
        "prompt_suffix": "Pure white background, studio lighting, product centered, e-commerce style, high detail, 4K",
        "strength": 0.82,
    },
    "home_scene": {
        "name": "温馨家居场景",
        "prompt_suffix": "Warm natural lighting, cozy home interior, lifestyle photography, soft shadows",
        "strength": 0.55,
    },
    "outdoor": {
        "name": "户外自然场景",
        "prompt_suffix": "Outdoor, golden hour lighting, cinematic, natural environment, depth of field",
        "strength": 0.52,
    },
    "instagram": {
        "name": "Instagram风格",
        "prompt_suffix": "Warm tones, flat lay composition, trendy aesthetic, bokeh background, Instagram style",
        "strength": 0.58,
    },
    "minimalist": {
        "name": "极简高级感",
        "prompt_suffix": "Minimalist, neutral gray background, clean composition, premium product photography",
        "strength": 0.78,
    },
    "russia": {
        "name": "俄罗斯本土场景",
        "prompt_suffix": "Moscow cityscape background, winter atmosphere, snow, Russian architecture, cinematic",
        "strength": 0.50,
    },
}

# 专业电商 Listing 图角色定义（高保真文生图版）
ECOMMERCE_LISTING_ROLES = [
    {
        "role": "hero",
        "label": "白底主图",
        "prompt": (
            "Professional e-commerce product photo, pure white background (#FFFFFF), "
            "studio softbox lighting from 45 degrees top-left and top-right, "
            "product perfectly centered, clean edges, high-resolution product photography style, 4K quality"
        ),
    },
    {
        "role": "hero_45",
        "label": "45度角展示",
        "prompt": (
            "Same exact product shown from a 45-degree three-quarter angle view, "
            "pure white background, professional studio lighting, product photography, "
            "show the side profile and front together, centered composition"
        ),
    },
    {
        "role": "detail_texture",
        "label": "材质细节特写",
        "prompt": (
            "Extreme close-up macro shot of the product material texture and surface detail, "
            "shallow depth of field, pure white or light gray background, "
            "product photography detail shot style"
        ),
    },
    {
        "role": "detail_feature",
        "label": "功能卖点特写",
        "prompt": (
            "Close-up showing the key functional feature of this product in action, "
            "real-world usage close-up, clean background, professional product demonstration photo"
        ),
    },
    {
        "role": "lifestyle_work",
        "label": "工作场景使用",
        "prompt": (
            "Person wearing/using this product in a realistic work environment, "
            "natural lighting, candid action shot showing practical use, "
            "lifestyle product photography, authentic usage scenario"
        ),
    },
    {
        "role": "lifestyle_scene",
        "label": "生活场景氛围",
        "prompt": (
            "Product placed in a natural lifestyle setting that matches its use case, "
            "warm ambient lighting, shallow depth of field, surrounding props related to the product category, "
            "editorial/lifestyle magazine photography style, aspirational mood"
        ),
    },
    {
        "role": "size_ref",
        "label": "尺寸比例参考",
        "prompt": (
            "Product held in an average adult hand for size reference, "
            "or placed next to common objects for scale comparison, "
            "clean light background, natural hand pose, product photography scale reference style"
        ),
    },
    {
        "role": "packaging_set",
        "label": "组合套装展示",
        "prompt": (
            "Product displayed as a complete set with accessories and packaging, "
            "flat lay or organized arrangement on white/light surface, "
            "top-down or slight angle view, e-commerce bundle display style, "
            "show everything included in the purchase"
        ),
    },
]

# 兼容旧代码的别名
LISTING_ROLES = ECOMMERCE_LISTING_ROLES


@router.post("/generate-listing-v2")
async def generate_listing_v2(req: Request, db: Session = Depends(get_db)):
    """Opus 文生图版 — gpt-image-2 生成 listing 组图并上传 OSS

    入参（前端 Products.vue 调用）：
    {
      "product_id": 1,
      "reference_urls": [...],     // 兼容字段, Opus 仅文生图, 本版忽略参考图
      "style_preset": "white_bg",  // 见 STYLE_PRESETS
      "custom_prompt": "",
      "custom_prompts": [...],     // 可选: 千问生成的多条英文 prompt, 优先于角色预设
      "n_images": 5,
      "sku_id": "sku_xxx"          // 可选: 生成的图打上该 sku_id 标签
    }
    """
    import json as _json
    from app.services.opus_client import (
        get_opus_client, b64_to_bytes, detect_image_content_type,
    )
    from app.services.oss_uploader import OSSUploader, make_product_object_key
    from app.models import Product

    data = _json.loads(await req.body())
    product_id = data.get("product_id")
    style_key = data.get("style_preset", "white_bg")
    custom_prompt = data.get("custom_prompt", "")
    custom_prompts = data.get("custom_prompts") or None
    n_images = int(data.get("n_images") or 5)
    n_images = max(1, min(n_images, 8))
    sku_id = data.get("sku_id")  # 可选：指定 SKU 后，生成的图会打上该 sku_id 标签

    # 图片生成走 Opus, 仅校验 OSS 配置（用于把图托管为 Ozon 可访问的公网 URL）
    cfg = _load_image_config(db)
    err = _require_config(cfg, "oss_access_key_id", "oss_access_key_secret",
                          "oss_bucket_name", "oss_endpoint")
    if err:
        return {"success": False, "error": err}

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"success": False, "error": f"商品 #{product_id} 不存在"}

    title_ru = product.title_ru or product.title_cn or "product"

    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["white_bg"])
    style_prompt = custom_prompt or style["prompt_suffix"]

    # 角色列表：优先用千问生成的 custom_prompts（每个是完整 prompt），否则用默认电商角色
    if custom_prompts and isinstance(custom_prompts, list) and len(custom_prompts) > 0:
        roles = [{"role": f"ai_{i}", "prompt": str(p)} for i, p in enumerate(custom_prompts[:n_images])]
    else:
        roles = LISTING_ROLES[:n_images]

    client = get_opus_client()

    async def _gen_raw(idx: int, role: dict):
        """生成单张图, 返回 url 或 b64_json（失败返回 None）。

        Opus gpt-image-2 仅文生图: 把角色提示词 + 商品标题 + 风格后缀拼成完整英文 prompt。
        """
        prompt = f"{role['prompt']}, {title_ru}, {style_prompt}"
        try:
            images = await client.generate_image(
                prompt=prompt, model="gpt-image-2", n=1, size="1024x1024"
            )
            if not images:
                logger.warning(f"生图 {role['role']} 返回空")
                return None
            img_data = images[0]
            return img_data.get("url") or img_data.get("b64_json")
        except Exception as e:
            logger.error(f"生成 {role['role']} 失败: {e}")
            return None

    # 并行生成：串行会 N×60s 超时挂死，并行后总耗时≈单张（约 25~40s）
    raw_list = await asyncio.gather(*[_gen_raw(i, r) for i, r in enumerate(roles)])

    # OSS uploader 是同步阻塞的（oss2），上传保持串行，避免并发踩同一 client
    uploader = OSSUploader(
        access_key_id=cfg["oss_access_key_id"],
        access_key_secret=cfg["oss_access_key_secret"],
        bucket_name=cfg["oss_bucket_name"],
        endpoint=cfg["oss_endpoint"],
    )

    generated = []  # 每张: {"url":..., "role":...}
    for idx, (b64_or_url, role) in enumerate(zip(raw_list, roles)):
        if not b64_or_url:
            continue
        try:
            if b64_or_url.startswith("http"):
                upload_res = uploader.upload_from_url(b64_or_url)
            else:
                img_bytes = b64_to_bytes(b64_or_url)
                content_type = detect_image_content_type(img_bytes)
                ext = "png" if content_type == "image/png" else "jpg"
                object_key = make_product_object_key(product_id, idx + 100, ext=ext)  # +100 避免和原图冲突
                upload_res = uploader.upload_image(img_bytes, object_key, content_type)

            if upload_res.get("success") and upload_res.get("url"):
                generated.append({"url": upload_res["url"], "role": role["role"]})
            else:
                logger.error(f"上传 {role['role']} 失败: {upload_res}")
        except Exception as e:
            logger.error(f"上传 {role['role']} 异常: {e}")

    # 追加到 product.images（不覆盖原图），AI 图标注 source='ai' 便于前端筛选/角标
    if generated:
        existing = product.images or []
        if isinstance(existing, str):
            try:
                existing = _json.loads(existing)
            except Exception:
                existing = [existing]
        if not isinstance(existing, list):
            existing = []
        # 规范化已有图片为对象数组（兜底）
        norm_existing = []
        for e in existing:
            if isinstance(e, str):
                norm_existing.append({"url": e, "source": "unknown", "role": None, "sku_id": None})
            elif isinstance(e, dict) and e.get("url"):
                e.setdefault("source", "unknown")
                e.setdefault("role", None)
                e.setdefault("sku_id", None)
                norm_existing.append(e)
        existing_urls = {e.get("url") for e in norm_existing}
        new_objs = [
            {"url": g["url"], "source": "ai", "role": g.get("role"), "sku_id": sku_id}
            for g in generated
            if g["url"] not in existing_urls
        ]
        merged = norm_existing + new_objs
        product.images = merged[:15]  # 最多 15 张
        db.commit()

    expected = len(roles)
    ok = len(generated)
    if ok == 0:
        message = "生图全部失败，请确认 Opus 中转站(koozhan.com)配置有效且网络可达后重试"
    elif ok < expected:
        message = f"部分成功：生成并上传 {ok}/{expected} 张（其余失败已跳过，可重试补齐）"
    else:
        message = f"成功生成并上传 {ok} 张 listing 图片到 OSS"

    return {
        "success": ok > 0,
        "product_id": product_id,
        "generated": ok,
        "expected": expected,
        "urls": [g["url"] for g in generated],
        "style": style["name"],
        "total_images": len(product.images or []) if product.images else 0,
        "message": message,
    }
