"""自动化选品编排 — 任务主入口

复用现有 scan_ozon_keyword / analyze_market / test_ozon_connection；
1688 比价仅在 cookie 有效且能抓到真实数据时进行，否则降级（profit 维度 NULL）。
"""
import re
import hashlib
import asyncio
import random
from datetime import datetime
from typing import Optional, Dict, Any, List

from app.database import SessionLocal
from app.models import SourcingTask, CandidateProduct, Settings
from app.services.ozon_market_scanner import scan_ozon_keyword, test_ozon_connection
from app.services.scraper_1688 import search_1688, set_1688_cookies
from app.services.scorecard import load_scorecard, score_candidate
from app.services.logistics_calculator import calc_total_logistics, get_commission_rate


def _extract_ozon_id(product_url: str) -> str:
    """从 Ozon 商品 URL 提取稳定 ID。

    URL 形如 https://www.ozon.ru/product/<slug>-<digits>/，正则取末段 6+ 位数字；
    取不到则用 url: + md5(product_url)[:16] 作稳定占位。
    """
    if product_url:
        nums = re.findall(r"\d{6,}", product_url)
        if nums:
            return nums[-1]
    return "url:" + hashlib.md5((product_url or "").encode("utf-8")).hexdigest()[:16]


async def _estimate_profit(kw: str, product: Dict[str, Any], alibaba_ok: bool) -> Optional[Dict[str, Any]]:
    """用真实 1688 数据核算利润率。

    仅当 alibaba_ok 且能抓到真实 1688 数据（real_only=True 过滤掉种子/推理/百度）才返回，
    否则返回 None（候选 profit 维度为 NULL，评分降级）。
    """
    if not alibaba_ok:
        return None
    try:
        res = await search_1688(kw, use_cookie=alibaba_ok, real_only=True)
    except Exception as e:
        print(f"[auto-sourcing] 1688 比价失败 keyword={kw}: {type(e).__name__}: {e}")
        return None

    items = res.get("items") or []
    if not items:
        return None  # 无真实 1688 数据，降级

    offer = items[0]
    price_cny = float(offer.get("price_cny") or 0)
    if price_cny <= 0:
        return None  # 无真实进价，无法核算

    weight_kg = float(offer.get("weight_kg") or 0.05)
    length_cm = float(offer.get("length_cm") or 15)
    width_cm = float(offer.get("width_cm") or 10)
    height_cm = float(offer.get("height_cm") or 3)

    logistics = calc_total_logistics(
        weight_kg=weight_kg,
        length_cm=length_cm,
        width_cm=width_cm,
        height_cm=height_cm,
        channel="",
    )
    commission_rate = get_commission_rate(kw)
    exchange_rate = 12.0

    cost_rub = price_cny * exchange_rate
    logistics_rub = float(logistics.get("total_logistics_rub", 0))
    selling_price_rub = float(product.get("price_rub") or 0)
    if selling_price_rub <= 0:
        return None

    commission_rub = round(selling_price_rub * commission_rate, 2)
    gross_profit = round(selling_price_rub - cost_rub - logistics_rub - commission_rub, 2)
    margin_pct = round(gross_profit / selling_price_rub * 100, 1) if selling_price_rub > 0 else 0

    return {
        "price_cny": round(price_cny, 2),
        "exchange_rate": exchange_rate,
        "cost_rub": round(cost_rub, 2),
        "logistics_rub": round(logistics_rub, 2),
        "commission_rate_pct": round(commission_rate * 100, 1),
        "commission_rub": commission_rub,
        "selling_price_rub": round(selling_price_rub, 2),
        "gross_profit_rub": gross_profit,
        "profit_margin_pct": margin_pct,
        "source": res.get("source", ""),
    }


