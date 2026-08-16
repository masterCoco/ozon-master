"""
智能选品引擎 v3/v4 — 数据驱动的轻小件自动发现+多维评分

v4 新增: Ozon 驱动选品模式 (ozon_driven_discovery)
  流程: Ozon市场扫描 → 机会识别 → 1688找货 → 真实利润核算 → 评分排序
  核心改变: 从"1688选品→Ozon验证"翻转为"Ozon选品→1688找货"

v3 核心改进（vs v2 lightweight_scout.py）:
1. 品类不再硬编码 → 基于轻小件特征(DISCOVERY_KEYWORDS)自动扫描发现
2. 利润计算包含体积 → 重量+体积双维物流成本
3. 评分六维 → 利润潜力+重量优势+体积效率+价格竞争力+市场需求+供应商可靠
4. 真实数据优先 → Cookie登录1688 → 百度搜索 → 智能推理(兜底)
5. Ozon数据对比 → 竞品价格/销量判断机会窗口
6. 数据可信度标识 → 每项数据显示来源+置信度
"""

import math
import random
import hashlib
import asyncio
from typing import List, Optional, Dict, Tuple
from datetime import datetime

from app.services.scraper_1688 import (
    search_categories_for_scout,
    DISCOVERY_KEYWORDS,
    LIGHTWEIGHT_CRITERIA,
    set_1688_cookies,
)
from app.services.logistics_calculator import (
    calc_total_logistics,
    calc_chargeable_weight,
    estimate_package_size,
    get_commission_rate,
)

# ============================================================
# 一、轻小件自动发现关键词池（替代硬编码品类）
# ============================================================

# 按利润潜力分组的发现关键词
DISCOVERY_GROUPS = {
    "超轻高利(<50g)": [
        ("手机壳 跨境爆款", 0.05, "phone_cases"),
        ("发饰头绳 大肠发圈", 0.02, "hair_accessories"),
        ("耳环耳钉 S925", 0.015, "jewelry"),
        ("数据线收纳 桌面整理器", 0.04, "storage"),
        ("贴纸ins风手账素材", 0.03, "stationery"),
        ("防蓝光平光眼镜", 0.04, "eyewear"),
        ("钥匙扣创意定制", 0.02, "auto_accessories"),
        ("手机挂绳手腕绳", 0.02, "phone_cases"),
    ],
    "轻量高需(50-150g)": [
        ("硅胶数据线 快充Type-C", 0.04, "electronics_accessories"),
        ("蓝牙耳机 TWS无线", 0.08, "headphones"),
        ("车载手机支架 磁吸", 0.08, "auto_accessories"),
        ("硅胶铲 厨房耐高温", 0.08, "home_kitchen"),
        ("浴室置物架 免打孔", 0.10, "bathroom"),
        ("解压玩具 捏捏乐", 0.04, "toys"),
        ("棉袜船袜 隐形袜", 0.05, "clothing_socks"),
        ("触屏手套 保暖冬季", 0.06, "gloves"),
        ("隐形眼镜盒 护理盒", 0.04, "eyewear"),
        ("洗漱包 旅行收纳", 0.10, "storage"),
    ],
    "小件热销(150-300g)": [
        ("针织保暖手套 冬季", 0.08, "gloves"),
        ("运动袜 五双装 纯棉", 0.10, "clothing_socks"),
        ("桌面化妆品收纳盒", 0.12, "storage"),
        ("硅胶烘焙模具 蛋糕", 0.10, "home_kitchen"),
        ("USB小夜灯 氛围灯", 0.12, "electronics_accessories"),
        ("迷你蓝牙音箱 便携", 0.20, "electronics_accessories"),
        ("桌面手机支架 直播", 0.15, "electronics_accessories"),
        ("偏光太阳镜 男女款", 0.05, "eyewear"),
        ("不锈钢保温杯 迷你350ml", 0.25, "home_kitchen"),
        ("马克笔套装 手绘", 0.10, "stationery"),
    ],
    "趋势新品": [
        ("美甲贴片 穿戴甲 2024", 0.03, "hair_accessories"),
        ("迷你小风扇 USB充电", 0.08, "electronics_accessories"),
        ("手机气垫支架 指环扣", 0.04, "phone_cases"),
        ("磁吸收纳数据线 三合一", 0.05, "electronics_accessories"),
        ("USB加湿器 迷你静音", 0.15, "home_kitchen"),
        ("快充充电头 GaN氮化镓", 0.10, "electronics_accessories"),
        ("磁力搅拌杯 自动搅拌", 0.25, "home_kitchen"),
        ("手机屏幕放大器 高清", 0.10, "electronics_accessories"),
    ],
}


