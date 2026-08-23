"""AI 补全服务 — 异步管道，与导入解耦（PM评审 B2 修复）

每个子任务独立执行、独立重试：
  1. translate_description  — 中文描述 → 俄语翻译
  2. generate_title_tags     — 生成 3 候选标题 + 20 搜索标签
  3. calculate_price         — 反向定价 → 卢布售价 + 划线价
  4. match_category          — Ozon 类目智能匹配 + 必填属性获取
  5. map_attributes          — 1688 规格表 → Ozon 属性 ID 映射

调用方式：
  POST /api/products/{id}/ai-complete          — 触发单个商品 AI 补全
  POST /api/products/batch-ai-complete          — 批量触发
"""
import asyncio
import json
import base64
import hashlib
from app.database import SessionLocal
from app.models import Product, Settings
from app.services.workflow_state import evaluate_product


# 中俄属性名对照表（1688 规格中文键 → 候选 Ozon 俄文属性名）
# 既用于「有 Ozon API」时的精确匹配，也用于「无 API」时的本地候选映射。
# 覆盖 1688 商品属性表常见同义词，键名即 1688 实际出现的规格名（精确匹配）。
ATTR_NAME_MAP = {
    # 颜色
    "颜色": ["Цвет", "color"],
    "颜色分类": ["Цвет", "color"],
    "主色": ["Цвет", "color"],
    "主要颜色": ["Цвет", "color"],
    # 材质 / 面料
    "材质": ["Материал", "material", "Состав"],
    "材质成分": ["Материал", "material", "Состав"],
    "面料名称": ["Материал", "material", "Состав"],
    "面料": ["Материал", "material", "Состав"],
    "成分": ["Материал", "material", "Состав"],
    "面料成分": ["Материал", "material", "Состав"],
    "主料成分": ["Материал", "material", "Состав"],
    "布料": ["Материал", "material", "Состав"],
    # 尺寸 / 尺码
    "尺寸": ["Размер", "size", "Габариты"],
    "尺码": ["Размер", "size"],
    "大小": ["Размер", "size"],
    "规格尺寸": ["Размер", "size"],
    "鞋码": ["Размер", "size"],
    "服装尺码": ["Размер", "size"],
    # 重量
    "重量": ["Вес", "weight"],
    "净重": ["Вес", "weight"],
    "毛重": ["Вес", "weight"],
    # 品牌
    "品牌": ["Бренд", "brand", "Производитель"],
    "品牌名": ["Бренд", "brand", "Производитель"],
    "品牌名称": ["Бренд", "brand", "Производитель"],
    # 型号 / 货号
    "型号": ["Модель", "model", "Артикул"],
    "货号": ["Модель", "model", "Артикул"],
    "款号": ["Модель", "model", "Артикул"],
    "商品编号": ["Модель", "model", "Артикул"],
    "型号编码": ["Модель", "model", "Артикул"],
    # 产地
    "产地": ["Страна производства", "country"],
    "原产地": ["Страна производства", "country"],
    "生产地": ["Страна производства", "country"],
    "加工地": ["Страна производства", "country"],
    # 容量 / 容积
    "容量": ["Объем", "volume", "capacity"],
    "容积": ["Объем", "volume", "capacity"],
    "容量规格": ["Объем", "volume", "capacity"],
    # 功率
    "功率": ["Мощность", "power"],
    "额定功率": ["Мощность", "power"],
    # 电压
    "电压": ["Напряжение", "voltage"],
    "额定电压": ["Напряжение", "voltage"],
    # 适用人群 / 对象
    "适用人群": ["Пол", "gender", "Возраст"],
    "适用对象": ["Пол", "gender", "Возраст"],
    "适用性别": ["Пол", "gender"],
    "适用年龄段": ["Возраст", "age"],
    "适合年龄": ["Возраст", "age"],
    # 季节
    "季节": ["Сезон", "season"],
    "适用季节": ["Сезон", "season"],
    # 风格 / 款式 / 版型
    "风格": ["Стиль", "style"],
    "款式": ["Стиль", "style"],
    "版型": ["Стиль", "style"],
    "风格款式": ["Стиль", "style"],
    # 图案 / 花纹
    "图案": ["Рисунок", "pattern"],
    "花纹": ["Рисунок", "pattern"],
    "图案样式": ["Рисунок", "pattern"],
}


