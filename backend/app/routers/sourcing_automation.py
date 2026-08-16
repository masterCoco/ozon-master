"""自动化选品 API 路由 — 前缀 /api/auto-sourcing

与现有 /api/sourcing（1688 采集）区分。convert 端点做类目匹配 422 阻断（呼应 P0-4）。
"""
from datetime import datetime
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Query, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.database import SessionLocal
from app.models import SourcingTask, CandidateProduct, Product, Settings
from app.services.scorecard import load_scorecard, default_scorecard
from app.services.auto_sourcing import run_sourcing_task
from app.scheduler import register_task, remove_task_job
from app.services.ozon_market_scanner import test_ozon_connection

router = APIRouter(prefix="/api/auto-sourcing", tags=["自动化选品"])


# ----------------------------- 请求模型 -----------------------------

class CreateTaskRequest(BaseModel):
    name: str
    keywords: List[str]
    schedule_type: str = "manual"
    schedule_config: Dict[str, Any] = Field(default_factory=dict)
    scorecard_key: str = "sourcing_scorecard"
    enabled: bool = True


class UpdateTaskRequest(BaseModel):
    name: Optional[str] = None
    keywords: Optional[List[str]] = None
    schedule_type: Optional[str] = None
    schedule_config: Optional[Dict[str, Any]] = None
    scorecard_key: Optional[str] = None
    enabled: Optional[bool] = None


class ScorecardUpdate(BaseModel):
    weights: Optional[Dict[str, float]] = None
    thresholds: Optional[Dict[str, Any]] = None
    candidate_threshold: Optional[float] = None
    pass_score: Optional[float] = None


class ConvertRequest(BaseModel):
    category: Optional[str] = None
    ozon_type_id: Optional[int] = None
    ozon_category_id: Optional[int] = None


# ----------------------------- 序列化 -----------------------------

def _serialize(obj) -> Dict[str, Any]:
    """ORM 对象 → dict（JSON 列原样保留，datetime → isoformat）。"""
    d: Dict[str, Any] = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.name)
        if isinstance(val, datetime):
            val = val.isoformat()
        d[col.name] = val
    return d


# ----------------------------- 任务 CRUD -----------------------------

