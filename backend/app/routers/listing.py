"""Ozon上架路由"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Product, Settings, ListingRecord
from app.schemas import ListingRequest, ListingBatchRequest, ListingResponse
from app.services.ozon_lister import list_product_on_ozon

router = APIRouter(prefix="/api/listing", tags=["Ozon上架"])


@router.post("/suggest-category")
async def suggest_category(req: Request):
    """根据商品标题/关键词自动推荐 Ozon 类目ID

    入参：{ "title": "1688商品标题", "keyword": "品类关键词" }
    出参：{ "success": True, "suggestions": [...], "best_match": {...} }
    """
    import json as _json
    from app.services.ozon_category_mapper import suggest_categories

    data = _json.loads(await req.body())
    title = data.get("title", "")
    keyword = data.get("keyword", "")

    suggestions = suggest_categories(title, keyword, top_n=5)

    return {
        "success": True,
        "input": {"title": title, "keyword": keyword},
        "suggestions": suggestions,
        "best_match": suggestions[0] if suggestions else None,
        "total": len(suggestions),
    }


@router.get("/categories")
def list_categories():
    """列出所有内置 Ozon 类目（用于审核页选择）"""
    from app.services.ozon_category_mapper import list_all_categories
    return {
        "success": True,
        "categories": list_all_categories(),
        "total": len(list_all_categories()),
    }


@router.post("/generate-title")
async def generate_title(req: Request):
    """AI 一键生成 Ozon 高分俄语标题（基于 9 法则教程）

    入参：{ "product_id": 123 }
    出参：{
      "success": True,
      "variants": [
        { "id": "v1_conservative", "title": "...", "strategy": "...", "char_count": 0, "highlights": [], "law_applied": [] },
        ...
      ],
      "current_ru_title": "原标题",
      "tips": "优化建议",
      "method": "ai" | "local",
      "rules": { step1..multivariant }
    }
    """
    import json as _json
    from app.services.title_generator import generate_ozon_title
    from app.database import SessionLocal

    data = _json.loads(await req.body())
    product_id = int(data.get("product_id") or 0)
    if not product_id:
        return {"success": False, "error": "缺少 product_id"}

    db = SessionLocal()
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            return {"success": False, "error": "商品不存在"}

        settings_dict = {s.key: s.value for s in db.query(Settings).all()}
        result = await generate_ozon_title(product, settings_dict)
        result["product_id"] = product_id
        result["product_title_cn"] = product.title_cn
        return result
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        db.close()


@router.post("/category-attributes")
async def category_attributes(req: Request):
    """获取指定 Ozon 类目的属性列表（含字典选项）

    入参：{ "category_id": 72163739, "type_id": 888258667 }
    出参：{ "success": True, "attributes": [{ id, name, type, is_required, is_dictionary, is_collection, dictionary_id, dictionary: [{id,value}] }] }
    """
    import json as _json
    from app.services.ozon_api import OzonAPI
    from app.services.category_attr_service import normalize_attribute, load_dictionary_values

    data = _json.loads(await req.body())
    category_id = int(data.get("category_id") or 0)
    type_id = int(data.get("type_id") or 0)
    if not category_id:
        return {"success": False, "attributes": [], "error": "缺少 category_id"}

    # 从 DB 读 Ozon 凭证
    db = next(get_db())
    try:
        settings_dict = {s.key: s.value for s in db.query(Settings).all()}
    finally:
        db.close()
    client_id = (settings_dict.get("ozon_client_id") or "").strip()
    api_key = (settings_dict.get("ozon_api_key") or "").strip()
    has_creds = bool(client_id and api_key)
    if not has_creds:
        return {"success": True, "attributes": [], "source": "no-credentials"}

    try:
        client = OzonAPI(client_id, api_key)
        result = await client.get_category_attributes(category_id, type_id)
        if not result.get("success"):
            return {"success": False, "attributes": [], "error": result.get("error", "Ozon 返回失败"), "source": "ozon-api"}
        raw_attrs = (result.get("data") or {}).get("result") or []

        # 用 normalize_attribute 保留完整字段（dictionary_id / is_dictionary / is_collection）
        attrs = [normalize_attribute(a) for a in raw_attrs]

        # 对字典类属性（dictionary_id > 0）懒加载选项值
        dict_attr_ids = [a["id"] for a in attrs if a.get("is_dictionary") and not a.get("dictionary")]
        if dict_attr_ids:
            db2 = next(get_db())
            try:
                for aid in dict_attr_ids:
                    vals, err = await load_dictionary_values(aid, category_id, type_id, db2, settings_dict)
                    if vals and not err:
                        for a in attrs:
                            if a["id"] == aid:
                                a["dictionary"] = vals
                                break
            finally:
                db2.close()

        return {"success": True, "attributes": attrs, "source": "ozon-api", "total": len(attrs)}
    except Exception as e:
        return {"success": False, "attributes": [], "error": str(e), "source": "error"}


@router.get("/ozon-status")
def ozon_api_status():
    """检测Ozon API凭证是否有效"""
    settings_dict = _load_settings()
    client_id = settings_dict.get("ozon_client_id", "").strip()
    api_key = settings_dict.get("ozon_api_key", "").strip()
    
    has_credentials = bool(client_id and api_key)
    
    # 尝试调一个轻量端点验证凭证
    valid = False
    error_msg = ""
    if has_credentials:
        try:
            import httpx, asyncio
            async def _check():
                headers = {
                    "Client-Id": client_id,
                    "Api-Key": api_key,
                    "Content-Type": "application/json",
                }
                async with httpx.AsyncClient(timeout=15) as c:
                    r = await c.request("POST", "https://api-seller.ozon.ru/v1/seller/info", headers=headers, json={})
                    return r.status_code == 200, r.text[:100] if r.status_code != 200 else ""
            loop = asyncio.new_event_loop()
            try:
                valid, error_msg = loop.run_until_complete(_check())
            finally:
                loop.close()
        except Exception as e:
            error_msg = str(e)
    
    return {
        "has_credentials": has_credentials,
        "valid": valid,
        "error": error_msg if not valid and has_credentials else "",
        "mode": "真实API" if valid else "模拟模式",
        "hint": "请到Ozon卖家后台(Настройки → API ключи)生成密钥" if not valid else "",
    }


# ============================================================
# 类目树管理（全量下载 + 搜索 + 人工选择）
# ============================================================

@router.get("/category-tree")
def get_category_tree(req: Request):
    """获取 Ozon 完整类目树（前端类目选择器用）

    支持三种数据源（按优先级）：
    1. API 实时拉取（需有效凭证）
    2. 本地 JSON 缓存（离线可用）
    3. 内置兜底表（最后手段）

    前端用此接口渲染可搜索的类目选择器。
    """
    from app.services.ozon_category_tree import get_category_tree

    settings_dict = _load_settings()
    client_id = (settings_dict.get("ozon_client_id") or "").strip()
    api_key = (settings_dict.get("ozon_api_key") or "").strip()

    tree = get_category_tree()

    # 如果有凭证且缓存过期，尝试刷新
    if client_id and api_key:
        try:
            result = tree.refresh(client_id, api_key)
            return result
        except Exception as e:
            logger = __import__("logging").getLogger(__name__)
            logger.warning("类目树 API 刷新失败，使用缓存: %s", e)

    return tree.get_tree()


@router.post("/search-category-v2")
async def search_category_v2(req: Request):
    """增强版类目搜索 — 支持中文/俄语关键词，返回 type_id + description_category_id 配对

    比 suggest-category 更准确：基于完整类目树搜索而非内置小表。
    返回 Top 匹配结果，每项含完整路径和双 ID。
    """
    from app.services.ozon_category_tree import get_category_tree

    body = await req.json()
    keyword = (body.get("keyword") or body.get("title") or "").strip()
    limit = min(body.get("limit", 10), 20)

    if not keyword:
        return {"success": False, "error": "关键词不能为空", "results": []}

    tree = get_category_tree()
    results = tree.search(keyword, limit=limit)

    # 取最佳匹配作为 best_match
    best = results[0] if results else None

    return {
        "success": True,
        "keyword": keyword,
        "total_found": len(tree._flat_list) if tree._flat_list else 0,
        "results": results,
        "best_match": best,
        "source": tree._source,
    }


@router.post("")
async def list_single(req: ListingRequest):
    """上架单个商品到Ozon"""
    settings_dict = _load_settings()
    result = await list_product_on_ozon(req.product_id, settings_dict)
    return result


@router.post("/batch")
async def list_batch(req: ListingBatchRequest):
    """批量上架到Ozon"""
    settings_dict = _load_settings()
    results = []
    for pid in req.product_ids:
        result = await list_product_on_ozon(pid, settings_dict)
        results.append(result)

    success = sum(1 for r in results if r.get("success"))
    return {
        "total": len(req.product_ids),
        "success": success,
        "failed": len(req.product_ids) - success,
        "results": results
    }


@router.get("/records")
def listing_records(product_id: int = None, db: Session = Depends(get_db)):
    """查询上架记录"""
    q = db.query(ListingRecord)
    if product_id:
        q = q.filter(ListingRecord.product_id == product_id)
    records = q.order_by(ListingRecord.created_at.desc()).limit(50).all()

    return {
        "total": len(records),
        "items": [
            {
                "id": r.id,
                "product_id": r.product_id,
                "ozon_sku": r.ozon_sku,
                "ozon_product_id": r.ozon_product_id,
                "listing_status": r.listing_status,
                "error_message": r.error_message,
                "listed_at": str(r.listed_at) if r.listed_at else None,
                "created_at": str(r.created_at),
            }
            for r in records
        ]
    }


def _load_settings() -> dict:
    """从数据库加载设置"""
    db = next(get_db())
    try:
        settings_dict = {}
        for s in db.query(Settings).all():
            settings_dict[s.key] = s.value
        return settings_dict
    finally:
        db.close()