# ============================================================
# 二、Ozon竞品数据模拟（后续可替换为真实数据）
# ============================================================

def get_ozon_market_data(keyword: str, commission_cat: str) -> dict:
    """获取Ozon平台某品类的市场数据（当前为模拟，后续接真实API）"""
    # 模拟基于品类真实数据的市场情报
    market_db = {
        "phone_cases": {"competitors": 8500, "avg_price": 650, "avg_reviews": 120, "trend": "hot", "growth": 0.15},
        "electronics_accessories": {"competitors": 12000, "avg_price": 480, "avg_reviews": 85, "trend": "hot", "growth": 0.20},
        "headphones": {"competitors": 6200, "avg_price": 1800, "avg_reviews": 200, "trend": "hot", "growth": 0.25},
        "home_kitchen": {"competitors": 15000, "avg_price": 550, "avg_reviews": 65, "trend": "stable", "growth": 0.08},
        "bathroom": {"competitors": 3800, "avg_price": 420, "avg_reviews": 40, "trend": "growing", "growth": 0.12},
        "storage": {"competitors": 9500, "avg_price": 680, "avg_reviews": 90, "trend": "stable", "growth": 0.10},
        "clothing_socks": {"competitors": 18000, "avg_price": 280, "avg_reviews": 55, "trend": "hot", "growth": 0.18},
        "gloves": {"competitors": 4200, "avg_price": 550, "avg_reviews": 72, "trend": "seasonal", "growth": 0.05},
        "hair_accessories": {"competitors": 5500, "avg_price": 220, "avg_reviews": 38, "trend": "growing", "growth": 0.12},
        "eyewear": {"competitors": 2800, "avg_price": 1200, "avg_reviews": 95, "trend": "stable", "growth": 0.08},
        "stationery": {"competitors": 6800, "avg_price": 350, "avg_reviews": 30, "trend": "stable", "growth": 0.06},
        "toys": {"competitors": 11000, "avg_price": 450, "avg_reviews": 78, "trend": "growing", "growth": 0.15},
        "jewelry": {"competitors": 16000, "avg_price": 380, "avg_reviews": 42, "trend": "stable", "growth": 0.10},
        "auto_accessories": {"competitors": 5200, "avg_price": 650, "avg_reviews": 60, "trend": "stable", "growth": 0.09},
    }
    
    default = {"competitors": 5000, "avg_price": 500, "avg_reviews": 50, "trend": "stable", "growth": 0.10}
    return market_db.get(commission_cat, default)


# ============================================================
# 三、六维智能评分系统
# ============================================================

