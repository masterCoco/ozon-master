"""Pydantic请求/响应模型"""
import json
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, model_validator


# ====== 商品 ======
class ProductCreate(BaseModel):
    source_url: Optional[str] = None
    title_cn: str
    description_cn: Optional[str] = None
    price_cny: Optional[float] = None
    price_rub: Optional[float] = None
    images: Optional[list] = None  # 支持字符串数组或对象数组[{url,source,role,sku_id}]
    specs: Optional[dict] = None
    variants: Optional[List[dict]] = None
    skus: Optional[list] = None  # SKU维度[{sku_id,name,attrs,cover_url}]
    category: Optional[str] = None
    weight_kg: Optional[float] = None
    package_size: Optional[str] = None
    profit_margin: Optional[float] = None
    keywords: Optional[str] = None
    status: Optional[str] = None


class ProductUpdate(BaseModel):
    """PM 第三轮 P0 修复：补全所有字段，否则审核弹窗的修改都丢"""
    title_ru: Optional[str] = None
    description_ru: Optional[str] = None
    price_rub: Optional[float] = None
    category: Optional[str] = None
    keywords: Optional[str] = None
    status: Optional[str] = None
    profit_margin: Optional[float] = None
    weight_kg: Optional[float] = None
    package_size: Optional[str] = None
    # PM P0-2 修复：以下字段之前丢失，导致审核弹窗的修改无法保存
    offer_id: Optional[str] = None
    ozon_category_id: Optional[int] = None
    ozon_type_id: Optional[int] = None
    vat: Optional[str] = None
    barcode: Optional[str] = None
    old_price_rub: Optional[float] = None
    dimension_unit: Optional[str] = None
    weight_unit: Optional[str] = None
    images: Optional[list] = None
    skus: Optional[list] = None
    ozon_attributes: Optional[dict] = None
    detail_images: Optional[list] = None  # 1688详情页图文块，供富内容使用


class ProductResponse(BaseModel):
    id: int
    source_url: Optional[str]
    source_platform: Optional[str]
    title_cn: Optional[str]
    title_ru: Optional[str]
    description_cn: Optional[str]
    description_ru: Optional[str]
    price_cny: Optional[float]
    price_rub: Optional[float]
    images: Optional[list]
    specs: Optional[dict]
    variants: Optional[list]
    skus: Optional[list]
    category: Optional[str]
    keywords: Optional[str]
    weight_kg: Optional[float]
    package_size: Optional[str]
    status: str
    profit_margin: Optional[float]
    # PM P0 修复：以下字段之前从响应过滤掉，导致前端看不到自己刚保存的值
    offer_id: Optional[str] = None
    old_price_rub: Optional[float] = None
    vat: Optional[str] = None
    currency_code: Optional[str] = None
    dimension_unit: Optional[str] = None
    weight_unit: Optional[str] = None
    ozon_type_id: Optional[int] = None
    ozon_category_id: Optional[int] = None
    barcode: Optional[str] = None
    ozon_attributes: Optional[dict] = None
    needs_eac: Optional[bool] = None
    ai_status: Optional[str] = None
    detail_images: Optional[list] = None
    rich_content_status: Optional[str] = None
    # ★ V9.16 中文翻译字段（供前端书页式预览右侧显示）
    title_ru_cn: Optional[str] = ""
    description_ru_cn: Optional[str] = ""
    keywords_cn: Optional[str] = ""
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _normalize_images_and_skus(self):
        """兼容旧数据：images 字符串数组 → 对象数组；skus 补默认空数组"""
        imgs = self.images
        if imgs:
            if isinstance(imgs, str):
                try:
                    imgs = json.loads(imgs)
                except Exception:
                    imgs = [imgs]
            if isinstance(imgs, list):
                normalized = []
                for i in imgs:
                    if isinstance(i, str):
                        normalized.append({"url": i, "source": "unknown", "role": None, "sku_id": None})
                    elif isinstance(i, dict) and i.get("url"):
                        i.setdefault("source", "unknown")
                        i.setdefault("role", None)
                        i.setdefault("sku_id", None)
                        normalized.append(i)
                imgs = normalized
            self.images = imgs
        else:
            self.images = []
        if not self.skus:
            self.skus = []
        return self

    class Config:
        from_attributes = True


class ProductListResponse(BaseModel):
    total: int
    items: List[ProductResponse]


# ====== 采集 ======
class SourceRequest(BaseModel):
    keyword: str
    page: int = 1
    min_price: Optional[float] = None
    max_price: Optional[float] = None
    use_real: bool = False
    use_cookie: bool = False


class SourceDetailRequest(BaseModel):
    url: str
    use_cookie: bool = True   # 默认尝试用已配置的 1688 Cookie（降低反爬概率）
    use_cdp: bool = False     # 优先用 CDP 连接本机已登录的真实 Chrome 采集（全量数据，绕过反爬）


# ====== AI优化 ======
class AIOptimizeRequest(BaseModel):
    product_id: int
    target_margin: float = 30.0  # 目标利润率%
    logistics_cost: float = 500.0  # 预估物流成本(卢布)


