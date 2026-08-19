"""轻小件自动选品引擎 v2 - 真实采集 + 智能推理 + 利润评分

V9.14 修复：calculate_profit 统一走 profit_engine_v2
"""
import math
import random
import hashlib
import asyncio
from typing import List, Optional, Dict
from app.services.scraper_1688 import search_categories_for_scout
from app.services.profit_engine_v2 import calc_profit

# ============================================================
# 一、轻小件金牌品类库（不变）
# ============================================================
LIGHTWEIGHT_CATEGORIES = [
    {
        "id": "phone_case", "name": "手机壳/手机套", "name_ru": "Чехлы для телефонов",
        "keywords": ["手机壳", "iPhone手机壳", "硅胶手机壳", "透明手机壳"],
        "weight_kg": 0.05, "ozon_category": "Чехлы для телефонов", "ozon_category_id": 17027629,
        "commission_rate": 0.10, "avg_price_cny_range": (2, 15), "avg_price_rub_range": (300, 1200),
        "demand_score": 95, "competition": "高", "tips": "iPhone系列最好卖，硅胶/透明款稳定出单"
    },
    {
        "id": "data_cable", "name": "数据线/充电线", "name_ru": "Кабели и зарядные устройства",
        "keywords": ["数据线", "Type-C数据线", "快充线", "三合一数据线"],
        "weight_kg": 0.04, "ozon_category": "Кабели и зарядные устройства", "ozon_category_id": 17029061,
        "commission_rate": 0.10, "avg_price_cny_range": (2, 15), "avg_price_rub_range": (250, 800),
        "demand_score": 90, "competition": "高", "tips": "快充/三合一是蓝海细分"
    },
    {
        "id": "earphone", "name": "耳机/耳机配件", "name_ru": "Наушники и аксессуары",
        "keywords": ["蓝牙耳机", "TWS耳机", "无线耳机", "耳机壳"],
        "weight_kg": 0.08, "ozon_category": "Наушники и аксессуары", "ozon_category_id": 17030200,
        "commission_rate": 0.12, "avg_price_cny_range": (8, 50), "avg_price_rub_range": (600, 3000),
        "demand_score": 88, "competition": "中高", "tips": "TWS耳机持续增长，配件（壳/套）竞争小"
    },
    {
        "id": "phone_holder", "name": "手机支架/车载支架", "name_ru": "Держатели и подставки",
        "keywords": ["手机支架", "车载手机架", "桌面支架", "磁吸支架"],
        "weight_kg": 0.10, "ozon_category": "Держатели и подставки", "ozon_category_id": 17030900,
        "commission_rate": 0.10, "avg_price_cny_range": (3, 25), "avg_price_rub_range": (350, 1500),
        "demand_score": 82, "competition": "中", "tips": "磁吸/多角度款利润好"
    },
    {
        "id": "silicone_kitchen", "name": "硅胶厨房用品", "name_ru": "Кухонные аксессуары",
        "keywords": ["硅胶铲", "硅胶刷", "硅胶模具", "厨房小工具"],
        "weight_kg": 0.08, "ozon_category": "Кухонные принадлежности", "ozon_category_id": 17033000,
        "commission_rate": 0.08, "avg_price_cny_range": (3, 18), "avg_price_rub_range": (300, 1200),
        "demand_score": 85, "competition": "中", "tips": "硅胶材质轻便，俄罗斯家庭需求大"
    },
    {
        "id": "storage_box", "name": "收纳盒/整理盒", "name_ru": "Органайзеры и контейнеры",
        "keywords": ["收纳盒", "桌面收纳", "化妆品收纳", "数据线收纳"],
        "weight_kg": 0.12, "ozon_category": "Органайзеры и контейнеры", "ozon_category_id": 17034500,
        "commission_rate": 0.10, "avg_price_cny_range": (3, 25), "avg_price_rub_range": (350, 1800),
        "demand_score": 80, "competition": "中", "tips": "桌面/化妆品收纳为旺季品"
    },
    {
        "id": "bathroom_acc", "name": "浴室小配件", "name_ru": "Аксессуары для ванной",
        "keywords": ["浴室置物架", "肥皂盒", "牙刷架", "毛巾架"],
        "weight_kg": 0.10, "ozon_category": "Аксессуары для ванной", "ozon_category_id": 17036000,
        "commission_rate": 0.10, "avg_price_cny_range": (3, 20), "avg_price_rub_range": (300, 1500),
        "demand_score": 78, "competition": "中低", "tips": "免打孔粘钩类复购率高"
    },
    {
        "id": "socks", "name": "袜子", "name_ru": "Носки",
        "keywords": ["袜子", "棉袜", "运动袜", "保暖袜"],
        "weight_kg": 0.05, "ozon_category": "Носки", "ozon_category_id": 17038000,
        "commission_rate": 0.10, "avg_price_cny_range": (1, 10), "avg_price_rub_range": (150, 600),
        "demand_score": 92, "competition": "高", "tips": "俄罗斯冬季厚袜需求巨大"
    },
    {
        "id": "gloves", "name": "手套", "name_ru": "Перчатки",
        "keywords": ["手套", "保暖手套", "触屏手套", "骑行手套"],
        "weight_kg": 0.06, "ozon_category": "Перчатки", "ozon_category_id": 17039500,
        "commission_rate": 0.10, "avg_price_cny_range": (2, 28), "avg_price_rub_range": (300, 1500),
        "demand_score": 88, "competition": "中", "tips": "触屏保暖手套是俄罗斯刚需"
    },
    {
        "id": "hair_acc", "name": "发饰/头饰", "name_ru": "Аксессуары для волос",
        "keywords": ["发圈", "发夹", "头绳", "发箍", "发饰"],
        "weight_kg": 0.02, "ozon_category": "Аксессуары для волос", "ozon_category_id": 17041000,
        "commission_rate": 0.10, "avg_price_cny_range": (1, 5), "avg_price_rub_range": (100, 500),
        "demand_score": 83, "competition": "中低", "tips": "体积最小运费超低，利润率高"
    },
    {
        "id": "sunglasses", "name": "太阳镜/眼镜配件", "name_ru": "Солнцезащитные очки",
        "keywords": ["太阳镜", "墨镜", "偏光镜", "眼镜盒"],
        "weight_kg": 0.05, "ozon_category": "Очки и аксессуары", "ozon_category_id": 17042500,
        "commission_rate": 0.12, "avg_price_cny_range": (5, 30), "avg_price_rub_range": (400, 2000),
        "demand_score": 80, "competition": "中", "tips": "偏光镜片款卖高价"
    },
    {
        "id": "stationery", "name": "文具/贴纸", "name_ru": "Канцелярские товары",
        "keywords": ["贴纸", "笔记本", "手账", "马克笔", "文具"],
        "weight_kg": 0.05, "ozon_category": "Канцелярские товары", "ozon_category_id": 17044000,
        "commission_rate": 0.08, "avg_price_cny_range": (1, 15), "avg_price_rub_range": (200, 1000),
        "demand_score": 75, "competition": "低", "tips": "贴纸/手账类复购率高，竞争小"
    },
    {
        "id": "small_toys", "name": "小玩具/解压玩具", "name_ru": "Маленькие игрушки",
        "keywords": ["解压玩具", "指尖陀螺", "小玩具", "捏捏乐"],
        "weight_kg": 0.04, "ozon_category": "Игрушки", "ozon_category_id": 17045500,
        "commission_rate": 0.10, "avg_price_cny_range": (1, 12), "avg_price_rub_range": (200, 800),
        "demand_score": 78, "competition": "低", "tips": "解压/减压类2024年起量明显"
    },
    {
        "id": "jewelry", "name": "首饰/小饰品", "name_ru": "Бижутерия",
        "keywords": ["耳环", "项链", "手链", "戒指", "胸针"],
        "weight_kg": 0.02, "ozon_category": "Бижутерия", "ozon_category_id": 17047000,
        "commission_rate": 0.12, "avg_price_cny_range": (1, 12), "avg_price_rub_range": (200, 1200),
        "demand_score": 85, "competition": "中高", "tips": "套装组合客单价高"
    },
    {
        "id": "car_acc", "name": "汽车小配件", "name_ru": "Автоаксессуары",
        "keywords": ["车载充电器", "车载香薰", "钥匙扣", "停车牌"],
        "weight_kg": 0.06, "ozon_category": "Автоаксессуары", "ozon_category_id": 17049000,
        "commission_rate": 0.10, "avg_price_cny_range": (2, 15), "avg_price_rub_range": (300, 1500),
        "demand_score": 80, "competition": "中", "tips": "俄罗斯车主人均消费力强"
    },
]

