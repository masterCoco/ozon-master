"""统一 AI 生图服务（全系统唯一生图入口）

所有生图链路（商品库画廊、AI 工作台、一键流水线自动生图）都委托本模块：
- generate_for_product(): 为商品生成 listing 组图 → OSS → 落库 product.images
- generate_raw():         裸文生图（工作台自由创作，不落库）

生图模型: Opus (koozhan.com) gpt-image-2, 仅支持文生图 (text-to-image)。
配置来源: settings 表 opus_api_key / opus_base_url, 缺省用 opus_client 内置默认。
"""
import asyncio
import logging
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import Settings as SettingsModel

logger = logging.getLogger(__name__)


# ============================================================
# 风格预设（文生图: 仅作为追加到提示词结尾的风格后缀）
# ============================================================
STYLE_PRESETS = {
    "white_bg": {
        "name": "纯白底电商图",
        "prompt_suffix": "Pure white background, studio lighting, product centered, e-commerce style, high detail, 4K",
    },
    "home_scene": {
        "name": "温馨家居场景",
        "prompt_suffix": "Warm natural lighting, cozy home interior, lifestyle photography, soft shadows",
    },
    "outdoor": {
        "name": "户外自然场景",
        "prompt_suffix": "Outdoor, golden hour lighting, cinematic, natural environment, depth of field",
    },
    "instagram": {
        "name": "Instagram风格",
        "prompt_suffix": "Warm tones, flat lay composition, trendy aesthetic, bokeh background, Instagram style",
    },
    "minimalist": {
        "name": "极简高级感",
        "prompt_suffix": "Minimalist, neutral gray background, clean composition, premium product photography",
    },
    "russia": {
        "name": "俄罗斯本土场景",
        "prompt_suffix": "Moscow cityscape background, winter atmosphere, snow, Russian architecture, cinematic",
    },
}