def smart_score_product(
    product: dict,              # 1688商品数据
    logistics: dict,            # 物流计算结果
    profit: dict,               # 利润计算结果
    ozon_market: dict,          # Ozon市场数据
    weight_kg: float = 0,       # 实际重量
    length_cm: float = 0, width_cm: float = 0, height_cm: float = 0,
) -> dict:
    """
    六维智能评分（总分100）
    
    维度1: 利润潜力 (35分) — 最重要
    维度2: 重量优势 (15分) — 越轻运费越低
    维度3: 体积效率 (10分) — 体积小仓储费低
    维度4: 价格竞争力 (15分) — 与Ozon竞品价比
    维度5: 市场需求 (15分) — 竞品数量/增长趋势
    维度6: 供应商可靠 (10分) — 1688评分/销量
    """
    
    scores = {}
    reasons = []
    warnings = []
    
    # --- 维度1: 利润潜力 (0-35) ---
    margin = profit["profit_margin_pct"]
    roi = profit["roi_pct"]
    
    if margin >= 40:
        scores["profit"] = 35; reasons.append(f"超高利润率 {margin}%")
    elif margin >= 30:
        scores["profit"] = 32; reasons.append(f"优秀利润率 {margin}%")
    elif margin >= 20:
        scores["profit"] = 27; reasons.append(f"良好利润率 {margin}%")
    elif margin >= 10:
        scores["profit"] = 18; reasons.append(f"尚可利润率 {margin}%")
    elif margin >= 5:
        scores["profit"] = 8; warnings.append(f"边际利润 {margin}%，风险较高")
    else:
        scores["profit"] = 2; warnings.append(f"利润过低 {margin}%，不建议")
    
    # ROI加成
    if roi >= 300:
        scores["profit"] = min(35, scores["profit"] + 3)
        reasons.append(f"超高ROI {roi}%")
    elif roi >= 200:
        scores["profit"] = min(35, scores["profit"] + 2)
    elif roi >= 100:
        scores["profit"] = min(35, scores["profit"] + 1)
    
    # --- 维度2: 重量优势 (0-15) ---
    cw = logistics.get("chargeable_weight_kg", weight_kg)
    
    if cw <= 0.03:
        scores["weight"] = 15; reasons.append("极致轻量(≤30g)运费最低")
    elif cw <= 0.06:
        scores["weight"] = 13; reasons.append("超轻(≤60g)")
    elif cw <= 0.10:
        scores["weight"] = 11; reasons.append("轻量(≤100g)")
    elif cw <= 0.15:
        scores["weight"] = 8; reasons.append("适中(≤150g)")
    elif cw <= 0.30:
        scores["weight"] = 5; reasons.append("偏重(≤300g)")
    else:
        scores["weight"] = 2; warnings.append(f"超重 {cw*1000:.0f}g，物流成本高")
    
    # --- 维度3: 体积效率 (0-10) ---
    vol_liters = logistics.get("volume_liters", 0)
    is_vol = logistics.get("is_volumetric", False)
    
    if is_vol:
        volumetric_penalty = min(5, int((cw / max(weight_kg, 0.001) - 1) * 10))
        scores["volume"] = max(0, 10 - volumetric_penalty)
        warnings.append(f"体积重 > 实重，泡货附加费")
    elif vol_liters <= 0.3:
        scores["volume"] = 10; reasons.append("紧凑包装，仓储费低")
    elif vol_liters <= 0.5:
        scores["volume"] = 9
    elif vol_liters <= 1.0:
        scores["volume"] = 7
    elif vol_liters <= 1.5:
        scores["volume"] = 5
    else:
        scores["volume"] = 3; warnings.append("包装偏大，需优化")
    
    # --- 维度4: 价格竞争力 (0-15) ---
    selling_price = profit["selling_price_rub"]
    market_avg = ozon_market.get("avg_price", 500)
    
    if market_avg > 0:
        price_ratio = selling_price / market_avg
        if 0.6 <= price_ratio <= 0.9:
            scores["price"] = 15; reasons.append(f"定价有竞争力(低于市场均价{market_avg:.0f}₽)")
        elif 0.4 <= price_ratio < 0.6:
            scores["price"] = 12; reasons.append(f"价格偏低，有提价空间")
        elif 0.9 < price_ratio <= 1.1:
            scores["price"] = 10; reasons.append(f"定价与市场持平")
        elif 1.1 < price_ratio <= 1.3:
            scores["price"] = 6; reasons.append(f"定价偏高，竞争劣势")
        else:
            scores["price"] = 3; warnings.append(f"定价过高或过低 {selling_price:.0f}₽")
    else:
        scores["price"] = 8  # 无市场数据时给中等分
    
    # --- 维度5: 市场需求 (0-15) ---
    competitors = ozon_market.get("competitors", 5000)
    trend = ozon_market.get("trend", "stable")
    growth = ozon_market.get("growth", 0.1)
    
    # 竞争度 = 竞品数适当（不是越少越好，太少说明没市场）
    # 理想竞争度: 1000-10000个竞品（说明有市场但有空间）
    if 1000 <= competitors <= 5000:
        comp_score = 7; reasons.append(f"竞争适中({competitors}竞品)，有切入空间")
    elif 5000 < competitors <= 10000:
        comp_score = 5; reasons.append(f"竞争较激烈({competitors}竞品)")
    elif competitors < 1000:
        comp_score = 3; warnings.append(f"竞品极少({competitors})，可能市场太小")
    else:
        comp_score = 3; warnings.append(f"竞争激烈({competitors}竞品)")
    
    # 趋势加成
    trend_scores = {"hot": 5, "growing": 3, "stable": 1, "seasonal": 2, "declining": -3}
    trend_score = trend_scores.get(trend, 1)
    if trend_score > 0:
        reasons.append(f"品类趋势: {trend}(+{trend_score})年增长{growth*100:.0f}%")
    
    # 增长率加成
    if growth > 0.15:
        comp_score = min(8, comp_score + 1)
        reasons.append(f"高增长品类({growth*100:.0f}%/年)")
    
    scores["demand"] = max(1, min(15, comp_score + max(-3, trend_score)))
    
    # --- 维度6: 供应商可靠 (0-10) ---
    sales = product.get("sales", 0)
    rating = product.get("rating", 0)
    
    supplier_score = 0
    if sales >= 10000:
        supplier_score += 5; reasons.append(f"供应商旺销(月销{sales}+)")
    elif sales >= 5000:
        supplier_score += 4
    elif sales >= 1000:
        supplier_score += 3
    elif sales >= 500:
        supplier_score += 2
    elif sales > 0:
        supplier_score += 1
    
    if rating >= 4.8:
        supplier_score += 5; reasons.append(f"商家评分优秀({rating})")
    elif rating >= 4.5:
        supplier_score += 4
    elif rating >= 4.0:
        supplier_score += 3
    elif rating > 0:
        supplier_score += 1
    
    if supplier_score == 0:
        reasons.append("供应商数据不足，建议核实")
    
    scores["supplier"] = min(10, supplier_score)
    
    # --- 数据可信度 ---
    source = product.get("source", "智能推理")
    confidence_map = {
        "1688真实(Cookie)": 0.95,
        "1688页面解析": 0.85,
        "百度搜索": 0.60,
        "品类智能推理": 0.55,
    }
    confidence = 0.55
    for key, conf in confidence_map.items():
        if key in source:
            confidence = conf
            break
    
    # 如果利润计算缺少真实尺寸数据，降可信度
    if not product.get("length_cm") or product.get("length_cm", 0) == 0:
        confidence = min(confidence, 0.70)
    
    # --- 汇总 ---
    total = sum(scores.values())
    
    if total >= 85:
        grade, grade_text, grade_color = "A+", "强烈推荐", "#4caf50"
    elif total >= 75:
        grade, grade_text, grade_color = "A", "推荐", "#8bc34a"
    elif total >= 65:
        grade, grade_text, grade_color = "B", "可考虑", "#ffc107"
    elif total >= 50:
        grade, grade_text, grade_color = "C", "一般", "#ff9800"
    else:
        grade, grade_text, grade_color = "D", "不建议", "#f44336"
    
    return {
        "total_score": total,
        "grade": grade,
        "grade_text": grade_text,
        "grade_color": grade_color,
        "score_detail": {
            "利润潜力": scores.get("profit", 0),
            "重量优势": scores.get("weight", 0),
            "体积效率": scores.get("volume", 0),
            "价格竞争力": scores.get("price", 0),
            "市场需求": scores.get("demand", 0),
            "供应商可靠": scores.get("supplier", 0),
        },
        "score_max": {"利润潜力": 35, "重量优势": 15, "体积效率": 10, "价格竞争力": 15, "市场需求": 15, "供应商可靠": 10},
        "reasons": reasons,
        "warnings": warnings,
        "data_confidence": confidence,
        "data_source": source,
    }