# ============================================================
# 二、利润计算器（V9.14 统一走 profit_engine_v2）
# ============================================================
def calculate_profit(
    price_cny: float, weight_kg: float, commission_rate: float,
    target_margin: float = 0.50, exchange_rate: float = 12.0,
    per_item_fee_cny: float = 15.0,     # 兼容旧签名，不再使用
    logistics_base_cny: float = 3.12,   # 兼容旧签名，不再使用
    logistics_per_kg_cny: float = 0.026,# 兼容旧签名，不再使用
    coupon_pct: float = 0.0,
    return_loss_pct: float = 0.04,
) -> dict:
    """V9.14：统一委托 profit_engine_v2.calc_profit 计算（保持返回格式兼容）"""
    v2_cfg = {
        "per_item_commission_base": 15.0, "commission_exchange_rate": 0.0935,
        "base_freight": 3.37, "weight_freight_rate": 0.028,
        "commission_pct": commission_rate * 100 if commission_rate < 1 else commission_rate,
        "return_loss_pct": return_loss_pct * 100 if return_loss_pct < 1 else return_loss_pct,
        "coupon_pct": coupon_pct * 100 if coupon_pct < 1 else coupon_pct,
        "ad_budget_pct": 5.0,
        "target_margin_pct": target_margin * 100 if target_margin < 1 else target_margin,
        "rub_conversion_divisor": 0.09,
    }
    pf = calc_profit(price_cny, weight_kg, v2_cfg)
    # 返回兼容旧调用方的格式
    return {
        "cost_rub": pf["selling_price_rub"] * (1 - pf["actual_margin_pct"]/100),
        "logistics_rub": round((pf["base_freight_cny"] + pf["weight_freight_cny"]) / 0.09, 1),
        "per_item_fee_rub": round(pf["per_item_commission_cny"] / 0.09, 2),
        "selling_price_rub": pf["selling_price_rub"],
        "commission_rub": pf["commission_cny"] / 0.09,
        "gross_profit_rub": pf["profit_rub"],
        "profit_margin_pct": pf["actual_margin_pct"],
        "roi_pct": round(pf["profit_rub"] / max(pf["cost_price_cny"], 0.01) * 100, 1),
    }
    actual_margin = round(gross_profit_rub / selling_price_rub * 100, 1) if selling_price_rub > 0 else 0
    roi = round(gross_profit_rub / total_cost_rub * 100, 1) if total_cost_rub > 0 else 0
    return {
        "cost_rub": round(cost_rub, 1),
        "logistics_rub": round(logistics_rub, 1),
        "per_item_fee_rub": round(per_item_fee_rub, 1),
        "selling_price_rub": selling_price_rub,
        "commission_rub": commission_rub,
        "return_loss_rub": return_loss_rub,
        "coupon_rub": coupon_rub,
        "gross_profit_rub": gross_profit_rub,
        "profit_margin_pct": actual_margin,
        "roi_pct": roi,
    }

