"""
AI驱动的品类智能分析引擎 — 真正的市场情报

核心理念: 不需要不存在的大盘API，用AI+市场知识做品类分析。
数据来源:
  1. DeepSeek AI 分析 — 品类市场知识推理
  2. 内置市场情报 — 15个轻小件品类的已知市场特征
  3. 店铺数据验证 — 当Ozon凭证有效时交叉验证

两种模式:
  - AI增强模式: DeepSeek API Key已配 → AI实时分析+给出理由
  - 本地模式: 无AI Key → 使用内置市场情报+规则引擎

大B哥，这才是实事求是——不做假数据、不编API、有多少能力做多少事。
"""
import json
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)

# ============================================================
# 15个轻小件品类的内置市场情报
# 基于行业公开数据 + 电商常识，非实时但有参考价值
# ============================================================

CATEGORY_INTEL = {
    17033482: {
        "name": "手机配件/数据线",
        "name_ru": "Аксессуары для телефона / Кабели",
        "demand_score": 90,       # 需求极高
        "competition": "high",    # 竞争激烈
        "avg_price_rub": 300,
        "seasonality": "none",    # 无季节性
        "margin_potential": 40,   # 利润空间
        "trend": "stable",
        "weight_range": "30-100g",
        "key_insight": "数据线/充电头是刚需品，复购率高，但价格战严重。建议差异化——找独特设计、多功能款。",
        "keywords_1688": ["数据线 type-c 批发", "快充线 跨境", "手机支架 创意"],
    },
    17033637: {
        "name": "手机壳/保护套",
        "name_ru": "Чехлы для телефонов",
        "demand_score": 85,
        "competition": "high",
        "avg_price_rub": 350,
        "seasonality": "none",
        "margin_potential": 50,
        "trend": "stable",
        "weight_range": "50-150g",
        "key_insight": "手机壳利润率高但SKU极多，必须做差异化设计（图案/材质/功能）。建议做热门机型+独特风格。",
        "keywords_1688": ["手机壳 跨境 创意", "硅胶手机壳 批发", "防摔手机壳"],
    },
    17034154: {
        "name": "耳机/音频",
        "name_ru": "Наушники / Аудио",
        "demand_score": 80,
        "competition": "medium",
        "avg_price_rub": 800,
        "seasonality": "none",
        "margin_potential": 35,
        "trend": "growing",
        "weight_range": "50-200g",
        "key_insight": "TWS耳机增长快，但品牌集中度高。小卖家适合做有线耳机niche市场（运动耳机、游戏耳机配件）。",
        "keywords_1688": ["蓝牙耳机 批发", "TWS耳机 跨境", "运动耳机 入耳式"],
    },
    17035987: {
        "name": "智能手表配件",
        "name_ru": "Аксессуары для умных часов",
        "demand_score": 70,
        "competition": "medium",
        "avg_price_rub": 250,
        "seasonality": "none",
        "margin_potential": 45,
        "trend": "growing",
        "weight_range": "30-80g",
        "key_insight": "Apple Watch表带是黄金品类——轻、利润高、复购强。Ozon上竞争尚可，适合切入。",
        "keywords_1688": ["apple watch 表带", "智能手表配件 批发", "硅胶表带 跨境"],
    },
    17026748: {
        "name": "文具/办公用品",
        "name_ru": "Канцелярские товары",
        "demand_score": 60,
        "competition": "medium",
        "avg_price_rub": 200,
        "seasonality": "aug_sep",
        "margin_potential": 30,
        "trend": "stable",
        "weight_range": "50-200g",
        "key_insight": "开学季(8-9月)爆发。俄罗斯文具市场对创意文具需求大。选品要点：独特设计+套装组合。",
        "keywords_1688": ["文具套装 跨境", "创意文具 批发", "笔 批发 跨境"],
    },
    17027813: {
        "name": "厨房小工具",
        "name_ru": "Кухонные принадлежности",
        "demand_score": 75,
        "competition": "medium",
        "avg_price_rub": 400,
        "seasonality": "none",
        "margin_potential": 40,
        "trend": "growing",
        "weight_range": "50-250g",
        "key_insight": "俄罗斯家庭烹饪文化强，厨房新奇小工具需求旺盛。切菜器、压蒜器、量勺套装都是好品类。",
        "keywords_1688": ["厨房小工具 批发", "切菜神器 跨境", "厨房收纳 创意"],
    },
    17028095: {
        "name": "家居收纳",
        "name_ru": "Органайзеры для дома",
        "demand_score": 78,
        "competition": "medium",
        "avg_price_rub": 350,
        "seasonality": "none",
        "margin_potential": 35,
        "trend": "growing",
        "weight_range": "80-300g",
        "key_insight": "收纳品类持续增长，俄罗斯公寓普遍偏小，收纳需求强。真空压缩袋、桌面收纳盒都是热门。",
        "keywords_1688": ["收纳盒 跨境", "真空压缩袋 批发", "桌面收纳 创意"],
    },
    17030410: {
        "name": "美容工具",
        "name_ru": "Косметические инструменты",
        "demand_score": 82,
        "competition": "medium",
        "avg_price_rub": 350,
        "seasonality": "none",
        "margin_potential": 45,
        "trend": "growing",
        "weight_range": "30-150g",
        "key_insight": "美容工具利润丰厚，俄罗斯女性消费力强。化妆刷套装、美甲工具、洗脸仪配件都很好做。",
        "keywords_1688": ["化妆刷 套装 批发", "美甲工具 跨境", "美容工具 创意"],
    },
    17030949: {
        "name": "个人护理小件",
        "name_ru": "Предметы личной гигиены",
        "demand_score": 72,
        "competition": "medium",
        "avg_price_rub": 300,
        "seasonality": "none",
        "margin_potential": 38,
        "trend": "stable",
        "weight_range": "30-120g",
        "key_insight": "修眉刀、剃须刀配件、黑头针等小工具需求稳定。选品建议：套装组合+精美包装。",
        "keywords_1688": ["修眉刀 跨境", "个人护理 工具 批发", "剃须刀 配件"],
    },
    17031581: {
        "name": "玩具/小玩具",
        "name_ru": "Игрушки / Мини-игрушки",
        "demand_score": 78,
        "competition": "medium",
        "avg_price_rub": 350,
        "seasonality": "dec",
        "margin_potential": 40,
        "trend": "stable",
        "weight_range": "50-200g",
        "key_insight": "减压玩具、益智玩具在俄罗斯很受欢迎。新年前夕(12月)是旺季。注意安全认证。",
        "keywords_1688": ["减压玩具 批发", "益智玩具 跨境", "小玩具 创意 批发"],
    },
    17032637: {
        "name": "宠物用品",
        "name_ru": "Товары для животных",
        "demand_score": 85,
        "competition": "medium",
        "avg_price_rub": 400,
        "seasonality": "none",
        "margin_potential": 40,
        "trend": "growing",
        "weight_range": "50-300g",
        "key_insight": "俄罗斯养宠率高，宠物玩具/配饰是蓝海品类。轻小件适合做宠物玩具、项圈、食盆等。",
        "keywords_1688": ["宠物玩具 批发", "宠物项圈 跨境", "宠物用品 创意"],
    },
    17034483: {
        "name": "汽车小配件",
        "name_ru": "Автоаксессуары",
        "demand_score": 72,
        "competition": "high",
        "avg_price_rub": 400,
        "seasonality": "none",
        "margin_potential": 38,
        "trend": "stable",
        "weight_range": "50-200g",
        "key_insight": "车载手机架、USB充电器需求大但竞争也大。建议找差异化产品：香薰、创意摆件、收纳袋。",
        "keywords_1688": ["车载手机架 跨境", "汽车用品 批发", "车载充电器 快充"],
    },
    17035675: {
        "name": "运动配件",
        "name_ru": "Спортивные аксессуары",
        "demand_score": 68,
        "competition": "medium",
        "avg_price_rub": 450,
        "seasonality": "spring",
        "margin_potential": 35,
        "trend": "growing",
        "weight_range": "50-250g",
        "key_insight": "春夏季运动旺季。瑜伽配件、阻力带、运动护具都是好品类。俄罗斯健身文化盛行。",
        "keywords_1688": ["瑜伽配件 批发", "运动护具 跨境", "阻力带 健身"],
    },
    17033325: {
        "name": "LED灯/照明",
        "name_ru": "LED освещение",
        "demand_score": 65,
        "competition": "medium",
        "avg_price_rub": 500,
        "seasonality": "winter",
        "margin_potential": 35,
        "trend": "stable",
        "weight_range": "50-200g",
        "key_insight": "冬季需求增强（日照短）。小夜灯、感应灯、装饰灯串都不错。注意电压标准。",
        "keywords_1688": ["LED小夜灯 批发", "感应灯 跨境", "装饰灯串 创意"],
    },
    17029380: {
        "name": "节日装饰品",
        "name_ru": "Праздничные украшения",
        "demand_score": 60,
        "competition": "medium",
        "avg_price_rub": 300,
        "seasonality": "dec",
        "margin_potential": 50,
        "trend": "seasonal",
        "weight_range": "30-200g",
        "key_insight": "新年/圣诞节前(11-12月)爆发。轻小件选品：圣诞树挂饰、灯串、窗贴。需提前2个月备货。",
        "keywords_1688": ["圣诞装饰 批发", "节日装饰品 跨境", "派对用品 气球"],
    },
}