async def complete_product_ai(product_id: int) -> dict:
    """对单个商品执行完整 AI 补全管道

    Returns:
        {
          "success": bool,
          "product_id": int,
          "steps": [{"name": "...", "success": bool, "detail": "..."}],
          "ai_status": "done" | "partial" | "failed"
        }
    """
    db = SessionLocal()
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            return {"success": False, "error": "商品不存在"}

        settings_dict = {s.key: s.value for s in db.query(Settings).all()}

        # 标记为运行中
        product.ai_status = "running"
        db.commit()

        steps = []
        all_ok = True

        # Step 1: 俄语翻译 + 定价（复用 ai_optimizer）
        try:
            r1 = await _step_translate_and_price(product, settings_dict)
            steps.append({"name": "translate_and_price", "success": True, "detail": r1})
        except Exception as e:
            steps.append({"name": "translate_and_price", "success": False, "detail": str(e)[:200]})
            all_ok = False

        # Step 2: 标题 + 标签生成（复用 title_generator）
        try:
            r2 = await _step_title_and_tags(product, settings_dict, db)
            steps.append({"name": "title_and_tags", "success": True, "detail": r2})
        except Exception as e:
            steps.append({"name": "title_and_tags", "success": False, "detail": str(e)[:200]})
            all_ok = False

        # Step 3: Ozon 类目匹配
        try:
            r3 = await _step_match_category(product, db)
            steps.append({"name": "match_category", "success": True, "detail": r3})
        except Exception as e:
            steps.append({"name": "match_category", "success": False, "detail": str(e)[:200]})
            all_ok = False  # NB3 修复：失败必须标记

        # Step 4: 获取 Ozon 类目必填属性 + 映射 1688 规格值
        try:
            r4 = await _step_fetch_and_map_attributes(product, settings_dict, db)
            steps.append({"name": "fetch_attributes", "success": True, "detail": r4})
        except Exception as e:
            steps.append({"name": "fetch_attributes", "success": False, "detail": str(e)[:200]})
            all_ok = False  # NB3 修复

        # Step 5: offer_id 生成（如果没有）
        try:
            r5 = _step_generate_offer_id(product, db)
            steps.append({"name": "generate_offer_id", "success": True, "detail": r5})
        except Exception as e:
            steps.append({"name": "generate_offer_id", "success": False, "detail": str(e)[:200]})
            all_ok = False  # NB3 修复

        # Step 6: SKU 变体映射到 Ozon complex_attributes
        try:
            r6 = _step_map_variants(product, db)
            steps.append({"name": "map_variants", "success": True, "detail": r6})
        except Exception as e:
            steps.append({"name": "map_variants", "success": False, "detail": str(e)[:200]})
            all_ok = False  # NB3 修复

        # 更新状态
        product.ai_status = "done" if all_ok else "partial"
        if all_ok:
            product.status = "optimized"
        db.commit()

        return {
            "success": True,
            "product_id": product_id,
            "steps": steps,
            "ai_status": product.ai_status,
            "workflow": evaluate_product(product).to_dict(),
        }
    except Exception as e:
        db.rollback()
        # 标记失败
        try:
            db2 = SessionLocal()
            p = db2.query(Product).filter(Product.id == product_id).first()
            if p:
                p.ai_status = "failed"
                db2.commit()
                workflow = evaluate_product(p).to_dict()
            else:
                workflow = None
            db2.close()
        except Exception:
            workflow = None
        response = {"success": False, "error": str(e), "product_id": product_id}
        if workflow:
            response["workflow"] = workflow
        return response
    finally:
        db.close()


async def _step_translate_and_price(product, settings_dict) -> str:
    """Step 1: 俄语翻译 + 反向定价"""
    from app.services.ai_optimizer import optimize_product
    result = await optimize_product(product.id, settings_dict)
    if not result.get("success"):
        raise Exception(f"翻译/定价失败: {result.get('error', '未知')}")
    return f"标题_ru={result.get('title_ru','')[:50]}... 价格_rub={result.get('price_rub')}"


