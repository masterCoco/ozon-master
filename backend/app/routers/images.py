"""图片生成与OSS上传 API 路由

端点:
- POST /api/images/analyze-ref          分析参考图风格
- POST /api/images/generate             单张文生图
- POST /api/images/generate-listing     为商品生成5张listing组图
- POST /api/images/upload               上传图片到阿里OSS (返回公网URL)
- POST /api/images/generate-and-upload  一站式生成+上传 (核心:返回公网URL列表)
- POST /api/images/test-oss             测试OSS连接
- GET  /api/images/test-apimart         测试apimart余额
"""
import json
import logging
import asyncio
from typing import Optional, List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.database import get_db, SessionLocal
from app.models import Settings as SettingsModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/images", tags=["图片生成与OSS"])


# ============================================================
# 请求/响应模型
# ============================================================
class AnalyzeRefRequest(BaseModel):
    image_url: str
    model: Optional[str] = "gpt-4o"


class GenerateImageRequest(BaseModel):
    prompt: str
    model: Optional[str] = "nano-banana-ext"
    n: Optional[int] = 1
    size: Optional[str] = "1024x1024"
    quality: Optional[str] = "high"


class GenerateListingRequest(BaseModel):
    product_id: int
    reference_urls: Optional[List[str]] = None
    n_images: Optional[int] = 5
    model: Optional[str] = "nano-banana-ext"
    use_reference: Optional[bool] = False  # 是否对主图用参考图
    upload_to_oss: Optional[bool] = False  # 生成后直接上传到OSS并返回公网URL


class UploadImageRequest(BaseModel):
    image_b64: Optional[str] = None  # base64编码图片 (可含 data:image/...;base64, 前缀)
    urls: Optional[List[str]] = None  # 公网图片URL列表 (后端下载后上传OSS)
    object_key: Optional[str] = None  # 不传则自动生成
    content_type: Optional[str] = "image/jpeg"


class GenerateAndUploadRequest(BaseModel):
    product_id: int
    reference_urls: Optional[List[str]] = None
    n_images: Optional[int] = 5
    model: Optional[str] = "nano-banana-ext"
    use_reference: Optional[bool] = False