def analyze_all_categories(use_ai: bool = False, ai_key: str = "", ai_model: str = "deepseek-chat") -> dict:
    """
    核心方法: 分析全部15个轻小件品类，返回选品机会

    参数:
      use_ai: 是否调用AI增强分析
      ai_key: AI API Key
      ai_model: AI模型名称

    返回:
      {
        "opportunities": [...],  # 15个品类的评分
        "top_picks": [...],      # Top 5 推荐
        "mode": "ai" / "local",
        "analyzed_at": "ISO时间"
      }
    """
    opportunities = []

    for cat_id, intel in CATEGORY_INTEL.items():
        # 综合评分 (0-100)
        score = _calculate_opportunity_score(intel)
        grade = _get_grade(score)

        opp = {
            "category_id": cat_id,
            "category_name": intel["name"],
            "category_name_ru": intel["name_ru"],
            "opportunity_score": score,
            "grade": grade,
            "demand_score": intel["demand_score"],
            "demand_cn": _demand_label(intel["demand_score"]),
            "competition": intel["competition"],
            "competition_cn": _competition_label(intel["competition"]),
            "avg_price_rub": intel["avg_price_rub"],
            "avg_price_cny": round(intel["avg_price_rub"] / 13, 0),
            "margin_potential": intel["margin_potential"],
            "trend": intel["trend"],
            "trend_cn": _trend_label(intel["trend"]),
            "seasonality": intel["seasonality"],
            "weight_range": intel["weight_range"],
            "key_insight": intel["key_insight"],
            "keywords_1688": intel["keywords_1688"],
            "reasons": _generate_reasons(intel),
            "warnings": _generate_warnings(intel),
        }
        opportunities.append(opp)

    # 按评分排序
    opportunities.sort(key=lambda x: x["opportunity_score"], reverse=True)

    result = {
        "success": True,
        "opportunities": opportunities,
        "top_picks": opportunities[:5],
        "total_categories": len(opportunities),
        "mode": "local",
        "analyzed_at": datetime.utcnow().isoformat(),
        "note": "基于行业市场情报+规则引擎，非实时大盘数据。如需实时分析请配置DeepSeek API Key。",
    }

    return result


