"""插件数据导入服务 — 解析浏览器插件采集的 1688 商品数据，存入 Product 表

PM评审 B2 修复：导入与 AI 补全解耦
- 导入只存原始数据（draft 状态，ai_status=pending）
- AI 补全通过独立端点 POST /api/products/{id}/ai-complete 触发
- 每个 AI 子任务独立执行、可重试

V9.15 修复：导入后自动调用利润引擎计算 price_rub / profit_margin

处理：
  1. 字段标准化（重量 g→kg、尺寸字符串、图片去重）
  2. 存入 Product 表（draft 状态，ai_status=pending）
  3. 自动调用 profit_engine_v2.calc_profit 计算 price_rub / profit_margin
  4. 不触发 AI（AI 补全通过独立端点处理）
"""
import json
import re
from typing import List
from app.database import SessionLocal
from app.models import Product, Settings


def _load_settings_dict(db) -> dict:
    """从 DB 加载系统设置为字典"""
    try:
        return {s.key: s.value for s in db.query(Settings).all()}
    except Exception:
        return {}


def import_products_from_extension(products_data: List[dict], trigger_ai: bool = False) -> dict:
    """主入口：批量导入插件采集的商品（只存数据，不触发 AI）

    Args:
        products_data: 插件采集的商品列表
        trigger_ai: 忽略（保留参数兼容），AI 补全通过独立端点触发

    Returns:
        {
          "success": True,
          "total": N,
          "success_count": M,
          "product_ids": [...],
          "ai_pending": True,   # AI 补全待触发
          "workflows": [{"product_id": 1, "workflow": {...}}],
          "workflow": {...},    # 单商品导入时的快捷字段
          "next_action": {...},  # 单商品导入时的快捷字段
          "errors": [...]
        }
    """
    db = SessionLocal()
    product_ids = []
    errors = []

    # ★ V9.15：预加载系统设置 + 利润引擎
    settings_dict = _load_settings_dict(db)
    from app.services.profit_engine_v2 import calc_profit

    try:
        for idx, pdata in enumerate(products_data):
            try:
                normalized = _normalize_product(pdata)

                # A4 修复：重复导入检测 — source_url 已存在则更新而非新建
                existing = None
                if normalized["source_url"]:
                    existing = db.query(Product).filter(
                        Product.source_url == normalized["source_url"]
                    ).first()

                if existing:
                    # 更新已有商品
                    existing.title_cn = normalized["title_cn"]
                    existing.description_cn = normalized["description_cn"]
                    existing.price_cny = normalized["price_cny"]
                    existing.specs = normalized["specs"]
                    existing.variants = normalized["variants"]
                    existing.images = normalized["images"]
                    existing.category = normalized["category"]
                    existing.weight_kg = normalized["weight_kg"]
                    existing.package_size = normalized["package_size"]
                    existing.barcode = normalized["barcode"]
                    existing.vat = normalized["vat"]
                    existing.needs_eac = normalized["needs_eac"]
                    existing.ai_status = "pending"  # 重新触发 AI 补全
                    existing.status = "draft"
                    # ★ V9.15：重算利润
                    _apply_profit(existing, normalized["price_cny"], normalized["weight_kg"], settings_dict)
                    db.flush()
                    product_ids.append(existing.id)
                else:
                    product = Product(
                        source_url=normalized["source_url"],
                        source_platform="1688",
                        title_cn=normalized["title_cn"],
                        description_cn=normalized["description_cn"],
                        price_cny=normalized["price_cny"],
                        specs=normalized["specs"],
                        variants=normalized["variants"],
                        images=normalized["images"],
                        category=normalized["category"],
                        weight_kg=normalized["weight_kg"],
                        package_size=normalized["package_size"],
                        barcode=normalized["barcode"],
                        vat=normalized["vat"],
                        offer_id=normalized["offer_id"],
                        currency_code="RUB",
                        dimension_unit="mm",
                        weight_unit="g",
                        needs_eac=normalized["needs_eac"],
                        ai_status="pending",
                        status="draft",
                    )
                    # ★ V9.15：计算利润
                    _apply_profit(product, normalized["price_cny"], normalized["weight_kg"], settings_dict)
                    db.add(product)
                    db.flush()
                    product_ids.append(product.id)
            except Exception as e:
                errors.append({"index": idx, "error": str(e)[:200]})

        db.commit()

        from app.services.workflow_state import evaluate_product

        workflows = []
        for product_id in product_ids:
            imported_product = db.query(Product).filter(Product.id == product_id).first()
            if not imported_product:
                continue
            workflows.append({
                "product_id": product_id,
                "workflow": evaluate_product(imported_product).to_dict(),
            })

        response = {
            "success": True,
            "total": len(products_data),
            "success_count": len(product_ids),
            "product_ids": product_ids,
            "ai_pending": True,
            "ai_completed": False,
            "workflows": workflows,
            "errors": errors,
        }
        if len(workflows) == 1:
            response["workflow"] = workflows[0]["workflow"]
            response["next_action"] = workflows[0]["workflow"]["next_action"]
        elif workflows:
            response["next_action"] = {
                "key": "batch_ai_complete",
                "label": "批量 AI 优化",
                "path": "/products",
            }
        return response
    except Exception as e:
        db.rollback()
        return {"success": False, "error": str(e), "total": len(products_data), "success_count": 0}
    finally:
        db.close()


