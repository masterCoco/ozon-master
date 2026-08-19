"""1688商品采集路由 - 兼容新版采集引擎"""
from fastapi import APIRouter, Query, Request, Depends
from sqlalchemy.orm import Session
from app.schemas import SourceRequest, SourceDetailRequest
from app.services.scraper_1688 import search_1688
from app.services.scrape_tasks import start_scrape_task, get_task_status, list_tasks
from app.services.logistics_calculator import estimate_package_size, calc_total_logistics, get_commission_rate
from app.database import get_db
from app.models import Settings

router = APIRouter(prefix="/api/sourcing", tags=["1688采集"])


@router.post("/search")
async def search_products(req: SourceRequest):
    """搜索1688商品 — 默认用 httpx 抓真实搜索页(图片+价格)"""
    result = await search_1688(req.keyword, req.page, req.min_price, req.max_price, req.use_real, req.use_cookie)
    return {
        "keyword": req.keyword,
        "page": req.page,
        "total": result["total"],
        "source": result["source"],
        "items": result["items"]
    }


@router.post("/search-real")
async def search_real(req: SourceRequest):
    """启动后台真实采集"""
    task_id = await start_scrape_task(req.keyword, req.page, req.min_price, req.max_price)
    return {
        "message": "真实采集任务已启动，请轮询结果",
        "task_id": task_id,
        "keyword": req.keyword,
    }


@router.get("/task/{task_id}")
async def task_status(task_id: str):
    status = get_task_status(task_id)
    if status is None:
        return {"error": "任务不存在", "task_id": task_id}
    return status


@router.get("/tasks")
async def all_tasks():
    return {"tasks": list_tasks()}


@router.post("/detail")
async def product_detail(req: SourceDetailRequest, db: Session = Depends(get_db)):
    """获取1688商品详情 — 抓取运费/规格/起批量/重量/SKU等

    use_cdp=True 时优先用本机已登录的真实 Chrome（CDP）采集，拿全量数据且绕过反爬；
    否则走 httpx/Playwright。
    """
    from app.services.scraper_1688 import fetch_offer_detail, fetch_offer_detail_cdp

    cookie_str = None
    if req.use_cookie:
        # 从系统设置读取已配置的 1688 Cookie
        row = db.query(Settings).filter(Settings.key == "cookie_1688").first()
        if row and row.value:
            cookie_str = row.value

    if req.use_cdp:
        detail = await fetch_offer_detail_cdp(req.url)
        return detail

    detail = await fetch_offer_detail(req.url, cookie=cookie_str)
    return detail


@router.post("/import-raw")
async def import_raw(req: Request):
    """解析用户从 1688 详情页粘贴的 JSON 数据（绕过反爬的直采通道）。

    用户在真实浏览器里拿到完整数据后复制成 JSON 粘进系统，
    服务端只做解析，不发起任何对 1688 的请求。
    """
    import json as _json
    try:
        body = await req.json()
    except Exception:
        return {"success": False, "error": "请求体不是合法 JSON"}
    raw = body.get("raw", "")
    from app.services.scraper_1688 import _parse_pasted_json
    return _parse_pasted_json(raw)


@router.get("/cdp-status")
async def cdp_status():
    """探测本机 Chrome 远程调试端口是否可用（用于前端显示 CDP 连接状态）。

    直接 HTTP 请求 DevTools 的 /json/version 端点，比启动 Playwright 更轻量。
    """
    import httpx
    cdp_url = "http://127.0.0.1:9222"
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{cdp_url}/json/version")
            if resp.status_code == 200:
                info = resp.json()
                return {
                    "connected": True,
                    "browser": info.get("Browser", "Chrome"),
                    "cdp_url": cdp_url,
                    "message": "已连接本机Chrome，可启用CDP采集"
                }
    except Exception:
        pass
    return {
        "connected": False,
        "cdp_url": cdp_url,
        "message": "未检测到Chrome调试端口，请按指引启动 chrome.exe --remote-debugging-port=9222"
    }



