"""图片生成与OSS上传 API 路由

端点:
- POST /api/images/upload               上传图片到阿里OSS (返回公网URL)
- GET  /api/images/test-oss             测试OSS连接
- POST /api/images/generate-listing-v2  为商品生成 listing 组图 (Opus gpt-image-2 文生图 + OSS)

说明:
- 生图逻辑统一在 app/services/image_gen.py（全系统唯一生图入口），
  本路由只做 HTTP 参数解析与委托。AI 工作台的生图走 /api/ai-workbench/generate-image。
- 图片生成走 Opus (koozhan.com) 中转站, 模型 gpt-image-2, 仅支持文生图(text-to-image)。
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
      "reference_urls": [...],     // 兼容字段, Opus 仅文生图, 忽略参考图
      "style_preset": "white_bg",  // 见 image_gen.STYLE_PRESETS
      "custom_prompt": "",
      "custom_prompts": [...],     // 可选: 多条完整英文 prompt, 优先于角色预设
      "n_images": 5,
      "sku_id": "sku_xxx"          // 可选: 生成的图打上该 sku_id 标签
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
    )