async def _step_title_and_tags(product, settings_dict, db) -> str:
    """Step 2: 生成标题候选 + 20 标签"""
    from app.services.title_generator import generate_ozon_title
    result = await generate_ozon_title(product, settings_dict)

    tags = result.get("tags", [])
    variants = result.get("variants", [])

    # 写入 keywords（仅当尚未由 AI 工作台生成，避免覆盖更高质量的俄语标签）
    if tags and not product.keywords:
        from app.services.text_sanitizer import sanitize_keywords, sanitize_listing_title
        keywords_str = ", ".join([t["value"] for t in tags if t.get("value")])
        product.keywords = sanitize_keywords(keywords_str)

    # 自动采用第一个候选标题（如果还没有）
    if variants and not product.title_ru:
        from app.services.text_sanitizer import sanitize_listing_title
        product.title_ru = sanitize_listing_title(variants[0].get("title", ""))

    db.commit()
    return f"标题候选 {len(variants)} 个，标签 {len(tags)} 个"


async def _step_match_category(product, db) -> str:
    """Step 3: Ozon 类目智能匹配 — 从 ozon_category_cache 表搜索真实类目

    重写（2026-08-05）：废弃硬编码 OZON_CATEGORY_MAP，改用 Ozon API 拉取的
    7967 条真实类目树缓存。搜索逻辑：
    1. 用中文标题 + 分类关键词搜索
    2. 优先匹配 type_id（叶子节点，上架必须的）
    3. 同时返回 description_category_id（父级分类）
    """
    from sqlalchemy import text

    # 搜索关键词：从商品标题和分类提取
    title_cn = (product.title_cn or "").lower()
    category_cn = (product.category or "").lower()

    # 中文→俄语关键词映射（词根，不加空格组合）
    CN_RU_MAP = {
        "电焊手套": ["рукавиц", "защитн"],
        "焊工手套": ["рукавиц", "защитн"],
        "劳保手套": ["рукавиц", "защитн"],
        "焊接": ["сварк"],
        "手套": ["рукавиц", "перчатк"],
        "指甲钳": ["кусачк", "маникюр"],
        "指甲刀": ["кусачк", "маникюр"],
        "指甲剪": ["кусачк", "маникюр"],
        "美甲": ["маникюр"],
        "手机壳": ["чехол"],
        "耳机": ["наушник"],
        "数据线": ["кабель"],
        "充电器": ["зарядн"],
        "保温杯": ["термос"],
        "收纳": ["органайзер"],
        "厨房": ["кухон"],
        "灯具": ["светильник"],
        "工具": ["инструмент"],
        "玩具": ["игрушк"],
        "宠物": ["животн"],
        "运动": ["спорт"],
    }

    # 提取搜索关键词（按标题匹配精确度排序：更长的中文关键词优先）
    search_terms = []
    sorted_cn = sorted(CN_RU_MAP.keys(), key=len, reverse=True)
    for cn in sorted_cn:
        if cn in title_cn or cn in category_cn:
            search_terms = CN_RU_MAP[cn]
            break  # 只取最精确的一个匹配

    if not search_terms:
        return "未匹配到类目（无关键词命中，需手动选择）"

    # 搜索策略：从数据库批量读取 type_id 节点，Python 侧过滤
    # 原因：SQLite 的 LOWER() 对俄语不生效，只能用 Python .lower()
    all_types_sql = """
        SELECT description_category_id, type_id, name, full_path, parent_cat_id
        FROM ozon_category_cache
        WHERE type_id IS NOT NULL
    """
    result = db.execute(text(all_types_sql))
    all_types = result.fetchall()

    # Python 侧过滤：name.lower() 包含所有搜索词（AND）
    rows = []
    for row in all_types:
        name_lower = (row[2] or "").lower()
        if all(term in name_lower for term in search_terms):
            rows.append(row)

    # AND 没结果，试 OR
    if not rows:
        for row in all_types:
            name_lower = (row[2] or "").lower()
            if any(term in name_lower for term in search_terms):
                rows.append(row)

    # 按路径长度排序（短的 = 更精确）
    rows.sort(key=lambda r: len(r[3] or ""))

    if not rows:
        return f"未匹配到类目（搜索词: {', '.join(search_terms[:3])}）"

    # 取第一个匹配（路径最短的 = 最精确的）
    best = rows[0]
    type_id = best[1]  # type_id
    desc_cat_id = best[0] or best[4]  # description_category_id 或 parent_cat_id

    if type_id and desc_cat_id:
        product.ozon_type_id = type_id
        product.ozon_category_id = desc_cat_id
        db.commit()
        return f"匹配类目: {best[2]} (cat={desc_cat_id} type={type_id})"
    elif type_id:
        # 只有 type_id，需要找父级 description_category_id
        product.ozon_type_id = type_id
        # 从 full_path 推断父级
        if best[4]:
            product.ozon_category_id = best[4]
            db.commit()
            return f"匹配类目: {best[2]} (cat={best[4]} type={type_id})"
        db.commit()
        return f"匹配类目: {best[2]} (type={type_id}, 缺 description_category_id)"
    elif desc_cat_id:
        product.ozon_category_id = desc_cat_id
        db.commit()
        return f"匹配分类: {best[2]} (cat={desc_cat_id}, 缺 type_id)"

    return "未匹配到类目"


