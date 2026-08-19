"""运营分析API路由"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.database import get_db
from app.services.analytics_engine import get_dashboard_analytics, get_profit_analysis, get_monthly_trend
from app.services.diagnosis_engine import diagnose_all_products
from app.services.profit_engine_v2 import calc_profit
from app.routers.settings import DEFAULT_SETTINGS, FLOAT_KEYS
from app.models import Settings as SettingsModel

router = APIRouter(prefix="/api/analytics", tags=["运营分析"])


def _load_settings(db: Session) -> dict:
    """加载系统设置"""
    result = {}
    for key, default in DEFAULT_SETTINGS.items():
        setting = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        if key in FLOAT_KEYS:
            result[key] = float(setting.value) if setting else float(default)
        else:
            result[key] = setting.value if setting else default
    return result


@router.get("/dashboard")
def dashboard_analytics(db: Session = Depends(get_db)):
    """运营看板数据"""
    settings = _load_settings(db)
    return get_dashboard_analytics(db, settings)


@router.get("/profit")
def profit_analysis(
    db: Session = Depends(get_db),
    group_by: str = Query("product", description="聚合维度: product/category")
):
    """利润分析"""
    settings = _load_settings(db)
    return get_profit_analysis(db, settings, group_by)


@router.get("/trend")
def monthly_trend(
    db: Session = Depends(get_db),
    months: int = Query(6, description="查询月数")
):
    """月度趋势"""
    settings = _load_settings(db)
    return {"trend": get_monthly_trend(db, settings, months)}


@router.get("/diagnosis")
def product_diagnosis(db: Session = Depends(get_db)):
    """商品健康诊断"""
    settings = _load_settings(db)
    return diagnose_all_products(db, settings)


@router.post("/calc-profit")
def calc_profit_endpoint(body: dict, db: Session = Depends(get_db)):
    """实时利润计算（v2公式，支持 what-if 试算）

    POST body:
    {
      "price_cny": 15.0,        // 进货价(元)
      "weight_kg": 0.2,         // 重量(kg)
      "overrides": {            // 可选：临时覆盖参数
        "target_margin_pct": 30,
        "commission_pct": 12
      }
    }
    """
    settings = _load_settings(db)
    price_cny = body.get("price_cny", 0)
    weight_kg = body.get("weight_kg", 0.1)
    overrides = body.get("overrides")

    result = calc_profit(
        price_cny=price_cny,
        weight_kg=weight_kg,
        settings=settings,
        overrides=overrides,
    )
    return result
