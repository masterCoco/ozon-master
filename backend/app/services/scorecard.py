"""自动化选品评分卡 — 五维归一化 + 权重求和

独立于旧的 find_opportunities（其阈值写死 max_price_rub=3000，保留兼容不改动）。
新评分走 score_candidate，从 market_analysis 与（可选）profit_data 取数。
"""
import json
from typing import Optional, Dict, Any

from app.database import SessionLocal
from app.models import Settings


def default_scorecard() -> Dict[str, Any]:
    """默认评分卡（与 Spec §7 / 架构 §3.1 一致）。"""
    return {
        "weights": {
            "competition": 0.20,
            "price_gap": 0.25,
            "demand": 0.25,
            "rating": 0.15,
            "profit_margin": 0.15,
        },
        "thresholds": {
            "max_price_rub": 3000,
            "min_review_count": 50,
            "min_rating": 4.0,
            "min_profit_margin_pct": 20,
            "max_competition_level": "high",
        },
        "candidate_threshold": 70,
        "pass_score": 60,
    }


def load_scorecard(db, key: str = "sourcing_scorecard") -> Dict[str, Any]:
    """从 settings 表读取评分卡；缺失或解析失败回退默认值。"""
    row = db.query(Settings).filter(Settings.key == key).first()
    if not row or not row.value:
        return default_scorecard()
    try:
        sc = json.loads(row.value)
    except (json.JSONDecodeError, TypeError):
        return default_scorecard()
    # 合并默认值，防止缺字段
    base = default_scorecard()
    if isinstance(sc.get("weights"), dict):
        base["weights"].update(sc["weights"])
    if isinstance(sc.get("thresholds"), dict):
        base["thresholds"].update(sc["thresholds"])
    if "candidate_threshold" in sc:
        base["candidate_threshold"] = sc["candidate_threshold"]
    if "pass_score" in sc:
        base["pass_score"] = sc["pass_score"]
    return base


# ------------------------- 单维归一化（0-100） -------------------------

def _norm_competition(level: Optional[str]) -> int:
    """竞争度：竞争越小越优。"""
    return {"low": 100, "medium": 70, "high": 40}.get(level, 50)


def _norm_price_gap(price: float, stats: Optional[Dict]) -> int:
    """价格差：相对市场分位越低越优。"""
    if not stats:
        return 50
    q1 = stats.get("q1") or stats.get("q25")
    median = stats.get("median")
    q3 = stats.get("q3") or stats.get("q75")
    if q1 is not None and price <= q1:
        return 100
    if median is not None and price <= median:
        return 75
    if q3 is not None and price <= q3:
        return 50
    return 30


def _norm_demand(review_count: int) -> int:
    """销量（评价数近似）。"""
    rc = review_count or 0
    if rc >= 1000:
        return 100
    if rc >= 500:
        return 85
    if rc >= 200:
        return 65
    if rc >= 50:
        return 45
    if rc > 0:
        return 25
    return 10


def _norm_rating(rating: float) -> int:
    """评分。"""
    r = rating or 0
    if r >= 4.5:
        return 100
    if r >= 4.0:
        return 80
    if r > 0:
        return 50
    return 20


def _norm_profit(margin_pct: Optional[float]) -> int:
    """利润率。缺失返回中性 50（权重交由调用方重分配）。"""
    if margin_pct is None:
        return 50
    if margin_pct >= 40:
        return 100
    if margin_pct >= 30:
        return 85
    if margin_pct >= 20:
        return 65
    if margin_pct >= 10:
        return 40
    return 20


def score_candidate(
    product: Dict[str, Any],
    market: Optional[Dict[str, Any]],
    scorecard: Dict[str, Any],
    profit_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """对单个候选商品评分。

    返回 {"score": float, "breakdown": {...}}，breakdown 含五维分值与权重，
    供看板展示「为何高分」。profit_data 缺失时 profit_margin 维取中性 50 且权重重分配。
    """
    market = market or {}
    weights = dict(scorecard.get("weights", default_scorecard()["weights"]))
    stats = market.get("price_stats", {}) or {}
    competition_level = market.get("competition_level", "unknown")
    demand_level = market.get("demand_level", "unknown")

    margin_pct = None
    if profit_data and profit_data.get("profit_margin_pct") is not None:
        margin_pct = profit_data["profit_margin_pct"]
    has_profit = margin_pct is not None

    comp = _norm_competition(competition_level)
    price = _norm_price_gap(product.get("price_rub") or 0, stats)
    demand = _norm_demand(product.get("review_count") or 0)
    rating = _norm_rating(product.get("rating") or 0)
    profit = _norm_profit(margin_pct)

    # 权重重分配：profit 缺失时，把其权重按比例分到其余四维
    w = dict(weights)
    if not has_profit and w.get("profit_margin", 0) > 0:
        removed = w["profit_margin"]
        w["profit_margin"] = 0.0
        others = ["competition", "price_gap", "demand", "rating"]
        other_sum = sum(w[o] for o in others)
        if other_sum > 0:
            for o in others:
                w[o] = w[o] + removed * (w[o] / other_sum)
        else:
            for o in others:
                w[o] = w[o] + removed / 4.0

    total = (
        w["competition"] * comp
        + w["price_gap"] * price
        + w["demand"] * demand
        + w["rating"] * rating
        + w["profit_margin"] * profit
    )

    breakdown = {
        "competition": comp,
        "price_gap": price,
        "demand": demand,
        "rating": rating,
        "profit_margin": profit,
        "total": round(total, 2),
        # 额外诊断信息（看板「为何高分」用，不影响分值）
        "weights": {k: round(v, 4) for k, v in w.items()},
        "details": {
            "competition_level": competition_level,
            "demand_level": demand_level,
            "price_rub": product.get("price_rub") or 0,
            "market_median_rub": stats.get("median"),
            "review_count": product.get("review_count") or 0,
            "rating": product.get("rating") or 0,
            "profit_margin_pct": margin_pct,
            "profit_available": has_profit,
        },
    }

    return {"score": round(total, 2), "breakdown": breakdown}