def _step_generate_offer_id(product, db) -> str:
    """Step 5: 生成 offer_id（如果为空）"""
    if not product.offer_id:
        product.offer_id = f"OZN-{product.id:06d}"
        db.commit()
        return f"生成 offer_id: {product.offer_id}"
    return f"已有 offer_id: {product.offer_id}"


async def _step_fetch_and_map_attributes(product, settings_dict, db) -> str:
    """Step 4: 调 Ozon API 获取类目必填属性，尝试映射 1688 规格值"""
    if not product.ozon_category_id:
        return "跳过（未匹配到类目）"

    # 从 DB 读 Ozon 凭证
    client_id = (settings_dict.get("ozon_client_id") or "").strip()
    api_key = (settings_dict.get("ozon_api_key") or "").strip()

    if not client_id or not api_key:
        # 本地兜底：未配置 Ozon API 时，用中俄属性名对照表生成候选映射，供人工确认
        local = _map_specs_to_ozon_attrs_local(product.specs or {})
        oa = product.ozon_attributes if isinstance(product.ozon_attributes, dict) else {}
        oa = dict(oa)
        oa["category_id"] = product.ozon_category_id
        oa["attributes"] = []
        oa["mapped_local"] = local
        # 并入 mapped：attr_id=None 时 lister 自动跳过，不影响实际上架；
        # 配置 Ozon API 后会由 _map_specs_to_ozon_attrs 用真实属性字典覆盖。
        oa["mapped"] = local
        oa["unmapped_required"] = []
        product.ozon_attributes = oa
        db.commit()
        if local:
            return f"本地候选映射 {len(local)} 个（未配置 Ozon API，配置后自动拉取官方字典精确匹配）"
        return "无可用对照属性（未配置 Ozon API）"

    from app.services.ozon_api import OzonAPI
    client = OzonAPI(client_id, api_key)

    # 调 Ozon API 获取类目属性（需要 description_category_id + type_id）
    type_id = product.ozon_type_id or product.ozon_category_id or 0
    result = await client.get_category_attributes(product.ozon_category_id, type_id)
    if not result.get("success"):
        return f"获取属性失败: {str(result.get('error', '' or result.get('data',{}).get('message','')))[:150]}"

    raw_attrs = (result.get("data") or {}).get("result") or []
    if not raw_attrs:
        return "类目无必填属性"

    # 整理属性列表
    attributes = []
    for a in raw_attrs:
        attributes.append({
            "id": a.get("id"),
            "name": a.get("name") or "",
            "type": a.get("type") or "String",
            "is_required": bool(a.get("is_required")),
            "dictionary": [
                {"id": d.get("id"), "value": d.get("value")}
                for d in (a.get("dictionary") or [])
            ],
        })

    # 尝试把 1688 规格值映射到 Ozon 属性
    mapped = _map_specs_to_ozon_attrs(product.specs or {}, attributes)

    # 存到 ozon_attributes 字段（保留用户手填的 manual / complex_attributes，避免被 AI 补全覆盖清空）
    oa = product.ozon_attributes if isinstance(product.ozon_attributes, dict) else {}
    oa = dict(oa)
    oa["category_id"] = product.ozon_category_id
    oa["attributes"] = attributes
    oa["mapped"] = mapped
    oa["unmapped_required"] = [a for a in attributes if a["is_required"] and a["id"] not in [m["attr_id"] for m in mapped]]
    product.ozon_attributes = oa
    db.commit()

    req_count = len([a for a in attributes if a["is_required"]])
    return f"获取 {len(attributes)} 个属性（必填 {req_count}），已映射 {len(mapped)} 个"


