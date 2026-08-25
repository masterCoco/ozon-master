"""数据模型"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Text, DateTime, Boolean, JSON, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base


class Product(Base):
    """商品主表 - 从1688采集或手动添加的商品"""
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_url = Column(String(1024), comment="1688原始链接")
    source_platform = Column(String(50), default="1688", comment="来源平台")

    # 原始信息
    title_cn = Column(String(500), comment="中文标题")
    title_ru = Column(String(500), comment="俄语标题(AI生成)")
    description_cn = Column(Text, comment="中文描述")
    description_ru = Column(Text, comment="俄语描述(AI生成)")
    # ★ 翻译字段（供运营审核俄语内容用）
    title_ru_cn = Column(Text, comment="俄语标题的中文翻译(供审核)")
    description_ru_cn = Column(Text, comment="俄语描述的中文翻译(供审核)")
    keywords_cn = Column(Text, comment="关键词的中文翻译(供审核)")
    price_cny = Column(Float, comment="人民币进货价")
    price_rub = Column(Float, comment="卢布售价(AI计算)")

    # 规格
    specs = Column(JSON, comment="规格参数JSON")
    variants = Column(JSON, comment="SKU变体JSON(插件采集原始数据)")
    images = Column(JSON, comment="图片对象数组[{url,source,role,sku_id,created_at}]")
    skus = Column(JSON, comment="SKU维度[{sku_id,name,attrs,cover_url}]")

    # 运营数据
    category = Column(String(200), comment="Ozon类目")
    keywords = Column(Text, comment="关键词")
    weight_kg = Column(Float, comment="重量(kg)")
    package_size = Column(String(100), comment="包装尺寸")

    # Ozon 上品必填字段（PM评审 B1 补全）
    offer_id = Column(String(100), comment="商家SKU(唯一标识)")
    old_price_rub = Column(Float, comment="划线价(卢布)")
    vat = Column(String(10), default="0", comment="增值税率: 0/0.1/0.2")
    currency_code = Column(String(10), default="RUB", comment="货币代码")
    dimension_unit = Column(String(10), default="mm", comment="尺寸单位: mm/cm")
    weight_unit = Column(String(10), default="g", comment="重量单位: g/kg")
    ozon_type_id = Column(Integer, comment="Ozon type_id(商品类目ID)")
    ozon_category_id = Column(Integer, comment="Ozon description_category_id(描述类目ID)")
    barcode = Column(String(50), comment="条码 EAN-13/Code-128")
    ozon_attributes = Column(JSON, comment="Ozon类目必填属性(映射后)")
    needs_eac = Column(Boolean, default=False, comment="是否需要EAC认证")
    ai_status = Column(String(30), default="pending", comment="AI补全状态: pending/running/done/failed")

    # 富内容(Rich Content)相关 —— 2026-08-11 新增
    detail_images = Column(JSON, comment="1688详情页图文块[{url, caption_cn, caption_ru, type}]")
    image_analysis = Column(JSON, comment="05图片分析结果{features,style_tags,target_audience,description,seed_prompt}")
    ai_workbench_state = Column(JSON, comment="AI工作台可恢复检查点")
    rich_content = Column(JSON, comment="已构建的富内容content_blocks JSON(用于预览/重提交)")
    rich_content_status = Column(String(30), default="empty", comment="富内容状态: empty/uploading/audit/passed/failed")

    # 状态追踪
    status = Column(String(30), default="draft", comment="状态: draft/optimized/listed/archived")
    profit_margin = Column(Float, comment="预估利润率")

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    listing_records = relationship("ListingRecord", back_populates="product")


class ListingRecord(Base):
    """上架记录"""
    __tablename__ = "listing_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    ozon_sku = Column(String(100), comment="Ozon SKU")
    ozon_product_id = Column(String(100), comment="Ozon商品ID")
    listing_status = Column(String(30), default="pending", comment="上架状态: pending/success/failed")
    error_message = Column(Text, comment="错误信息")
    listing_data = Column(JSON, comment="提交的完整数据")
    response_data = Column(JSON, comment="Ozon返回数据")
    listed_at = Column(DateTime, comment="上架时间")
    created_at = Column(DateTime, default=datetime.utcnow)

    product = relationship("Product", back_populates="listing_records")


class Supplier(Base):
    """供应商"""
    __tablename__ = "suppliers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), comment="供应商名称")
    url_1688 = Column(String(1024), comment="1688店铺链接")
    rating = Column(Float, comment="评分")
    contact = Column(String(200), comment="联系方式")
    notes = Column(Text, comment="备注")
    created_at = Column(DateTime, default=datetime.utcnow)


class OperationLog(Base):
    """操作日志"""
    __tablename__ = "operation_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    action = Column(String(100), comment="操作类型")
    target_type = Column(String(50), comment="目标类型")
    target_id = Column(Integer, comment="目标ID")
    detail = Column(JSON, comment="详情")
    created_at = Column(DateTime, default=datetime.utcnow)


class Settings(Base):
    """系统设置"""
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    key = Column(String(100), unique=True, comment="设置键")
    value = Column(Text, comment="设置值")
    description = Column(String(200), comment="说明")


class CategoryAttributeCache(Base):
    """Ozon 类目属性 schema 缓存（省 API 额度、避免进页面频繁调用与限流）

    以 (description_category_id, type_id) 为维度缓存该类目的全部 characteristic。
    """
    __tablename__ = "category_attribute_cache"

    id = Column(Integer, primary_key=True, autoincrement=True)
    category_id = Column(Integer, comment="Ozon description_category_id", index=True)
    type_id = Column(Integer, comment="Ozon type_id(商品类型ID)", index=True)
    schema_json = Column(JSON, comment="该类目全部属性数组(Ozon 原始返回)")
    fetched_at = Column(DateTime, default=datetime.utcnow, comment="拉取时间")

    __table_args__ = (
        # 同一 (category_id, type_id) 只保留一份缓存
        {"sqlite_autoincrement": False},
    )


class SourcingTask(Base):
    """自动化选品任务 — 定时扫描 Ozon 市场 + 可配置评分卡"""
    __tablename__ = "sourcing_tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), comment="任务名称")
    keywords = Column(JSON, comment="中文关键词数组，如 ['手机壳','发饰头绳']")
    schedule_type = Column(String(20), default="cron", comment="cron/interval/manual")
    schedule_config = Column(JSON, comment="cron:{hour,minute,day_of_week} / interval:{hours,minutes}")
    scorecard_key = Column(String(100), default="sourcing_scorecard", comment="settings 表评分卡键，支持任务级覆盖")
    enabled = Column(Boolean, default=True, comment="是否纳入定时调度（用户开关）")
    status = Column(String(30), default="active", comment="active/running/degraded/failed（最近一次运行结果）")
    degraded = Column(Boolean, default=False, comment="本次运行是否降级（Ozon 成功但 1688 缺失）")
    last_run_at = Column(DateTime, comment="上次运行时间")
    last_run_status = Column(String(30), comment="success/degraded/failed")
    last_error = Column(Text, comment="错误信息")
    next_run_at = Column(DateTime, comment="预计下次运行（由调度器回写）")
    total_candidates = Column(Integer, default=0, comment="累计候选数")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 索引
    __table_args__ = (
        Index("ix_sourcing_tasks_enabled", "enabled"),
        Index("ix_sourcing_tasks_status", "status"),
    )


class CandidateProduct(Base):
    """候选品库 — 评分后的 Ozon 商品候选"""
    __tablename__ = "candidate_products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, ForeignKey("sourcing_tasks.id"), comment="来源任务")
    keyword_cn = Column(String(100), comment="命中的中文关键词")
    keyword_ru = Column(String(100), comment="实际搜索用的俄语词")
    ozon_product_id = Column(String(100), comment="Ozon 稳定 ID（从 product_url 提取，或 url:<md5> 兜底）")
    ozon_product_url = Column(String(1024), comment="Ozon 商品链接")
    title = Column(String(500), comment="商品标题")
    price_rub = Column(Float, comment="Ozon 售价(RUB)")
    old_price_rub = Column(Float, comment="划线价(RUB)")
    rating = Column(Float, comment="评分")
    review_count = Column(Integer, comment="评价数（销量近似）")
    image_url = Column(String(1024), comment="主图")
    seller = Column(String(200), comment="卖家")
    market_median_rub = Column(Float, comment="该关键词市场中位价")
    competition_level = Column(String(20), comment="high/medium/low")
    demand_level = Column(String(20), comment="very_high/high/medium/low")
    source = Column(String(30), comment="ozon_real/ozon_regex/failed")
    data_confidence = Column(Float, comment="数据可信度 0.95/0.75/0.0（仅来自真实扫描）")
    score = Column(Float, comment="加权评分 0-100")
    score_breakdown = Column(JSON, comment="{competition,price_gap,demand,rating,profit_margin,total}")
    profit_margin_pct = Column(Float, comment="预估利润率%（需 1688，缺失为 NULL）")
    profit_data = Column(JSON, comment="1688 利润核算明细（缺失为 NULL）")
    data_source = Column(String(30), default="ozon_only", comment="ozon_only / ozon_1688 / seed_fallback")
    status = Column(String(30), default="new", comment="new/confirmed/converted/rejected/archived")
    product_id = Column(Integer, ForeignKey("products.id"), comment="一键建商品后关联的 Product.id")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 索引
    __table_args__ = (
        Index("ix_candidate_task_id", "task_id"),
        Index("ix_candidate_status", "status"),
        Index("ix_candidate_score", "score"),            # 看板按分排序
        Index("ix_candidate_keyword", "keyword_cn"),
        # 去重唯一键：同一关键词下同一 Ozon 商品只存一条（重扫=更新）
        UniqueConstraint("keyword_cn", "ozon_product_id", name="uq_candidate_kw_ozon"),
    )


class ImageGenLog(Base):
    """生图花费埋点（对账）：每次生图事件落库，区分真实生图 / 缓存复用 / 预检拦截 / 失败。

    用途：让用户对「花了多少额度」有数、能定位最贵的一次，并证明缓存/预检确实省了钱。
    """

    __tablename__ = "image_gen_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, index=True, comment="商品ID")
    event_type = Column(String(30), comment="generate/cache_hit/precheck_block")
    model = Column(String(50), comment="生图模型")
    resolution = Column(String(10), comment="分辨率 1K/2K/4K")
    size = Column(String(20), comment="尺寸")
    fidelity = Column(String(20), comment="保真度")
    use_reference = Column(Boolean, default=False, comment="是否图生图(有参考图)")
    n_requested = Column(Integer, default=0, comment="请求张数")
    n_generated = Column(Integer, default=0, comment="实际生成/复用张数")
    cached_count = Column(Integer, default=0, comment="缓存复用张数")
    duration_ms = Column(Integer, default=0, comment="耗时(毫秒)")
    success = Column(Boolean, default=True, comment="是否成功")
    error_type = Column(String(30), comment="错误类型: quota/invalid_param/timeout/auth/empty_title/no_reference/precheck")
    error_msg = Column(String(500), comment="错误详情")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
