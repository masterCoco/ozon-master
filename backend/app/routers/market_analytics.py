"""品类市场分析 — API 路由

使用AI+内置市场情报做品类机会分析。
不再依赖不存在的Ozon大盘API端点。

数据来源:
  1. 15个轻小件品类内置市场情报（行业公开数据）
  2. DeepSeek AI增强分析（需配置AI API Key）
  3. Ozon店铺数据交叉验证（需有效凭证）
"""
from fastapi import APIRouter, Query
from pydantic import BaseModel
from typing import Optional, List
from app.services.category_intelligence import (
    analyze_all_categories,
    analyze_with_ai,
    CATEGORY_INTEL,
)
from app.database import SessionLocal
from app.models import Settings

router = APIRouter(prefix="/api/market-analytics", tags=["品类市场分析"])


def _get_ai_settings() -> tuple:
    """获取AI API配置"""
    db = SessionLocal()
    try:
        ai_key = db.query(Settings).filter(Settings.key == "ai_api_key").first()
        ai_model = db.query(Settings).filter(Settings.key == "ai_model").first()
        key = ai_key.value.strip() if ai_key and ai_key.value else ""
        model = ai_model.value.strip() if ai_model and ai_model.value else "deepseek-chat"
        return key, model
    finally:
        db.close()


@router.get("/analyze")
async def analyze_categories(
    use_ai: bool = Query(False, description="是否使用AI增强分析"),
):
    """
    核心端点: 分析15个轻小件品类的市场机会

    返回:
      - opportunities: 全部15个品类评分（按机会评分排序）
      - top_picks: Top 5 推荐
      - mode: "ai" (AI增强) 或 "local" (本地规则引擎)
    """
    if use_ai:
        ai_key, ai_model = _get_ai_settings()
        if not ai_key:
            return {
                "success": False,
                "message": "AI增强分析需要配置DeepSeek API Key（系统设置 → AI API Key）",
                "fallback": True,
                "result": analyze_all_categories(),
            }
        result = await analyze_with_ai(ai_key, ai_model)
        return {"success": True, **result}

    result = analyze_all_categories()
    return {"success": True, **result}


@router.get("/category/{category_id}")
async def get_category_detail(category_id: int):
    """获取单个品类的详细信息"""
    intel = CATEGORY_INTEL.get(category_id)
    if not intel:
        return {
            "success": False,
            "message": f"品类ID {category_id} 不在轻小件品类列表中",
            "available_ids": list(CATEGORY_INTEL.keys()),
        }

    from app.services.category_intelligence import (
        _calculate_opportunity_score,
        _get_grade,
        _generate_reasons,
        _generate_warnings,
    )

    return {
        "success": True,
        "category_id": category_id,
        "category_name": intel["name"],
        "category_name_ru": intel["name_ru"],
        "demand_score": intel["demand_score"],
        "competition": intel["competition"],
        "avg_price_rub": intel["avg_price_rub"],
        "avg_price_cny": round(intel["avg_price_rub"] / 13, 0),
        "margin_potential": intel["margin_potential"],
        "trend": intel["trend"],
        "seasonality": intel["seasonality"],
        "weight_range": intel["weight_range"],
        "key_insight": intel["key_insight"],
        "keywords_1688": intel["keywords_1688"],
        "opportunity_score": _calculate_opportunity_score(intel),
        "grade": _get_grade(_calculate_opportunity_score(intel)),
        "reasons": _generate_reasons(intel),
        "warnings": _generate_warnings(intel),
    }


@router.get("/categories")
async def list_categories():
    """获取全部15个轻小件品类列表（简要）"""
    categories = []
    for cat_id, intel in CATEGORY_INTEL.items():
        categories.append({
            "id": cat_id,
            "name": intel["name"],
            "name_ru": intel["name_ru"],
            "demand_score": intel["demand_score"],
            "competition": intel["competition"],
            "avg_price_rub": intel["avg_price_rub"],
        })
    return {
        "success": True,
        "total": len(categories),
        "categories": sorted(categories, key=lambda x: x["demand_score"], reverse=True),
    }


@router.get("/top-picks")
async def get_top_picks():
    """快速获取Top 5推荐品类"""
    result = analyze_all_categories()
    return {
        "success": True,
        "top_picks": result["top_picks"],
        "note": result["note"],
    }


class AiAnalyzeRequest(BaseModel):
    """AI增强分析请求"""
    pass  # 不需要额外参数，自动读取Settings中的AI Key


@router.post("/ai-analyze")
async def ai_enhanced_analyze():
    """
    AI增强分析 — 调用DeepSeek对15个品类做深度分析

    需要先在系统设置中配置 ai_api_key。
    返回:
      - 基础分析 (本地规则引擎)
      - AI市场评论 (DeepSeek)
      - Top5推荐 + 避坑建议 + 季节性策略
    """
    ai_key, ai_model = _get_ai_settings()
    if not ai_key:
        return {
            "success": False,
            "message": "请先在「系统设置」中配置 AI API Key (DeepSeek) 以启用AI增强分析",
            "hint": "无需AI也能使用本地规则引擎分析 → GET /api/market-analytics/analyze",
        }

    result = await analyze_with_ai(ai_key, ai_model)
    return {"success": True, **result}