class AIOptimizeResponse(BaseModel):
    success: Optional[bool] = None
    product_id: int
    title_ru: str
    description_ru: str
    price_rub: float
    keywords: str
    profit_margin: float
    method: Optional[str] = None
    # ★ V9.16 中文翻译字段（供运营审核俄语内容）
    title_ru_cn: Optional[str] = ""
    description_ru_cn: Optional[str] = ""
    keywords_cn: Optional[str] = ""


# ====== 上架 ======
class ListingRequest(BaseModel):
    product_id: int


class ListingBatchRequest(BaseModel):
    product_ids: List[int]


class ListingResponse(BaseModel):
    id: int
    product_id: int
    ozon_sku: Optional[str]
    listing_status: str
    error_message: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


# ====== 设置 ======
class SettingsUpdate(BaseModel):
    ai_api_key: Optional[str] = None
    ai_model: Optional[str] = None
    ai_api_host: Optional[str] = None
    exchange_rate: Optional[float] = None
    ozon_api_key: Optional[str] = None
    ozon_client_id: Optional[str] = None
    ozon_currency: Optional[str] = None
    default_margin: Optional[float] = None
    default_logistics: Optional[float] = None
    cookie_1688: Optional[str] = None
    first_mile_method: Optional[str] = None
    logistics_zone: Optional[str] = None
    packaging_cost_rub: Optional[float] = None
    ad_budget_pct: Optional[float] = None
    return_loss_pct: Optional[float] = None
    apimart_api_key: Optional[str] = None
    apimart_proxy: Optional[str] = None
    oss_access_key_id: Optional[str] = None
    oss_access_key_secret: Optional[str] = None
    oss_bucket_name: Optional[str] = None
    oss_endpoint: Optional[str] = None
    # 利润计算参数（严格对齐截图表格 2026-08-12）
    per_item_commission_base: Optional[float] = None    # ③ 佣金基数
    commission_exchange_rate: Optional[float] = None     # ③ 佣金汇率
    base_freight: Optional[float] = None                # ④ 起运价
    weight_freight_rate: Optional[float] = None         # ⑤ 费率(元/克)
    commission_pct: Optional[float] = None              # ⑦ 平台佣金
    return_loss_pct: Optional[float] = None             # ⑧ 退货损耗
    coupon_pct: Optional[float] = None                  # ⑨ 优惠券
    ad_budget_pct: Optional[float] = None               # ⑩ 推广费
    target_margin_pct: Optional[float] = None           # ⑪ 利润率
    cny_to_rub_rate: Optional[float] = None             # 兼容旧字段
    rub_conversion_divisor: Optional[float] = None       # ⑬ 除数
    # 公式预览示例值
    purchase_price_example: Optional[float] = None   # ① 示例进货价
    weight_g_example: Optional[float] = None         # ② 示例重量(g)


class SettingsResponse(BaseModel):
    exchange_rate: float = 12.0
    default_margin: float = 30.0
    default_logistics: float = 500.0
    ozon_api_key: str = ""
    ozon_client_id: str = ""
    ozon_currency: str = "RUB"
    ai_api_key: str = ""
    ai_model: str = "qwen-plus"
    ai_api_host: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    cookie_1688: str = ""
    first_mile_method: str = "air_economy"
    logistics_zone: str = "zone_1"
    packaging_cost_rub: float = 15.0
    ad_budget_pct: float = 5.0
    return_loss_pct: float = 4.0
    apimart_api_key: str = ""
    apimart_proxy: str = ""
    oss_access_key_id: str = ""
    oss_access_key_secret: str = ""
    oss_bucket_name: str = "aabbcc-112233"
    oss_endpoint: str = "oss-cn-beijing.aliyuncs.com"
    # 利润计算参数（对齐截图）
    per_item_commission_base: float = 15.0        # ③
    commission_exchange_rate: float = 0.0935      # ③
    base_freight: float = 3.12                    # ④
    weight_freight_rate: float = 0.028           # ⑤ 费率(元/克)
    commission_pct: float = 12.0                  # ⑦
    return_loss_pct: float = 4.0                  # ⑧
    coupon_pct: float = 0.0                       # ⑨
    ad_budget_pct: float = 5.0                    # ⑩
    target_margin_pct: float = 25.0               # ⑪
    cny_to_rub_rate: float = 11.0                 # 兼容
    rub_conversion_divisor: float = 0.09           # ⑬
    # 公式预览示例值
    purchase_price_example: float = 7.35           # ① 示例进货价
    weight_g_example: float = 87                   # ② 示例重量(g)


# ====== 轻小件自动选品 ======
class LightweightScanRequest(BaseModel):
    category_ids: Optional[List[str]] = None  # 指定品类ID列表，为空则扫描全部
    items_per_category: int = 3
    target_margin: float = 0.30
    exchange_rate: float = 12.0
    min_score: int = 50
    use_real: bool = False  # 是否尝试百度搜索获取真实标题


class LightweightImportRequest(BaseModel):
    items: List[dict]  # 要导入的商品列表（含完整字段）
