"""Ozon 富内容(Rich Content)构建与发布服务

把 1688 详情页的图文块(卖点图标/材质场景图/参数表)自动搬进 Ozon 商品详情页：
  1. 取商品详情图(优先 detail_images，兜底 product.images)
  2. 千问翻译/生成俄语文案(title_ru + text_ru)
  3. 组装 showcaseChess / raShowcase content_blocks JSON
  4. 提交到 Ozon 富内容接口

图片引用策略(可配置):
  - mode=url  (默认): 直接用公网图片 URL(我们的 OSS 图是 public-read，稳定可达)
  - mode=media: 先调 Ozon 图片导入拿 picture_id，再用 media_file_id:<pid> 引用
    （Ozon 当前 seller API 的 media 上传端点有变动，url 模式更稳，待端点确认后可切）

注意: Ozon 公开文档里的 /v2/product/content/update 与 /v1/upload/link-for-picture
在当前 seller API 已返回 404（端点迁移）。实测确认富内容应随「商品导入」一起提交：
  POST /v3/product/import  body={items:[{offer_id, product_id, type_id, content:[...]}]}
然后轮询 /v1/product/import/info 确认终态（imported/failed/skipped）。
（独立 content/update 端点不存在；/v1/products/update 也已 404。）
"""
import json
import re
import logging

import httpx

from app.models import Product, Settings as SettingsModel, ListingRecord
from app.services.ozon_api import OzonAPI
from app.services import ozon_lister

logger = logging.getLogger(__name__)

# 详情图类型 -> 在富内容里的默认组件
WIDGET_CHESS = "showcaseChess"   # 2~6 宫格图文
WIDGET_BILLBOARD = "raShowcase"  # 单图横幅

# 可配置项默认值
DEFAULT_CONTENT_ENDPOINT = "/v2/product/content/update"  # 文档路径，待 Seller 后台核实
DEFAULT_IMG_MODE = "url"                            # url | media


# ============================================================
# 配置读取
# ============================================================
def _get_settings_dict(db) -> dict:
    return {s.key: s.value for s in db.query(SettingsModel).all()}


def _get_ai_config(db) -> dict:
    s = _get_settings_dict(db)
    return {
        "ai_api_key": (s.get("ai_api_key") or "").strip(),
        "ai_model": s.get("ai_model") or "qwen-plus",
        "ai_api_host": s.get("ai_api_host") or "https://dashscope.aliyuncs.com/compatible-mode/v1",
    }


def _get_ozon_settings(db) -> dict:
    s = _get_settings_dict(db)
    return {
        "ozon_client_id": (s.get("ozon_client_id") or "").strip(),
        "ozon_api_key": (s.get("ozon_api_key") or "").strip(),
        "content_endpoint": (s.get("ozon_rich_content_endpoint") or DEFAULT_CONTENT_ENDPOINT).strip(),
        "img_mode": (s.get("ozon_rich_content_img_mode") or DEFAULT_IMG_MODE).strip(),
    }


def _get_ozon_product_id(db, product) -> int:
    """定位 Ozon 商品 product_id

    优先从 ListingRecord(已成功上架) 读 —— 比调用 /v2/product/info 稳
    （该 GET 端点当前 seller API 偶发 404）。失败时回退到 API 解析。
    """
    rec = db.query(ListingRecord).filter(
        ListingRecord.product_id == product.id,
        ListingRecord.listing_status == "success",
    ).order_by(ListingRecord.id.desc()).first()
    if rec and rec.ozon_product_id:
        try:
            return int(rec.ozon_product_id)
        except (ValueError, TypeError):
            pass
    return None


