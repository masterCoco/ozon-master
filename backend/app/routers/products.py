"""商品管理路由"""
import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from typing import Optional
from app.database import get_db
from app.models import Product
from app.schemas import ProductCreate, ProductUpdate, ProductResponse, ProductListResponse
from app.services.workflow_state import evaluate_product

router = APIRouter(prefix="/api/products", tags=["商品管理"])


def _to_response(p: Product):
    """ORM → dict，手动规范化 images(字符串数组→对象数组) 与 skus(补默认)，再交由 response_model 序列化"""
    d = {c.name: getattr(p, c.name) for c in p.__table__.columns}
    imgs = d.get("images")
    if imgs:
        if isinstance(imgs, str):
            try:
                imgs = json.loads(imgs)
            except Exception:
                imgs = [imgs]
        norm = []
        for i in imgs:
            if isinstance(i, str):
                norm.append({"url": i, "source": "unknown", "role": None, "sku_id": None})
            elif isinstance(i, dict) and i.get("url"):
                i.setdefault("source", "unknown")
                i.setdefault("role", None)
                i.setdefault("sku_id", None)
                norm.append(i)
        d["images"] = norm
    else:
        d["images"] = []
    if not d.get("skus"):
        d["skus"] = []
    d["workflow"] = evaluate_product(p).to_dict()
    return d