# ============================================================
# 专业电商 Listing 图角色定义（唯一来源）
# ============================================================
ROLE_PROMPTS = [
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


# ============================================================
# 配置 / 客户端
# ============================================================
def _load_oss_config(db: Session) -> dict:
    keys = [
        "oss_access_key_id", "oss_access_key_secret",
        "oss_bucket_name", "oss_endpoint",
    ]
    result = {}
    for key in keys:
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        result[key] = s.value if s and s.value else ""
    return result


def get_opus_from_db(db: Session):
    """从 settings 表读取 Opus 配置构建客户端（设置优先, 内置默认兜底）"""
    from app.services.opus_client import get_opus_client, DEFAULT_API_KEY, DEFAULT_BASE_URL
    cfg = {}
    for key in ("opus_api_key", "opus_base_url"):
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        cfg[key] = s.value if s and s.value else ""
    return get_opus_client(
        api_key=cfg.get("opus_api_key") or DEFAULT_API_KEY,
        base_url=cfg.get("opus_base_url") or DEFAULT_BASE_URL,
    )


def get_image_client(db: Session):
    """生图专用客户端: visionary 中转站 (异步任务模式).

    从 settings 读 image_base_url / image_api_key, 缺省用 opus_client 内置的
    VISIONARY_BASE_URL / VISIONARY_API_KEY。 chat(关键词/分析/场景识别)仍走 koozhan。
    """
    from app.services.opus_client import get_opus_client, VISIONARY_API_KEY, VISIONARY_BASE_URL
    cfg = {}
    for key in ("image_api_key", "image_base_url"):
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        cfg[key] = s.value if s and s.value else ""
    return get_opus_client(
        api_key=cfg.get("image_api_key") or VISIONARY_API_KEY,
        base_url=cfg.get("image_base_url") or VISIONARY_BASE_URL,
    )


def _get_uploader(db: Session):
    """获取 OSS uploader（配置缺失时返回错误信息）"""
    from app.services.oss_uploader import OSSUploader
    cfg = _load_oss_config(db)
    missing = [k for k in ("oss_access_key_id", "oss_access_key_secret",
                           "oss_bucket_name", "oss_endpoint") if not cfg.get(k, "").strip()]
    if missing:
        return None, f"缺少配置: {', '.join(missing)}. 请先在「系统设置」中配置."
    return OSSUploader(
        access_key_id=cfg["oss_access_key_id"],
        access_key_secret=cfg["oss_access_key_secret"],
        bucket_name=cfg["oss_bucket_name"],
        endpoint=cfg["oss_endpoint"],
    ), None


# ============================================================
# 核心能力: 为商品生成 listing 组图（生成 → OSS → 落库）
# ============================================================
async def generate_for_product(
    db: Session,
    product_id: int,
    style_key: str = "white_bg",
    custom_prompt: str = "",
    custom_prompts: Optional[List[str]] = None,
    n_images: int = 5,
    sku_id: Optional[str] = None,
) -> dict:
    """为商品生成一组 listing 图并上传 OSS、追加到 product.images

    Returns:
        {"success", "product_id", "generated", "expected", "urls", "style", "message"}
    """
    import json as _json
    from app.services.opus_client import b64_to_bytes, detect_image_content_type
    from app.services.oss_uploader import make_product_object_key
    from app.models import Product

    n_images = max(1, min(int(n_images or 5), 8))

    uploader, err = _get_uploader(db)
    if err:
        return {"success": False, "error": err}

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"success": False, "error": f"商品 #{product_id} 不存在"}

    title_ru = product.title_ru or product.title_cn or "product"
    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["white_bg"])
    style_prompt = custom_prompt or style["prompt_suffix"]

    # 角色列表: 优先用自定义 prompts（千问/工作台生成的完整 prompt），否则用默认电商角色
    if custom_prompts and isinstance(custom_prompts, list) and len(custom_prompts) > 0:
        roles = [{"role": f"ai_{i}", "label": f"AI{i + 1}", "prompt": str(p)}
                 for i, p in enumerate(custom_prompts[:n_images])]
    else:
        roles = ROLE_PROMPTS[:n_images]

    client = get_image_client(db)

    async def _gen_raw(idx: int, role: dict):
        """生成单张图, 返回 url 或 b64_json（失败返回 None）"""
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

    # 并行生成: 串行会 N×60s 超时挂死, 并行后总耗时≈单张
    raw_list = await asyncio.gather(*[_gen_raw(i, r) for i, r in enumerate(roles)])

    # OSS uploader 是同步阻塞的（oss2）, 上传保持串行, 避免并发踩同一 client
    generated = []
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

    # 追加到 product.images（不覆盖原图）, AI 图标注 source='ai'
    if generated:
        existing = product.images or []
        if isinstance(existing, str):
            try:
                existing = _json.loads(existing)
            except Exception:
                existing = [existing]
        if not isinstance(existing, list):
            existing = []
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
        message = "生图全部失败，请确认生图中转站(visionary)配置有效且网络可达后重试"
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
# 裸文生图（工作台自由创作, 不落库）
# ============================================================
async def generate_raw(
    db: Session,
    prompt: str,
    n: int = 1,
    size: str = "1024x1024",
    quality: str = "standard",
    upload_to_oss: bool = True,
    product_id: Optional[int] = None,
) -> dict:
    """自由文生图.

    默认 upload_to_oss=True: 生成后逐张上传 OSS 并产出公网 URL（Ozon 上品需要稳定公网 URL，
    Opus 返回的临时 URL 会过期、b64 不入 OSS，都不能直接给 Ozon）。
    product_id 给定时，上传成功的图追加到 product.images（source='ai'），
    让「去上架审核」能直接带图。

    Returns:
        {"success", "model", "count", "images": [{"url"}], "uploaded_to_oss"}
    """
    if not (prompt or "").strip():
        return {"success": False, "error": "prompt 不能为空"}

    n = max(1, min(int(n or 1), 4))
    if size not in ("1024x1024", "1024x1536", "1536x1024"):
        size = "1024x1024"

    client = get_image_client(db)
    try:
        images = await client.generate_image(
            prompt=prompt, model="gpt-image-2", n=n, size=size, quality=quality,
        )
    except Exception as e:
        logger.error(f"自由生图失败: {e}")
        return {"success": False, "error": f"自由生图失败: {e}"}
    if not images:
        return {"success": False, "error": "Opus 返回空结果"}

    # 默认上传 OSS 并产出公网 URL（Ozon 不可用临时/内联图）
    oss_images = images
    if upload_to_oss:
        uploader, err = _get_uploader(db)
        if err:
            # 无 OSS 配置时退化为返回原始结果（仍可预览，但不能上架）
            logger.warning(f"OSS 未配置，自由生图返回原始结果: {err}")
            return {
                "success": True, "model": "gpt-image-2", "count": len(images),
                "images": images, "uploaded_to_oss": False, "oss_error": err,
            }
        import json as _json
        import base64 as _b64
        from app.services.oss_uploader import make_product_object_key
        from app.services.opus_client import detect_image_content_type
        from app.models import Product

        oss_images = []
        for idx, img in enumerate(images):
            raw = img.get("url") or img.get("b64_json")
            if not raw:
                continue
            try:
                if raw.startswith("http"):
                    up = uploader.upload_from_url(raw)
                else:
                    b64 = raw.split(",", 1)[1] if "," in raw else raw
                    img_bytes = _b64.b64decode(b64)
                    ct = detect_image_content_type(img_bytes)
                    ext = "png" if ct == "image/png" else "jpg"
                    key = make_product_object_key(product_id or 0, idx + 200, ext=ext)
                    up = uploader.upload_image(img_bytes, key, ct)
                if up.get("success") and up.get("url"):
                    oss_images.append({"url": up["url"], "source": "ai"})
                else:
                    oss_images.append(img)  # 上传失败保留原始，至少能预览
            except Exception as e:
                logger.error(f"自由生图 OSS 上传失败: {e}")
                oss_images.append(img)

        # 若给定商品，把 OSS 公网 URL 追加到 product.images
        if product_id:
            try:
                product = db.query(Product).filter(Product.id == product_id).first()
                if product:
                    existing = product.images or []
                    if isinstance(existing, str):
                        try:
                            existing = _json.loads(existing)
                        except Exception:
                            existing = [existing]
                    if not isinstance(existing, list):
                        existing = []
                    norm = []
                    for e in existing:
                        if isinstance(e, str):
                            norm.append({"url": e, "source": "unknown"})
                        elif isinstance(e, dict) and e.get("url"):
                            e.setdefault("source", "unknown")
                            norm.append(e)
                    have = {e.get("url") for e in norm}
                    new = [o for o in oss_images if o.get("url") and o["url"] not in have]
                    product.images = (norm + new)[:15]
                    db.commit()
            except Exception as e:
                logger.error(f"自由生图回写 product.images 失败: {e}")

    return {
        "success": len(oss_images) > 0,
        "model": "gpt-image-2",
        "count": len(oss_images),
        "images": oss_images,
        "uploaded_to_oss": upload_to_oss,
    }
