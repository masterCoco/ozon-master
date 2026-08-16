"""自动化选品增量 — 单元测试

覆盖：
  1. score_candidate 算法正确性（五维归一化 + 权重求和 + profit 缺失重分配）
  2. convert 端点类目缺失 422 阻断（P0-4）
  3. 模型建表（sourcing_tasks / candidate_products 已存在）
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import inspect
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine
from app.models import CandidateProduct, Product
from app.services.scorecard import score_candidate, default_scorecard
# 导入 app.main 触发 Base.metadata.create_all（启动即建表），确保测试库含新表
from app.main import app


def test_score_candidate_full_profit():
    sc = default_scorecard()
    product = {"price_rub": 500, "rating": 4.6, "review_count": 1200}
    market = {
        "price_stats": {"median": 600, "q1": 400, "q3": 800},
        "competition_level": "low",
        "demand_level": "very_high",
    }
    profit = {"profit_margin_pct": 45}
    res = score_candidate(product, market, sc, profit)
    b = res["breakdown"]
    assert b["competition"] == 100          # low
    assert b["price_gap"] == 75             # 500 <= median 600
    assert b["demand"] == 100               # 1200 >= 1000
    assert b["rating"] == 100               # 4.6 >= 4.5
    assert b["profit_margin"] == 100        # 45 >= 40
    expected = 0.20 * 100 + 0.25 * 75 + 0.25 * 100 + 0.15 * 100 + 0.15 * 100
    assert abs(res["score"] - expected) < 0.01


def test_score_candidate_profit_missing_realloc():
    sc = default_scorecard()
    product = {"price_rub": 500, "rating": 4.0, "review_count": 50}
    market = {
        "price_stats": {"median": 600, "q1": 400, "q3": 800},
        "competition_level": "medium",
        "demand_level": "high",
    }
    res = score_candidate(product, market, sc, None)
    b = res["breakdown"]
    assert b["profit_margin"] == 50                       # 缺失取中性 50
    w = b["weights"]
    assert abs(w["profit_margin"]) < 1e-6                 # 权重已重分配为 0
    assert abs(sum(w.values()) - 1.0) < 1e-6              # 权重和仍为 1
    expected = (
        w["competition"] * b["competition"]
        + w["price_gap"] * b["price_gap"]
        + w["demand"] * b["demand"]
        + w["rating"] * b["rating"]
    )
    assert abs(res["score"] - expected) < 0.01


def test_tables_created():
    insp = inspect(engine)
    tables = insp.get_table_names()
    assert "sourcing_tasks" in tables
    assert "candidate_products" in tables


def test_convert_requires_category_422():
    import time
    ozon_id = f"test_{int(time.time() * 1000)}"

    # 先插一条候选（task_id=0 仅为测试，SQLite 不强制外键）
    db = SessionLocal()
    try:
        cand = CandidateProduct(
            task_id=0,
            keyword_cn="蓝牙耳机",
            keyword_ru="наушники",
            ozon_product_id=ozon_id,
            ozon_product_url=f"https://www.ozon.ru/product/test-{ozon_id}/",
            title="测试蓝牙耳机 TWS",
            price_rub=1200.0,
            rating=4.5,
            review_count=300,
            source="ozon_real",
            data_confidence=0.95,
            score=82.0,
            score_breakdown={"competition": 100, "price_gap": 75, "demand": 65, "rating": 100, "profit_margin": 85, "total": 82.0},
            data_source="ozon_only",
            status="new",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        cid = cand.id
    finally:
        db.close()

    product_id = None
    try:
        with TestClient(app) as client:
            # 不传类目 -> 422 阻断
            r = client.post(f"/api/auto-sourcing/candidates/{cid}/convert", json={})
            assert r.status_code == 422, r.text
            assert r.json()["code"] == 42201

            # 传类目 -> 建商品成功
            r2 = client.post(
                f"/api/auto-sourcing/candidates/{cid}/convert",
                json={"ozon_type_id": 12345, "ozon_category_id": 67890},
            )
            assert r2.status_code in (200, 201), r2.text
            body = r2.json()
            assert body["status"] == "converted"
            product_id = body["product_id"]
    finally:
        # 清理：删除建出的商品与测试候选
        db = SessionLocal()
        try:
            if product_id:
                p = db.query(Product).filter(Product.id == product_id).first()
                if p:
                    db.delete(p)
            c = db.query(CandidateProduct).filter(CandidateProduct.id == cid).first()
            if c:
                db.delete(c)
            db.commit()
        finally:
            db.close()