@router.get("", response_model=ProductListResponse)
def list_products(
    status: Optional[str] = None,
    keyword: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db)
):
    query = db.query(Product)
    if status:
        query = query.filter(Product.status == status)
    if keyword:
        query = query.filter(
            Product.title_cn.contains(keyword) |
            Product.title_ru.contains(keyword)
        )
    total = query.count()
    items = query.order_by(Product.updated_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    items = [_to_response(p) for p in items]
    return ProductListResponse(total=total, items=items)


@router.get("/{product_id}", response_model=ProductResponse)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")
    return _to_response(product)


@router.get("/{product_id}/workflow")
def get_product_workflow(product_id: int, db: Session = Depends(get_db)):
    """Return the canonical workflow snapshot for one product."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")
    return evaluate_product(product).to_dict()


@router.post("", response_model=ProductResponse)
def create_product(data: ProductCreate, db: Session = Depends(get_db)):
    create_data = data.model_dump()
    # 允许前端指定status，未指定则默认为draft
    status = create_data.pop("status", "draft") if "status" in create_data else "draft"
    product = Product(**create_data, status=status)
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@router.put("/{product_id}", response_model=ProductResponse)
def update_product(product_id: int, data: ProductUpdate, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(product, key, value)
    db.commit()
    db.refresh(product)
    return product


@router.delete("/{product_id}")
def delete_product(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")
    db.delete(product)
    db.commit()
    return {"message": "商品已删除"}


@router.get("/stats/summary")
def product_stats(db: Session = Depends(get_db)):
    products = db.query(Product).all()
    total = len(products)
    workflow_counts = {
        "imported": 0,
        "optimizing": 0,
        "optimized": 0,
        "review": 0,
        "listing_pending": 0,
        "listed": 0,
        "failed": 0,
    }
    for product in products:
        stage = evaluate_product(product).stage
        if stage in workflow_counts:
            workflow_counts[stage] += 1
    draft = workflow_counts["imported"]
    ready = workflow_counts["review"]
    optimized = workflow_counts["optimized"]
    listed = workflow_counts["listed"]
    return {
        "total": total,
        "draft": draft,
        "ready": ready,
        "optimized": optimized,
        "listed": listed,
        "workflow": workflow_counts,
    }


@router.post("/import-from-extension")
async def import_from_extension(req: Request):
    """浏览器插件采集的商品导入端点

    入参：
    {
      "products": [
        {
          "title": "不锈钢保温杯500ml",
          "source_url": "https://detail.1688.com/offer/xxx.html",
          "price_cny": 15.0,
          "weight_g": 300,
          "package_size": "20×15×8cm",
          "images": ["https://...", ...],
          "specs": {"材质": "304不锈钢", "容量": "500ml"},
          "variants": [{"sku_id": "...", "spec": "...", "price": 15, "stock": 100}],
          "brand": "...",
          "barcode": "...",
          "supplier": "...",
          "category": "...",
          "description_cn": "..."
        }
      ],
      "trigger_ai": true
    }

    出参：
    {
      "success": true,
      "total": N,
      "success_count": M,
      "product_ids": [1, 2, ...],
      "ai_completed": bool,
      "errors": [...]
    }
    """
    import json as _json
    from app.services.extension_importer import import_products_from_extension

    data = _json.loads(await req.body())
    products = data.get("products", [])
    trigger_ai = bool(data.get("trigger_ai", False))

    if not products:
        return {"success": False, "error": "products 不能为空"}

    if len(products) > 20:
        return {"success": False, "error": "单次最多导入 20 个商品"}

    return import_products_from_extension(products, trigger_ai=trigger_ai)


@router.post("/{product_id}/ai-complete")
async def trigger_ai_complete(product_id: int):
    """触发单个商品的 AI 补全（异步管道，与导入解耦）

    子任务：
    1. 俄语翻译 + 反向定价
    2. 生成标题候选 + 20 标签
    3. Ozon 类目智能匹配
    4. 生成 offer_id

    Returns:
    {
      "success": bool,
      "product_id": int,
      "steps": [...],
      "ai_status": "done" | "partial" | "failed"
    }
    """
    from app.services.ai_completer import complete_product_ai
    return await complete_product_ai(product_id)


@router.post("/batch-ai-complete")
async def batch_ai_complete(req: Request):
    """批量触发 AI 补全

    入参：{ "product_ids": [1, 2, 3] }
    """
    import json as _json
    from app.services.ai_completer import batch_complete_ai

    data = _json.loads(await req.body())
    product_ids = data.get("product_ids", [])
    if not product_ids:
        return {"success": False, "error": "product_ids 不能为空"}
    if len(product_ids) > 20:
        return {"success": False, "error": "单次最多 20 个"}
    return await batch_complete_ai(product_ids)


@router.post("/{product_id}/process-images")
async def process_images(product_id: int):
    """处理单个商品图片：下载 1688 图片 → 上传 OSS → 替换 URL"""
    from app.services.image_pipeline import process_product_images
    return await process_product_images(product_id)


@router.post("/{product_id}/auto-pipeline")
async def auto_pipeline(product_id: int):
    """一键流水线编排（A1 优化）

    串联：AI 补全 → 图片 OSS 迁移 → 就绪检查
    用户只需点一次，前置步骤全自动完成。上架仍需用户确认。
    """
    from app.services.ai_completer import auto_pipeline as run_pipeline
    return await run_pipeline(product_id)


@router.post("/batch-auto-pipeline")
async def batch_auto_pipeline(req: Request):
    """批量一键流水线 — 多个商品并行处理 AI 补全+图片+就绪检查

    入参：{ "product_ids": [1, 2, 3] }
    """
    import json as _json
    from app.services.ai_completer import auto_pipeline as run_pipeline

    data = _json.loads(await req.body())
    product_ids = data.get("product_ids", [])
    if not product_ids:
        return {"success": False, "error": "product_ids 不能为空"}
    if len(product_ids) > 20:
        return {"success": False, "error": "单次最多 20 个"}

    semaphore = asyncio.Semaphore(2)  # 2 路并行（图片生成较重）

    async def _run(pid):
        async with semaphore:
            return await run_pipeline(pid)

    results = await asyncio.gather(*[_run(pid) for pid in product_ids], return_exceptions=True)
    processed = []
    for r in results:
        if isinstance(r, Exception):
            processed.append({"success": False, "error": str(r)[:200]})
        else:
            processed.append(r)

    ready_count = sum(1 for r in processed if r.get("ready"))
    return {
        "success": True,
        "total": len(product_ids),
        "ready_count": ready_count,
        "results": processed,
    }


@router.post("/batch-adjust-price")
def batch_adjust_price(data: dict, db: Session = Depends(get_db)):
    """批量调价 — 按固定金额或百分比调整"""
    product_ids = data.get("ids", [])
    adjust_type = data.get("type", "fixed")  # fixed / percent
    adjust_value = data.get("value", 0)  # 固定金额(₽) 或 百分比(%)
    
    if not product_ids:
        raise HTTPException(status_code=400, detail="请选择商品")
    
    updated = 0
    for pid in product_ids:
        p = db.query(Product).filter(Product.id == pid).first()
        if not p or not p.price_rub:
            continue
        
        if adjust_type == "fixed":
            new_price = p.price_rub + adjust_value
        else:
            new_price = p.price_rub * (1 + adjust_value / 100)
        
        if new_price < 50:
            new_price = 50  # 最低售价保护
        
        p.price_rub = round(new_price, 0)
        
        # 重新计算利润率（v2公式）
        from app.services.profit_engine_v2 import calc_profit_quick
        from app.models import Settings
        st = {s.key: s.value for s in db.query(Settings).all()}
        pf = calc_profit_quick(p.price_cny or 0, p.weight_kg or 0.1, st)
        if new_price > 0:
            # 用实际售价反算实际利润率
            cny2rub = float(st.get("cny_to_rub_rate", 11.0))
            cost_cny = (p.price_cny or 0) + (st.get("base_freight", 3.5) or 3.5)
            commission = float(st.get("commission_pct", 11.0) or 11.0)
            ret_loss = float(st.get("return_loss_pct", 3.0) or 3.0)
            coupon = float(st.get("coupon_pct", 2.0) or 2.0)
            ad_pct = float(st.get("ad_budget_pct", 5.0) or 5.0)
            total_deduction = (commission + ret_loss + coupon + ad_pct) / 100.0
            selling_cny = new_price / cny2rub
            p.profit_margin = round((selling_cny * (1 - total_deduction) - cost_cny) / selling_cny * 100, 1) if selling_cny > 0 else 0
        
        updated += 1
    
    db.commit()
    return {"updated": updated, "message": f"已更新{updated}个商品的价格"}


@router.post("/batch-update-status")
def batch_update_status(data: dict, db: Session = Depends(get_db)):
    """批量更新商品状态"""
    product_ids = data.get("ids", [])
    new_status = data.get("status", "draft")
    
    if not product_ids:
        raise HTTPException(status_code=400, detail="请选择商品")
    
    valid_statuses = ["draft", "ready", "optimized", "listed", "archived"]
    if new_status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"无效状态，可选: {valid_statuses}")
    
    updated = 0
    for pid in product_ids:
        p = db.query(Product).filter(Product.id == pid).first()
        if p:
            p.status = new_status
            updated += 1
    
    db.commit()
    return {"updated": updated, "message": f"已更新{updated}个商品状态为{new_status}"}


def _settings_dict(db: Session) -> dict:
    """读取全部系统设置（与 ai_completer 同口径）"""
    from app.models import Settings
    return {s.key: s.value for s in db.query(Settings).all()}


# AI 工作台图片分析 → Ozon 属性建议的字段映射（英文 key → 候选 Ozon 属性俄文名）
# 仅用于把 ai_suggested 匹配到当前类目属性，供上架页「一键采纳」。纯本地、零额度。
_AI_SUGGEST_FIELD_MAP = {
    "material": {"zh": "材质", "ozon_names": ["Материал", "Материалы"]},
    "color":    {"zh": "颜色", "ozon_names": ["Цвет", "Цвет товара"]},
    "size":     {"zh": "尺寸", "ozon_names": ["Размер", "Размер товара"]},
    "style":    {"zh": "风格", "ozon_names": ["Стиль"]},
    "audience": {"zh": "适用人群", "ozon_names": ["Назначение", "Для кого", "Тип товара"]},
    # description 不是类目属性，而是商品描述字段，单独处理
}


def _build_ai_suggestions(attributes: list, oa: dict) -> list:
    """把 product.ozon_attributes.ai_suggested（图片分析沉淀的语义）匹配到当前类目属性，
    返回可「一键采纳」的建议列表。纯本地、零额度。

    返回项: { key, zh, value, attr_id, attr_name, type, matched, hint? }
      - matched=True  → 命中类目属性，前端可直接把钱填进该属性；
      - matched=False → 当前类目无对应属性或为商品描述，仅供用户参考。
    """
    if not isinstance(oa, dict):
        return []
    suggested = oa.get("ai_suggested")
    if not isinstance(suggested, dict):
        return []
    name_to_attr = {a.get("name", ""): a for a in (attributes or [])}
    result = []
    for key, meta in _AI_SUGGEST_FIELD_MAP.items():
        value = suggested.get(key)
        if not value:
            continue
        matched_attr = None
        for cand in meta["ozon_names"]:
            if cand in name_to_attr:
                matched_attr = name_to_attr[cand]
                break
        if matched_attr:
            result.append({
                "key": key,
                "zh": meta["zh"],
                "value": value,
                "attr_id": matched_attr.get("id"),
                "attr_name": matched_attr.get("name", ""),
                "type": matched_attr.get("type"),
                "matched": True,
            })
        else:
            result.append({
                "key": key,
                "zh": meta["zh"],
                "value": value,
                "attr_id": None,
                "attr_name": "",
                "type": None,
                "matched": False,
                "hint": "当前类目无对应属性，仅供参考",
            })
    # description 单独作为商品描述建议
    desc = suggested.get("description")
    if desc:
        result.append({
            "key": "description",
            "zh": "商品描述",
            "value": desc,
            "attr_id": None,
            "attr_name": "",
            "type": None,
            "matched": False,
            "hint": "建议填到商品描述字段（非类目属性）",
        })
    return result


@router.get("/{product_id}/ozon-attributes")
async def get_ozon_attributes(product_id: int, db: Session = Depends(get_db)):
    """获取商品可编辑的 Ozon 类目属性全貌

    返回：类目信息 + 按 group 分组的属性（含类型/必填/字典选项/current 当前值）+ 变体 + 完整度。
    类目未匹配时返回明确错误（不再静默吞掉，对应 PM P0）。
    """
    from app.services.category_attr_service import load_schema, current_values

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")

    settings = _settings_dict(db)
    norm_attrs, err = await load_schema(product, db, settings)
    if err:
        return {
            "success": False,
            "error": err,
            "category_id": product.ozon_category_id,
            "type_id": product.ozon_type_id,
        }

    cur = current_values(product)
    for a in norm_attrs:
        a["current"] = cur.get(a["id"], [])

    groups = {}
    for a in norm_attrs:
        groups.setdefault(a["group_id"], a.get("group_name") or f"分组 {a['group_id']}")
    group_list = [{"group_id": g, "name": n} for g, n in sorted(groups.items(), key=lambda x: str(x[0]))]

    req = [a for a in norm_attrs if a["is_required"]]
    req_filled = [a for a in req if a["current"]]

    oa = product.ozon_attributes if isinstance(product.ozon_attributes, dict) else {}
    return {
        "success": True,
        "product_id": product_id,
        "category_id": product.ozon_category_id,
        "type_id": product.ozon_type_id or product.ozon_category_id,
        "category_name": product.category or "",
        "attributes": norm_attrs,
        "groups": group_list,
        "complex_attributes": oa.get("complex_attributes") or [],
        "ai_suggestions": _build_ai_suggestions(norm_attrs, oa),
        "completeness": {
            "required_total": len(req),
            "required_filled": len(req_filled),
        },
    }


@router.put("/{product_id}/ozon-attributes")
async def save_ozon_attributes(product_id: int, body: dict, db: Session = Depends(get_db)):
    """保存人工编辑的 Ozon 属性（manual 覆盖 mapped），并做必填校验"""
    from app.services.category_attr_service import load_schema, current_values

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")

    oa = product.ozon_attributes
    if not isinstance(oa, dict):
        oa = {}
    oa = dict(oa)  # 新建引用，确保 SQLAlchemy 检测到字段变更并落库
    manual = []
    for a in body.get("attributes", []):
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
    if "complex_attributes" in body:
        oa["complex_attributes"] = body["complex_attributes"]
    product.ozon_attributes = oa
    db.commit()

    # 必填校验（合并后）
    settings = _settings_dict(db)
    norm_attrs, err = await load_schema(product, db, settings)
    missing = []
    if norm_attrs:
        cur = current_values(product)
        for a in norm_attrs:
            if a["is_required"] and not cur.get(a["id"]):
                missing.append({"id": a["id"], "name": a["name"]})

    return {
        "success": True,
        "saved_count": len(manual),
        "missing_required": missing,
    }


@router.post("/{product_id}/change-ozon-category")
async def change_ozon_category(product_id: int, body: dict, db: Session = Depends(get_db)):
    """手动改类目 → 写回商品 → 重新拉取并缓存该类目属性 schema"""
    from app.services.category_attr_service import fetch_fresh, load_schema, normalize_attribute

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")

    new_cat = body.get("ozon_category_id")
    new_type = body.get("ozon_type_id") or new_cat
    if not new_cat or not new_type:
        return {"success": False, "error": "请提供 ozon_category_id 与 ozon_type_id"}

    product.ozon_category_id = int(new_cat)
    product.ozon_type_id = int(new_type)
    db.commit()

    settings = _settings_dict(db)
    raw, err = await fetch_fresh(int(new_cat), int(new_type), db, settings)
    if err:
        return {"success": False, "error": err, "category_id": new_cat, "type_id": new_type}

    norm, err2 = await load_schema(product, db, settings)
    if err2:
        norm = [normalize_attribute(a) for a in raw]
    return {
        "success": True,
        "category_id": new_cat,
        "type_id": new_type,
        "attributes": norm,
    }


@router.get("/{product_id}/ozon-attributes/values")
async def attribute_values(
    product_id: int,
    attribute_id: int,
    db: Session = Depends(get_db),
):
    """懒加载某字典属性（type=1）的可选项（Ozon 官方下拉）"""
    from app.services.category_attr_service import load_dictionary_values

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")

    category_id = product.ozon_category_id
    type_id = product.ozon_type_id or product.ozon_category_id
    settings = _settings_dict(db)
    vals, err = await load_dictionary_values(attribute_id, category_id, type_id, db, settings)
    if err:
        return {"success": False, "error": err}
    return {"success": True, "values": vals}


@router.post("/{product_id}/ozon-attributes/preview")
async def preview_ozon_payload(product_id: int, body: dict, db: Session = Depends(get_db)):
    """用前端草稿构建最终将提交给 Ozon 的 payload（所见即所传，不落库）"""
    from app.services.ozon_lister import _build_ozon_payload, apply_ozon_attribute_draft

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")

    settings = _settings_dict(db)
    apply_ozon_attribute_draft(product, body)  # 仅内存，不 commit
    payload = _build_ozon_payload(product, settings)
    return {"success": True, "payload": payload}