# ============================================================
# 三、智能评分系统（不变）
# ============================================================
def score_product(product: dict, category: dict, profit_data: dict, settings: Optional[dict] = None) -> dict:
    scores = {}
    reasons = []
    
    margin = profit_data["profit_margin_pct"]
    if margin >= 35:
        scores["profit"] = 40; reasons.append(f"超高利润 {margin}%")
    elif margin >= 25:
        scores["profit"] = 35; reasons.append(f"高利润 {margin}%")
    elif margin >= 15:
        scores["profit"] = 28; reasons.append(f"中等利润 {margin}%")
    elif margin >= 5:
        scores["profit"] = 18; reasons.append(f"低利润 {margin}%")
    else:
        scores["profit"] = 5; reasons.append(f"利润过低 {margin}%，谨慎！")
    
    roi = profit_data["roi_pct"]
    if roi > 200:
        scores["profit"] = min(40, scores["profit"] + 5); reasons.append(f"ROI {roi}% 回报率高")
    
    weight = category.get("weight_kg", 0.1)
    if weight <= 0.03:
        scores["weight"] = 20; reasons.append("超轻件(≤30g)运费极低")
    elif weight <= 0.06:
        scores["weight"] = 18; reasons.append("轻件(≤60g)运费低")
    elif weight <= 0.10:
        scores["weight"] = 15; reasons.append("小件(≤100g)运费合理")
    elif weight <= 0.20:
        scores["weight"] = 10; reasons.append("中等重量(≤200g)")
    else:
        scores["weight"] = 5; reasons.append("偏重，物流成本高")
    
    selling_price = profit_data["selling_price_rub"]
    avg_range = category.get("avg_price_rub_range", (200, 2000))
    low, high = avg_range
    if low <= selling_price <= high:
        scores["price"] = 15; reasons.append(f"售价 {selling_price:.0f}₽ 在最佳区间")
    elif selling_price < low * 0.5:
        scores["price"] = 8; reasons.append(f"售价偏低 {selling_price:.0f}₽，可调高")
    elif selling_price > high * 1.5:
        scores["price"] = 5; reasons.append(f"售价偏高 {selling_price:.0f}₽，竞争劣势")
    else:
        ratio = min(1.0, high / selling_price) if selling_price > high else min(1.0, selling_price / low)
        scores["price"] = max(5, int(15 * ratio))
    
    demand = category.get("demand_score", 70)
    if demand >= 90:
        scores["demand"] = 15; reasons.append("品类超热门🔥")
    elif demand >= 80:
        scores["demand"] = 12; reasons.append("品类热门")
    elif demand >= 70:
        scores["demand"] = 9; reasons.append("品类中等热度")
    else:
        scores["demand"] = 5
    
    comp = category.get("competition", "中")
    if comp == "低":
        scores["demand"] = min(15, scores["demand"] + 3); reasons.append("竞争小，蓝海机会")
    elif comp == "高":
        scores["demand"] = max(0, scores["demand"] - 3)
    
    sales = product.get("sales", 0)
    rating = product.get("rating", 0)
    score_supplier = 0
    if sales >= 3000: score_supplier += 5
    elif sales >= 1000: score_supplier += 4
    elif sales >= 500: score_supplier += 3
    elif sales >= 100: score_supplier += 2
    else: score_supplier += 1
    if rating >= 4.8: score_supplier += 5
    elif rating >= 4.5: score_supplier += 4
    elif rating >= 4.0: score_supplier += 3
    else: score_supplier += 1
    scores["supplier"] = score_supplier
    
    if score_supplier >= 8: reasons.append(f"供应商可靠(销量{sales} 评分{rating})")
    elif score_supplier >= 5: reasons.append(f"供应商中等(销量{sales})")
    else: reasons.append("供应商数据较少，建议核实")
    
    total = sum(scores.values())
    if total >= 85: grade, grade_text, grade_color = "A+", "强烈推荐", "#4caf50"
    elif total >= 75: grade, grade_text, grade_color = "A", "推荐", "#8bc34a"
    elif total >= 65: grade, grade_text, grade_color = "B", "可考虑", "#ffc107"
    elif total >= 50: grade, grade_text, grade_color = "C", "一般", "#ff9800"
    else: grade, grade_text, grade_color = "D", "不建议", "#f44336"
    
    # 数据可信度
    source = product.get("source", "智能推理")
    confidence = 0.85 if "百度" in source or "真实" in source else 0.75
    
    return {
        "total_score": total, "grade": grade, "grade_text": grade_text,
        "grade_color": grade_color, "score_detail": scores, "reasons": reasons,
        "data_confidence": confidence, "data_source": source,
    }

