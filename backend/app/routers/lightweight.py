"""轻小件智能选品 - API路由 v3/v4（数据驱动+Ozon真实市场数据）"""
from fastapi import APIRouter, Depends, BackgroundTasks
from sqlalchemy.orm import Session
from typing import Optional, List
import uuid

from app.database import get_db
from app.schemas import LightweightScanRequest, LightweightImportRequest
from app.services.smart_scout import (
    auto_discover_lightweight_products,
    start_background_discovery,
    get_task_status,
    get_discovery_groups_summary,
    start_background_ozon_discovery,
    get_ozon_task_status,
    get_ozon_keywords,
)
from app.services.scraper_1688 import set_1688_cookies
from app.models import Settings as SettingsModel

router = APIRouter(prefix="/api/lightweight", tags=["轻小件智能选品"])


@router.get("/groups")
async def list_discovery_groups():
    """获取发现分组的摘要（替代旧的品类列表）"""
    return {"groups": get_discovery_groups_summary()}


@router.get("/categories")
async def list_categories():
    """兼容旧接口：返回发现分组摘要"""
    return {"categories": get_discovery_groups_summary()}


@router.post("/scan-async")
async def scan_lightweight_async(req: LightweightScanRequest, background_tasks: BackgroundTasks):
    """自动发现轻小件（异步后台模式，数据驱动扫描）"""
    task_id = str(uuid.uuid4())[:8]
    
    # 检查是否有Cookie
    use_cookie = req.use_real and _check_cookie_available()
    
    background_tasks.add_task(
        start_background_discovery,
        scan_count_per_group=req.items_per_category,
        target_margin=req.target_margin,
        exchange_rate=req.exchange_rate,
        min_score=req.min_score,
        use_real=req.use_real,
        use_cookie=use_cookie,
        task_id=task_id,
    )
    
    return {
        "task_id": task_id,
        "message": f"后台扫描已启动（{'Cookie真实采集' if use_cookie else '智能推理'}模式）",
        "mode": "cookie" if use_cookie else ("real" if req.use_real else "smart"),
        "estimated_categories": 40,  # DISCOVERY_GROUPS中的总关键词数
    }


@router.get("/scan-status/{task_id}")
async def get_scan_status(task_id: str):
    """轮询后台扫描进度"""
    status = get_task_status(task_id)
    if not status:
        return {"status": "not_found", "message": "任务不存在或已过期"}
    return status


@router.post("/set-cookie")
async def set_cookie(data: dict):
    """设置1688 Cookie"""
    cookie_str = data.get("cookie", "")
    if cookie_str.strip():
        set_1688_cookies(cookie_str)
        return {"success": True, "message": "Cookie已保存"}
    return {"success": False, "message": "Cookie不能为空"}


@router.get("/cookie-status")
async def check_cookie():
    """检查Cookie是否已配置"""
    available = _check_cookie_available()
    return {"cookie_set": available, "message": "Cookie已配置，可使用真实采集" if available else "未配置Cookie，将使用智能推理"}


@router.post("/import")
async def import_selected(req: LightweightImportRequest, db: Session = Depends(get_db)):
    """将选品结果批量导入商品库"""
    from app.models import Product
    imported = []

    for item in req.items:
        try:
            product = Product(
                source_url=item.get("url", ""),
                source_platform="1688",
                title_cn=item.get("title_cn", ""),
                price_cny=item.get("price_cny", 0),
                price_rub=item.get("selling_price_rub", 0),
                images=[item.get("image")] if item.get("image") else [],
                category=item.get("category_name", ""),
                weight_kg=item.get("weight_kg", 0),
                package_size=f"{item.get('length_cm', 0)}×{item.get('width_cm', 0)}×{item.get('height_cm', 0)}",
                profit_margin=item.get("profit_margin_pct", 0),
                status="draft",
            )
            db.add(product)
            db.flush()
            imported.append({
                "id": product.id,
                "title_cn": product.title_cn,
                "price_rub": product.price_rub,
                "score": item.get("total_score", 0),
            })
        except Exception as e:
            print(f"[导入失败] {item.get('title_cn', '?')}: {e}")
            continue

    db.commit()
    return {"imported_count": len(imported), "items": imported}


