"""店铺数据分析 — API 路由

基于 Ozon Seller API 真实数据，不爬取、不用代理、100%安全。
对标 Ozon 卖家后台「Аналитика → Товары на Ozon」功能。
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import Optional
from datetime import datetime, timedelta

from app.database import get_db
from app.models import Settings as SettingsModel
from app.services.ozon_store_analytics import OzonStoreAnalytics

router = APIRouter(prefix="/api/store-analytics", tags=["店铺数据分析"])


# ---- 辅助函数 ----

def _get_ozon_credentials(db: Session):
    """从数据库获取 Ozon API 凭证（Settings 是 key-value 表）"""
    client_id_row = db.query(SettingsModel).filter(SettingsModel.key == "ozon_client_id").first()
    api_key_row = db.query(SettingsModel).filter(SettingsModel.key == "ozon_api_key").first()

    client_id = client_id_row.value.strip() if client_id_row and client_id_row.value else ""
    api_key = api_key_row.value.strip() if api_key_row and api_key_row.value else ""

    if not client_id or not api_key:
        return None, None

    return client_id, api_key


def _make_analytics(db: Session) -> Optional[OzonStoreAnalytics]:
    """创建分析服务实例"""
    client_id, api_key = _get_ozon_credentials(db)
    if not client_id:
        return None
    return OzonStoreAnalytics(client_id, api_key)


# ---- API 端点 ----

@router.post("/test-connection")
async def test_connection(db: Session = Depends(get_db)):
    """测试 Ozon API 连接"""
    analytics = _make_analytics(db)
    if not analytics:
        return {
            "success": False,
            "message": "请先在「系统设置」中配置 Ozon API 凭证 (Client-Id + Api-Key)",
        }
    return await analytics.test_connection()


@router.get("/overview")
async def get_overview(db: Session = Depends(get_db)):
    """
    店铺总览

    返回：总商品数、28天收入、28天订单、平均转化率、日均数据
    """
    analytics = _make_analytics(db)
    if not analytics:
        return {"success": False, "message": "请先配置 Ozon API 凭证"}

    try:
        result = await analytics.get_store_overview()
        return {"success": True, **result}
    except Exception as e:
        return {"success": False, "message": f"获取店铺概览失败: {type(e).__name__}: {e}"}


@router.get("/top-products")
async def get_top_products(
    days: int = Query(28, ge=7, le=90, description="统计天数，默认28天"),
    sort_by: str = Query("ordered_units", description="排序方式: ordered_units/revenue/conversion_rate"),
    limit: int = Query(50, ge=10, le=200),
    db: Session = Depends(get_db),
):
    """
    热销商品排行

    类似卖家后台「Товары на Ozon」热销榜。
    返回每个SKU的销量、收入、转化率、搜索曝光等核心指标。
    """
    analytics = _make_analytics(db)
    if not analytics:
        return {"success": False, "message": "请先配置 Ozon API 凭证"}

    try:
        result = await analytics.get_top_products(days=days, sort_by=sort_by, limit=limit)
        return {"success": True, **result}
    except Exception as e:
        return {"success": False, "message": f"获取热销排行失败: {type(e).__name__}: {e}"}


@router.get("/hot-ranking")
async def get_hot_ranking(
    min_orders: int = Query(1, description="最低28天订单数"),
    max_price: Optional[float] = Query(None, description="最高价格(卢布)"),
    limit: int = Query(50, ge=10, le=200),
    db: Session = Depends(get_db),
):
    """
    28天热销排行 — 轻小件选品专用

    对标 Ozon 卖家后台「Аналитика → Товары на Ozon」
    - 28天连续销量排行
    - 自动标记轻小件潜力商品（低单价+高销量+高转化）
    - 综合评分排序
    """
    analytics = _make_analytics(db)
    if not analytics:
        return {"success": False, "message": "请先配置 Ozon API 凭证"}

    try:
        result = await analytics.get_hot_ranking_28d(
            min_orders=min_orders,
            max_price=max_price,
            limit=limit,
        )
        return {"success": True, **result}
    except Exception as e:
        return {"success": False, "message": f"获取热销排行失败: {type(e).__name__}: {e}"}


@router.get("/search-queries")
async def get_search_queries(
    days: int = Query(28, ge=7, le=90),
    db: Session = Depends(get_db),
):
    """
    搜索词分析

    买家通过什么搜索词找到你的商品？
    高流量词 = 市场需求信号 → 去1688找更多这类商品
    """
    analytics = _make_analytics(db)
    if not analytics:
        return {"success": False, "message": "请先配置 Ozon API 凭证"}

    try:
        result = await analytics.get_search_queries_analysis(days=days)
        return {"success": True, **result}
    except Exception as e:
        return {"success": False, "message": f"获取搜索词分析失败: {type(e).__name__}: {e}"}


@router.get("/opportunities")
async def get_opportunities(
    lightweight_only: bool = Query(True, description="只显示轻小件机会"),
    max_price: float = Query(1000, description="最高价格(卢布)"),
    db: Session = Depends(get_db),
):
    """
    扩品建议 — 店铺数据驱动的选品方向

    基于你的真实销售数据：
    1. 识别热销轻小件品类
    2. 提取高流量搜索词
    3. 推荐去1688找货的方向
    """
    analytics = _make_analytics(db)
    if not analytics:
        return {"success": False, "message": "请先配置 Ozon API 凭证"}

    try:
        result = await analytics.get_expansion_opportunities(
            lightweight_only=lightweight_only,
            max_price_rub=max_price,
        )
        return {"success": True, **result}
    except Exception as e:
        return {"success": False, "message": f"获取扩品建议失败: {type(e).__name__}: {e}"}


@router.get("/category-performance")
async def get_category_performance(db: Session = Depends(get_db)):
    """品类表现分析"""
    analytics = _make_analytics(db)
    if not analytics:
        return {"success": False, "message": "请先配置 Ozon API 凭证"}

    try:
        result = await analytics.get_category_performance()
        return {"success": True, **result}
    except Exception as e:
        return {"success": False, "message": f"获取品类分析失败: {type(e).__name__}: {e}"}