class StylePackRequest(BaseModel):
    """借鉴参考图风格生成一组图

    参考图三种来源任选/混用, 后端统一归一化成公网URL:
      - ref_images_b64: 本地上传的图 (base64, 后端自动传OSS托管)
      - reference_urls: 已经是公网可访问的URL
      - product_id:     用该商品已有的图当参考 (配 use_product_images)
    """
    subject: str = ""                                  # 主体描述, 空则从商品标题取
    ref_images_b64: Optional[List[str]] = None
    reference_urls: Optional[List[str]] = None
    product_id: Optional[int] = None
    use_product_images: Optional[bool] = False
    n_images: Optional[int] = 5                        # 1~6
    model: Optional[str] = "nano-banana-ext"
    size: Optional[str] = "1024x1024"
    strength: Optional[float] = 0.55                   # 参考强度 0~1
    analyze_style: Optional[bool] = True               # 是否调 vision 抽风格DNA
    analyze_model: Optional[str] = "gpt-4o"
    extra_hint: Optional[str] = ""                     # 额外要求, 如材质/配色
    upload_to_oss: Optional[bool] = True               # 生成后直接托管, 给Ozon用
    save_to_product: Optional[bool] = False            # 写回商品图片字段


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
# 辅助: 从数据库读 apimart 和 oss 配置
# ============================================================
def _load_image_config(db: Session) -> dict:
    """从 settings 库读 apimart + oss 配置"""
    keys = [
        "apimart_api_key",
        "apimart_proxy",  # 可选：api.apimart.ai 国内被DNS污染，需走代理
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


def _get_generator(db: Session):
    """获取 apimart generator 实例"""
    from app.services.image_generator import ApimartImageGenerator
    cfg = _load_image_config(db)
    err = _require_config(cfg, "apimart_api_key")
    if err:
        return None, err
    return ApimartImageGenerator(api_key=cfg["apimart_api_key"], proxy=cfg.get("apimart_proxy")), None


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
# 端点
# ============================================================
@router.get("/test-apimart")
async def test_apimart(db: Session = Depends(get_db)):
    """测试 apimart 连接 + 查余额"""
    gen, err = _get_generator(db)
    if err:
        return {"success": False, "message": err}
    try:
        balance = await gen.check_balance()
        return {"success": True, "balance": balance, "message": "apimart 连接正常"}
    except Exception as e:
        return {"success": False, "message": f"apimart 连接失败: {type(e).__name__}: {e}"}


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


@router.post("/analyze-ref")
async def analyze_reference_image(req: AnalyzeRefRequest, db: Session = Depends(get_db)):
    """分析参考图的设计风格, 返回可用于生图的描述"""
    gen, err = _get_generator(db)
    if err:
        return {"success": False, "message": err}
    try:
        result = await gen.analyze_reference_image(req.image_url, model=req.model)
        return {"success": True, "result": result}
    except Exception as e:
        return {"success": False, "message": str(e)}


@router.post("/generate")
async def generate_image(req: GenerateImageRequest, db: Session = Depends(get_db)):
    """单张文生图 (返回 base64 或 URL)"""
    gen, err = _get_generator(db)
    if err:
        return {"success": False, "message": err}
    try:
        images = await gen.generate_text_to_image(
            prompt=req.prompt,
            model=req.model,
            n=req.n,
            size=req.size,
            quality=req.quality,
        )
        if not images:
            # 零张图就是失败，不能报 success:true 让前端以为跑通了
            return {
                "success": False,
                "model": req.model,
                "count": 0,
                "images": [],
                "message": "生图返回 0 张，请查看后端日志确认上游原因",
            }
        return {
            "success": True,
            "model": req.model,
            "count": len(images),
            "images": images,
        }
    except Exception as e:
        return {"success": False, "message": str(e)}


@router.post("/upload")
async def upload_image(req: UploadImageRequest, db: Session = Depends(get_db)):
    """上传图片到阿里OSS (public-read), 返回公网URL

    支持两种输入:
    - urls: 公网图片URL列表, 后端下载后上传OSS (前端 ImageLab 走这条, 修 P0 #2)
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
            import time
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


@router.post("/generate-listing")
async def generate_listing_images(req: GenerateListingRequest, db: Session = Depends(get_db)):
    """为商品生成5张listing组图 (返回 base64 列表)"""
    from app.models import Product
    gen, err = _get_generator(db)
    if err:
        return {"success": False, "message": err}

    product = db.query(Product).filter(Product.id == req.product_id).first()
    if not product:
        return {"success": False, "message": f"商品 #{req.product_id} 不存在"}

    # 取商品信息
    title_cn = product.title_cn or ""
    title_ru = product.title_ru or title_cn
    description_ru = product.description_ru or ""
    category_hint = product.category or ""

    # 是否使用参考图
    ref_urls = req.reference_urls if req.use_reference else None

    try:
        results = await gen.generate_listing_pack(
            product_title_cn=title_cn,
            product_title_ru=title_ru,
            product_description_ru=description_ru,
            category_hint=category_hint,
            reference_urls=ref_urls,
            model=req.model,
            n_images=req.n_images,
        )
        # 统计
        success_count = sum(1 for r in results if "image" in r)

        # 可选：生成后直接上传到 OSS，返回公网URL（生成图片并上传到OSS 一步到位）
        public_urls = []
        if req.upload_to_oss:
            from app.services.oss_uploader import OSSUploader, make_product_object_key
            from app.services.image_generator import b64_to_bytes, detect_image_content_type
            cfg = _load_image_config(db)
            try:
                oss_up = OSSUploader(
                    access_key_id=cfg["oss_access_key_id"],
                    access_key_secret=cfg["oss_access_key_secret"],
                    bucket_name=cfg["oss_bucket_name"],
                    endpoint=cfg["oss_endpoint"],
                )
                for idx, item in enumerate(results):
                    if "error" in item or "image" not in item:
                        continue
                    b64_or_url = item["image"].get("b64_json") or item["image"].get("url")
                    if not b64_or_url:
                        continue
                    if b64_or_url.startswith("http"):
                        res = oss_up.upload_from_url(b64_or_url)
                    else:
                        img_bytes = b64_to_bytes(b64_or_url)
                        ct = detect_image_content_type(img_bytes)
                        ext = "png" if ct == "image/png" else "jpg"
                        res = oss_up.upload_image(
                            img_bytes, make_product_object_key(req.product_id, idx, ext=ext), ct
                        )
                    if res.get("success") and res.get("url"):
                        public_urls.append(res["url"])
            except Exception as e:
                logger.error(f"generate-listing 上传OSS失败: {e}")

        return {
            "success": True,
            "product_id": req.product_id,
            "total": len(results),
            "success_count": success_count,
            "images": results,
            "public_urls": public_urls,  # OSS 公网地址，可直接给 Ozon API
        }
    except Exception as e:
        return {"success": False, "message": str(e)}


@router.post("/generate-and-upload")
async def generate_and_upload_listing(req: GenerateAndUploadRequest, db: Session = Depends(get_db)):
    """一键生成 listing 图 + 上传OSS + 写回商品库

    这是核心端点: 一次调用, 返回 5 张公网可访问的图, 可直接给Ozon API
    """
    from app.services.oss_uploader import make_product_object_key
    from app.services.image_generator import b64_to_bytes, detect_image_content_type
    from app.models import Product

    # 同时取 generator 和 uploader
    cfg = _load_image_config(db)
    err = _require_config(cfg, "apimart_api_key", "oss_access_key_id",
                          "oss_access_key_secret", "oss_bucket_name", "oss_endpoint")
    if err:
        return {"success": False, "message": err}

    product = db.query(Product).filter(Product.id == req.product_id).first()
    if not product:
        return {"success": False, "message": f"商品 #{req.product_id} 不存在"}

    title_cn = product.title_cn or ""
    title_ru = product.title_ru or title_cn
    description_ru = product.description_ru or ""
    category_hint = product.category or ""

    ref_urls = req.reference_urls if req.use_reference else None

    # 1. 生成图片
    from app.services.image_generator import ApimartImageGenerator
    gen = ApimartImageGenerator(api_key=cfg["apimart_api_key"], proxy=cfg.get("apimart_proxy"))

    try:
        generated = await gen.generate_listing_pack(
            product_title_cn=title_cn,
            product_title_ru=title_ru,
            product_description_ru=description_ru,
            category_hint=category_hint,
            reference_urls=ref_urls,
            model=req.model,
            n_images=req.n_images,
        )
    except Exception as e:
        return {"success": False, "stage": "generate", "message": str(e)}

    # 2. 上传每张到 OSS
    from app.services.oss_uploader import OSSUploader
    uploader = OSSUploader(
        access_key_id=cfg["oss_access_key_id"],
        access_key_secret=cfg["oss_access_key_secret"],
        bucket_name=cfg["oss_bucket_name"],
        endpoint=cfg["oss_endpoint"],
    )

    upload_results = []
    public_urls = []
    for idx, item in enumerate(generated):
        if "error" in item:
            upload_results.append({
                "role": item.get("role"),
                "success": False,
                "error": item["error"],
            })
            continue

        image_data = item["image"]
        b64_or_url = image_data.get("b64_json") or image_data.get("url")

        # 拿到二进制
        if b64_or_url and b64_or_url.startswith("http"):
            # URL 形式: 下载后上传
            upload_res = uploader.upload_from_url(b64_or_url)
        elif b64_or_url:
            # base64 形式
            img_bytes = b64_to_bytes(b64_or_url)
            content_type = detect_image_content_type(img_bytes)
            ext = "png" if content_type == "image/png" else "jpg"
            object_key = make_product_object_key(req.product_id, idx, ext=ext)
            upload_res = uploader.upload_image(img_bytes, object_key, content_type)
        else:
            upload_res = {"success": False, "error": "无图片数据"}

        # 记录
        upload_results.append({
            "role": item.get("role"),
            "success": upload_res.get("success", False),
            "url": upload_res.get("url"),
            "key": upload_res.get("key"),
            "error": upload_res.get("error"),
        })
        if upload_res.get("success") and upload_res.get("url"):
            public_urls.append(upload_res["url"])

    # 3. 写回商品库 (images 字段更新为公网URL列表)
    if public_urls:
        product.images = public_urls
        db.commit()
        logger.info(f"商品 #{req.product_id} images 字段已更新为 {len(public_urls)} 个公网URL")

    return {
        "success": True,
        "product_id": req.product_id,
        "total": len(generated),
        "uploaded_count": len(public_urls),
        "public_urls": public_urls,
        "details": upload_results,
        "message": f"成功生成并上传 {len(public_urls)} 张listing图片到OSS"
    }


# ============================================================
# PM 图片增强方案 — generate-listing-v2
# 支持 reference_urls + style_preset + custom_prompt
# 4 张用 nano-banana-ext 图生图，1 张用文生图
# ============================================================

# 6 种风格预设
STYLE_PRESETS = {
    "white_bg": {
        "name": "纯白底电商图（高保真）",
        "prompt_suffix": "Pure white background, studio lighting, product centered, e-commerce style, high detail, 4K, remove text and watermarks",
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

# ============================================================
# 千问生成 listing 提示词（PM 增强：先用 AI 写 prompt 再生成图）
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
# 专业电商 Listing 图角色定义（高保真图生图版）
# 核心原则：每张图都带参考图，Prompt 只描述"要变什么"
# strength 越高越像原商品，越低越允许 AI 发挥
# ============================================================
ECOMMERCE_LISTING_ROLES = [
    {
        "role": "hero",
        "label": "白底主图",
        "prompt": (
            "Professional e-commerce product photo, pure white background (#FFFFFF), "
            "studio softbox lighting from 45 degrees top-left and top-right, "
            "product perfectly centered, clean edges, remove all text/labels/watermarks "
            "from original image, high-resolution product photography style, 4K quality"
        ),
        "strength": 0.82,
        "desc": "基于真品做白底精修主图（去文字/水印，保留商品原貌）",
    },
    {
        "role": "hero_45",
        "label": "45度角展示",
        "prompt": (
            "Same exact product shown from a 45-degree three-quarter angle view, "
            "pure white background, professional studio lighting, product photography, "
            "show the side profile and front together, centered composition"
        ),
        "strength": 0.80,
        "desc": "同款商品45度侧角展示",
    },
    {
        "role": "detail_texture",
        "label": "材质细节特写",
        "prompt": (
            "Extreme close-up macro shot of the product material texture and surface detail, "
            "show leather grain, stitching quality, fabric weave or material structure, "
            "shallow depth of field, pure white or light gray background, "
            "product photography detail shot style"
        ),
        "strength": 0.78,
        "desc": "放大展示材质/做工细节",
    },
    {
        "role": "detail_feature",
        "label": "功能卖点特写",
        "prompt": (
            "Close-up showing the key functional feature of this product in action, "
            "demonstrate durability or special capability, real-world usage close-up, "
            "clean background, professional product demonstration photo"
        ),
        "strength": 0.72,
        "desc": "展示核心功能点（如防烫、耐磨）",
    },
    {
        "role": "lifestyle_work",
        "label": "工作场景使用",
        "prompt": (
            "Person wearing/using this product in a realistic work environment, "
            "natural lighting, candid action shot showing practical use, "
            "workshop or job site background slightly blurred (bokeh), "
            "lifestyle product photography, authentic usage scenario"
        ),
        "strength": 0.55,
        "desc": "真实使用场景（允许AI发挥场景创意）",
    },
    {
        "role": "lifestyle_scene",
        "label": "生活场景氛围",
        "prompt": (
            "Product placed in a natural lifestyle setting that matches its use case, "
            "warm ambient lighting, shallow depth of field, surrounding props related to the product category, "
            "editorial/lifestyle magazine photography style, aspirational mood"
        ),
        "strength": 0.50,
        "desc": "生活化氛围图（更多创作空间）",
    },
    {
        "role": "size_ref",
        "label": "尺寸比例参考",
        "prompt": (
            "Product held in an average adult hand for size reference, "
            "or placed next to common objects for scale comparison, "
            "clean light background, natural hand pose, product photography scale reference style"
        ),
        "strength": 0.75,
        "desc": "手拿/对比物展示尺寸",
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
        "strength": 0.65,
        "desc": "全套配件/包装平铺展示",
    },
]

# 兼容旧代码的别名
LISTING_ROLES = ECOMMERCE_LISTING_ROLES


@router.post("/generate-listing-v2")
async def generate_listing_v2(req: Request, db: Session = Depends(get_db)):
    """PM 图片增强 v2 — nano-banana-ext 图生图 + 风格预设

    入参：
    {
      "product_id": 1,
      "reference_urls": ["https://...", "https://..."],  // 用户选的参考图（可选）
      "style_preset": "white_bg",  // 6种预设
      "custom_prompt": "",  // 可选自定义 prompt
      "sku_id": "sku_xxx"  // 可选：指定 SKU 后，生成的图自动打上该 sku_id，
                            // 并用该 SKU 已有图片作参考（未传 reference_urls 时）
    }
    """
    import json as _json
    from app.services.image_generator import ApimartImageGenerator, b64_to_bytes, detect_image_content_type
    from app.services.oss_uploader import OSSUploader, make_product_object_key
    from app.models import Product

    data = _json.loads(await req.body())
    product_id = data.get("product_id")
    reference_urls = data.get("reference_urls", []) or []
    style_key = data.get("style_preset", "white_bg")
    custom_prompt = data.get("custom_prompt", "")
    # 千问生成的丰富提示词数组（每个元素是一张图的完整英文 prompt），优先于风格后缀
    custom_prompts = data.get("custom_prompts") or None
    n_images = int(data.get("n_images") or 5)
    n_images = max(1, min(n_images, 8))
    sku_id = data.get("sku_id")  # 可选：指定 SKU 后，生成的图会打上该 sku_id 标签

    # 加载配置
    cfg = _load_image_config(db)
    err = _require_config(cfg, "apimart_api_key", "oss_access_key_id",
                          "oss_access_key_secret", "oss_bucket_name", "oss_endpoint")
    if err:
        return {"success": False, "error": err}

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"success": False, "error": f"商品 #{product_id} 不存在"}

    # 若指定 SKU 且前端未显式传参考图，自动用该 SKU 已有图片作为参考
    if sku_id and not reference_urls:
        sku_imgs = product.images or []
        if isinstance(sku_imgs, str):
            try:
                sku_imgs = _json.loads(sku_imgs)
            except Exception:
                sku_imgs = []
        if isinstance(sku_imgs, list):
            reference_urls = [
                e.get("url") for e in sku_imgs
                if isinstance(e, dict) and e.get("sku_id") == sku_id and e.get("url")
            ]

    # 未显式传参考图、也没 SKU 参考时，自动把「采集到的真实商品图」作为参考做图生图。
    # 否则走纯文生图，模型会凭空脑补（之前空参考生成出手机壳之类无关商品）。
    if not reference_urls:
        seed_imgs = product.images or []
        if isinstance(seed_imgs, str):
            try:
                seed_imgs = _json.loads(seed_imgs)
            except Exception:
                seed_imgs = []
        if isinstance(seed_imgs, list):
            reference_urls = [
                (e if isinstance(e, str) else e.get("url"))
                for e in seed_imgs
                if (isinstance(e, str) and e)
                or (isinstance(e, dict) and e.get("url") and e.get("source") != "ai")
            ]

    # 参考图必须是真实商品图 —— 1688 采集会混入 15x8 的 svg 追踪像素，
    # 拿它做图生图的参考，出来的必然是废图
    from app.services.image_filter import is_valid_product_image
    reference_urls = [u for u in reference_urls if is_valid_product_image(u)]

    # 获取风格预设
    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["white_bg"])
    style_prompt = custom_prompt or style["prompt_suffix"]
    strength = style["strength"]

    # 商品信息
    title_ru = product.title_ru or product.title_cn or "product"
    title_cn = product.title_cn or ""

    # 角色列表：优先用千问生成的 custom_prompts（每个是完整 prompt），否则用默认 ECOMMERCE_LISTING_ROLES
    if custom_prompts and isinstance(custom_prompts, list) and len(custom_prompts) > 0:
        # 千问 prompt 模式：每张都用高保真图生图（strength 用风格预设值）
        roles = [
            {"role": f"ai_{i}", "full_prompt": str(p), "strength": strength}
            for i, p in enumerate(custom_prompts[:n_images])
        ]
    else:
        # 默认模式：使用专业电商角色（自带 per-image strength + label）
        roles = LISTING_ROLES[:n_images]

    gen = ApimartImageGenerator(api_key=cfg["apimart_api_key"], proxy=cfg.get("apimart_proxy"))
    uploader = OSSUploader(
        access_key_id=cfg["oss_access_key_id"],
        access_key_secret=cfg["oss_access_key_secret"],
        bucket_name=cfg["oss_bucket_name"],
        endpoint=cfg["oss_endpoint"],
    )

    async def _gen_raw(idx: int, role: dict):
        """生成单张图，返回 b64 或 url（失败返回 None，绝不抛，避免拖垮整批）

        高保真模式（2026-08-16 升级）：
        - 有参考图时：全部走图生图（img2img），每张独立 strength
        - 无参考图时：降级为纯文生图（质量会差，应尽量避免）
        - custom 模式：full_prompt 已是千问写好的完整 prompt
        """
        # 构建最终 prompt
        prompt = role.get("full_prompt") or f"{role['prompt']}, {title_ru}, {style_prompt}"

        # 每张图的独立 strength（角色定义优先 > 风格预设全局值）
        img_strength = role.get("strength", strength)

        try:
            if reference_urls:
                # ===== 高保真图生图：所有图片都带参考图 =====
                # 循环使用参考图（多张参考时轮换，单张则复用）
                ref = reference_urls[idx % len(reference_urls)]
                images = await gen.generate_with_reference(
                    prompt=prompt,
                    reference_urls=[ref],
                    model="nano-banana-ext",
                    n=1,
                    size="1024x1024",
                    strength=img_strength,
                )
            else:
                # 降级：无参考图时走纯文生图（质量差，仅兜底）
                logger.warning(f"图片 #{idx+1} ({role['role']}) 无参考图，降级为纯文生图")
                images = await gen.generate_text_to_image(
                    prompt=prompt,
                    model="nano-banana-ext",
                    n=1,
                    size="1024x1024",
                    quality="auto",
                )
            if not images:
                logger.warning(f"生图 {role['role']} 返回空")
                return None
            img_data = images[0]
            return img_data.get("b64_json") or img_data.get("url")
        except Exception as e:
            logger.error(f"生成 {role['role']} 失败: {e}")
            return None

    # 并行生成：串行会 5×60s 超时挂死，并行后总耗时≈单张（约 25~40s）
    raw_list = await asyncio.gather(*[_gen_raw(i, r) for i, r in enumerate(roles)])

    # OSS uploader 是同步阻塞的（oss2），上传保持串行，避免并发踩同一 client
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
        # 规范化已有图片为对象数组（_to_response 已规范化，这里兜底）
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
        message = "生图全部失败，请确认 Clash 代理已开启、apimart 配置有效后重试"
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


# ============================================================
# 风格克隆组图: 借鉴上传图的风格, 生成一组风格统一的商品图
# ============================================================
def _normalize_ref_images(req: "StylePackRequest", db: Session):
    """把三种来源的参考图统一成公网URL列表。

    apimart 是在它自己的服务器上去下载参考图的, 所以本地 base64 必须先托管到 OSS
    换成公网 URL, 否则上游根本拿不到图。
    返回 (urls, error_msg)
    """
    from app.services.image_generator import b64_to_bytes, detect_image_content_type
    import time as _time

    urls: List[str] = []

    # 来源1: 已经是公网URL, 直接用
    for u in (req.reference_urls or []):
        u = (u or "").strip()
        if u.startswith("http"):
            urls.append(u)

    # 来源2: 商品已有图
    if req.use_product_images and req.product_id:
        from app.models import Product
        p = db.query(Product).filter(Product.id == req.product_id).first()
        if p and p.images:
            imgs = p.images
            if isinstance(imgs, str):
                try:
                    imgs = json.loads(imgs)
                except Exception:
                    imgs = [imgs]
            for it in (imgs or [])[:3]:  # 最多取 3 张当参考, 再多会稀释风格
                u = it.get("url") if isinstance(it, dict) else it
                if isinstance(u, str) and u.startswith("http"):
                    urls.append(u)

    # 来源3: 本地上传的 base64 -> 传OSS拿公网URL
    b64_list = [b for b in (req.ref_images_b64 or []) if b and b.strip()]
    if b64_list:
        uploader, err = _get_uploader(db)
        if err:
            return [], "本地上传的参考图需要OSS托管才能给apimart访问。" + err
        for idx, b64 in enumerate(b64_list):
            try:
                raw = b64_to_bytes(b64)
                ct = detect_image_content_type(raw)
                ext = "png" if ct == "image/png" else "jpg"
                key = f"style-ref/{int(_time.time())}_{idx}.{ext}"
                res = uploader.upload_image(raw, key, ct)
                if res.get("success") and res.get("url"):
                    urls.append(res["url"])
                else:
                    logger.warning(f"参考图 #{idx} 上传OSS失败: {res}")
            except Exception as e:
                logger.error(f"参考图 #{idx} 处理失败: {e}")

    # 去重保序
    seen, uniq = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    return uniq, None


@router.post("/style-pack")
async def generate_style_pack(req: StylePackRequest, db: Session = Depends(get_db)):
    """借鉴参考图风格, 生成一组风格统一的商品图。

    和 /generate-listing 的区别: 那个只有第一张用参考图, 后面是纯文生图,
    出来的组图风格是散的; 这里每一张都带同一批参考图 + 同一段风格DNA。
    """
    from app.models import Product

    gen, err = _get_generator(db)
    if err:
        return {"success": False, "message": err}

    # 1) 参考图归一化成公网URL
    ref_urls, err = _normalize_ref_images(req, db)
    if err:
        return {"success": False, "message": err}
    if not ref_urls:
        return {
            "success": False,
            "message": "没有可用的参考图。请上传本地图片、填公网图片URL，或勾选用商品已有图。",
        }

    # 2) 主体描述: 没填就从商品标题兜底
    subject = (req.subject or "").strip()
    product = None
    if req.product_id:
        product = db.query(Product).filter(Product.id == req.product_id).first()
    if not subject and product:
        subject = (product.title_ru or product.title_cn or "").strip()
    if not subject:
        return {"success": False, "message": "请填写主体描述（生成什么产品），或选一个商品自动取标题。"}

    n = max(1, min(int(req.n_images or 5), 6))

    # 3) 生成
    try:
        pack = await gen.generate_style_pack(
            subject=subject,
            reference_urls=ref_urls,
            n_images=n,
            model=req.model or "nano-banana-ext",
            size=req.size or "1024x1024",
            strength=float(req.strength if req.strength is not None else 0.55),
            analyze_style=bool(req.analyze_style),
            analyze_model=req.analyze_model or "gpt-4o",
            extra_hint=req.extra_hint or "",
        )
    except Exception as e:
        return {"success": False, "message": str(e), "reference_urls": ref_urls}

    results = pack.get("images", [])

    # 4) 托管到 OSS (Ozon 只认公网可访问的图)
    public_urls: List[str] = []
    if req.upload_to_oss:
        from app.services.image_generator import b64_to_bytes, detect_image_content_type
        import time as _time
        uploader, up_err = _get_uploader(db)
        if up_err:
            logger.warning(f"style-pack 跳过OSS托管: {up_err}")
        else:
            for idx, item in enumerate(results):
                img = item.get("image")
                if not img:
                    continue
                src = img.get("url") or img.get("b64_json")
                if not src:
                    continue
                try:
                    if src.startswith("http"):
                        res = uploader.upload_from_url(src)
                    else:
                        raw = b64_to_bytes(src)
                        ct = detect_image_content_type(raw)
                        ext = "png" if ct == "image/png" else "jpg"
                        key = f"style-pack/{int(_time.time())}_{idx}.{ext}"
                        res = uploader.upload_image(raw, key, ct)
                    if res.get("success") and res.get("url"):
                        item["public_url"] = res["url"]
                        public_urls.append(res["url"])
                except Exception as e:
                    logger.error(f"style-pack 第 {idx + 1} 张托管失败: {e}")

    # 5) 可选写回商品图库 (沿用 generate-listing-v2 的对象数组格式)
    saved = 0
    if req.save_to_product and product and public_urls:
        existing = product.images or []
        if isinstance(existing, str):
            try:
                existing = json.loads(existing)
            except Exception:
                existing = [existing]
        if not isinstance(existing, list):
            existing = []
        norm = []
        for e in existing:
            if isinstance(e, str):
                norm.append({"url": e, "source": "unknown", "role": None, "sku_id": None})
            elif isinstance(e, dict) and e.get("url"):
                e.setdefault("source", "unknown")
                e.setdefault("role", None)
                e.setdefault("sku_id", None)
                norm.append(e)
        have = {e.get("url") for e in norm}
        for item in results:
            u = item.get("public_url")
            if u and u not in have:
                norm.append({"url": u, "source": "ai", "role": item.get("role"), "sku_id": None})
                have.add(u)
                saved += 1
        # JSON 列必须换新引用才会触发 UPDATE, 同引用改动 SQLAlchemy 检测不到
        product.images = list(norm[:15])
        db.commit()

    ok = sum(1 for r in results if "image" in r)
    return {
        "success": ok > 0,
        "subject": subject,
        "reference_urls": ref_urls,
        "style": pack.get("style"),
        "total": len(results),
        "success_count": ok,
        "images": results,
        "public_urls": public_urls,
        "saved_to_product": saved,
    }