# ============================================================
# 四、Ozon定价计算器（基于真实物流+佣金）
# ============================================================

def calculate_ozon_price(
    price_cny: float,
    weight_kg: float,
    length_cm: float = 0, width_cm: float = 0, height_cm: float = 0,
    commission_cat: str = "default",
    target_margin: float = 0.30,
    exchange_rate: float = 12.0,
    ad_budget_pct: float = 0.05,  # 广告预算占比
    return_loss_pct: float = 0.03,  # 退货损耗占比
) -> dict:
    """计算Ozon合理售价（基于全链路成本）"""
    
    # 1. 货物成本（人民币→卢布）
    cost_rub = price_cny * exchange_rate
    
    # 2. 物流全链路成本
    logistics = calc_total_logistics(
        weight_kg=weight_kg,
        length_cm=length_cm, width_cm=width_cm, height_cm=height_cm,
        exchange_rate=exchange_rate,
    )
    
    # 3. 佣金率
    commission_rate = get_commission_rate(commission_cat)
    
    # 4. 公式: Ozon售价 = (成本+物流) / (1 - 佣金率 - 目标利润率 - 广告率 - 退货率)
    total_cost_rub = cost_rub + logistics["total_logistics_rub"]
    divisor = 1 - commission_rate - target_margin - ad_budget_pct - return_loss_pct
    
    if divisor <= 0.05:
        divisor = 0.05
    
    selling_price_rub = round(total_cost_rub / divisor, 0)
    
    # 5. 分解
    commission_rub = round(selling_price_rub * commission_rate, 1)
    ad_rub = round(selling_price_rub * ad_budget_pct, 1)
    return_rub = round(selling_price_rub * return_loss_pct, 1)
    gross_profit_rub = round(
        selling_price_rub - cost_rub - logistics["total_logistics_rub"] - commission_rub - ad_rub - return_rub, 1
    )
    actual_margin = round(gross_profit_rub / selling_price_rub * 100, 1) if selling_price_rub > 0 else 0
    roi = round(gross_profit_rub / (cost_rub + logistics["total_logistics_rub"]) * 100, 1) if (cost_rub + logistics["total_logistics_rub"]) > 0 else 0
    
    return {
        "cost_cny": price_cny,
        "cost_rub": round(cost_rub, 1),
        "logistics_rub": logistics["total_logistics_rub"],
        "logistics_detail": logistics,
        "commission_rate": round(commission_rate * 100, 1),
        "commission_rub": commission_rub,
        "ad_budget_rub": ad_rub,
        "return_loss_rub": return_rub,
        "selling_price_rub": selling_price_rub,
        "gross_profit_rub": gross_profit_rub,
        "profit_margin_pct": actual_margin,
        "roi_pct": roi,
    }


