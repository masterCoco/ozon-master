"""商品健康诊断引擎 — 自动扫描商品库，发现问题并给出建议"""
from sqlalchemy.orm import Session
from app.models import Product


def diagnose_all_products(db: Session, settings: dict) -> dict:
    """全库商品健康诊断"""
    products = db.query(Product).all()
    exchange_rate = settings.get("exchange_rate", 12.0)
    default_margin = settings.get("default_margin", 30.0)
    
    red_alerts = []    # 严重问题
    yellow_alerts = [] # 需要关注
    green_items = []   # 健康商品
    healthy_count = 0
    warning_count = 0
    critical_count = 0
    
    for p in products:
        issues = []
        severity = "green"
        
        # 检查1: 缺少俄语标题
        if not p.title_ru or len(p.title_ru or "") < 10:
            issues.append({
                "type": "missing_translation",
                "message": "缺少俄语标题，买家无法理解商品",
                "severity": "red",
                "action": "前往AI优化页面生成俄语标题和描述",
                "action_url": "/ai",
            })
        
        # 检查2: 价格异常
        if p.price_rub and p.price_rub < 100:
            issues.append({
                "type": "price_too_low",
                "message": f"售价过低({p.price_rub}₽)，可能亏本",
                "severity": "red",
                "action": "检查定价策略，确保覆盖物流和佣金成本",
                "action_url": "/profit",
            })
        
        if p.price_rub and p.price_rub > 10000:
            issues.append({
                "type": "price_too_high",
                "message": f"售价过高({p.price_rub}₽)，影响转化率",
                "severity": "yellow",
                "action": "对比Ozon竞品价格，考虑调整定价",
                "action_url": "/profit",
            })
        
        # 检查3: 利润率过低
        cost_rub = (p.price_cny or 0) * exchange_rate
        if p.price_rub and p.price_rub > 0:
            actual_margin = (p.price_rub - cost_rub) / p.price_rub * 100
            if actual_margin < 10:
                issues.append({
                    "type": "low_margin",
                    "message": f"实际利润率仅{actual_margin:.0f}%，扣除物流佣金后可能亏损",
                    "severity": "red",
                    "action": "检查物流成本，提高售价或寻找更低价货源",
                    "action_url": "/profit",
                })
            elif actual_margin < 20:
                issues.append({
                    "type": "moderate_margin",
                    "message": f"利润率{actual_margin:.0f}%偏低，抗风险能力弱",
                    "severity": "yellow",
                    "action": "考虑优化物流方案或小幅提价",
                    "action_url": "/profit",
                })
        
        # 检查4: 长期未更新
        from datetime import datetime, timedelta
        if p.updated_at:
            days_since_update = (datetime.utcnow() - p.updated_at).days
            if days_since_update > 30:
                issues.append({
                    "type": "stale_listing",
                    "message": f"已{days_since_update}天未更新，信息可能已过时",
                    "severity": "yellow",
                    "action": "检查1688货源是否上下架、价格是否变动",
                    "action_url": "/sourcing",
                })
        
        # 检查5: 缺少图片
        if not p.images or len(p.images) == 0:
            issues.append({
                "type": "missing_images",
                "message": "没有商品图片，无法上架",
                "severity": "red",
                "action": "从1688采集商品图片或手动上传",
                "action_url": "/sourcing",
            })
        
        # 检查6: 状态卡住 — draft很久没优化
        if p.status == "draft" and p.created_at:
            days_pending = (datetime.utcnow() - p.created_at).days
            if days_pending > 14:
                issues.append({
                    "type": "stuck_draft",
                    "message": f"已入库{days_pending}天仍未优化，请及时处理",
                    "severity": "yellow",
                    "action": "前往AI优化页面批量处理",
                    "action_url": "/ai",
                })
        
        # 检查7: optimized很久没上架
        if p.status == "optimized" and p.updated_at:
            days_optimized = (datetime.utcnow() - p.updated_at).days
            if days_optimized > 7:
                issues.append({
                    "type": "not_listed",
                    "message": f"已优化{days_optimized}天未上架，错失销售机会",
                    "severity": "yellow",
                    "action": "前往Ozon上架页面发布商品",
                    "action_url": "/listing",
                })
        
        # 汇总严重级别
        has_red = any(i["severity"] == "red" for i in issues)
        has_yellow = any(i["severity"] == "yellow" for i in issues)
        
        if has_red:
            severity = "red"
            critical_count += 1
        elif has_yellow:
            severity = "yellow"
            warning_count += 1
        else:
            severity = "green"
            healthy_count += 1
        
        item = {
            "id": p.id,
            "title_cn": p.title_cn or "未命名商品",
            "title_ru": p.title_ru or "",
            "category": p.category or "未分类",
            "status": p.status,
            "price_cny": p.price_cny or 0,
            "price_rub": p.price_rub or 0,
            "profit_margin": p.profit_margin or 0,
            "images_count": len(p.images) if p.images else 0,
            "created_at": p.created_at.isoformat() if p.created_at else "",
            "updated_at": p.updated_at.isoformat() if p.updated_at else "",
            "severity": severity,
            "issues": issues,
            "issues_count": len(issues),
        }
        
        if has_red:
            red_alerts.append(item)
        elif has_yellow:
            yellow_alerts.append(item)
        else:
            green_items.append(item)
    
    # 排序：问题多的排前面
    red_alerts.sort(key=lambda x: x["issues_count"], reverse=True)
    yellow_alerts.sort(key=lambda x: x["issues_count"], reverse=True)
    
    return {
        "summary": {
            "total": len(products),
            "healthy": healthy_count,
            "warning": warning_count,
            "critical": critical_count,
            "health_score": round(healthy_count / len(products) * 100, 1) if products else 100,
        },
        "red_alerts": red_alerts,
        "yellow_alerts": yellow_alerts,
        "green_items": green_items[:20],  # 健康商品只显示前20
        "issue_stats": _count_issue_types(red_alerts + yellow_alerts),
    }


def _count_issue_types(items: list) -> dict:
    """统计问题类型分布"""
    from collections import Counter
    type_map = {
        "missing_translation": "缺俄语翻译",
        "price_too_low": "售价过低",
        "price_too_high": "售价过高",
        "low_margin": "利润率低",
        "moderate_margin": "利润率偏低",
        "stale_listing": "长期未更新",
        "missing_images": "缺少图片",
        "stuck_draft": "待优化积压",
        "not_listed": "已优化未上架",
    }
    counter = Counter()
    for item in items:
        for issue in item.get("issues", []):
            cn_name = type_map.get(issue["type"], issue["type"])
            counter[cn_name] += 1
    return dict(counter.most_common(10))
