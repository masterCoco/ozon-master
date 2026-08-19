"""Ozon 类目属性 schema 缓存 + 字典值拉取服务（DB 缓存版）

设计依据（docs/Ozon属性编辑器-方案.md，用户已确认决策）：
- 类目属性 schema 缓存到 DB（CategoryAttributeCache 表，key=(category_id, type_id)），省 Ozon API 额度
- 优先复用 AI 补全已写入的 product.ozon_attributes.attributes（legacy 缓存），必要时调 Ozon 实时拉取
- 字典类属性（type=1）的可选项优先用 schema 内联 dictionary；缺失时再调 /v1/description-category/attribute/values 懒加载
"""
from app.models import CategoryAttributeCache
from app.services.ozon_api import OzonAPI


def _client(settings: dict) -> OzonAPI:
    return OzonAPI(
        (settings.get("ozon_client_id") or "").strip(),
        (settings.get("ozon_api_key") or "").strip(),
    )


def _has_ozon_key(settings: dict) -> bool:
    return bool((settings.get("ozon_client_id") or "").strip() and (settings.get("ozon_api_key") or "").strip())


def normalize_attribute(raw: dict) -> dict:
    """把 Ozon 原始 attribute 规范化为前端友好的统一结构。

    Ozon 真实返回：type 是字符串（"String"/"Decimal"/"Integer"/"URL"/"Boolean"），
    字典类属性由 dictionary_id > 0 标识（其可选项需 /v1/description-category/attribute/values 懒加载，
    内联 dictionary 通常为 null）。据此判定前端控件：
    - dictionary_id > 0  → type=1（下拉，懒加载选项）
    - Decimal/Integer     → type=2（数字）
    - 其它                → type=0（文本/URL/布尔）
    """
    t_raw = raw.get("type") or "String"
    dictionary_id = raw.get("dictionary_id") or 0
    is_dict = bool(dictionary_id and dictionary_id > 0)
    numeric = t_raw in ("Decimal", "Integer", "Float")
    if is_dict:
        otype = 1
    elif numeric:
        otype = 2
    else:
        otype = 0
    try:
        gid = int(raw.get("group_id") or 0)
    except (TypeError, ValueError):
        gid = 0
    dic = raw.get("dictionary") or []
    return {
        "id": raw.get("id"),
        "name": raw.get("name") or "",
        "description": raw.get("description") or "",
        "type": otype,
        "is_dictionary": is_dict,
        "group_id": gid,
        "group_name": (raw.get("group_name") or "").strip(),
        "is_required": bool(raw.get("is_required")),
        "is_collection": bool(raw.get("is_collection")),
        "dictionary_id": dictionary_id,
        "dictionary": [{"id": d.get("id"), "value": d.get("value", "")} for d in dic],
        "restrictions": raw.get("value_restrictions") or {},
    }


def get_cached(category_id: int, type_id: int, db) -> list | None:
    row = db.query(CategoryAttributeCache).filter_by(category_id=category_id, type_id=type_id).first()
    return row.schema_json if row else None


def cache_store(category_id: int, type_id: int, attrs: list, db) -> None:
    db.query(CategoryAttributeCache).filter_by(category_id=category_id, type_id=type_id).delete()
    db.add(CategoryAttributeCache(category_id=category_id, type_id=type_id, schema_json=attrs))
    db.commit()


def _has_group_info(attrs: list) -> bool:
    return bool(attrs) and any("group_id" in a for a in attrs)


async def fetch_fresh(category_id: int, type_id: int, db, settings: dict):
    """调 Ozon 拉取并缓存，返回 (raw_attributes, error)"""
    resp = await _client(settings).get_category_attributes(category_id, type_id)
    if not resp.get("success"):
        return None, resp.get("error") or f"Ozon 返回状态码 {resp.get('status_code')}"
    raw = (resp.get("data") or {}).get("result") or []
    cache_store(category_id, type_id, raw, db)
    return raw, None