# ============================================================
# 四、自动扫描引擎 v2（支持真实采集 + 进度回调）
# ============================================================

# 全局任务状态（简单内存存储）
_scout_tasks: Dict[str, dict] = {}


def get_task_status(task_id: str) -> Optional[dict]:
    """获取后台任务状态"""
    return _scout_tasks.get(task_id)


async def auto_scan_categories(
    categories: Optional[List[str]] = None,
    items_per_category: int = 3,
    target_margin: float = 0.30,
    exchange_rate: float = 12.0,
    min_score: int = 50,
    use_real: bool = False,
    task_id: str = "",
) -> dict:
    """自动扫描品类，返回评分排序结果"""
    
    categories_to_scan = LIGHTWEIGHT_CATEGORIES
    if categories:
        categories_to_scan = [c for c in LIGHTWEIGHT_CATEGORIES if c["id"] in categories]
    
    total_cats = len(categories_to_scan)
    results = []
    
    for idx, cat in enumerate(categories_to_scan):
        # 更新进度
        if task_id:
            _scout_tasks[task_id] = {
                "status": "scanning",
                "progress": round(idx / total_cats * 100, 1),
                "current_category": cat["name"],
                "scanned_count": len(results),
                "categories_total": total_cats,
                "categories_done": idx,
            }
        
        keyword = cat["keywords"][0]
        
        # 调用采集引擎
        items = await search_categories_for_scout(
            keyword=keyword,
            count=items_per_category,
            category_id=cat["id"],
            use_real=use_real,
        )
        
        for item in items:
            profit = calculate_profit(
                price_cny=item["price_cny"],
                weight_kg=cat["weight_kg"],
                commission_rate=cat["commission_rate"],
                target_margin=target_margin,
                exchange_rate=exchange_rate,
            )
            scoring = score_product(item, cat, profit)
            
            if scoring["total_score"] >= min_score:
                results.append({
                    "title_cn": item["title"],
                    "price_cny": item["price_cny"],
                    "image": item["image"],
                    "url": item["url"],
                    "supplier": item["supplier"],
                    "moq": item.get("moq", ""),
                    "sales": item.get("sales", 0),
                    "rating": item.get("rating", 0),
                    "category_id": cat["id"],
                    "category_name": cat["name"],
                    "category_name_ru": cat["name_ru"],
                    "ozon_category": cat["ozon_category"],
                    "ozon_category_id": cat["ozon_category_id"],
                    "weight_kg": cat["weight_kg"],
                    "commission_rate": cat["commission_rate"],
                    "competition": cat["competition"],
                    "tips": cat["tips"],
                    "demand_score": cat["demand_score"],
                    **profit, **scoring,
                })
    
    # 最终进度
    if task_id:
        _scout_tasks[task_id] = {
            "status": "done",
            "progress": 100,
            "scanned_count": len(results),
            "categories_total": total_cats,
            "categories_done": total_cats,
        }
    
    # 按总分降序排列
    results.sort(key=lambda x: x["total_score"], reverse=True)
    
    grade_counts = {}
    for r in results:
        g = r["grade"]
        grade_counts[g] = grade_counts.get(g, 0) + 1
    
    return {
        "total_scanned": len(results),
        "categories_count": total_cats,
        "grade_summary": grade_counts,
        "avg_score": round(sum(r["total_score"] for r in results) / len(results), 1) if results else 0,
        "data_source": "百度搜索+智能推理" if use_real else "品类智能推理",
        "items": results,
    }