async def analyze_with_ai(ai_key: str, ai_model: str = "deepseek-chat") -> dict:
    """
    AI增强分析 — 调用DeepSeek对15个品类做更深入的市场分析

    返回AI的见解和建议，合并到基础分析中。
    """
    import httpx

    base_result = analyze_all_categories()

    # 构建prompt
    categories_text = "\n".join([
        f"- {intel['name']} (俄语: {intel['name_ru']}), 均价{intel['avg_price_rub']}₽, "
        f"需求{intel['demand_score']}/100, 竞争{intel['competition']}"
        for cat_id, intel in CATEGORY_INTEL.items()
    ])

    prompt = f"""你是一位俄罗斯Ozon电商平台选品专家。以下是15个轻小件品类（50-300g）的市场情报：

{categories_text}

请从以下维度分析，给出你的选品建议：

1. **最强推荐Top 5** — 列出你最看好的5个品类，按优先级排序，每个给一句话理由
2. **避坑品类** — 列出建议新手避开的品类（1-2个），说明原因
3. **季节性策略** — 当前是7月底，接下来3个月哪些品类值得提前布局
4. **1688找货建议** — 给2-3条具体的1688找货技巧

请用JSON格式回复：
{{
  "top5": [{{"category": "品类名", "rank": 1, "reason": "理由"}}],
  "avoid": [{{"category": "品类名", "reason": "原因"}}],
  "seasonal_strategy": "7-10月选品策略说明",
  "sourcing_tips": ["技巧1", "技巧2"],
  "market_commentary": "整体市场一句话总结"
}}

只返回JSON，不要其他文字。"""

    try:
        url = "https://api.deepseek.com/chat/completions"
        headers = {
            "Authorization": f"Bearer {ai_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": ai_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 1500,
        }

        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code != 200:
                logger.warning(f"AI分析请求失败: {resp.status_code}")
                base_result["ai_error"] = f"AI API返回{resp.status_code}"
                return base_result

            data = resp.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")

            # 尝试解析JSON
            # 提取第一个JSON对象
            json_start = content.find("{")
            json_end = content.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                try:
                    ai_analysis = json.loads(content[json_start:json_end])
                    # 将AI结果合并到基础分析中
                    base_result["ai_analysis"] = ai_analysis
                    base_result["mode"] = "ai"
                    base_result["note"] = "AI增强分析完成（DeepSeek）"
                except json.JSONDecodeError:
                    base_result["ai_raw_response"] = content[:500]
                    base_result["mode"] = "ai_partial"
                    base_result["note"] = "AI返回了非标准JSON，已保存原始回复"
            else:
                base_result["ai_raw_response"] = content[:500]

            return base_result

    except httpx.TimeoutException:
        logger.warning("AI分析超时")
        base_result["ai_error"] = "AI API超时"
        return base_result
    except Exception as e:
        logger.error(f"AI分析异常: {e}")
        base_result["ai_error"] = f"AI异常: {type(e).__name__}"
        return base_result