async def load_schema(product, db, settings: dict):
    """返回 (normalized_attributes, error)。

    优先级：新缓存表(带 group_id) → legacy 产品内 ozon_attributes.attributes → 实时调 Ozon。
    """
    category_id = product.ozon_category_id
    type_id = product.ozon_type_id or product.ozon_category_id
    if not category_id or not type_id:
        return None, "类目未匹配（缺少 description_category_id 或 type_id），请先跑 AI 补全或手动选类目"

    # 1. 新缓存表
    schema = get_cached(category_id, type_id, db)
    if schema and _has_group_info(schema):
        return [normalize_attribute(a) for a in schema], None

    # 2. legacy：产品自身 ozon_attributes.attributes（AI 补全写入）
    oa = product.ozon_attributes
    legacy = oa.get("attributes") if isinstance(oa, dict) else None
    has_key = _has_ozon_key(settings)

    if legacy and has_key:
        # 优先实时拉取以获取 group_id + 完整 dictionary
        raw, err = await fetch_fresh(category_id, type_id, db, settings)
        if not err:
            _mirror_to_product(product, raw, db)
            return [normalize_attribute(a) for a in raw], None
        # 拉取失败则降级用 legacy
        return [normalize_attribute(a) for a in legacy], None

    if legacy and not has_key:
        return [normalize_attribute(a) for a in legacy], None

    if has_key:
        raw, err = await fetch_fresh(category_id, type_id, db, settings)
        if err:
            return None, err
        _mirror_to_product(product, raw, db)
        return [normalize_attribute(a) for a in raw], None

    return None, "类目属性尚未拉取，请在「系统设置」配置 Ozon API 后点击「刷新类目属性」"


def _mirror_to_product(product, raw: list, db) -> None:
    """把拉取的 schema 镜像回 product.ozon_attributes.attributes（兼容下游 _build_attributes / mapped）"""
    oa = product.ozon_attributes
    if not isinstance(oa, dict):
        oa = {}
    oa = dict(oa)  # 新建引用，确保 SQLAlchemy 检测变更并落库
    oa["attributes"] = raw
    product.ozon_attributes = oa
    db.commit()


async def load_dictionary_values(attribute_id: int, category_id: int, type_id: int, db, settings: dict):
    """懒加载某字典属性（type=1）的可选项。优先用缓存 schema 的内联 dictionary。"""
    schema = get_cached(category_id, type_id, db)
    if schema:
        for a in schema:
            if a.get("id") == attribute_id and a.get("dictionary"):
                return [{"id": d.get("id"), "value": d.get("value", "")} for d in a["dictionary"]], None
    # 回退：实时调 Ozon values 端点
    if not _has_ozon_key(settings):
        return None, "未配置 Ozon API，无法拉取字典选项"
    resp = await _client(settings).get_category_attribute_values(attribute_id, category_id, type_id)
    if not resp.get("success"):
        return None, resp.get("error") or f"Ozon 返回状态码 {resp.get('status_code')}"
    vals = resp.get("data", {}).get("result", {}).get("attributes", [])
    return [{"id": v.get("id"), "value": v.get("value", "")} for v in vals], None


def current_values(product) -> dict:
    """返回 {attr_id: [{value, value_id?}]}，人工填(manual) 覆盖 AI 填(mapped)"""
    oa = product.ozon_attributes
    if not isinstance(oa, dict):
        return {}
    manual = {m["id"]: m for m in (oa.get("manual") or []) if "id" in m}
    result = {}
    for mid, m in manual.items():
        vals = m.get("values") or []
        if vals:
            result[mid] = vals
    for m in (oa.get("mapped") or []):
        aid = m.get("attr_id")
        if aid is None or aid in result:
            continue
        vals = []
        if m.get("value_id") is not None:
            vals.append({"value": m.get("value", ""), "value_id": m["value_id"]})
        elif (m.get("value") or "").strip():
            vals.append({"value": str(m.get("value"))})
        if vals:
            result[aid] = vals
    return result