@router.post("/calc-profit")
async def calc_profit(req: Request):
    """
    计算选品利润：根据关键词+进货价，自动估算包装/物流/佣金/售价/利润率
    完整成本结构：
      ① 1688进价(¥→₽)
      ② 1688国内运费(¥→₽) — 商家发到中转仓/集运仓
      ③ 头程运费(中国→俄罗斯)
      ④ 尾程派送(Ozon仓库→俄罗斯买家)
      ⑤ Ozon佣金(售价×佣金率)
      ⑥ 目标利润率30%
    """
    import json as _json
    data = _json.loads(await req.body())
    keyword = data.get("keyword", "")
    price_cny = data.get("price_cny", 0)
    title = data.get("title", keyword)
    shipping_cny = float(data.get("shipping_cny", 0))
    weight_g = float(data.get("weight_g", 0))
    length_cm_in = float(data.get("length_cm", 0))
    width_cm_in = float(data.get("width_cm", 0))
    height_cm_in = float(data.get("height_cm", 0))
    channel = data.get("channel", "")  # Ozon Partner 渠道: epacket/gbs/hecny/unitrade/cdek/economy

    # 1. 根据关键词估算包装尺寸和重量（前端传入优先）
    if weight_g > 0:
        weight_kg = weight_g / 1000.0
        pkg = {"estimated_weight_kg": weight_kg, "length_cm": 15, "width_cm": 10, "height_cm": 3, "source": "用户输入"}
    else:
        pkg = estimate_package_size(keyword, 0.08)
        weight_kg = pkg["estimated_weight_kg"]

    length_cm = length_cm_in if length_cm_in > 0 else pkg["length_cm"]
    width_cm = width_cm_in if width_cm_in > 0 else pkg["width_cm"]
    height_cm = height_cm_in if height_cm_in > 0 else pkg["height_cm"]

    # 2. 计算完整物流成本（支持渠道模式）
    logistics = calc_total_logistics(
        weight_kg=weight_kg,
        length_cm=length_cm,
        width_cm=width_cm,
        height_cm=height_cm,
        channel=channel,
    )

    # 3. 获取佣金率
    commission_rate = get_commission_rate(keyword)

    # 4. 汇率（默认12）
    exchange_rate = 12.0
    cost_rub = price_cny * exchange_rate
    # 1688 国内运费转卢布
    shipping_rub = round(shipping_cny * exchange_rate, 2)
    logistics_rub = logistics["total_logistics_rub"]
    commission_rub = 0  # 先不算，卖出去再扣

    # 5. 目标利润率30%，倒推售价（总成本包含 1688运费）
    target_margin = 0.30
    total_cost = cost_rub + shipping_rub + logistics_rub
    selling_price_rub = round(total_cost / (1 - target_margin - commission_rate), 0)
    if selling_price_rub < 100:
        selling_price_rub = 100  # 最低售价

    # 6. 算实际利润
    commission_rub = round(selling_price_rub * commission_rate, 2)
    gross_profit = round(selling_price_rub - total_cost - commission_rub, 2)
    actual_margin = round(gross_profit / selling_price_rub * 100, 1) if selling_price_rub > 0 else 0

    return {
        "success": True,
        "input": {"keyword": keyword, "price_cny": price_cny, "shipping_cny": shipping_cny},
        "package": {
            "weight_kg": weight_kg,
            "weight_g": int(weight_kg * 1000),
            "length_cm": length_cm,
            "width_cm": width_cm,
            "height_cm": height_cm,
            "package_size": f"{length_cm}x{width_cm}x{height_cm}",
            "estimate_source": pkg.get("source", "默认估算"),
        },
        "shipping": {
            "cny": shipping_cny,
            "rub": shipping_rub,
            "note": "1688国内运费（商家→中转仓）",
        },
        "logistics": {
            "total_rub": logistics_rub,
            "first_mile_rub": logistics.get("first_mile", {}).get("cost_rub", 0),
            "last_mile_rub": logistics.get("last_mile", {}).get("total_delivery_rub", 0),
            "is_lightweight": logistics.get("is_lightweight", False),
            "channel_mode": logistics.get("channel_mode", False),
            "channel_used": channel or "传统分段",
            "all_channels": logistics.get("all_channels", []),
        },
        "cost_breakdown": {
            "cost_cny": price_cny,
            "cost_rub": cost_rub,
            "shipping_rub": shipping_rub,
            "logistics_rub": logistics_rub,
            "commission_rate": round(commission_rate * 100, 1),
            "commission_rub": commission_rub,
            "total_cost_rub": round(total_cost + commission_rub, 2),
        },
        "pricing": {
            "selling_price_rub": int(selling_price_rub),
            "target_margin_pct": target_margin * 100,
            "actual_profit_rub": gross_profit,
            "actual_margin_pct": actual_margin,
            "roi_pct": round(gross_profit / total_cost * 100, 1) if total_cost > 0 else 0,
        },
    }


@router.post("/calc-sku-profits")
async def calc_sku_profits(req: Request, db: Session = Depends(get_db)):
    """批量按 SKU 计算利润（利润引擎 v2）—— 前端传每个 SKU 的「进价 + 克重」反推定价与利润。

    产品原则：定价/利润完全由用户手填的（进货价 + 克重）驱动，不用 1688 爬来的价格。

    入参：
      {
        "items": [ {"price_cny": 7.35, "weight_g": 87}, ... ],   # 每个 SKU 的独立进价与克重
        "overrides": { ... 可选临时参数 }                          # 不落库的 what-if 试算
      }
    出参：
      { "success": true, "results": [ <calc_profit 完整返回>, ... ] }
        calc_profit 返回含：purchase_price_cny / weight_g / cost_price_cny /
        selling_price_cny / selling_price_rub / profit_cny / profit_rub / actual_margin_pct 等
    """
    import json as _json
    from app.services.profit_engine_v2 import calc_profit

    data = _json.loads(await req.body())
    items = data.get("items", []) or []
    overrides = data.get("overrides")

    # 读取系统设置（费率参数），与 v2 引擎同口径
    settings = {s.key: s.value for s in db.query(Settings).all()}

    results = []
    for it in items:
        price = float(it.get("price_cny", 0) or 0)
        weight_g = float(it.get("weight_g", 0) or 0)
        try:
            r = calc_profit(price, weight_g / 1000.0, settings, overrides)
        except Exception as e:
            r = {"error": str(e)[:200], "purchase_price_cny": price, "weight_g": weight_g}
        results.append(r)

    return {"success": True, "results": results}
