"""运营分析引擎 — 利润分析、品类统计、运营漏斗、趋势数据"""
from sqlalchemy.orm import Session
from sqlalchemy import func, extract
from datetime import datetime, timedelta
from collections import defaultdict
from app.models import Product, ListingRecord, OperationLog
from app.services.profit_engine_v2 import calc_profit
from app.services.workflow_state import evaluate_product


def get_dashboard_analytics(db: Session, settings: dict) -> dict:
    """运营看板核心数据（v2 利润公式）"""
    products = db.query(Product).all()

    # 基础统计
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
    draft_count = 0
    optimized_count = 0
    listed_count = 0
    archived_count = 0

    for p in products:
        if p.status == "archived":
            archived_count += 1
        workflow = evaluate_product(p)
        if workflow.stage in workflow_counts:
            workflow_counts[workflow.stage] += 1
        if workflow.stage == "imported":
            draft_count += 1
        elif workflow.stage == "optimized":
            optimized_count += 1
        elif workflow.stage == "listed":
            listed_count += 1

    # 利润分析 — v2 公式
    total_profit_rub = 0.0
    total_revenue_rub = 0.0
    total_cost_cny = 0.0

    category_stats = defaultdict(lambda: {"count": 0, "cost": 0, "revenue": 0, "profit": 0, "margin_pct": 0})

    for p in products:
        pf = calc_profit(
            price_cny=p.price_cny or 0,
            weight_kg=p.weight_kg or 0.1,
            settings=settings,
        )
        total_cost_cny += p.price_cny or 0
        total_revenue_rub += pf["selling_price_rub"]
        total_profit_rub += pf["profit_rub"]

        cat = p.category or "未分类"
        category_stats[cat]["count"] += 1
        category_stats[cat]["cost"] += pf["cost_price_cny"]
        category_stats[cat]["revenue"] += pf["selling_price_rub"]
        category_stats[cat]["profit"] += pf["profit_rub"]

    # 计算品类利润率
    for cat in category_stats:
        if category_stats[cat]["revenue"] > 0:
            category_stats[cat]["margin_pct"] = round(
                category_stats[cat]["profit"] / category_stats[cat]["revenue"] * 100, 1
            )

    # 品类排行（按利润）
    category_ranking = sorted(
        [{"name": k, **v} for k, v in category_stats.items()],
        key=lambda x: x["profit"], reverse=True
    )[:10]

    # 利润率Top10商品
    top_margin_products = []
    for p in sorted(products, key=lambda x: x.profit_margin or 0, reverse=True)[:10]:
        top_margin_products.append({
            "id": p.id,
            "title": p.title_cn or "未命名",
            "margin": p.profit_margin or 0,
            "status": p.status,
        })

    # 运营漏斗
    funnel = [
        {"stage": "已采集", "count": total, "color": "#6366f1"},
        {"stage": "待 AI", "count": draft_count, "color": "#f59e0b"},
        {"stage": "待补字段", "count": optimized_count, "color": "#3b82f6"},
        {"stage": "已上架", "count": listed_count, "color": "#10b981"},
        {"stage": "已归档", "count": archived_count, "color": "#6b7280"},
    ]

    # 最近操作日志
    recent_logs = db.query(OperationLog).order_by(
        OperationLog.created_at.desc()
    ).limit(20).all()

    activity_timeline = []
    for log in recent_logs:
        activity_timeline.append({
            "action": log.action,
            "target": log.target_type,
            "detail": str(log.detail)[:100] if log.detail else "",
            "time": log.created_at.isoformat() if log.created_at else "",
        })

    return {
        "summary": {
            "total_products": total,
            "draft": draft_count,
            "optimized": optimized_count,
            "listed": listed_count,
            "archived": archived_count,
        },
        "profit_summary": {
            "total_cost_cny": round(total_cost_cny, 0),
            "total_revenue_rub": round(total_revenue_rub, 0),
            "total_profit_rub": round(total_profit_rub, 0),
            "total_profit_cny": round(total_profit_rub / (settings.get("cny_to_rub_rate", 11.0)), 0),
            "avg_margin_pct": round(total_profit_rub / total_revenue_rub * 100, 1) if total_revenue_rub > 0 else 0,
            "est_monthly_profit_rub": round(total_profit_rub, 0),
        },
        "category_ranking": category_ranking,
        "top_margin_products": top_margin_products,
        "funnel": funnel,
        "activity_timeline": activity_timeline,
    }


