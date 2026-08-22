"""阿里 OSS 图片上传服务

功能:
1. 上传图片到阿里 OSS bucket (设 public-read 让 Ozon 可访问)
2. 返回公网 URL
3. 支持批量上传 + 自动命名

注意:
- bucket 保持私有, 但每个 Object 设 public-read 让单个图片公开可访问
- 上传用 GBK 编码时路径要 URL-safe
- 阿里 OSS endpoint: oss-cn-beijing.aliyuncs.com (外网)
- 公网 URL 格式: https://{bucket}.{endpoint}/{object_key}
"""
import os
import io
import time
import hashlib
import logging
from typing import Optional, List, Dict
from datetime import datetime

import oss2

logger = logging.getLogger(__name__)


class OSSUploader:
    """阿里 OSS 上传器

    使用方式:
        uploader = OSSUploader(access_key_id, access_key_secret, bucket, endpoint)
        result = uploader.upload_image(image_bytes, object_key="products/abc_001.jpg")
        # result: {"url": "https://...", "key": "products/abc_001.jpg", "size": 12345}
    """

    def __init__(self, access_key_id: str, access_key_secret: str,
                 bucket_name: str, endpoint: str):
        self.bucket_name = bucket_name
        self.endpoint = endpoint
        self.access_key_id = access_key_id
        self.access_key_secret = access_key_secret

        # 创建 OSS 认证和 bucket 句柄
        self.auth = oss2.Auth(access_key_id, access_key_secret)
        self.bucket = oss2.Bucket(self.auth, endpoint, bucket_name)

        # 测试连接
        try:
            self.bucket.get_bucket_info()
            logger.info(f"OSS 连接成功: {bucket_name} @ {endpoint}")
        except oss2.exceptions.OssError as e:
            logger.error(f"OSS 连接失败: {e}")
            raise

    def upload_image(self, image_bytes: bytes, object_key: str,
                     content_type: str = "image/jpeg") -> Dict:
        """上传图片到 OSS, 设 public-read 让 Ozon 可访问

        参数:
            image_bytes: 图片二进制内容
            object_key: OSS 对象路径, 例如 "products/abc_001.jpg"
            content_type: MIME 类型

        返回:
            {"url": 公网URL, "key": 对象路径, "size": 字节数, "etag": ETag}
        """
        try:
            # 上传并设置 object ACL 为 public-read
            headers = {
                'x-oss-object-acl': 'public-read',
                'Content-Type': content_type,
                'Cache-Control': 'public, max-age=31536000',  # 1年缓存
            }
            result = self.bucket.put_object(object_key, image_bytes, headers=headers)

            # 构造公网 URL
            url = self._build_public_url(object_key)

            return {
                "success": True,
                "url": url,
                "key": object_key,
                "size": len(image_bytes),
                "etag": result.etag,
                "content_type": content_type,
            }
        except oss2.exceptions.OssError as e:
            logger.error(f"OSS 上传失败 [{object_key}]: {e}")
            return {
                "success": False,
                "error": str(e),
                "key": object_key,
            }

    def upload_from_base64(self, b64_data: str, object_key: str,
                           content_type: str = "image/png") -> Dict:
        """上传 base64 编码图片 (Opus gpt-image-2 返回 b64_json 时使用)"""
        import base64
        # 去掉可能的 data:image/...;base64, 前缀
        if "," in b64_data:
            b64_data = b64_data.split(",", 1)[1]
        image_bytes = base64.b64decode(b64_data)
        return self.upload_image(image_bytes, object_key, content_type)

    def upload_from_url(self, source_url: str, object_key: Optional[str] = None) -> Dict:
        """从公网 URL 下载并上传到 OSS"""
        import httpx
        try:
            with httpx.Client(timeout=30, follow_redirects=True) as client:
                resp = client.get(source_url)
                resp.raise_for_status()
                image_bytes = resp.content

                # 自动推断 MIME
                content_type = resp.headers.get("content-type", "image/jpeg")

                # 自动生成 object_key
                if not object_key:
                    ext = content_type.split("/")[-1].split(";")[0]
                    if ext not in ("jpeg", "jpg", "png", "webp"):
                        ext = "jpg"
                    hash_id = hashlib.md5(image_bytes[:1024]).hexdigest()[:12]
                    object_key = f"products/{hash_id}_{int(time.time())}.{ext}"

                return self.upload_image(image_bytes, object_key, content_type)
        except Exception as e:
            logger.error(f"从 URL 上传失败 [{source_url}]: {e}")
            return {"success": False, "error": str(e), "source_url": source_url}

    def batch_upload(self, items: List[Dict]) -> List[Dict]:
        """批量上传, items: [{bytes: ..., key: ..., content_type: ...}, ...]"""
        results = []
        for item in items:
            res = self.upload_image(
                image_bytes=item["bytes"],
                object_key=item["key"],
                content_type=item.get("content_type", "image/jpeg"),
            )
            results.append(res)
        return results

    def _build_public_url(self, object_key: str) -> str:
        """构造公网 URL (bucket 外网 endpoint)"""
        return f"https://{self.bucket_name}.{self.endpoint}/{object_key}"

    def delete_object(self, object_key: str) -> bool:
        """删除 OSS 对象"""
        try:
            self.bucket.delete_object(object_key)
            return True
        except oss2.exceptions.OssError as e:
            logger.error(f"删除失败 [{object_key}]: {e}")
            return False

    def object_exists(self, object_key: str) -> bool:
        """检查对象是否存在"""
        try:
            return self.bucket.object_exists(object_key)
        except Exception:
            return False


def make_product_object_key(product_id: int, image_idx: int, ext: str = "jpg") -> str:
    """生成商品 listing 图片的标准 key

    格式: products/{product_id}/listing_{idx}_{timestamp}.{ext}
    """
    ts = int(time.time())
    return f"products/{product_id}/listing_{image_idx}_{ts}.{ext}"


def make_reference_object_key(product_id: int, image_idx: int = 0) -> str:
    """生成参考图存储 key"""
    ts = int(time.time())
    return f"products/{product_id}/ref_{image_idx}_{ts}.jpg"


# ============================================================
# 单例 (供业务调用)
# ============================================================
_default_uploader: Optional[OSSUploader] = None


def init_default_uploader(access_key_id: str, access_key_secret: str,
                          bucket_name: str = "aabbcc-112233",
                          endpoint: str = "oss-cn-beijing.aliyuncs.com") -> OSSUploader:
    """初始化全局默认 uploader"""
    global _default_uploader
    _default_uploader = OSSUploader(access_key_id, access_key_secret, bucket_name, endpoint)
    return _default_uploader


def get_uploader() -> OSSUploader:
    """获取默认 uploader (需先初始化)"""
    if _default_uploader is None:
        raise RuntimeError("OSS uploader 未初始化, 请先调用 init_default_uploader")
    return _default_uploader