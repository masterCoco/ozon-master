"""系统设置路由"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Settings as SettingsModel
from app.schemas import SettingsUpdate, SettingsResponse

router = APIRouter(prefix="/api/settings", tags=["系统设置"])


DEFAULT_SETTINGS = {
    "exchange_rate": "12.0",
    "default_margin": "30.0",
    "default_logistics": "500.0",
    "ozon_api_key": "",
    "ozon_client_id": "",
    # Ozon 合同结算货币。中国卖家合同通常为 CNY，俄罗斯本地卖家为 RUB。
    # 非 RUB 合同时，上架价格会自动按 exchange_rate 换算成合同货币再提交。
    "ozon_currency": "RUB",
    "ai_api_key": "",
    "ai_model": "qwen-plus",
    "ai_api_host": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "cookie_1688": "",
    "packaging_cost_rub": "15.0",
    "ad_budget_pct": "5.0",
    "return_loss_pct": "3.0",
    # OSS 上传配置（AI 生图走 Opus, 生成的图托管到 OSS 供 Ozon 访问）
    "oss_access_key_id": "",
    "oss_access_key_secret": "",
    "oss_bucket_name": "aabbcc-112233",
    "oss_endpoint": "oss-cn-beijing.aliyuncs.com",
    # ---- 利润计算参数（严格对齐截图表格 2026-08-12）----
    # ③ 每件佣金
    "per_item_commission_base": "15.0",        # 佣金基数
    "commission_exchange_rate": "0.0935",      # 佣金汇率系数
    # ④⑤ 运费
    "base_freight": "3.37",                    # 运费起运价(元)（固定）
    "weight_freight_rate": "0.028",           # 重量费率(元/克)
    # ⑦~⑩ 扣项费率
    "commission_pct": "12.0",                  # 平台佣金(%)
    "return_loss_pct": "4.0",                  # 退货损耗(%)
    "coupon_pct": "0.0",                       # 优惠券(%)
    "ad_budget_pct": "5.0",                    # 推广费(%)
    # ⑪⑬
    "target_margin_pct": "25.0",              # 目标利润率(%)
    "cny_to_rub_rate": "11.0",                # 兼容旧字段
    "rub_conversion_divisor": "0.09",          # P(元)→P(卢布) 除数
    # 公式预览示例值（前端默认，不存DB也返回）
    "purchase_price_example": "7.35",           # ① 示例进货价(元)
    "weight_g_example": "87",                   # ② 示例重量(g)
    # Opus AI 工作台 (wawapii.com 中转站, Claude 系列模型)
    "opus_api_key": "",
    "opus_base_url": "https://wawapii.com/v1",
    # 生图中转站 (visionary.beer, 异步任务模式; 与 Opus 互相独立)
    "image_api_key": "",
    "image_base_url": "https://api.visionary.beer/v1",
    # 默认生图模型：nano-banana-pro（基于 Gemini 图像编辑，对「保持同一件产品」还原度明显
    # 优于 gpt-image-2 的纯文生图倾向）。有参考图时 pick_reference_model 也会把 gpt-image-2
    # 升级到它；此处直接设为默认，纯文生图场景同样受益。注意 nano-banana-pro 仅支持 2K/4K，
    # 分辨率会被 normalize_resolution 自动抬到 2K，不另发 1K 以免 100% 失败。
    "image_model": "nano-banana-pro",
    # 视觉分析中转站 (默认与文本共用 wawapii; 留空则回退 opus_*)
    "vision_api_key": "",
    "vision_base_url": "",
}

FLOAT_KEYS = {
    "exchange_rate", "default_margin", "default_logistics", "packaging_cost_rub",
    "ad_budget_pct", "return_loss_pct",
    # 利润计算（对齐截图）
    "per_item_commission_base", "commission_exchange_rate", "base_freight",
    "weight_freight_rate", "commission_pct", "return_loss_pct", "coupon_pct",
    "target_margin_pct", "cny_to_rub_rate", "rub_conversion_divisor",
    # 公式预览示例
    "purchase_price_example", "weight_g_example",
}


@router.get("", response_model=SettingsResponse)
def get_settings(db: Session = Depends(get_db)):
    """获取当前设置"""
    result = {}
    for key, default in DEFAULT_SETTINGS.items():
        setting = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        # DB 有记录但值为空/null 时，回退到代码默认值
        if setting and setting.value not in (None, '', 'null', 'None'):
            if key in FLOAT_KEYS:
                result[key] = float(setting.value)
            else:
                result[key] = setting.value
        else:
            result[key] = float(default) if key in FLOAT_KEYS else default
    return SettingsResponse(**result)


@router.put("")
def update_settings(data: dict, db: Session = Depends(get_db)):
    """更新设置"""
    from app.services.scraper_1688 import set_1688_cookies
    
    for key, value in data.items():
        if value is None:
            continue
        setting = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        if setting:
            setting.value = str(value)
        else:
            db.add(SettingsModel(key=key, value=str(value), description=f"Auto-set: {key}"))
    
    db.commit()
    
    # 如果更新了Cookie，立刻注入采集引擎
    if "cookie_1688" in data and data["cookie_1688"]:
        set_1688_cookies(data["cookie_1688"])
    
    return {"message": "设置已更新"}