@router.post("/tasks")
def create_task(req: CreateTaskRequest):
    if not req.keywords:
        return JSONResponse(status_code=400, content={"code": 40001, "message": "关键词不能为空", "data": None})
    if req.schedule_type not in ("cron", "interval", "manual", "daily", "hourly", "custom"):
        return JSONResponse(status_code=400, content={"code": 40001, "message": "schedule_type 必须为 daily/hourly/custom/manual/interval/cron", "data": None})

    db = SessionLocal()
    try:
        task = SourcingTask(
            name=req.name,
            keywords=req.keywords,
            schedule_type=req.schedule_type,
            schedule_config=req.schedule_config,
            scorecard_key=req.scorecard_key,
            enabled=req.enabled,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        if req.enabled and req.schedule_type != "manual":
            register_task(db, task.id)
        return {
            "task_id": task.id,
            "name": task.name,
            "status": task.status,
            "enabled": task.enabled,
            "next_run_at": task.next_run_at.isoformat() if task.next_run_at else None,
        }
    finally:
        db.close()


@router.get("/tasks")
def list_tasks(enabled: Optional[bool] = Query(None)):
    db = SessionLocal()
    try:
        q = db.query(SourcingTask)
        if enabled is not None:
            q = q.filter(SourcingTask.enabled == enabled)
        tasks = q.order_by(SourcingTask.id.desc()).all()
        return {"tasks": [_serialize(t) for t in tasks], "total": len(tasks)}
    finally:
        db.close()


@router.get("/tasks/{task_id}")
def get_task(task_id: int):
    db = SessionLocal()
    try:
        task = db.query(SourcingTask).filter(SourcingTask.id == task_id).first()
        if not task:
            return JSONResponse(status_code=404, content={"code": 40401, "message": "任务不存在", "data": None})
        return _serialize(task)
    finally:
        db.close()


@router.patch("/tasks/{task_id}")
def update_task(task_id: int, req: UpdateTaskRequest):
    db = SessionLocal()
    try:
        task = db.query(SourcingTask).filter(SourcingTask.id == task_id).first()
        if not task:
            return JSONResponse(status_code=404, content={"code": 40401, "message": "任务不存在", "data": None})

        if req.name is not None:
            task.name = req.name
        if req.keywords is not None:
            task.keywords = req.keywords
        if req.schedule_type is not None:
            if req.schedule_type not in ("cron", "interval", "manual", "daily", "hourly", "custom"):
                return JSONResponse(status_code=400, content={"code": 40001, "message": "schedule_type 必须为 daily/hourly/custom/manual/interval/cron", "data": None})
            task.schedule_type = req.schedule_type
        if req.schedule_config is not None:
            task.schedule_config = req.schedule_config
        if req.scorecard_key is not None:
            task.scorecard_key = req.scorecard_key
        if req.enabled is not None:
            task.enabled = req.enabled

        db.commit()
        # 调度作业随启停/计划变更重注册或移除
        if task.enabled and task.schedule_type != "manual":
            register_task(db, task.id)
        else:
            remove_task_job(task.id)
        db.refresh(task)
        return _serialize(task)
    finally:
        db.close()


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int):
    db = SessionLocal()
    try:
        task = db.query(SourcingTask).filter(SourcingTask.id == task_id).first()
        if not task:
            return JSONResponse(status_code=404, content={"code": 40401, "message": "任务不存在", "data": None})
        # 移除调度作业
        remove_task_job(task_id)
        # 级联删除该任务的候选（已建商品保留在 products 表，不随任务删除）
        db.query(CandidateProduct).filter(CandidateProduct.task_id == task_id).delete()
        db.delete(task)
        db.commit()
        return {"deleted": True}
    finally:
        db.close()


@router.post("/tasks/{task_id}/run")
async def run_task(task_id: int):
    db = SessionLocal()
    try:
        task = db.query(SourcingTask).filter(SourcingTask.id == task_id).first()
        if not task:
            return JSONResponse(status_code=404, content={"code": 40401, "message": "任务不存在", "data": None})
    finally:
        db.close()
    # 直接 await（不走调度器），便于调试与补跑
    await run_sourcing_task(task_id)
    db = SessionLocal()
    try:
        task = db.query(SourcingTask).filter(SourcingTask.id == task_id).first()
        return {
            "message": "扫描已完成",
            "status": task.status,
            "last_run_status": task.last_run_status,
            "total_candidates": task.total_candidates,
            "last_error": task.last_error,
        }
    finally:
        db.close()


# ----------------------------- 候选看板 -----------------------------

@router.get("/candidates")
def list_candidates(
    task_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    min_score: Optional[float] = Query(None),
    keyword: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=200),
    sort: str = Query("score"),
):
    db = SessionLocal()
    try:
        q = db.query(CandidateProduct)
        if task_id is not None:
            q = q.filter(CandidateProduct.task_id == task_id)
        if status:
            q = q.filter(CandidateProduct.status == status)
        if min_score is not None:
            q = q.filter(CandidateProduct.score >= min_score)
        if keyword:
            q = q.filter(CandidateProduct.keyword_cn == keyword)

        total = q.count()
        # 看板默认按 score 降序
        q = q.order_by(CandidateProduct.score.desc())
        rows = q.offset((page - 1) * limit).limit(limit).all()
        items = [_serialize(c) for c in rows]
        has_more = (page * limit) < total
        return {"items": items, "total": total, "page": page, "limit": limit, "has_more": has_more}
    finally:
        db.close()


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: int):
    db = SessionLocal()
    try:
        cand = db.query(CandidateProduct).filter(CandidateProduct.id == candidate_id).first()
        if not cand:
            return JSONResponse(status_code=404, content={"code": 40401, "message": "候选不存在", "data": None})
        return _serialize(cand)
    finally:
        db.close()