async def start_background_scan(
    categories: Optional[List[str]],
    items_per_category: int,
    target_margin: float,
    exchange_rate: float,
    min_score: int,
    use_real: bool,
    task_id: str,
) -> None:
    """后台启动扫描任务"""
    _scout_tasks[task_id] = {
        "status": "starting",
        "progress": 0,
        "current_category": "",
        "scanned_count": 0,
    }
    
    result = await auto_scan_categories(
        categories=categories,
        items_per_category=items_per_category,
        target_margin=target_margin,
        exchange_rate=exchange_rate,
        min_score=min_score,
        use_real=use_real,
        task_id=task_id,
    )
    
    _scout_tasks[task_id] = {
        "status": "done",
        "progress": 100,
        "scanned_count": result["total_scanned"],
        "categories_total": result["categories_count"],
        "categories_done": result["categories_count"],
        "result": result,
    }


def get_categories_summary() -> List[dict]:
    return [
        {
            "id": c["id"], "name": c["name"], "name_ru": c["name_ru"],
            "weight_kg": c["weight_kg"], "commission_rate": c["commission_rate"],
            "demand_score": c["demand_score"], "competition": c["competition"],
            "tips": c["tips"], "keyword_count": len(c["keywords"]),
        }
        for c in LIGHTWEIGHT_CATEGORIES
    ]
