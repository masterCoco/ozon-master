"""Ozon上架引擎 - 对接Ozon Seller API v3

PM二次评审 NB1+NB2 修复：
- NB1: 上架时读取所有 AI 补全字段（attributes/barcode/vat/variants/category等）
- NB2: 删除本文件的 OZON_CATEGORIES 硬编码，统一用 product.ozon_category_id（AI 补全写入）
"""
import json
from datetime import datetime
from app.database import SessionLocal
from app.models import Product, ListingRecord
from app.services.ozon_api import OzonAPI
from app.services.image_filter import is_valid_product_image
from app.services.text_sanitizer import (
    sanitize_listing_title,
    sanitize_keywords,
    sanitize_description,
)
from app.services.workflow_state import evaluate_product, listing_blockers


async def list_product_on_ozon(product_id: int, settings: dict) -> dict:
    """上架单个商品到Ozon — 读取 AI 补全的全部字段构建完整 payload"""
    db = SessionLocal()
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            return {
                "success": False,
                "error": "商品不存在",
                "blockers": ["商品不存在"],
                "next_action": {"key": "products", "label": "返回商品库", "path": "/products"},
            }

        workflow = evaluate_product(product)

        # 检查 AI 补全状态
        if product.ai_status not in ("done", "partial"):
            return {
                "success": False,
                "error": f"AI 补全未完成（当前状态: {product.ai_status}），请先触发 AI 补全",
                "blockers": ["AI补全未完成"],
                "next_action": {
                    "key": "ai_workbench",
                    "label": "去 AI 优化",
                    "path": f"/ai-workbench?pid={product_id}",
                },
                "workflow": workflow.to_dict(),
            }

        # 上架前校验：属性 / 图片 / 价格 / 标题缺一不可，避免空 payload 被 Ozon 静默拒绝
        blockers = listing_blockers(product)
        if blockers:
            return {
                "success": False,
                "error": "上架前校验未通过",
                "blockers": blockers,
                "next_action": _next_listing_action(blockers, product_id),
                "workflow": workflow.to_dict(),
            }

        ozon_api_key = (settings.get("ozon_api_key") or "").strip()
        ozon_client_id = (settings.get("ozon_client_id") or "").strip()
        # PM 第三轮 + 用户反馈 bug 修复：
        # 如果 Ozon API Key 配了就默认走 real 模式（除非显式 mock）
        listing_mode = (settings.get("listing_mode") or "").strip().lower()
        if listing_mode == "mock":
            use_real = False  # 用户显式 mock
        else:
            use_real = bool(ozon_api_key and ozon_client_id)  # 有 Key 就默认 real

        # 构建 Ozon v3 上架 payload（读取 AI 补全的全部字段）
        product_data = _build_ozon_payload(product, settings)

        # P1-1/P1-2 回写：若上架用的俄语标题/描述是从中文兜底的，写回商品库，
        # 让用户在商品页也能看到正确俄文，避免下次上架再次重复兜底。
        _rewritten = False
        if _has_cjk(product.title_ru or ""):
            product.title_ru = product_data["name"]
            _rewritten = True
        if (not product.description_ru) or _has_cjk(product.description_ru):
            base_ru = _ensure_russian_description(product)
            if base_ru and base_ru != (product.description_ru or ""):
                product.description_ru = base_ru
                _rewritten = True
        if _rewritten:
            db.commit()

        if use_real:
            result = await _submit_to_ozon(settings, product_data)
            # /v3/product/import 是异步任务：返回 task_id 仅代表「已入队」，不代表上架成功。
            # 必须轮询 /v1/product/import/info 确认最终状态，否则会谎报成功。
            if result.get("success"):
                task_id = result.get("data", {}).get("result", {}).get("task_id")
                api = OzonAPI(ozon_client_id, ozon_api_key)
                poll = await _poll_import_status(api, task_id)
                if poll["status"] == "imported":
                    # 真成功：保留 success
                    result = {**result, "poll": poll}
                elif poll["status"] in ("failed", "skipped"):
                    # Ozon 真正拒绝/跳过（属性缺失/图片无效/offer_id 冲突等）——如实返回失败，不标记 success
                    err = f"Ozon 上架失败(status={poll['status']}): " + _format_poll_errors(poll.get("errors"))
                    if poll["status"] == "skipped":
                        err += "；常见原因：offer_id 与 Ozon 已有商品冲突（同一 SKU 已被占用或上次上架残留）。可改一个全新的 offer_id 后重试。"
                    result = {
                        "success": False,
                        "error": err,
                        "data": result.get("data"),
                    }
                else:
                    # importing / timeout / unknown —— 任务仍在处理，绝不能谎报 success
                    result = {
                        "success": True,
                        "pending": True,
                        "poll": poll,
                        "message": "已提交 Ozon，正在处理中（通常需数分钟），请在 Ozon 后台确认，或稍后重新查询上架状态",
                    }
        else:
            # 模拟模式
            result = {
                "success": True,
                "data": {
                    "result": {
                        "task_id": f"local_{product_id:06d}",
                        "task_status": "本地记录(未发布到Ozon)"
                    }
                },
                "status_code": 200,
            }

        # 记录上架（pending 表示已提交但 Ozon 仍在处理，绝不谎报 listed）
        is_pending = bool(result.get("pending"))
        record = ListingRecord(
            product_id=product_id,
            ozon_sku=product_data["offer_id"],
            ozon_product_id=str(result.get("data", {}).get("result", {}).get("task_id", f"mock_{product_id}")),
            listing_status="pending" if is_pending else ("success" if result.get("success") else "failed"),
            listing_data=product_data,
            response_data=result,
            listed_at=datetime.utcnow() if (result.get("success") and not is_pending) else None,
        )
        db.add(record)

        # 只有真正成功（非 pending）才标记 listed，绝不谎报
        if result.get("success") and not is_pending:
            product.status = "listed"
        db.commit()

        # 返回结果：以 result 为主（保留 success / pending / error / poll），
        # 再补充商品级字段。绝不丢弃失败原因（过去曾因重建 dict 把 error 吞掉）。
        task_id = result.get("data", {}).get("result", {}).get("task_id")
        return {
            **{k: v for k, v in result.items() if k != "data"},
            "product_id": product_id,
            "ozon_offer_id": product_data["offer_id"],
            "ozon_task_id": task_id,
            "method": "real" if use_real else "mock",
            "category_id": product_data.get("type_id"),
            "payload_fields": list(product_data.keys()),
            "workflow": evaluate_product(product).to_dict(),
        }
    except Exception as e:
        import traceback as _tb
        _tb.print_exc()
        return {"success": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        db.close()


def _inject_keywords_into_description(description_ru: str, keywords: str) -> str:
    """把俄语搜索标签（keywords）并入提交给 Ozon 的 description。

    Ozon v3 /product/import 没有独立的 keywords 字段，搜索索引依赖 name + description。
    因此把俄语标签以结构化块追加到描述末尾，提升搜索曝光与质量分（上架成功率/质量）。

    规则：
    - 仅作用于上架 payload，不改动存储的 description_ru。
    - 遵守 Ozon 5000 字符上限。
    - 若标签正文已出现在描述里，跳过该标签避免重复堆砌。
    """
    desc = sanitize_description(description_ru)
    kws = sanitize_keywords(keywords)
    if not kws:
        return desc[:5000]
    kws_list = [k.strip() for k in kws.replace(";", ",").split(",") if k.strip()]
    kws_list = [k for k in kws_list if k.lower() not in desc.lower()]
    if not kws_list:
        return desc[:5000]
    block = "\n\nКлючевые слова: " + ", ".join(kws_list)
    return (desc + block)[:5000]


def _has_cjk(text: str) -> bool:
    """判断文本是否仍含中文（俄语上架字段里的中文都是残留噪声）"""
    return bool(text) and any('\u4e00' <= c <= '\u9fff' for c in text)


def _suggest_category_ru_name(product: Product) -> str:
    """用 Ozon 类目俄语名兜底标题——本地映射，无需 API，保证全俄文且类目准确。"""
    try:
        from app.services.ozon_category_mapper import suggest_categories
        sugg = suggest_categories(
            getattr(product, "title_cn", None) or getattr(product, "title_ru", None) or "",
            getattr(product, "category", None) or "",
            top_n=1,
        )
        if sugg:
            return (sugg[0].get("name_ru") or "").strip()
    except Exception:
        pass
    return ""


def _ensure_russian_title(product: Product) -> str:
    """上架标题俄文化兜底（P1-1）。

    优先用已清洗的 title_ru；若它为空或仍是中文（1688 采集曾直接把中文灌进
    title_ru），则：
      1) 先尝试本地中→俄逐词翻译；
      2) 若翻译后仍残留中文（本地词典未覆盖该词），改用 Ozon 类目俄语名兜底，
         确保提交给 Ozon 的标题 100% 俄文、且类目准确。
    """
    raw = product.title_ru or product.title_cn or ""
    cleaned = sanitize_listing_title(raw)
    if cleaned and not _has_cjk(cleaned):
        return cleaned
    from app.services.ai_optimizer import _cn_to_ru_title
    translated = _cn_to_ru_title(product.title_cn or product.title_ru or "Товар")
    if not _has_cjk(translated):
        return translated
    # 仍含中文 → 类目俄语名兜底（全俄文、类目准确）
    cat_ru = _suggest_category_ru_name(product)
    return cat_ru or "Качественный товар"


def _ensure_russian_description(product: Product) -> str:
    """上架描述俄文化兜底（P1-2）。

    优先用 description_ru；若为空或仍是中文（sanitize 会把纯中文描述清空），
    则用 1688 中文描述/标题套模板生成俄语描述。返回不含关键词块的纯描述，
    关键词由 _inject_keywords_into_description 另行并入。
    """
    raw = product.description_ru or ""
    if raw and not _has_cjk(raw):
        base = sanitize_description(raw)
        if len(base) >= 80:  # 有足够俄语内容才复用，避免极短文案
            return base
    from app.services.ai_optimizer import _generate_ru_description
    title_cn = product.title_cn or "Товар"
    return sanitize_description(
        _generate_ru_description(title_cn, product.specs or {}, product.description_cn or "")
    )


def _build_ozon_payload(product: Product, settings: dict = None) -> dict:
    """构建完整的 Ozon v3 product/import payload

    读取 AI 补全写入的全部字段：
    - offer_id / name(title_ru) / description(description_ru) / price(price_rub)
    - old_price(old_price_rub) / vat / barcode
    - type_id(ozon_type_id) / description_category_id(ozon_category_id)
    - images / weight(weight_kg→g) / weight_unit
    - height/depth/width(package_size解析) / dimension_unit
    - attributes(ozon_attributes.mapped)
    - complex_attributes(ozon_attributes.complex_attributes) — SKU 变体
    """
    images = _normalize_images(product.images)

    # offer_id：优先用 AI 生成的，兜底用默认格式
    offer_id = product.offer_id or f"OZN-{product.id:06d}"

    # 类目：用 AI 补全写入的 ozon_type_id / ozon_category_id
    category_id = product.ozon_type_id or product.ozon_category_id or 0
    if not category_id:
        # 兜底：调类目映射器
        from app.services.ozon_category_mapper import suggest_categories
        suggestions = suggest_categories(product.title_cn or "", product.category or "", top_n=1)
        if suggestions:
            category_id = suggestions[0].get("category_id", 0)

    # 重量：kg → g（Ozon 要求单位为 g）
    # 如果 weight_kg 是默认值 0.3 且没有真实规格数据，按小商品默认 200g
    wk = product.weight_kg or 0
    if wk <= 0:
        wk = 0.2  # 默认 200g（无数据时的小商品兜底）
    weight_g = int(wk * 1000)

    # 尺寸：优先 package_size 字段 → 其次从 specs 提取 → 最后用类目默认值
    height, depth, width = _parse_package_size(product.package_size)
    if (height + depth + width) == 0:
        # 尝试从 1688 specs 里提取尺寸（常见格式: "30*20*10" / "30x20x10cm"）
        height, depth, width = _extract_dimensions_from_specs(product.specs)
    if (height + depth + width) == 0:
        # 兜底：小商品默认尺寸 20x15x5 cm = 200x150x50 mm
        height, depth, width = 200, 150, 50

    # VAT
    vat = str(product.vat or "0")

    # 价格（内部统一以 RUB 存储；提交 Ozon 时按合同货币换算）
    price_rub = product.price_rub or 0
    old_price_rub = product.old_price_rub or 0
    if not old_price_rub and price_rub:
        old_price_rub = round(price_rub * 1.2)  # 默认划线价 = 售价 × 1.2

    # Ozon 合同结算货币：RUB 直发；非 RUB（如中国卖家合同为 CNY）需按汇率换算成合同货币再提交
    currency_code = "RUB"
    if settings:
        currency_code = str((settings.get("ozon_currency") or "RUB")).strip().upper() or "RUB"
    if currency_code != "RUB":
        rate = float((settings or {}).get("exchange_rate", 12.0) or 12.0)
        price_sent = round(price_rub / rate, 2) if rate else price_rub
        old_price_sent = round(old_price_rub / rate, 2) if rate else old_price_rub
    else:
        price_sent = price_rub
        old_price_sent = old_price_rub

    # 构建属性列表（从 AI 映射的 ozon_attributes 提取）
    attributes = _build_attributes(product)

    payload = {
        "offer_id": offer_id,
        "price": str(price_sent),
        "old_price": str(old_price_sent),
        "vat": vat,
        "currency_code": currency_code,
        "type_id": category_id,
        "description_category_id": product.ozon_category_id or category_id,
        "images": images,
        "weight": weight_g,
        "weight_unit": product.weight_unit or "g",
        "dimension_unit": product.dimension_unit or "mm",
        "barcode": product.barcode or "",
        # name：俄文化兜底——若存储标题仍是中文/空，翻译为俄语（P1-1）
        "name": _ensure_russian_title(product),
        # description：俄语简介 + 并入的俄语标签（Ozon 无独立 keywords 字段，靠描述做搜索索引）
        # description_ru 若为空/中文，先用俄文化兜底生成纯俄语描述（P1-2），再由本函数并入关键词
        "description": _inject_keywords_into_description(_ensure_russian_description(product), product.keywords),
        "attributes": attributes,
    }

    # 尺寸（如果有）
    if height and depth and width:
        payload["height"] = height
        payload["depth"] = depth
        payload["width"] = width

    # SKU 变体（complex_attributes）—— 只在有效变体数据时才发送
    # 1688 采集的"变体"常是起购量(¥/100件混批)而非真颜色/尺码，必须过滤
    ozon_attrs = product.ozon_attributes
    if isinstance(ozon_attrs, dict) and ozon_attrs.get("complex_attributes"):
        valid_complex = _filter_valid_variants(ozon_attrs["complex_attributes"])
        if valid_complex:
            payload["complex_attributes"] = valid_complex

    # ===== 多 SKU 上架预留（二期真实 Ozon 联调，沙箱不可达暂不启用）=====
    # 若 product.skus 有多个（采集而来的多规格），应遍历生成多个 offer_id items，
    # 每个 SKU 价格由其 price_cny 经利润引擎反算卢布、库存用 stock、图片用 cover_url。
    # 当前保持单 SKU 上架（N=1 时行为与现有一致），多 SKU 分支见 PM 方案文档二期。
    return payload


def _build_attributes(product: Product) -> list:
    """从 ozon_attributes 提取 Ozon 属性列表（人工填 manual 覆盖 AI 填 mapped）

    输出格式：[{id, complex_id: 0, values: [{value: "..."} 或 {value_id: N}]}]
    字典类(type=1)属性有 value_id 时精确匹配，字符串类用 value。
    支持 collection（同一属性多个值）。

    品牌(Brand/Бренд)特殊处理：
    - 如果值看起来不像品牌名（太长、含描述性文字），默认设为 "Нет бренда"
    - Ozon 大部分类目要求必须填品牌，"无品牌"是合法字典值
    """
    ozon_attrs = product.ozon_attributes
    if not ozon_attrs or not isinstance(ozon_attrs, dict):
        return []

    # 人工填：{attr_id: values}
    manual = {m["id"]: (m.get("values") or []) for m in (ozon_attrs.get("manual") or []) if "id" in m}
    # AI 填
    mapped = ozon_attrs.get("mapped", [])

    merged = {}
    for aid, vals in manual.items():
        if vals:
            merged[aid] = vals
    for m in mapped:
        aid = m.get("attr_id")
        if aid is None or aid in merged:
            continue
        if m.get("value_id") is not None:
            merged[aid] = [{"value": m.get("value", ""), "value_id": m["value_id"]}]
        elif (m.get("value") or "").strip():
            merged[aid] = [{"value": str(m.get("value"))}]

    # 品牌(Brand/Бренд)后处理：拦截明显错误的映射值
    attributes = []
    for aid, vals in merged.items():
        clean_vals = []
        for v in vals:
            val_str = (v.get("value") or "").strip()
            if v.get("value_id") is not None:
                clean_val = {"value_id": v["value_id"], "value": v.get("value", "")}
            elif val_str:
                clean_val = {"value": val_str}
            else:
                continue

            # 品牌属性校验：如果值看起来像描述而非品牌名 → 强制替换为"无品牌"
            attr_name_lower = ""
            for attr in (ozon_attrs.get("attributes") or []):
                if str(attr.get("id")) == str(aid):
                    attr_name_lower = (attr.get("name") or "").lower()
                    break
            if attr_name_lower and any(k in attr_name_lower for k in ["бренд", "brand"]):
                if _looks_like_bad_brand(val_str):
                    clean_val = {"value": "Нет бренда"}

            clean_vals.append(clean_val)

        if clean_vals:
            attributes.append({"id": aid, "complex_id": 0, "values": clean_vals})

    return attributes


def _looks_like_bad_brand(value: str) -> bool:
    """判断品牌值是否明显不是品牌名（而是被错误映射的规格描述等）"""
    if not value:
        return True  # 空值也算坏
    # 超过 40 字符的不像品牌名（品牌名通常 ≤ 20 字符）
    if len(value) > 40:
        return True
    # 包含这些关键词的通常是规格描述而不是品牌
    bad_keywords = ["材质", "用途", "适用于", "规格", "颜色", "尺寸", "重量",
                     "牛皮", "焊接", "建筑", "船舶", "铸造", "применение",
                     "материал", "для", "размер", "цвет", "вес"]
    vl = value.lower()
    return any(k in vl for k in bad_keywords)


def apply_ozon_attribute_draft(product: Product, draft: dict) -> None:
    """把前端草稿（与 PUT 同结构）合并进 product.ozon_attributes（仅内存，不落库），供 preview 构建 payload

    draft: { attributes: [{id, values:[{value, value_id?}]}], complex_attributes: [...] }
    """
    oa = product.ozon_attributes
    if not isinstance(oa, dict):
        oa = {}
    oa = dict(oa)  # 新建引用，确保变更被检测到（仅内存，不落库）

    manual = []
    for a in draft.get("attributes", []):
        aid = a.get("id")
        if aid is None:
            continue
        vals = []
        for v in (a.get("values") or []):
            if v.get("value_id") is not None:
                vals.append({"value": v.get("value", ""), "value_id": v["value_id"]})
            elif (v.get("value") or "").strip():
                vals.append({"value": v["value"].strip()})
        if vals:
            manual.append({"id": aid, "values": vals})

    oa["manual"] = manual
    if "complex_attributes" in draft:
        oa["complex_attributes"] = draft["complex_attributes"]
    product.ozon_attributes = oa


def _parse_package_size(package_size: str) -> tuple:
    """解析包装尺寸字符串，返回 (height, depth, width) 单位 mm

    输入格式：'20x15x8cm' 或 '20×15×8' 或 '200x150x80mm'
    输出：转成 mm 的整数
    """
    if not package_size:
        return 0, 0, 0

    import re
    # 匹配 数字×数字×数字 + 可选单位
    m = re.match(r'(\d+(?:\.\d+)?)\s*[×x*X]\s*(\d+(?:\.\d+)?)\s*[×x*X]\s*(\d+(?:\.\d+)?)\s*(cm|mm|厘米|毫米)?',
                 package_size.strip(), re.IGNORECASE)
    if not m:
        return 0, 0, 0

    h, d, w = float(m.group(1)), float(m.group(2)), float(m.group(3))
    unit = (m.group(4) or "cm").lower()

    if "cm" in unit or "厘米" in unit:
        # cm → mm
        h, d, w = h * 10, d * 10, w * 10
    elif "mm" in unit or "毫米" in unit:
        pass  # 已经是 mm

    return int(h), int(d), int(w)


def _extract_dimensions_from_specs(specs: dict) -> tuple:
    """从 1688 specs 字典里提取尺寸，返回 (height, depth, width) 单位 mm

    常见 key: 尺寸 / 规格 / 产品尺寸 / 包装尺寸
    常见值: "30*20*10" / "30x20x10cm" / "长30宽20高10"
    """
    if not specs or not isinstance(specs, dict):
        return 0, 0, 0

    # 可能包含尺寸信息的 key
    size_keys = []
    for k in specs.keys():
        kl = (k or "").lower()
        if any(w in kl for w in ["尺寸", "规格", "大小", "体积", "size", "dimension"]):
            size_keys.append(k)

    import re
    for k in size_keys:
        val = str(specs.get(k, "")).strip()
        if not val:
            continue
        # 匹配 数字*x*数字*x*数字 + 可选单位
        m = re.match(r'(\d+(?:\.\d+)?)\s*[×x*X*\-]\s*(\d+(?:\.\d+)?)\s*[×x*X*\-]\s*(\d+(?:\.\d+)?)\s*(cm|mm|厘米|毫米)?',
                     val, re.IGNORECASE)
        if m:
            h, d, w = float(m.group(1)), float(m.group(2)), float(m.group(3))
            unit = (m.group(4) or "cm").lower()
            if unit in ("cm", "厘米"):
                h, d, w = h * 10, d * 10, w * 10
            return int(h), int(d), int(w)

    return 0, 0, 0


OZON_MAX_IMAGES = 10


def _normalize_images(images) -> list:
    """标准化图片列表 —— Ozon 图片挂在商品维度，这里把 SKU 维度的对象数组摊平成 URL 列表

    支持两种格式：字符串 URL 数组 与 对象数组 [{url, source, role, sku_id}]

    两条硬规则：
    1. 剔除 Ozon 不收的格式与采集混入的图标/追踪像素（1688 常把 15x8 的 svg 抓进来，
       它排在 index 0 会直接变成主图）。
    2. 超过 10 张上限时不能盲截前 10 —— AI 生成图是追加在数组末尾的，盲截会把精修图
       全部丢掉、只发原始 1688 图。首图（用户在 Listing 里「设为主图」会被移到 index 0）
       固定保留，其余名额 AI 图优先。
    """
    if not images:
        return []
    if isinstance(images, str):
        try:
            images = json.loads(images)
        except json.JSONDecodeError:
            images = [images]
    if not isinstance(images, list):
        return []

    entries = []  # [(url, source)]
    seen = set()
    for img in images:
        if isinstance(img, str):
            url, source = img.strip(), "unknown"
        elif isinstance(img, dict):
            url = str(img.get("url") or "").strip()
            source = str(img.get("source") or "unknown")
        else:
            continue
        if not is_valid_product_image(url) or url in seen:
            continue
        seen.add(url)
        entries.append((url, source))

    if len(entries) <= OZON_MAX_IMAGES:
        return [u for u, _ in entries]

    # 超限：保留用户指定的主图，剩余名额 AI 图优先（组内保持原有顺序）
    head, rest = entries[:1], entries[1:]
    ai = [e for e in rest if e[1] == "ai"]
    other = [e for e in rest if e[1] != "ai"]
    return [u for u, _ in (head + ai + other)[:OZON_MAX_IMAGES]]



def _filter_valid_variants(complex_attrs: list) -> list:
    """过滤有效的 SKU 变体数据。

    1688 采集的 variants 常混入垃圾数据：
    - sku_id = "¥" / "100件混批" / "规格:xxx"（起购量/规格描述，不是颜色尺码）
    - attributes 里没有真正的颜色/尺码值

    只保留有有效颜色或尺码值的变体组。
    """
    if not complex_attrs:
        return []

    valid = []
    for ca in complex_attrs:
        if not isinstance(ca, dict):
            continue
        attrs = ca.get("attributes", [])
        if not attrs:
            continue
        # 检查每个属性值是否像真实的颜色/尺码（不是起购量/规格文本）
        has_real_value = False
        for a in attrs:
            vals = a.get("values", [])
            for v in vals:
                val_str = (v.get("value") or "").strip()
                # 有效变体值：短（≤20字符）、不含特殊垃圾标记
                if val_str and len(val_str) <= 20 and not any(
                    junk in val_str.lower() for junk in
                    ["¥", "元", "混批", "起订", "规格:", "spec", "color:", "sku"]
                ):
                    has_real_value = True
                    break
            if has_real_value:
                break
        if has_real_value:
            valid.append(ca)

    return valid


async def _submit_to_ozon(settings: dict, product_data: dict) -> dict:
    """提交到 Ozon API v3"""
    client_id = settings.get("ozon_client_id", "")
    api_key = settings.get("ozon_api_key", "")

    api = OzonAPI(client_id, api_key)
    return await api.import_product(product_data)


async def _poll_import_status(api, task_id, max_attempts: int = 18, interval: float = 5.0) -> dict:
    """轮询 Ozon 商品导入任务的最终状态。

    Ozon /v3/product/import 是异步的，返回 task_id 只表示「任务已接收」。
    必须轮询 /v1/product/import/info 直到状态变为终态，或超时。

    Ozon 终态：
      - imported：成功（product_id 有值）
      - failed：失败（errors 有原因）
      - skipped：被跳过（通常是 offer_id 冲突 / 商品已存在 / 字段重复）
    中间态 importing 等继续等待；超时仍无终态则标记 timeout。

    返回：{"status": "imported"|"failed"|"skipped"|"timeout"|"unknown", "errors": [...], "product_id": ...}
    """
    if not task_id:
        return {"status": "unknown", "errors": ["提交成功但未返回 task_id"]}
    import asyncio
    for _ in range(max_attempts):
        info = await api.get_import_info(task_id)
        if info.get("success"):
            items = (info.get("data", {}).get("result", {}) or {}).get("items", []) or []
            if items:
                it = items[0]
                st = (it.get("status") or "").lower()
                # 终态：直接定论
                if st in ("imported", "failed", "skipped"):
                    return {"status": st, "product_id": it.get("product_id"), "errors": it.get("errors") or []}
                # importing / 其他中间态 → 继续等
        # 接口未成功或仍在处理中，等待后重试
        await asyncio.sleep(interval)
    return {"status": "timeout", "errors": ["轮询超时（约 %d 秒），状态未知" % (max_attempts * interval)]}


def _format_poll_errors(errors) -> str:
    """把 Ozon 返回的 errors 数组格式化成可读字符串"""
    if not errors:
        return "未知原因"
    parts = []
    for e in errors[:5]:
        if isinstance(e, dict):
            msg = e.get("message") or e.get("error") or e.get("text") or str(e)
            code = e.get("code")
            parts.append(f"[{code}] {msg}" if code else str(msg))
        else:
            parts.append(str(e))
    raw = "；".join(parts) if parts else "未知原因"

    # 专项检测：类目树不匹配 —— 给出明确修复指引
    if "levels_category_not_found" in raw:
        return (
            f"[类目失效] Ozon 类目树中找不到当前 type_id/description_category_id。\n"
            f"原始错误：{raw}\n\n"
            f"【修复方法】回到「AI 优化」页重新跑一次 AI 补全，"
            f"系统会重新从 Ozon 拉取最新的类目树并匹配正确的 type_id。"
            f"如果反复出现，可在 Listing 页「Ozon 类目」下拉换一个相近类目后再上架。"
        )
    return raw


def _validate_before_listing(product: Product) -> str | None:
    """上架前校验，返回 None 表示通过，否则返回错误原因字符串。

    避免在 payload 缺关键字段时被 Ozon 静默拒绝，导致「显示已上架实则没上架」。
    """
    blockers = listing_blockers(product)
    return blockers[0] if blockers else None


def _next_listing_action(blockers: list[str], product_id: int) -> dict:
    text = " ".join(blockers)
    if "图片" in text:
        return {"key": "images", "label": "去补图片", "path": f"/listing?product_id={product_id}"}
    if "属性" in text or "类目" in text:
        return {"key": "ozon_attributes", "label": "去补 Ozon 属性", "path": f"/ozon-attributes/{product_id}"}
    return {"key": "listing_review", "label": "返回上架审核", "path": f"/listing?product_id={product_id}"}
