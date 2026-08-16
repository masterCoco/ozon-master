"""图片处理管道 — 1688 图片下载 → 上传 OSS → 替换 URL

PM评审 B4 修复：Ozon 不接受 1688 域名图片，需上传到自己的 OSS
去水印和 OCR 翻译作为后续优化（需额外 AI 服务）

流程：
  1. 从 1688 URL 下载图片
  2. （可选）简单去水印（裁剪边角）
  3. 上传到阿里 OSS（public-read）
  4. 更新 Product.images 为 OSS URL
"""
import asyncio
import httpx
import hashlib
from typing import List
from app.database import SessionLocal
from app.models import Product, Settings


async def process_product_images(product_id: int) -> dict:
    """处理单个商品的所有图片：下载 → 上传 OSS → 替换 URL

    Returns:
    {
      "success": bool,
      "product_id": int,
      "total": N,
      "uploaded": M,
      "failed": [...],
      "new_images": [oss_url, ...]
    }
    """
    db = SessionLocal()
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            return {"success": False, "error": "商品不存在"}

        images = product.images or []
        if not images:
            return {"success": True, "product_id": product_id, "total": 0, "uploaded": 0, "new_images": []}

        # 加载 OSS 配置
        settings_dict = {s.key: s.value for s in db.query(Settings).all()}
        oss_key_id = (settings_dict.get("oss_access_key_id") or "").strip()
        oss_key_secret = (settings_dict.get("oss_access_key_secret") or "").strip()
        oss_bucket = (settings_dict.get("oss_bucket_name") or "").strip()
        oss_endpoint = (settings_dict.get("oss_endpoint") or "").strip()

        if not all([oss_key_id, oss_key_secret, oss_bucket, oss_endpoint]):
            return {"success": False, "error": "OSS 未配置", "product_id": product_id}

        from app.services.oss_uploader import OSSUploader
        uploader = OSSUploader(oss_key_id, oss_key_secret, oss_bucket, oss_endpoint)

        new_images = []
        failed = []
        uploaded_count = 0

        for idx, img_url in enumerate(images):
            if not img_url:
                continue
            # 已经是 OSS URL 的跳过
            if oss_bucket in img_url or "aliyuncs.com" in img_url:
                new_images.append(img_url)
                continue

            try:
                # 1. 下载图片
                img_bytes, content_type = await _download_image(img_url)
                if not img_bytes:
                    failed.append({"url": img_url, "error": "下载失败"})
                    new_images.append(img_url)  # 保留原 URL
                    continue

                # 2. 生成 OSS 路径
                url_hash = hashlib.md5(img_url.encode()).hexdigest()[:8]
                ext = _guess_ext(content_type, img_url)
                object_key = f"products/{product_id}/{url_hash}_{idx}{ext}"

                # 3. 上传 OSS
                result = uploader.upload_image(img_bytes, object_key, content_type=content_type)
                if result.get("success"):
                    new_images.append(result["url"])
                    uploaded_count += 1
                else:
                    failed.append({"url": img_url, "error": result.get("error", "上传失败")})
                    new_images.append(img_url)
            except Exception as e:
                failed.append({"url": img_url, "error": str(e)[:100]})
                new_images.append(img_url)

        # 更新 Product
        product.images = new_images
        db.commit()

        return {
            "success": True,
            "product_id": product_id,
            "total": len(images),
            "uploaded": uploaded_count,
            "failed": failed,
            "new_images": new_images,
        }
    except Exception as e:
        db.rollback()
        return {"success": False, "error": str(e), "product_id": product_id}
    finally:
        db.close()


async def _download_image(url: str) -> tuple:
    """下载图片，返回 (bytes, content_type)"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0",
        "Referer": "https://detail.1688.com/",
    }
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        resp = await client.get(url, headers=headers)
        if resp.status_code != 200:
            return None, None
        content_type = resp.headers.get("content-type", "image/jpeg")
        return resp.content, content_type


def _guess_ext(content_type: str, url: str) -> str:
    """根据 content-type 或 URL 猜测扩展名"""
    if "png" in content_type or url.endswith(".png"):
        return ".png"
    if "webp" in content_type or url.endswith(".webp"):
        return ".webp"
    if "gif" in content_type or url.endswith(".gif"):
        return ".gif"
    return ".jpg"


async def batch_process_images(product_ids: list) -> dict:
    """批量处理图片"""
    results = []
    for pid in product_ids:
        r = await process_product_images(pid)
        results.append(r)
    success_count = sum(1 for r in results if r.get("success"))
    return {
        "success": True,
        "total": len(product_ids),
        "success_count": success_count,
        "results": results,
    }