@router.post("/candidates/{candidate_id}/convert")
def convert_candidate(candidate_id: int, req: ConvertRequest):
    db = SessionLocal()
    try:
        cand = db.query(CandidateProduct).filter(CandidateProduct.id == candidate_id).first()
        if not cand:
            return JSONResponse(status_code=404, content={"code": 40401, "message": "候选不存在", "data": None})
        if cand.product_id:
            return {"product_id": cand.product_id, "status": "converted", "message": "该候选已建商品"}

        # 类目匹配阻断（P0-4）：无 ozon_type_id / ozon_category_id 不许静默建无类目商品
        if not req.ozon_type_id and not req.ozon_category_id:
            return JSONResponse(
                status_code=422,
                content={
                    "code": 42201,
                    "message": "类目未匹配，请先人工指定类目（ozon_type_id / ozon_category_id）后再建商品",
                    "data": {"candidate_id": candidate_id, "title": cand.title},
                },
            )

        product = Product(
            title_cn=cand.title,
            source_url=cand.ozon_product_url,
            source_platform="ozon",
            price_rub=cand.price_rub,
            old_price_rub=cand.old_price_rub,
            status="draft",
            ozon_type_id=req.ozon_type_id,
            ozon_category_id=req.ozon_category_id,
            category=req.category,
        )
        db.add(product)
        db.commit()
        db.refresh(product)

        cand.product_id = product.id
        cand.status = "converted"
        db.commit()

        return {"product_id": product.id, "status": "converted"}
    finally:
        db.close()


@router.post("/candidates/{candidate_id}/reject")
def reject_candidate(candidate_id: int):
    db = SessionLocal()
    try:
        cand = db.query(CandidateProduct).filter(CandidateProduct.id == candidate_id).first()
        if not cand:
            return JSONResponse(status_code=404, content={"code": 40401, "message": "候选不存在", "data": None})
        cand.status = "rejected"
        db.commit()
        return {"status": "rejected"}
    finally:
        db.close()


# ----------------------------- 评分卡 -----------------------------

@router.get("/scorecard")
def get_scorecard():
    db = SessionLocal()
    try:
        return load_scorecard(db, "sourcing_scorecard")
    finally:
        db.close()


@router.put("/scorecard")
def update_scorecard(req: ScorecardUpdate):
    import json as _json
    db = SessionLocal()
    try:
        row = db.query(Settings).filter(Settings.key == "sourcing_scorecard").first()
        sc = _json.loads(row.value) if (row and row.value) else default_scorecard()
        if req.weights is not None:
            sc.setdefault("weights", {}).update(req.weights)
        if req.thresholds is not None:
            sc.setdefault("thresholds", {}).update(req.thresholds)
        if req.candidate_threshold is not None:
            sc["candidate_threshold"] = req.candidate_threshold
        if req.pass_score is not None:
            sc["pass_score"] = req.pass_score

        if not row:
            row = Settings(key="sourcing_scorecard", value=_json.dumps(sc, ensure_ascii=False), description="自动化选品评分卡")
            db.add(row)
        else:
            row.value = _json.dumps(sc, ensure_ascii=False)
        db.commit()
        return {"updated": True}
    finally:
        db.close()


# ----------------------------- 健康检查 -----------------------------

@router.get("/health")
async def health():
    db = SessionLocal()
    try:
        ozon_conn = await test_ozon_connection()
        cookie_row = db.query(Settings).filter(Settings.key == "cookie_1688").first()
        configured = bool(cookie_row and cookie_row.value)
        valid = bool(configured and "占位" not in cookie_row.value)
        ozon_ok = bool(ozon_conn.get("success"))
        return {
            "ozon": {"success": ozon_ok, "method": ozon_conn.get("method")},
            "alibaba": {"configured": configured, "valid": valid},
            "degraded": bool(ozon_ok and not valid),
        }
    finally:
        db.close()