# ============================================================
# 千问调用（自包含）
# ============================================================
async def _call_qwen(prompt: str, ai_config: dict) -> dict:
    api_key = ai_config.get("ai_api_key")
    if not api_key:
        raise Exception("未配置千问 API Key")
    api_host = (ai_config.get("ai_api_host") or "").rstrip("/")
    url = f"{api_host}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": ai_config.get("ai_model") or "qwen-plus",
        "messages": [
            {"role": "system", "content": "Ты — копирайтер Ozon. Отвечай ТОЛЬКО валидным JSON без markdown."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.6,
        "max_tokens": 2500,
    }
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code != 200:
            raise Exception(f"AI API 返回 {resp.status_code}: {resp.text[:200]}")
        content = resp.json()["choices"][0]["message"]["content"]
    return _parse_qwen_json(content)


def _parse_qwen_json(content: str) -> dict:
    content = content.strip()
    if content.startswith("```"):
        parts = content.split("```")
        if len(parts) >= 2:
            content = parts[1]
            if content.lower().startswith("json"):
                content = content[4:]
    content = content.strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\[.*\]", content, re.DOTALL)
        if m:
            try:
                return {"captions": json.loads(m.group(0))}
            except Exception:
                pass
        return {"captions": []}


# ============================================================
# 文案：翻译已有中文说明 或 从商品上下文生成俄语文案
# ============================================================
async def _build_captions(product: Product, image_specs: list, ai_config: dict) -> list:
    n = len(image_specs)
    if n == 0:
        return []
    title_ru = (product.title_ru or "")[:200]
    title_cn = (product.title_cn or "")[:200]
    desc_ru = (product.description_ru or "")[:600]
    specs_str = ""
    if product.specs:
        specs_str = "\n".join(f"  - {k}: {v}" for k, v in list(product.specs.items())[:8])

    cap_lines = []
    for i, spec in enumerate(image_specs):
        cn = (spec.get("caption_cn") or "").strip()
        cap_lines.append(f"  图片{i+1}: {('中文说明=' + cn) if cn else '(无中文说明，请基于商品上下文自行提炼卖点)'}")
    cap_block = "\n".join(cap_lines)

    prompt = f"""Ты — профессиональный копирайтер для Ozon (Россия). Нужно написать короткие русские подписи для {n} изображений товара в блоке «Богатое описание» (Rich Content).

═══ ИНФОРМАЦИЯ О ТОВАРЕ ═══
Название (RU): {title_ru}
Название (CN): {title_cn}
Описание (RU): {desc_ru}
Характеристики:
{specs_str or '  (не указаны)'}

═══ ИЗОБРАЖЕНИЯ ═══
{cap_block}

═══ ЗАДАНИЕ ═══
Для КАЖДОГО изображения верни:
- title_ru: короткий заголовок (2-5 слов), продающий выгоду
- text_ru: одно предложение (до 100 символов), раскрывающее деталь

Правила:
- Только русский язык, без капслока, без "!!!"
- Если есть китайская подпись — переведи и адаптируй под российского покупателя
- Без упоминания бренда, если он не известен

Верни ТОЛЬКО валидный JSON (без markdown):
{{
  "captions": [
    {{"title_ru": "...", "text_ru": "..."}},
    ...
  ]
}}
"""
    try:
        result = await _call_qwen(prompt, ai_config)
        captions = result.get("captions") or []
        if isinstance(captions, list) and len(captions) >= n:
            return captions[:n]
        return [_fallback_caption(i, spec) for i, spec in enumerate(image_specs)]
    except Exception as e:
        logger.warning(f"千问生成富内容文案失败，降级本地: {e}")
        return [_fallback_caption(i, spec) for i, spec in enumerate(image_specs)]


def _fallback_caption(i: int, spec: dict) -> dict:
    cn = (spec.get("caption_cn") or "").strip()
    if cn:
        return {"title_ru": cn[:40], "text_ru": cn[:100]}
    return {"title_ru": f"Преимущество {i+1}", "text_ru": "Качественный товар по выгодной цене."}


# ============================================================
# 图片引用：url 直链 or media 导入
# ============================================================
async def _resolve_image_ref(url: str, img_mode: str, ozon_api: OzonAPI, ozon_pid: int, referer: str) -> str:
    """返回富内容里 img.src 用的引用字符串"""
    if img_mode == "media":
        try:
            pic_id = await ozon_api.import_picture(ozon_pid, url)
            if pic_id:
                return f"media_file_id:{pic_id}"
        except Exception as e:
            logger.warning(f"media 导入失败，回退 url: {e}")
    # 默认/回退：直链
    return url


# ============================================================
# 组装富内容 JSON
# ============================================================
def _build_block(img_ref: str, caption: dict) -> dict:
    return {
        "img": {
            "src": img_ref,
            "srcMobile": img_ref,
            "width": 1000,
            "height": 1000,
            "widthMobile": 1000,
            "heightMobile": 1000,
        },
        "title": (caption.get("title_ru") or "").strip()[:80],
        "text": {
            "content": [(caption.get("text_ru") or "").strip()[:200]],
        },
    }


def build_rich_content(blocks: list) -> list:
    """由 blocks 组装 content 数组（自动选组件类型）

    1 张图 → raShowcase billboard；2~6 张 → showcaseChess；>6 取前 6。
    """
    if not blocks:
        return []
    if len(blocks) == 1:
        return [{
            "widgetName": WIDGET_BILLBOARD,
            "type": "billboard",
            "blocks": blocks,
        }]
    return [{
        "widgetName": WIDGET_CHESS,
        "type": "chess",
        "blocks": blocks[:6],
    }]


# ============================================================
# 主入口：发布富内容
# ============================================================
async def publish_rich_content(product_id: int, db, dry_run: bool = False) -> dict:
    """构建并发布富内容到 Ozon

    dry_run=True：构建 JSON（用 url 模式组装引用）但不提交，便于验证。
    dry_run=False(默认)：真正提交到配置的内容端点，进入人工审核。
    """
    product = db.get(Product, product_id)
    if not product:
        return {"success": False, "error": f"商品不存在: {product_id}"}

    product.rich_content_status = "uploading"
    db.commit()

    ozon_settings = _get_ozon_settings(db)
    if not ozon_settings["ozon_client_id"] or not ozon_settings["ozon_api_key"]:
        product.rich_content_status = "failed"
        db.commit()
        return {"success": False, "error": "未配置 Ozon API Key / Client-Id"}

    ozon_api = OzonAPI(ozon_settings["ozon_client_id"], ozon_settings["ozon_api_key"])

    # 1) 解析 Ozon 商品 product_id（富内容提交时必填；dry_run 预览不强制）
    ozon_pid = _get_ozon_product_id(db, product)
    if not ozon_pid and not dry_run:
        product.rich_content_status = "failed"
        db.commit()
        return {"success": False, "error": "未找到该商品的 Ozon 上架记录(product_id)。请先成功上架商品。"}

    # 2) 收集详情图
    #    策略（贴合用户诉求：结合「自己上传的主图」+「采集信息」）：
    #    优先用 AI 生成的 Listing 主图(source='ai')，其次 1688 采集详情图(detail_images)，
    #    最后兜底其它图。富内容图文块 = 高质量主图 + 采集信息喂给千问的俄语文案。
    ai_imgs, other_imgs = [], []
    for i in (product.images or []):
        if isinstance(i, dict) and i.get("url"):
            spec = {
                "url": i["url"],
                "caption_cn": i.get("caption_cn") or i.get("caption") or "",
                "type": "image",
            }
            if i.get("source") == "ai":
                ai_imgs.append(spec)
            else:
                other_imgs.append(spec)
    detail = product.detail_images or []
    detail_specs = [
        {
            "url": d["url"],
            "caption_cn": d.get("caption_cn") or d.get("caption") or "",
            "type": d.get("type") or "image",
        }
        for d in detail if isinstance(d, dict) and d.get("url")
    ]
    # 优先级：AI 主图 > 采集详情图 > 其它
    image_specs = ai_imgs + detail_specs + other_imgs

    if not image_specs:
        product.rich_content_status = "failed"
        db.commit()
        return {"success": False, "error": "商品没有可用图片（detail_images / images 均为空）"}

    image_specs = image_specs[:6]  # Ozon chess 最多 6 块

    # 3) 文案（千问翻译/生成）
    ai_config = _get_ai_config(db)
    captions = await _build_captions(product, image_specs, ai_config)

    # 4) 图片引用（url 直链 or media 导入）
    referer = product.source_url or ""
    blocks = []
    ref_errors = []
    for spec, cap in zip(image_specs, captions):
        try:
            img_ref = await _resolve_image_ref(spec["url"], ozon_settings["img_mode"], ozon_api, ozon_pid, referer)
            blocks.append(_build_block(img_ref, cap))
        except Exception as e:
            msg = f"{spec['url'][:60]} → {e}"
            ref_errors.append(msg)
            logger.warning(f"富内容图片引用失败: {msg}")

    if not blocks:
        product.rich_content_status = "failed"
        db.commit()
        return {
            "success": False,
            "error": "所有图片引用构建失败",
            "ref_errors": ref_errors,
        }

    # 5) 组装 content JSON
    content = build_rich_content(blocks)
    product.rich_content = content

    if dry_run:
        # 预览模式：完全不触碰 Ozon（强制 url 引用，避免 media 导入对 ozon_pid 的依赖），
        # 用户未上架也能先看到将生成的富内容图文块。
        product.rich_content_status = "empty"
        db.commit()
        return {
            "success": True,
            "dry_run": True,
            "image_count": len(blocks),
            "ref_errors": ref_errors,
            "content": content,
            "message": "dry_run 完成：已组装富内容 JSON（预览模式，未提交 Ozon，未上架也可预览）。",
        }

    # 6) 提交富内容到 Ozon（需已上架商品）
    #    实测确认：当前 seller API 不存在独立的 content/update 端点（/v2/* 与 /v1/products/update 均 404）。
    #    富内容 = /v3/product/import 商品导入 item 内的 content 字段（与上架同一端点）。
    #    用「最小 item」(offer_id + product_id + type_id + content) 更新，不触碰其它字段，最安全。
    if not ozon_pid:
        product.rich_content_status = "failed"
        db.commit()
        return {"success": False, "error": "未找到该商品的 Ozon 上架记录(product_id)。请先成功上架商品。"}

    offer_id = product.offer_id or f"OZN-{product.id:06d}"
    type_id = int(product.ozon_type_id or product.ozon_category_id or 0)
    item = {
        "offer_id": str(offer_id),
        "product_id": ozon_pid,
        "type_id": type_id,
        "content": content,
    }
    submit_resp = await ozon_api.import_product(item)
    if not submit_resp.get("success"):
        product.rich_content_status = "failed"
        db.commit()
        return {
            "success": False,
            "error": f"提交富内容失败: {submit_resp.get('error')}",
            "ozon_response": submit_resp.get("data"),
            "tip": "富内容随商品导入(/v3/product/import)提交。若返回 404，说明该端点路径在当前 Ozon seller API 已变更。",
        }

    task_id = submit_resp.get("data", {}).get("result", {}).get("task_id")
    poll = await ozon_lister._poll_import_status(ozon_api, task_id)
    if poll["status"] == "imported":
        product.rich_content_status = "audit"
        db.commit()
        return {
            "success": True,
            "product_id": ozon_pid,
            "image_count": len(blocks),
            "ref_errors": ref_errors,
            "ozon_task_id": task_id,
            "message": "富内容已随商品更新提交并被 Ozon 接收，进入人工审核(通常 5-7 工作日)后展示。",
        }
    elif poll["status"] in ("failed", "skipped"):
        product.rich_content_status = "failed"
        db.commit()
        return {
            "success": False,
            "error": f"富内容提交被 Ozon 拒绝(status={poll['status']}): " + ozon_lister._format_poll_errors(poll.get("errors")),
            "ozon_task_id": task_id,
            "ref_errors": ref_errors,
        }
    else:
        # importing / timeout —— 已入队，待审核，不谎报失败
        product.rich_content_status = "audit"
        db.commit()
        return {
            "success": True,
            "pending": True,
            "product_id": ozon_pid,
            "image_count": len(blocks),
            "ozon_task_id": task_id,
            "message": "富内容已提交 Ozon，正在处理中，请在 Ozon 后台确认。",
        }


def get_rich_content_status(product_id: int, db) -> dict:
    product = db.get(Product, product_id)
    if not product:
        return {"success": False, "error": "商品不存在"}
    return {
        "success": True,
        "product_id": product_id,
        "rich_content_status": product.rich_content_status or "empty",
        "has_detail_images": bool(product.detail_images),
        "detail_image_count": len(product.detail_images or []),
        "preview": product.rich_content or None,
    }