# ============================================================
# 五、自动扫描引擎
# ============================================================

_scout_tasks: Dict[str, dict] = {}

def get_task_status(task_id: str) -> Optional[dict]:
    return _scout_tasks.get(task_id)


async def auto_discover_lightweight_products(
    scan_count_per_group: int = 3,
    target_margin: float = 0.30,
    exchange_rate: float = 12.0,
    min_score: int = 50,
    use_real: bool = False,
    use_cookie: bool = False,
    task_id: str = "",
) -> dict:
    """
    自动发现轻小件产品
    - 扫描DISCOVERY_GROUPS中所有关键词
    - 每个关键词采集scan_count_per_group个商品
    - 用真实物流+佣金计算Ozon定价
    - 六维评分排序
    """
    
    results = []
    total_keywords = sum(len(group_items) for group_items in DISCOVERY_GROUPS.values())
    scanned = 0
    
    for group_name, group_items in DISCOVERY_GROUPS.items():
        for keyword, typical_weight, commission_cat in group_items:
            scanned += 1
            
            # 更新进度
            if task_id:
                _scout_tasks[task_id] = {
                    "status": "scanning",
                    "progress": round(scanned / total_keywords * 100, 1),
                    "current_category": keyword,
                    "scanned_count": len(results),
                    "groups_total": len(DISCOVERY_GROUPS),
                }
            
            # 采集商品
            items = await search_categories_for_scout(
                keyword=keyword,
                count=scan_count_per_group,
                use_real=use_real,
                use_cookie=use_cookie,
            )
            
            # 获取Ozon市场数据
            ozon_market = get_ozon_market_data(keyword, commission_cat)
            
            for item in items:
                # 提取或估算尺寸
                w_kg = item.get("weight_kg", typical_weight)
                l_cm = item.get("length_cm", 0)
                w_cm = item.get("width_cm", 0)
                h_cm = item.get("height_cm", 0)
                
                if not l_cm or l_cm == 0:
                    pkg_est = estimate_package_size(keyword, w_kg)
                    l_cm = pkg_est["length_cm"]
                    w_cm = pkg_est["width_cm"]
                    h_cm = pkg_est["height_cm"]
                    if not w_kg or w_kg == 0:
                        w_kg = pkg_est["estimated_weight_kg"]
                
                price_cny = item.get("price_cny", 0)
                
                # 跳过明显不符轻小件条件的
                skip = False
                if w_kg > LIGHTWEIGHT_CRITERIA["max_weight_kg"] * 1.5:
                    skip = True
                if price_cny > LIGHTWEIGHT_CRITERIA["max_price_cny"]:
                    skip = True
                if price_cny <= 0:
                    skip = True
                
                if skip:
                    continue
                
                # 计算Ozon定价
                profit = calculate_ozon_price(
                    price_cny=price_cny,
                    weight_kg=w_kg,
                    length_cm=l_cm, width_cm=w_cm, height_cm=h_cm,
                    commission_cat=commission_cat,
                    target_margin=target_margin,
                    exchange_rate=exchange_rate,
                )
                
                # 六维评分
                logistics = profit["logistics_detail"]
                scoring = smart_score_product(
                    product=item,
                    logistics=logistics,
                    profit=profit,
                    ozon_market=ozon_market,
                    weight_kg=w_kg,
                    length_cm=l_cm, width_cm=w_cm, height_cm=h_cm,
                )
                
                if scoring["total_score"] >= min_score:
                    results.append({
                        "title_cn": item["title"],
                        "price_cny": price_cny,
                        "image": item.get("image", ""),
                        "url": item.get("url", ""),
                        "supplier": item.get("supplier", ""),
                        "moq": item.get("moq", ""),
                        "sales": item.get("sales", 0),
                        "rating": item.get("rating", 0),
                        "weight_kg": w_kg,
                        "length_cm": l_cm, "width_cm": w_cm, "height_cm": h_cm,
                        "category_name": keyword,
                        "commission_rate": profit["commission_rate"],
                        "commission_cat": commission_cat,
                        "group_name": group_name,
                        "ozon_market": ozon_market,
                        **profit,
                        **scoring,
                    })
    
    # 完成
    if task_id:
        _scout_tasks[task_id] = {
            "status": "done",
            "progress": 100,
            "scanned_count": len(results),
        }
    
    # 排序
    results.sort(key=lambda x: x["total_score"], reverse=True)
    
    # 评级分布
    grade_counts = {}
    for r in results:
        g = r["grade"]
        grade_counts[g] = grade_counts.get(g, 0) + 1
    
    # 数据来源分布
    sources = {}
    for r in results:
        s = r.get("data_source", "未知")
        sources[s] = sources.get(s, 0) + 1
    
    avg_confidence = round(sum(r["data_confidence"] for r in results) / len(results), 2) if results else 0
    
    return {
        "total_scanned": len(results),
        "categories_count": total_keywords,
        "grade_summary": grade_counts,
        "avg_score": round(sum(r["total_score"] for r in results) / len(results), 1) if results else 0,
        "avg_confidence": avg_confidence,
        "data_sources": sources,
        "data_source": ", ".join(f"{k}({v})" for k, v in sources.items()) if sources else "智能推理",
        "items": results,
    }