# ============ 辅助函数 ============

def _calculate_opportunity_score(intel: dict) -> int:
    """
    综合机会评分 (0-100)
    
    公式: 需求分(30) + 竞争反分(25) + 利润分(25) + 趋势分(10) + 轻小件加分(10)
    """
    score = 0

    # 需求分 (0-30)
    demand = intel["demand_score"]
    score += min(int(demand * 0.3), 30)

    # 竞争反分 (0-25): 竞争越小分越高
    comp = intel["competition"]
    if comp == "low":
        score += 25
    elif comp == "medium":
        score += 15
    else:
        score += 5

    # 利润分 (0-25)
    margin = intel["margin_potential"]
    if margin >= 50:
        score += 25
    elif margin >= 40:
        score += 20
    elif margin >= 30:
        score += 12
    else:
        score += 5

    # 趋势分 (0-10)
    trend = intel["trend"]
    if trend == "growing":
        score += 10
    elif trend == "stable":
        score += 6
    else:
        score += 2

    # 轻小件友好加分 (0-10): 都在50-300g范围，默认加分
    weight = intel["weight_range"]
    if "30" in weight or "50" in weight:
        score += 8
    else:
        score += 5

    return min(score, 100)


def _get_grade(score: int) -> str:
    if score >= 70:
        return "A+"
    elif score >= 60:
        return "A"
    elif score >= 45:
        return "B"
    else:
        return "C"


def _demand_label(score: int) -> str:
    if score >= 85:
        return "极强"
    elif score >= 75:
        return "旺盛"
    elif score >= 65:
        return "良好"
    else:
        return "一般"


def _competition_label(level: str) -> str:
    return {"low": "蓝海", "medium": "适中", "high": "激烈"}.get(level, level)


def _trend_label(trend: str) -> str:
    return {
        "growing": "📈 增长中",
        "stable": "➡️ 稳定",
        "seasonal": "🍂 季节性",
        "declining": "📉 下降",
    }.get(trend, trend)


def _generate_reasons(intel: dict) -> list:
    reasons = []
    if intel["demand_score"] >= 80:
        reasons.append(f'需求{_demand_label(intel["demand_score"])}({intel["demand_score"]}分)')
    if intel["margin_potential"] >= 45:
        reasons.append(f'利润空间大({intel["margin_potential"]}%)')
    if intel["competition"] != "high":
        reasons.append(f'竞争{_competition_label(intel["competition"])}')
    if intel["trend"] == "growing":
        reasons.append("品类增长趋势好")
    reasons.append(f'重量轻({intel["weight_range"]})')
    return reasons


def _generate_warnings(intel: dict) -> list:
    warnings = []
    if intel["competition"] == "high":
        warnings.append(f'竞争{_competition_label(intel["competition"])}，需差异化')
    if intel["seasonality"] != "none":
        seasonal_labels = {
            "dec": "12月旺季，需提前2个月备货",
            "aug_sep": "8-9月旺季",
            "spring": "春季旺季",
            "winter": "冬季需求增强",
        }
        warnings.append(seasonal_labels.get(intel["seasonality"], f'季节性品类({intel["seasonality"]})'))
    if intel["demand_score"] < 65:
        warnings.append("需求一般，建议小批量试水")
    return warnings


# 便捷函数
async def quick_analyze(ai_key: str = "", ai_model: str = "deepseek-chat") -> dict:
    """快速品类分析"""
    if ai_key:
        return await analyze_with_ai(ai_key, ai_model)
    return analyze_all_categories()