def _check_cookie_available() -> bool:
    """检查Cookie是否可用"""
    from app.services.scraper_1688 import _cached_cookies
    return bool(_cached_cookies and _cached_cookies.strip())


# ============================================================
# Ozon 驱动选品 (v4)
# ============================================================

@router.get("/ozon-keywords")
async def list_ozon_keywords():
    """获取 Ozon 驱动选品的关键词列表"""
    keywords = get_ozon_keywords()
    return {
        "total": len(keywords),
        "keywords": keywords,
    }


@router.post("/ozon-test")
async def test_ozon_connection():
    """测试 Ozon 连接是否正常"""
    from app.services.ozon_market_scanner import test_ozon_connection as test_conn
    result = await test_conn()
    return result


@router.post("/ozon-scan")
async def ozon_scan(
    data: dict,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    启动 Ozon 驱动的选品扫描

    流程: Ozon市场扫描 → 机会识别 → 1688找货 → 真实利润核算 → 评分排序

    请求参数:
    - keywords: 可选, 自定义关键词列表 [{cn, ru, cat}], 不传则用全部
    - keyword_count: 每组扫描关键词数 (默认3)
    - target_margin: 目标利润率 (默认30)
    - exchange_rate: 汇率 (默认12)
    - min_score: 最低评分 (默认50)
    - use_real_1688: 是否真实采集1688 (默认false)
    """
    # 获取设置
    settings = _get_settings(db)
    exchange_rate = float(settings.get("exchange_rate", 12.0))
    target_margin = float(settings.get("default_margin", 30.0)) / 100

    # 请求参数
    custom_keywords = data.get("keywords", [])
    keyword_count = data.get("keyword_count", 3)
    min_score = data.get("min_score", 50)
    use_real_1688 = data.get("use_real_1688", False)

    # 检查 Cookie
    use_cookie = use_real_1688 and _check_cookie_available()

    # 构建关键词列表
    all_keywords = get_ozon_keywords()

    if custom_keywords:
        # 使用自定义关键词
        kw_tuples = [(k["cn"], k.get("ru", k["cn"]), k.get("cat", "default"))
                      for k in custom_keywords]
    else:
        # 从每组取前 keyword_count 个关键词
        from collections import defaultdict
        groups = defaultdict(list)
        for kw in all_keywords:
            groups[kw["group_name"]].append(kw)

        kw_tuples = []
        for group_name, kws in groups.items():
            for kw in kws[:keyword_count]:
                kw_tuples.append((
                    kw["cn_keyword"],
                    kw["ru_keyword"],
                    kw["commission_cat"],
                ))

    task_id = str(uuid.uuid4())[:8]

    background_tasks.add_task(
        start_background_ozon_discovery,
        keywords=kw_tuples,
        target_margin=target_margin,
        exchange_rate=exchange_rate,
        min_score=min_score,
        use_real_1688=use_real_1688,
        use_cookie=use_cookie,
        task_id=task_id,
    )

    return {
        "task_id": task_id,
        "message": f"Ozon驱动选品已启动 (扫描{len(kw_tuples)}个关键词)",
        "mode": "ozon_driven",
        "keywords_count": len(kw_tuples),
        "use_real_1688": use_real_1688,
        "use_cookie": use_cookie,
    }


@router.get("/ozon-scan-status/{task_id}")
async def get_ozon_scan_status(task_id: str):
    """轮询 Ozon 驱动选品扫描进度"""
    status = get_ozon_task_status(task_id)
    if not status:
        return {"status": "not_found", "message": "任务不存在或已过期"}
    return status


def _get_settings(db: Session) -> dict:
    """从数据库获取设置"""
    result = {}
    for key in ["exchange_rate", "default_margin", "default_logistics",
                "ozon_api_key", "ozon_client_id", "cookie_1688"]:
        setting = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        result[key] = setting.value if setting else ""
    return result