async def start_background_discovery(
    scan_count_per_group: int,
    target_margin: float,
    exchange_rate: float,
    min_score: int,
    use_real: bool,
    use_cookie: bool,
    task_id: str,
) -> None:
    """后台启动自动发现任务"""
    _scout_tasks[task_id] = {
        "status": "starting",
        "progress": 0,
        "current_category": "",
        "scanned_count": 0,
    }
    
    result = await auto_discover_lightweight_products(
        scan_count_per_group=scan_count_per_group,
        target_margin=target_margin,
        exchange_rate=exchange_rate,
        min_score=min_score,
        use_real=use_real,
        use_cookie=use_cookie,
        task_id=task_id,
    )
    
    _scout_tasks[task_id] = {
        "status": "done",
        "progress": 100,
        "scanned_count": result["total_scanned"],
        "result": result,
    }


def get_discovery_groups_summary() -> List[dict]:
    """获取发现分组摘要"""
    return [
        {
            "group_name": group_name,
            "keyword_count": len(items),
            "description": f"包含{len(items)}个关键词，覆盖{group_name}轻小件",
        }
        for group_name, items in DISCOVERY_GROUPS.items()
    ]


# ============================================================
# 七、Ozon 驱动选品 (v4 — 真实市场数据驱动)
# ============================================================

_ozon_scan_tasks: Dict[str, dict] = {}


def get_ozon_task_status(task_id: str) -> Optional[dict]:
    """获取 Ozon 扫描任务状态"""
    return _ozon_scan_tasks.get(task_id)


def get_ozon_keywords() -> List[Dict]:
    """获取 Ozon 驱动选品的关键词列表 (从 DISCOVERY_GROUPS 转换)"""
    from app.services.ozon_market_scanner import get_russian_keyword

    result = []
    for group_name, items in DISCOVERY_GROUPS.items():
        for keyword, typical_weight, commission_cat in items:
            # 提取中文核心关键词 (取第一个词组)
            cn_core = keyword.split()[0] if " " in keyword else keyword
            ru_keyword = get_russian_keyword(cn_core)
            result.append({
                "cn_keyword": keyword,
                "cn_core": cn_core,
                "ru_keyword": ru_keyword,
                "commission_cat": commission_cat,
                "typical_weight": typical_weight,
                "group_name": group_name,
            })
    return result