def _apply_profit(product: Product, price_cny: float, weight_kg: float, settings_dict: dict):
    """V9.15：调用利润引擎计算 price_rub / profit_margin 并回写 Product"""
    try:
        result = calc_profit(
            price_cny=float(price_cny or 0),
            weight_kg=float(weight_kg or 0),
            settings=settings_dict,
        )
        product.price_rub = int(result.get("selling_price_rub", 0) or 0)
        # profit_margin 存实际利润率(%)
        product.profit_margin = round(result.get("actual_margin", 0) or 0, 1)
    except Exception as e:
        # 利润计算失败不阻断导入，留空即可
        pass


def _normalize_product(pdata: dict) -> dict:
    """标准化插件采集的字段"""
    weight_g = pdata.get("weight_g", 0) or 0
    weight_kg = round(weight_g / 1000, 3) if weight_g > 0 else 0

    images = pdata.get("images", []) or []
    if isinstance(images, str):
        try:
            images = json.loads(images)
        except json.JSONDecodeError:
            images = [images]
    # 去重 + 剔除采集混入的图标/追踪像素与 Ozon 不收的格式（如 1688 的 15x8 .svg）
    from app.services.image_filter import is_valid_product_image
    seen = set()
    unique_images = []
    for img in images:
        if isinstance(img, str) and is_valid_product_image(img) and img not in seen:
            seen.add(img)
            unique_images.append(img)
    unique_images = unique_images[:10]

    # ★ V9.14 兜底：商品级images为空时，从variants的SKU图中提取
    if not unique_images:
        variants_raw = pdata.get("variants", []) or []
        if isinstance(variants_raw, list):
            for sku in variants_raw:
                if isinstance(sku, dict) and sku.get("image"):
                    img_url = sku["image"]
                    if img_url and img_url not in seen:
                        try:
                            from app.services.image_filter import is_valid_product_image
                            if is_valid_product_image(img_url):
                                seen.add(img_url)
                                unique_images.append(img_url)
                        except ImportError:
                            seen.add(img_url)
                            unique_images.append(img_url)
                if len(unique_images) >= 5:  # 最多取5张SKU图作为商品主图
                    break

    specs = pdata.get("specs", {}) or {}
    if not isinstance(specs, dict):
        specs = {}
    else:
        specs = {str(k)[:50]: str(v)[:200] for k, v in specs.items() if k and v}

    variants = pdata.get("variants", []) or []
    if not isinstance(variants, list):
        variants = []

    price_cny = float(pdata.get("price_cny", 0) or 0)
    price_ladder = pdata.get("price_ladder", []) or []
    if price_ladder and not price_cny:
        prices = [p.get("price", 0) for p in price_ladder if isinstance(p, dict) and p.get("price")]
        if prices:
            price_cny = min(prices)

    # ★ V9.15 修正：price_cny 已由扩展面板算好（含国内运费的全包到手成本）
    # 不再用 variants 裸价覆盖，否则会把运费丢掉（两段运费是独立的：
    #   ① 进价里的运费 = 用户买货时付的国内运费
    #   ② 利润引擎运费 = 发往俄罗斯的国际运费，二者不混）
    # 仅当 price_cny 完全缺失时，才用 variants 最低价兜底

    brand = pdata.get("brand", "") or ""
    if brand and "品牌" not in specs:
        specs["品牌"] = brand

    barcode = pdata.get("barcode", "") or ""

    description_cn = pdata.get("description_cn", "") or ""
    if description_cn and "<" in description_cn:
        description_cn = re.sub(r"<[^>]+>", " ", description_cn)
        description_cn = " ".join(description_cn.split())[:5000]

    # EAC 认证预判
    needs_eac = _predict_eac(pdata)

    # offer_id 生成（如果插件没传）
    offer_id = pdata.get("offer_id", "") or ""

    # vat 预判
    vat = pdata.get("vat", "0") or "0"

    return {
        "source_url": pdata.get("source_url", "") or "",
        "title_cn": (pdata.get("title", "") or "")[:500],
        "description_cn": description_cn,
        "price_cny": round(price_cny, 2),
        "specs": specs,
        "variants": variants,
        "images": unique_images,
        "category": pdata.get("category", "") or "",
        "weight_kg": weight_kg,
        "package_size": pdata.get("package_size", "") or "",
        "barcode": barcode,
        "vat": vat,
        "offer_id": offer_id,
        "needs_eac": needs_eac,
    }


# EAC 认证预判关键词
_EAC_KEYWORDS = [
    "充电器", "电源", "电池", "电器", "电子", "电动", "usb", "蓝牙", "wifi",
    "灯", "灯泡", "led", "电吹风", "剃须刀", "美容仪",
    "儿童", "婴儿", "宝宝", "玩具", "童车", "奶瓶", "童装",
    "餐具", "杯子", "水壶", "保温杯", "饭盒", "厨具", "锅",
    "化妆品", "护肤", "面膜", "口红", "香水",
    "口罩", "体温计", "血压", "医疗",
]


def _predict_eac(pdata: dict) -> bool:
    """根据品类关键词预判是否需要 EAC 认证"""
    text = f"{pdata.get('title', '')} {pdata.get('category', '')} {json.dumps(pdata.get('specs', {}), ensure_ascii=False)}".lower()
    return any(kw in text for kw in _EAC_KEYWORDS)