def _map_specs_to_ozon_attrs(specs: dict, ozon_attrs: list) -> list:
    """把 1688 规格表的值映射到 Ozon 属性 ID（需传入 Ozon 类目属性字典）

    策略：关键词匹配（中→俄常见对照）
    """
    mapped = []
    for cn_name, value in specs.items():
        ru_names = ATTR_NAME_MAP.get(cn_name, [])
        if not ru_names:
            # 模糊匹配
            for attr in ozon_attrs:
                if cn_name.lower() in (attr["name"] or "").lower():
                    mapped.append({
                        "attr_id": attr["id"],
                        "attr_name": attr["name"],
                        "source_key": cn_name,
                        "value": str(value),
                        "needs_translation": True,
                    })
                    break
            continue

        # 精确匹配
        for attr in ozon_attrs:
            attr_name_lower = (attr["name"] or "").lower()
            if any(ru.lower() in attr_name_lower for ru in ru_names):
                # 如果是枚举类型，尝试匹配字典值
                if attr.get("dictionary"):
                    dict_match = None
                    for d in attr["dictionary"]:
                        if str(value).lower() in (d.get("value") or "").lower():
                            dict_match = d
                            break
                    if dict_match:
                        mapped.append({
                            "attr_id": attr["id"],
                            "attr_name": attr["name"],
                            "source_key": cn_name,
                            "value": dict_match["value"],
                            "value_id": dict_match["id"],
                            "needs_translation": False,
                        })
                    else:
                        mapped.append({
                            "attr_id": attr["id"],
                            "attr_name": attr["name"],
                            "source_key": cn_name,
                            "value": str(value),
                            "needs_translation": True,
                        })
                else:
                    mapped.append({
                        "attr_id": attr["id"],
                        "attr_name": attr["name"],
                        "source_key": cn_name,
                        "value": str(value),
                        "needs_translation": True,
                    })
                break

    return mapped


def _map_specs_to_ozon_attrs_local(specs: dict) -> list:
    """无 Ozon API 时的本地候选映射（降级方案）

    只依赖中俄属性名对照表，把 1688 规格键映射成「候选 Ozon 俄文属性名」，
    attr_id 置空（真实 ID 需配置 Ozon API 后拉取官方属性字典才能确定）。
    值保持中文原值并标记 needs_translation=True，供人工确认/翻译。

    存储到 ozon_attributes.mapped_local，同时并入 mapped（attr_id=None 时
    lister 会自动跳过，不会污染实际上架），配置 API 后由 _map_specs_to_ozon_attrs 覆盖。
    """
    mapped = []
    if not isinstance(specs, dict):
        return mapped
    for cn_name, value in specs.items():
        ru_names = ATTR_NAME_MAP.get(cn_name, [])
        if not ru_names:
            continue  # 无对照的规格不猜测，避免噪声
        mapped.append({
            "attr_id": None,
            "attr_name": ru_names[0],  # 取第一个俄文候选名
            "source_key": cn_name,
            "value": str(value),
            "needs_translation": True,
            "local": True,
        })
    return mapped