async def ozon_driven_discovery(
    keywords: List[Tuple[str, str, str]],
    target_margin: float = 0.30,
    exchange_rate: float = 12.0,
    min_score: int = 50,
    use_real_1688: bool = False,
    use_cookie: bool = False,
    task_id: str = "",
) -> dict:
    """
    Ozon 驱动的选品发现 (v4)

    流程: Ozon市场扫描 → 机会识别 → 1688找货 → 真实利润核算 → 评分排序

    keywords: [(中文关键词, 俄语关键词, 佣金品类), ...]

    与 v3 的核心区别:
    - v3: 1688关键词 → 1688商品 → 假的Ozon数据 → 评分
    - v4: Ozon关键词 → 真实Ozon商品价格 → 1688找货 → 真实利润 → 评分
    """
    from app.services.ozon_market_scanner import scan_ozon_keyword

    results = []
    ozon_market_results = []
    total = len(keywords)
    scanned = 0

    for cn_kw, ru_kw, commission_cat in keywords:
        scanned += 1

        # ---- Phase 1: 扫描 Ozon 市场 ----
        if task_id:
            _ozon_scan_tasks[task_id] = {
                "status": "scanning_ozon",
                "progress": round(scanned / total * 40, 1),
                "current_keyword": f"Ozon: {ru_kw}",
                "scanned_count": len(results),
                "phase": "ozon_scan",
                "ozon_scanned": scanned,
                "ozon_total": total,
            }

        ozon_result = await scan_ozon_keyword(cn_kw, ru_kw)
        ozon_market_results.append(ozon_result)

        if not ozon_result["products"]:
            print(f"[Ozon驱动] {cn_kw}({ru_kw}): Ozon未返回商品数据, 跳过")
            continue

        market = ozon_result["market_analysis"]
        opportunities = ozon_result["opportunities"]

        # 真实 Ozon 市场价格
        price_stats = market.get("price_stats", {})
        ozon_avg_price = price_stats.get("avg", 0)
        ozon_median_price = price_stats.get("median", 0)
        ozon_q25 = price_stats.get("q25", 0)

        if ozon_median_price <= 0:
            print(f"[Ozon驱动] {cn_kw}: Ozon价格数据无效, 跳过")
            continue

        # ---- Phase 2: 1688 找货 ----
        if task_id:
            _ozon_scan_tasks[task_id] = {
                "status": "searching_1688",
                "progress": round(scanned / total * 40 + 20, 1),
                "current_keyword": f"1688: {cn_kw}",
                "scanned_count": len(results),
                "phase": "1688_search",
                "ozon_scanned": scanned,
                "ozon_total": total,
            }

        items = await search_categories_for_scout(
            keyword=cn_kw,
            count=3,
            use_real=use_real_1688,
            use_cookie=use_cookie,
        )

        if not items:
            print(f"[Ozon驱动] {cn_kw}: 1688未找到匹配商品, 跳过")
            continue

        # ---- Phase 3: 真实利润核算 ----
        for item in items:
            w_kg = item.get("weight_kg", 0.05)
            l_cm = item.get("length_cm", 0)
            w_cm = item.get("width_cm", 0)
            h_cm = item.get("height_cm", 0)

            if not l_cm or l_cm == 0:
                pkg_est = estimate_package_size(cn_kw, w_kg)
                l_cm = pkg_est["length_cm"]
                w_cm = pkg_est["width_cm"]
                h_cm = pkg_est["height_cm"]
                if not w_kg or w_kg == 0:
                    w_kg = pkg_est["estimated_weight_kg"]

            price_cny = item.get("price_cny", 0)

            if price_cny <= 0 or price_cny > 50:
                continue
            if w_kg > 0.45:
                continue

            # 物流成本
            logistics = calc_total_logistics(
                weight_kg=w_kg,
                length_cm=l_cm, width_cm=w_cm, height_cm=h_cm,
                method="air_economy",
                zone="zone_1",
            )

            # 用真实 Ozon 中位价作为售价参考
            # 策略: 定价在中位数附近, 略低于均价以保持竞争力
            selling_price = ozon_median_price

            # 成本核算
            cost_rub = price_cny * exchange_rate
            total_cost = cost_rub + logistics["total_rub"]
            commission_rate = get_commission_rate(commission_cat)
            commission_rub = selling_price * commission_rate
            ad_cost = selling_price * 0.05
            return_cost = selling_price * 0.03

            gross_profit = selling_price - total_cost - commission_rub - ad_cost - return_cost
            profit_margin = (gross_profit / selling_price * 100) if selling_price > 0 else 0
            roi = (gross_profit / total_cost * 100) if total_cost > 0 else 0

            profit = {
                "cost_cny": price_cny,
                "cost_rub": round(cost_rub, 2),
                "logistics_rub": round(logistics["total_rub"], 2),
                "total_cost_rub": round(total_cost, 2),
                "selling_price_rub": round(selling_price, 2),
                "commission_rub": round(commission_rub, 2),
                "commission_rate": commission_rate,
                "ad_cost_rub": round(ad_cost, 2),
                "return_cost_rub": round(return_cost, 2),
                "gross_profit_rub": round(gross_profit, 2),
                "profit_margin_pct": round(profit_margin, 1),
                "roi_pct": round(roi, 1),
                "logistics_detail": logistics,
            }

            # 真实 Ozon 市场数据 (替换原来的硬编码假数据)
            ozon_market = {
                "competitors": market.get("total_found", 0),
                "avg_price": ozon_avg_price,
                "median_price": ozon_median_price,
                "q25_price": ozon_q25,
                "avg_reviews": market.get("review_stats", {}).get("avg", 0),
                "max_reviews": market.get("review_stats", {}).get("max", 0),
                "trend": market.get("demand_level", "unknown"),
                "growth": 0.10,
                "source": "ozon_real",
                "competition_level": market.get("competition_level", "unknown"),
                "demand_level": market.get("demand_level", "unknown"),
                "price_stats": price_stats,
            }

            # 六维评分 (使用真实 Ozon 数据)
            scoring = smart_score_product(
                product=item,
                logistics=logistics,
                profit=profit,
                ozon_market=ozon_market,
                weight_kg=w_kg,
                length_cm=l_cm, width_cm=w_cm, height_cm=h_cm,
            )

            if scoring["total_score"] >= min_score:
                results.append({
                    "title_cn": item["title"],
                    "price_cny": price_cny,
                    "image": item.get("image", ""),
                    "url": item.get("url", ""),
                    "supplier": item.get("supplier", ""),
                    "moq": item.get("moq", ""),
                    "sales": item.get("sales", 0),
                    "rating": item.get("rating", 0),
                    "weight_kg": w_kg,
                    "length_cm": l_cm, "width_cm": w_cm, "height_cm": h_cm,
                    "category_name": cn_kw,
                    "commission_rate": commission_rate,
                    "commission_cat": commission_cat,
                    # Ozon 真实市场数据
                    "ozon_market": ozon_market,
                    "ozon_avg_price": ozon_avg_price,
                    "ozon_median_price": ozon_median_price,
                    "ozon_real_price": True,
                    "ozon_opportunities": opportunities[:3],
                    # 利润和评分
                    **profit,
                    **scoring,
                })

    # ---- 完成 ----
    results.sort(key=lambda x: x["total_score"], reverse=True)

    grade_counts = {}
    for r in results:
        g = r["grade"]
        grade_counts[g] = grade_counts.get(g, 0) + 1

    # 统计 Ozon 扫描成功率
    ozon_success = sum(1 for r in ozon_market_results if r["products"])
    ozon_failed = sum(1 for r in ozon_market_results if not r["products"])

    if task_id:
        _ozon_scan_tasks[task_id] = {
            "status": "done",
            "progress": 100,
            "scanned_count": len(results),
            "result": {
                "total_scanned": len(results),
                "ozon_markets_scanned": len(ozon_market_results),
                "ozon_success": ozon_success,
                "ozon_failed": ozon_failed,
                "grade_summary": grade_counts,
                "avg_score": round(sum(r["total_score"] for r in results) / len(results), 1) if results else 0,
                "items": results,
                "ozon_market_results": ozon_market_results,
                "mode": "ozon_driven",
            },
        }

    return {
        "total_scanned": len(results),
        "ozon_markets_scanned": len(ozon_market_results),
        "ozon_success": ozon_success,
        "ozon_failed": ozon_failed,
        "grade_summary": grade_counts,
        "avg_score": round(sum(r["total_score"] for r in results) / len(results), 1) if results else 0,
        "items": results,
        "ozon_market_results": ozon_market_results,
        "mode": "ozon_driven",
    }


async def start_background_ozon_discovery(
    keywords: List[Tuple[str, str, str]],
    target_margin: float,
    exchange_rate: float,
    min_score: int,
    use_real_1688: bool,
    use_cookie: bool,
    task_id: str,
) -> None:
    """后台启动 Ozon 驱动的选品任务"""
    _ozon_scan_tasks[task_id] = {
        "status": "starting",
        "progress": 0,
        "current_keyword": "初始化...",
        "scanned_count": 0,
        "phase": "init",
    }

    try:
        result = await ozon_driven_discovery(
            keywords=keywords,
            target_margin=target_margin,
            exchange_rate=exchange_rate,
            min_score=min_score,
            use_real_1688=use_real_1688,
            use_cookie=use_cookie,
            task_id=task_id,
        )

        _ozon_scan_tasks[task_id] = {
            "status": "done",
            "progress": 100,
            "scanned_count": result["total_scanned"],
            "result": result,
        }
    except Exception as e:
        _ozon_scan_tasks[task_id] = {
            "status": "error",
            "progress": 100,
            "scanned_count": 0,
            "error": str(e),
        }
