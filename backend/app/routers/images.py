"""图片生成与OSS上传 API 路由

端点:
- POST /api/images/upload               上传图片到阿里OSS (返回公网URL)
- GET  /api/images/test-oss             测试OSS连接
- POST /api/images/generate-listing-v2  为商品生成 listing 组图 (visionary 文生图 + OSS)
- POST /api/images/analyze              智能图片分析 (Vision 多模态, 看图产出生图提示词)

说明:
- 生图逻辑统一在 app/services/image_gen.py（全系统唯一生图入口），
  本路由只做 HTTP 参数解析与委托。AI 工作台的生图走 /api/ai-workbench/generate-image。
- 图片生成走 visionary 中转站 (gpt-image-2 / nano-banana 系列), 支持文生图 + 图生图。
- 图片分析(视觉)默认与文本共用 wawapii 中转站 (Claude 系列, 原生支持看图多模态);
  若 settings 表单独配置 vision_api_key / vision_base_url 则优先使用 (可选独立视觉端点)。
- OSS 仅用于把生成的图托管为 Ozon 可访问的公网 URL。
"""
import time
import logging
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


class AnalyzeImageRequest(BaseModel):
    images: Optional[List[dict]] = None  # [{"b64_json": "..."}] 或 [{"url": "..."}], 最多 5 张
    seed_keywords: Optional[str] = ""    # 可选, 引导热搜词方向
    interface: Optional[str] = "default"  # default | opus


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
# 商品 Listing 组图生成（委托 image_gen 统一服务）
# ============================================================
@router.post("/generate-listing-v2")
async def generate_listing_v2(req: Request, db: Session = Depends(get_db)):
    """为商品生成 listing 组图并上传 OSS（商品库画廊 / 快捷生图 / SKU 生图调用）

    入参：
    {
      "product_id": 1,
      "reference_urls": [...],     // 兼容字段, 已采集图自动作参考, 这里可显式覆盖
      "style_preset": "white_bg",  // 见 image_gen.STYLE_PRESETS
      "custom_prompt": "",
      "custom_prompts": [...],     // 可选: 多条完整英文 prompt, 优先于角色预设
      "n_images": 5,
      "sku_id": "sku_xxx",         // 可选: 生成的图打上该 sku_id 标签
      "model": "gpt-image-2",      // 可选: gpt-image-2 / nano-banana-pro / nano-banana-2-lite / nano-banana-pro-cl
      "use_reference": true,       // 可选: 用商品采集图作参考(图生图)
      "resolution": "1K",          // 可选: 1K / 2K / 4K
      "optimize_chinese_text": false,  // 可选: 仅 nano-banana-pro 生效
      "reference_images": [...]    // 可选: 显式参考图(URL/DataURI), 覆盖自动采集
    }
    """
    import json as _json
    from app.services import image_gen

    try:
        data = _json.loads(await req.body())
    except Exception:
        return {"success": False, "error": "请求体不是合法 JSON"}

    product_id = data.get("product_id")
    if not product_id:
        return {"success": False, "error": "缺少 product_id"}

    return await image_gen.generate_for_product(
        db,
        product_id=product_id,
        style_key=data.get("style_preset", "white_bg"),
        custom_prompt=data.get("custom_prompt", ""),
        custom_prompts=data.get("custom_prompts"),
        n_images=data.get("n_images", 5),
        sku_id=data.get("sku_id"),
        model=data.get("model") or image_gen.get_default_image_model(db),
        use_reference=data.get("use_reference", True),
        resolution=data.get("resolution", "1K"),
        optimize_chinese_text=data.get("optimize_chinese_text", False),
        reference_images=data.get("reference_images"),
        # 上架页 AI 补图默认走「严格还原 + 一致性质检」，避免补出来的图不是这件商品
        fidelity=data.get("fidelity", "strict"),
        verify=data.get("verify", True),
        min_score=data.get("min_score", 60),
    )


# ============================================================
# 智能图片分析（Vision 多模态 → 生图提示词）
# ============================================================
@router.post("/analyze")
async def analyze_image(req: AnalyzeImageRequest, db: Session = Depends(get_db)):
    """智能图片分析: 看图提炼卖点/风格, 产出可直接用于文生图的 Prompt

    入参:
    {
      "images": [{"b64_json": "..."} 或 {"url": "https://..."}],  // 最多 5 张
      "seed_keywords": "可选 引导方向",
      "interface": "default" | "opus"   // default=系统默认视觉模型, opus=深度分析
    }

    返回:
    {
      "success": true,
      "features": [...], "target_audience": [...], "style_tags": [...],
      "seed_prompt": "英文生图提示词", "description": "...",
      "interface": "default", "model": "claude-haiku-4-5-20251001"
    }
    """
    from app.services.opus_client import get_vision_client, VISION_API_KEY, VISION_BASE_URL

    images = req.images or []
    if not images:
        return {"success": False, "error": "请提供至少一张图片 (images)"}
    if len(images) > 5:
        return {"success": False, "error": "最多支持 5 张图片"}

    # base64 体积护栏: 单张上限 ~8MB, 防止超出视觉模型上下文
    clean_images = []
    for img in images[:5]:
        if img.get("b64_json"):
            b64 = img["b64_json"]
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            if len(b64) > 11_000_000:  # ~8MB base64
                return {"success": False, "error": "单张图片过大, 请压缩后重试"}
            clean_images.append({"b64_json": b64})
        elif img.get("url"):
            clean_images.append({"url": img["url"]})

    if not clean_images:
        return {"success": False, "error": "图片格式不支持, 需含 b64_json 或 url"}

    interface = req.interface if req.interface in ("default", "opus") else "default"
    # 视觉分析默认与文本共用 wawapii (opus_api_key / opus_base_url, Claude 系列原生支持视觉);
    # 若 settings 表单独配置了 vision_api_key / vision_base_url 则优先使用 (可选独立视觉端点).
    cfg = {}
    for key in ("vision_api_key", "vision_base_url", "opus_api_key", "opus_base_url"):
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        cfg[key] = s.value if s and s.value else ""
    v_key = cfg.get("vision_api_key") or cfg.get("opus_api_key") or VISION_API_KEY
    v_url = cfg.get("vision_base_url") or cfg.get("opus_base_url") or VISION_BASE_URL
    client = get_vision_client(api_key=v_key, base_url=v_url)
    try:
        result = await client.analyze_image(
            images=clean_images,
            seed_keywords=req.seed_keywords or "",
            interface=interface,
        )
        return {
            "success": True,
            "features": result.get("features", []),
            "target_audience": result.get("target_audience", []),
            "style_tags": result.get("style_tags", []),
            "seed_prompt": result.get("seed_prompt", ""),
            "description": result.get("description", ""),
            "interface": interface,
            "model": result.get("model", ""),
        }
    except Exception as e:
        logger.error(f"图片分析失败: {e}")
        return {"success": False, "error": str(e)[:300]}