def _step_map_variants(product, db) -> str:
    """Step 6: SKU 变体映射到 Ozon complex_attributes 结构

    PM三轮评审 B11 修复：去掉多余字段，加 complex_id，价格/库存分离存储

    Ozon API 期望格式：
    [
      {
        "attributes": [
          {"id": 颜色ID, "complex_id": 0, "values": [{"value": "Черный"}]},
          {"id": 尺码ID, "complex_id": 0, "values": [{"value": "M"}]}
        ]
      }
    ]

    变体的价格/库存单独存到 variant_pricing 字段，用于后续按变体上架
    """
    variants = product.variants or []
    if not variants:
        return "无 SKU 变体，单 SKU 上架"

    # 从 ozon_attributes 里找颜色和尺码属性 ID
    ozon_attrs = product.ozon_attributes or {}
    attributes_list = ozon_attrs.get("attributes", []) if isinstance(ozon_attrs, dict) else []

    color_attr_id = None
    size_attr_id = None
    for attr in attributes_list:
        name_lower = (attr.get("name") or "").lower()
        if any(k in name_lower for k in ["цвет", "color"]):
            color_attr_id = attr.get("id")
        if any(k in name_lower for k in ["размер", "size"]):
            size_attr_id = attr.get("id")

    # 构造纯净的 Ozon complex_attributes（只含 Ozon 规范字段）
    complex_attrs = []
    variant_pricing = []  # 价格/库存分离存储

    for v in variants:
        spec = v.get("spec", "") or ""
        sku_id = v.get("sku_id", "")
        variant_offer_id = f"{product.offer_id}-{sku_id}" if product.offer_id else ""

        complex_attr = []
        if color_attr_id:
            color_value = _extract_color_from_spec(spec)
            if color_value:
                complex_attr.append({
                    "id": color_attr_id,
                    "complex_id": 0,
                    "values": [{"value": color_value}]
                })
        if size_attr_id:
            size_value = _extract_size_from_spec(spec)
            if size_value:
                complex_attr.append({
                    "id": size_attr_id,
                    "complex_id": 0,
                    "values": [{"value": size_value}]
                })

        # complex_attributes 只保留 Ozon 规范字段
        if complex_attr:
            complex_attrs.append({"attributes": complex_attr})

        # 价格/库存单独存储
        variant_pricing.append({
            "offer_id": variant_offer_id,
            "sku_id": sku_id,
            "price": v.get("price", product.price_cny),
            "stock": v.get("stock", 0)
        })

    # 存到 ozon_attributes
    if isinstance(ozon_attrs, dict):
        ozon_attrs["complex_attributes"] = complex_attrs
        ozon_attrs["variant_pricing"] = variant_pricing
        product.ozon_attributes = ozon_attrs
        db.commit()

    return f"映射 {len(complex_attrs)} 个变体（颜色ID={color_attr_id}, 尺码ID={size_attr_id}）"


# 常见颜色中俄对照
_COLOR_MAP = {
    "黑": "Черный", "黑色": "Черный", "白": "Белый", "白色": "Белый",
    "红": "Красный", "红色": "Красный", "蓝": "Синий", "蓝色": "Синий",
    "绿": "Зеленый", "绿色": "Зеленый", "黄": "Желтый", "黄色": "Желтый",
    "粉": "Розовый", "粉色": "Розовый", "紫": "Фиолетовый", "紫色": "Фиолетовый",
    "灰": "Серый", "灰色": "Серый", "橙": "Оранжевый", "橙色": "Оранжевый",
    "棕": "Коричневый", "棕色": "Коричневый", "金": "Золотой", "银": "Серебряный",
}

# 常见尺码
_SIZE_PATTERNS = ["XS", "S", "M", "L", "XL", "XXL", "XXXL", "均码"]


def _extract_color_from_spec(spec: str) -> str:
    """从规格字符串提取颜色"""
    for cn, ru in _COLOR_MAP.items():
        if cn in spec:
            return ru
    return ""


def _extract_size_from_spec(spec: str) -> str:
    """从规格字符串提取尺码"""
    import re
    for size in _SIZE_PATTERNS:
        if re.search(r'\b' + size + r'\b', spec, re.IGNORECASE):
            return size
    # 数字尺码（如 40, 42）
    m = re.search(r'(\d{2,3})\s*(?:码|尺寸|size)?', spec, re.IGNORECASE)
    if m:
        return m.group(1)
    return ""


async def batch_complete_ai(product_ids: list, max_concurrent: int = 3) -> dict:
    """批量 AI 补全（并行执行，A2 优化）

    用 asyncio.Semaphore 控制并发，3 路并行可将 20 个商品从 10-20 分钟缩短到 3-7 分钟
    """
    semaphore = asyncio.Semaphore(max_concurrent)

    async def _run(pid):
        async with semaphore:
            return await complete_product_ai(pid)

    results = await asyncio.gather(*[_run(pid) for pid in product_ids], return_exceptions=True)

    # 处理异常
    processed = []
    for r in results:
        if isinstance(r, Exception):
            processed.append({"success": False, "error": str(r)[:200]})
        else:
            processed.append(r)

    success_count = sum(1 for r in processed if r.get("success"))
    return {
        "success": True,
        "total": len(product_ids),
        "success_count": success_count,
        "results": processed,
    }