def _to_candidate_row(
    task: SourcingTask,
    kw: str,
    res: Dict[str, Any],
    p: Dict[str, Any],
    sc: Dict[str, Any],
    profit: Optional[Dict[str, Any]],
    alibaba_ok: bool,
) -> Dict[str, Any]:
    """把单个 Ozon 商品 + 评分结果装配成 candidate_products 行字典。"""
    market = res.get("market_analysis", {}) or {}
    price_stats = market.get("price_stats", {}) or {}
    ozon_id = _extract_ozon_id(p.get("product_url", ""))
    profit_margin_pct = profit["profit_margin_pct"] if profit else None
    data_source = "ozon_1688" if (alibaba_ok and profit) else "ozon_only"

    return {
        "task_id": task.id,
        "keyword_cn": kw,
        "keyword_ru": res.get("keyword_ru", ""),
        "ozon_product_id": ozon_id,
        "ozon_product_url": p.get("product_url", ""),
        "title": (p.get("title") or "")[:500],
        "price_rub": p.get("price_rub"),
        "old_price_rub": p.get("old_price_rub"),
        "rating": p.get("rating", 0),
        "review_count": p.get("review_count", 0),
        "image_url": p.get("image_url", ""),
        "seller": p.get("seller", ""),
        "market_median_rub": price_stats.get("median"),
        "competition_level": market.get("competition_level"),
        "demand_level": market.get("demand_level"),
        "source": res.get("source", ""),
        "data_confidence": res.get("confidence", 0.0),
        "score": sc["score"],
        "score_breakdown": sc["breakdown"],
        "profit_margin_pct": profit_margin_pct,
        "profit_data": profit,
        "data_source": data_source,
        "status": "new",
    }


def _save_candidates(db, rows: List[Dict[str, Any]]):
    """批量 upsert 候选：同 (keyword_cn, ozon_product_id) 只刷新不新增。"""
    for row in rows:
        existing = (
            db.query(CandidateProduct)
            .filter_by(keyword_cn=row["keyword_cn"], ozon_product_id=row["ozon_product_id"])
            .first()
        )
        if existing:
            for k, v in row.items():
                if k in ("id", "created_at"):
                    continue
                setattr(existing, k, v)
            existing.updated_at = datetime.utcnow()
        else:
            db.add(CandidateProduct(**row))
    db.commit()


async def run_sourcing_task(task_id: int):
    """任务主入口：被调度器 job 与手动端点调用。

    流程：Ozon 探活 → 1688 cookie 探活 → 逐关键词扫描+评分 → 落库(upsert) → 状态回写。
    Ozon 不可达 → failed（不更新候选库）；仅缺 1688 → degraded（半自动，不阻断）。
    """
    db = SessionLocal()
    task = db.query(SourcingTask).filter(SourcingTask.id == task_id).first()
    if not task:
        db.close()
        return

    task.status = "running"
    db.commit()
    now = datetime.utcnow()

    try:
        # 1) Ozon 探活
        ozon_conn = await test_ozon_connection()
        ozon_ok = bool(ozon_conn.get("success"))
        if not ozon_ok:
            task.status = "failed"
            task.last_error = "Ozon 不可达（检查代理/网络）"
            task.last_run_at = now
            task.last_run_status = "failed"
            db.commit()
            return

        # 2) 1688 cookie 探活
        cookie_row = db.query(Settings).filter(Settings.key == "cookie_1688").first()
        alibaba_ok = bool(cookie_row and cookie_row.value and "占位" not in cookie_row.value)
        # 同步 cookie 到内存缓存，供 search_1688 的 Cookie 模式使用
        if alibaba_ok:
            set_1688_cookies(cookie_row.value)

        # 3) 加载评分卡
        scorecard = load_scorecard(db, task.scorecard_key or "sourcing_scorecard")

        # 4) 逐关键词扫描 + 评分
        rows: List[Dict[str, Any]] = []
        keywords = task.keywords or []
        for idx, kw in enumerate(keywords):
            if idx > 0:
                await asyncio.sleep(random.uniform(1, 3))  # 随机延时防限流
            res = await scan_ozon_keyword(kw)
            if res.get("source") == "failed":
                continue
            for p in res.get("products", []):
                profit = None
                if alibaba_ok:
                    profit = await _estimate_profit(kw, p, alibaba_ok)
                sc = score_candidate(p, res.get("market_analysis", {}), scorecard, profit)
                rows.append(_to_candidate_row(task, kw, res, p, sc, profit, alibaba_ok))

        # 5) 落库（upsert）
        _save_candidates(db, rows)

        # 6) 状态回写
        task.last_run_at = now
        task.last_run_status = "degraded" if not alibaba_ok else "success"
        task.status = "degraded" if not alibaba_ok else "active"
        task.degraded = not alibaba_ok
        task.total_candidates = db.query(CandidateProduct).filter(CandidateProduct.task_id == task.id).count()
        db.commit()

    except Exception as e:
        task.status = "failed"
        task.last_error = str(e)[:500]
        task.last_run_status = "failed"
        db.commit()
    finally:
        db.close()