def get_profit_analysis(db: Session, settings: dict, group_by: str = "product") -> dict:
    """利润分析 v2 — 按用户表格公式（成本价=进货+每件运费+重量运费）"""
    products = db.query(Product).all()
    items = []

    for p in products:
        pf = calc_profit(
            price_cny=p.price_cny or 0,
            weight_kg=p.weight_kg or 0.1,
            settings=settings,
        )

        items.append({
            "id": p.id,
            "title_cn": p.title_cn or "未命名",
            "title_ru": p.title_ru or "",
            "category": p.category or "未分类",
            "status": p.status,
            # 原始输入
            "cost_cny": round(p.price_cny or 0, 2),
            "weight_g": pf["weight_g"],
            # v2 公式中间值
            "per_item_freight": pf["per_item_freight_cny"],
            "weight_freight": pf["weight_freight_cny"],
            "cost_price_cny": pf["cost_price_cny"],          # ⑤ 成本价
            # 费用明细
            "commission_rub": round(pf["commission_cny"] * (settings.get("cny_to_rub_rate", 11.0)), 0),
            "return_loss_rub": round(pf["return_loss_cny"] * (settings.get("cny_to_rub_rate", 11.0)), 0),
            "coupon_rub": round(pf["coupon_cny"] * (settings.get("cny_to_rub_rate", 11.0)), 0),
            "ad_rub": round(pf["ad_cny"] * (settings.get("cny_to_rub_rate", 11.0)), 0),
            # 最终
            "selling_price_rub": pf["selling_price_rub"],      # P(卢布)
            "gross_profit_rub": pf["profit_rub"],              # 利润(卢布)
            "margin_pct": pf["actual_margin_pct"],
            "roi_pct": round(pf["profit_cny"] / pf["cost_price_cny"] * 100, 1) if pf["cost_price_cny"] > 0 else 0,
        })

    # 排序：利润降序
    items.sort(key=lambda x: x["gross_profit_rub"], reverse=True)

    # 按品类聚合
    by_category = defaultdict(lambda: {"count": 0, "total_cost": 0, "total_revenue": 0, "total_profit": 0})
    for item in items:
        cat = item["category"]
        by_category[cat]["count"] += 1
        by_category[cat]["total_cost"] += item["cost_price_cny"]
        by_category[cat]["total_revenue"] += item["selling_price_rub"]
        by_category[cat]["total_profit"] += item["gross_profit_rub"]

    category_summary = []
    for cat, data in sorted(by_category.items(), key=lambda x: x[1]["total_profit"], reverse=True):
        data["category"] = cat
        data["avg_margin"] = round(data["total_profit"] / data["total_revenue"] * 100, 1) if data["total_revenue"] > 0 else 0
        data["total_cost"] = round(data["total_cost"], 0)
        data["total_revenue"] = round(data["total_revenue"], 0)
        data["total_profit"] = round(data["total_profit"], 0)
        category_summary.append(data)

    # 汇总
    total_cost = sum(i["cost_price_cny"] for i in items)
    total_revenue = sum(i["selling_price_rub"] for i in items)
    total_profit = sum(i["gross_profit_rub"] for i in items)

    return {
        "items": items[:100],  # Top 100
        "category_summary": category_summary,
        "overall": {
            "total_products": len(items),
            "total_cost_rub": round(total_cost, 0),
            "total_revenue_rub": round(total_revenue, 0),
            "total_profit_rub": round(total_profit, 0),
            "avg_margin_pct": round(total_profit / total_revenue * 100, 1) if total_revenue > 0 else 0,
            "profitable_count": sum(1 for i in items if i["gross_profit_rub"] > 0),
            "loss_count": sum(1 for i in items if i["gross_profit_rub"] <= 0),
        },
    }


def get_monthly_trend(db: Session, settings: dict, months: int = 6) -> list:
    """获取月度趋势数据（基于商品创建时间分布）"""
    exchange_rate = settings.get("exchange_rate", 12.0)
    now = datetime.utcnow()
    
    trend = []
    for i in range(months - 1, -1, -1):
        target_month = now.month - i
        target_year = now.year
        if target_month <= 0:
            target_month += 12
            target_year -= 1
        
        month_products = db.query(Product).filter(
            extract('year', Product.created_at) == target_year,
            extract('month', Product.created_at) == target_month,
        ).all()
        
        cost_total = sum((p.price_cny or 0) * exchange_rate for p in month_products)
        revenue_total = sum(p.price_rub or 0 for p in month_products)
        
        trend.append({
            "month": f"{target_year}-{target_month:02d}",
            "products_added": len(month_products),
            "est_cost_rub": round(cost_total, 0),
            "est_revenue_rub": round(revenue_total, 0),
            "est_profit_rub": round(revenue_total - cost_total, 0),
        })
    
    return trend