async def auto_pipeline(product_id: int) -> dict:
    """一键流水线编排（增强版）

    串联：AI 补全 → 图片 OSS 迁移 → 图片生成（不足时）→ 就绪检查 → 标记就绪

    用户只需点一次，前置步骤全自动完成。上架仍需用户确认（合规要求）。

    Returns:
    {
      "success": bool,
      "product_id": int,
      "ai_result": {...},
      "image_oss_result": {...},
      "image_gen_result": {...},
      "ready": bool,
      "ready_score": int,
      "ready_check": {...}
    }
    """
    steps = []

    # Step 1: AI 补全
    ai_result = await complete_product_ai(product_id)
    steps.append({
        "name": "ai_complete",
        "success": bool(ai_result.get("success")),
        "detail": ai_result.get("error") or ai_result.get("ai_status", "completed"),
    })

    # Step 2: 图片 OSS 迁移
    image_oss_result = None
    try:
        from app.services.image_pipeline import process_product_images
        image_oss_result = await process_product_images(product_id)
        steps.append({
            "name": "images_oss",
            "success": bool(image_oss_result.get("success", True)),
            "detail": image_oss_result.get("error") or "completed",
        })
    except Exception as e:
        image_oss_result = {"success": False, "error": str(e)[:200]}
        steps.append({"name": "images_oss", "success": False, "detail": image_oss_result["error"]})

    # Step 3: 图片生成（如果图片不足 3 张）
    image_gen_result = None
    db = SessionLocal()
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        if product:
            img_count = len(product.images or [])
            if img_count < 3:
                image_gen_result = await _auto_generate_images(product, db)
            else:
                image_gen_result = {"skipped": True, "reason": f"已有 {img_count} 张图片"}
            steps.append({
                "name": "generate_images",
                "success": bool(image_gen_result.get("success", image_gen_result.get("skipped", False))),
                "detail": image_gen_result.get("error") or image_gen_result.get("reason") or "completed",
            })
    except Exception as e:
        image_gen_result = {"success": False, "error": str(e)[:200]}
        steps.append({"name": "generate_images", "success": False, "detail": image_gen_result["error"]})
    finally:
        db.close()

    # Step 4: 就绪检查 + 评分
    db = SessionLocal()
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        ready = False
        ready_score = 0
        ready_check = {}
        workflow = None
        if product:
            workflow = evaluate_product(product)
            ready = workflow.can_submit_listing
            blocker_count = len(workflow.blockers)
            ready_score = 100 if ready else max(0, 100 - blocker_count * 20)
            ready_check = {
                "stage": workflow.stage,
                "blockers": workflow.blockers,
                "warnings": workflow.warnings,
                "ai_status": product.ai_status,
            }

            # 就绪度高则标记 ready 状态
            if ready and product.status == "optimized":
                product.status = "ready"
                db.commit()
                workflow = evaluate_product(product)
    finally:
        db.close()

    workflow_dict = workflow.to_dict() if workflow else ai_result.get("workflow")
    next_action = (workflow_dict or {}).get("next_action", {"key": "retry", "label": "重试"})
    if next_action.get("key") == "ai_workbench":
        next_action = {**next_action, "path": f"/ai-workbench?pid={product_id}"}
    elif next_action.get("key") == "listing_review":
        next_action = {**next_action, "path": f"/listing?product_id={product_id}"}

    return {
        "success": bool(ai_result.get("success")) and all(step["success"] for step in steps),
        "product_id": product_id,
        "steps": steps,
        "ai_result": ai_result,
        "image_oss_result": image_oss_result,
        "image_gen_result": image_gen_result,
        "ready": ready,
        "ready_score": ready_score,
        "ready_check": ready_check,
        "workflow": workflow_dict,
        "next_action": next_action,
    }


async def _auto_generate_images(product, db) -> dict:
    """自动为商品生成一组 listing 图片（图片不足时触发）

    委托 app/services/image_gen.py 统一生图服务（Opus gpt-image-2 文生图
    → OSS 上传 → 落库 product.images），与其他生图入口共用同一条链路。
    """
    from app.services import image_gen

    result = await image_gen.generate_for_product(
        db,
        product_id=product.id,
        style_key="white_bg",
        n_images=5,
    )
    return {
        "success": bool(result.get("success")),
        "generated": result.get("generated", 0),
        "total_images": result.get("total_images", len(product.images or [])),
    }
