"""AI优化路由"""
from typing import List, Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Product, Settings
from app.schemas import AIOptimizeRequest, AIOptimizeResponse
from app.services.ai_optimizer import optimize_product

router = APIRouter(prefix="/api/ai", tags=["AI优化"])


class BatchOptimizeRequest(BaseModel):
    """批量优化请求体：前端 POST body 传 {product_ids:[...]}"""
    product_ids: List[int]
    target_margin: Optional[float] = 30.0
    logistics_cost: Optional[float] = 500.0


@router.post("/optimize", response_model=AIOptimizeResponse)
async def ai_optimize(req: AIOptimizeRequest):
    """AI优化单个商品"""
    # 获取全局设置
    db = next(get_db())
    try:
        settings_dict = {}
        settings_rows = db.query(Settings).all()
        for s in settings_rows:
            settings_dict[s.key] = s.value
    finally:
        db.close()

    settings_dict["target_margin"] = req.target_margin
    settings_dict["default_logistics"] = req.logistics_cost

    result = await optimize_product(req.product_id, settings_dict)
    if not result.get("success"):
        return {"success": False, "error": result.get("error", "优化失败"), "product_id": req.product_id, "title_ru": "", "description_ru": "", "price_rub": 0, "keywords": "", "profit_margin": 0, "method": "none"}
    return result


@router.post("/batch-optimize")
async def batch_optimize(req: BatchOptimizeRequest):
    """批量AI优化 —— 接收 POST body {product_ids:[...]}"""
    product_ids = req.product_ids
    target_margin = req.target_margin
    logistics_cost = req.logistics_cost
    results = []
    db = next(get_db())
    try:
        settings_dict = {}
        settings_rows = db.query(Settings).all()
        for s in settings_rows:
            settings_dict[s.key] = s.value
    finally:
        db.close()

    settings_dict["target_margin"] = target_margin
    settings_dict["default_logistics"] = logistics_cost

    for pid in product_ids:
        result = await optimize_product(pid, settings_dict)
        results.append(result)

    success_count = sum(1 for r in results if r.get("success"))
    return {"total": len(product_ids), "success": success_count, "results": results}
