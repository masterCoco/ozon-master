"""利润计算引擎 v2 — 严格对齐用户截图表格（2026-08-12 晚）

截图公式体系（全人民币成本，最终转卢布售价）：
  ① 进货价（元）    = price_cny
  ② 重量（g）       = weight_kg * 1000
  ③ 每件佣金（元）  = per_item_commission_base * commission_exchange_rate
                       （基数×汇率，如 15 × 0.0935 = 1.4025，确定值）
  ④ 运费起运价（元） = base_freight  （固定，如 3.12）
  ⑤ 运费（元）      = base_freight + weight_g * weight_freight_rate
                       （起运价 + 克重×费率元/克，如 3.37 + 87×0.028 = 5.806）
  ⑥ 成本价（元）    = ① + ③ + ④ + ⑤
  ⑦ 平台佣金（%）   = commission_pct  （确定，如 12%）
  ⑧ 退货损耗（%）   = return_loss_pct  （退货数据，如 4%）
  ⑨ 优惠券（%）     = coupon_pct  （保发佣，如 0%）
  ⑩ 推广费（%）     = ad_budget_pct  （保知和，如 5%）
  ⑪ 目标利润率（%） = target_margin_pct  （自定支，如 8/20/30/50）
  ⑫ P（元）         = ⑥成本 / (1 - ⑦% - ⑧% - ⑨% - ⑩% - ⑪%)   [除销售价]
  ⑬ P（卢布）       = P(元) / rub_conversion_divisor  （默认÷0.09）[除销售价]
  利润（元）         = P(元) - ⑥成本 - P(元)×(⑦+⑧+⑨+⑩)%
  利润（卢布）       = 利润(元) / rub_conversion_divisor

所有费率参数均可通过系统设置调整。
"""

from typing import Optional, Dict, Any


# 默认参数（与用户截图表格一致）
DEFAULT_PROFIT_CONFIG = {
    # ③ 每件佣金
    "per_item_commission_base": 15.0,        # 佣金基数（默认15）
    "commission_exchange_rate": 0.0935,      # 佣金汇率系数（默认0.0935）
    # ④⑤ 运费
    "base_freight": 3.37,                    # 运费起运价(元)（固定）
    "weight_freight_rate": 0.028,           # 重量费率(元/克)
    # ⑦~⑩ 扣项费率
    "commission_pct": 12.0,                  # 平台佣金(%)
    "return_loss_pct": 4.0,                  # 退货损耗(%)
    "coupon_pct": 0.0,                       # 优惠券(%)
    "ad_budget_pct": 5.0,                    # 推广费(%)
    # ⑪ 目标
    "target_margin_pct": 25.0,              # 目标利润率(%)
    # ⑬ 换算
    "cny_to_rub_rate": 11.0,                # 兼容旧字段：CNY→RUB乘数
    "rub_conversion_divisor": 0.09,          # P(元)→P(卢布) 除数（默认0.09）
}


def _cfg(settings: Dict[str, Any], key: str, fallback: float) -> float:
    """从设置字典取值，缺省用 fallback"""
    val = settings.get(key)
    if val is None:
        return fallback
    try:
        return float(val)
    except (TypeError, ValueError):
        return fallback


def calc_profit(
    price_cny: float,
    weight_kg: float,
    settings: Optional[Dict[str, Any]] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> dict:
    """计算单个商品完整利润明细（v2 公式 — 对齐截图）

    Args:
        price_cny: 进货价(元) → ①
        weight_kg: 重量(kg)，内部转克 → ②
        settings: 系统设置字典（从 DB Settings 表读取）
        overrides: 临时覆盖参数（不落库，用于what-if试算）

    Returns:
        完整利润明细字典，含所有中间步骤（①~⑬ + 利润）
    """
    if settings is None:
        settings = {}

    # 合并覆盖
    cfg = dict(DEFAULT_PROFIT_CONFIG)
    if overrides:
        cfg.update(overrides)

    # ---- 从 settings 取值 ----
    comm_base = _cfg(settings, "per_item_commission_base", cfg["per_item_commission_base"])
    comm_exrate = _cfg(settings, "commission_exchange_rate", cfg["commission_exchange_rate"])
    base_freight = _cfg(settings, "base_freight", cfg["base_freight"])
    wt_rate = _cfg(settings, "weight_freight_rate", cfg["weight_freight_rate"])
    commission = _cfg(settings, "commission_pct", cfg["commission_pct"])
    return_loss = _cfg(settings, "return_loss_pct", cfg["return_loss_pct"])
    coupon = _cfg(settings, "coupon_pct", cfg["coupon_pct"])
    ad_budget = _cfg(settings, "ad_budget_pct", cfg["ad_budget_pct"])
    margin = _cfg(settings, "target_margin_pct", cfg["target_margin_pct"])
    cny2rub = _cfg(settings, "cny_to_rub_rate", cfg["cny_to_rub_rate"])
    rub_div = _cfg(settings, "rub_conversion_divisor", cfg.get("rub_conversion_divisor", 0.09))
    use_division = rub_div > 0

    # ---- ① 进货价 ----
    purchase_price = float(price_cny or 0)

    # ---- ② 重量(g) ----
    weight_g = float(weight_kg or 0) * 1000

    # ---- ③ 每件佣金(元) = 基数 × 汇率 ----
    per_item_commission = round(comm_base * comm_exrate, 4)

    # ---- ④ 运费起运价(元)（固定）----
    # (就是 base_freight 本身)

    # ---- ⑤ 重量运费(元) = 重量(g) × 费率(元/克)（不含起运价，避免与④重复）----
    weight_freight = round(weight_g * wt_rate, 3)

    # ---- ⑥ 成本价(元) = ① + ③ + ④ + ⑤ ----
    # ④起运价 + ⑤重量运费 = 总跨境运费（CEL公式：起运+重量费率），不重复
    cost_price = round(purchase_price + per_item_commission + base_freight + weight_freight, 4)

    # ---- 费率合计（分母扣项：⑦+⑧+⑨+⑩+⑪）----
    total_deduction_pct = margin + commission + return_loss + coupon + ad_budget
    total_deduction = total_deduction_pct / 100.0

    # 防除零/负
    if total_deduction >= 1.0:
        total_deduction = 0.99

    # ---- ⑫ P(元) = 成本 / (1 - 总扣除%) ----
    selling_price_cny = round(cost_price / (1.0 - total_deduction), 2)

    # ---- ⑬ P(卢布) = P(元) ÷ divisor ----
    if use_division:
        selling_price_rub = round(selling_price_cny / rub_div, 0)
    else:
        selling_price_rub = round(selling_price_cny * cny2rub, 0)

    # ---- 各项费用(元) ----
    commission_cny = round(selling_price_cny * commission / 100.0, 2)
    return_loss_cny = round(selling_price_cny * return_loss / 100.0, 2)
    coupon_cny = round(selling_price_cny * coupon / 100.0, 2)
    ad_cny = round(selling_price_cny * ad_budget / 100.0, 2)

    # ---- 利润(元) = 售价 - 成本 - 各项费用 ----
    profit_cny = round(selling_price_cny - cost_price - commission_cny - return_loss_cny - coupon_cny - ad_cny, 2)

    # ---- 利润(卢布) ----
    if use_division:
        profit_rub = round(profit_cny / rub_div, 0)
    else:
        profit_rub = round(profit_cny * cny2rub, 0)

    # ---- 实际利润率 ----
    actual_margin = round(profit_cny / selling_price_cny * 100, 1) if selling_price_cny > 0 else 0

    return {
        # 输入
        "purchase_price_cny": purchase_price,            # ①
        "weight_g": round(weight_g, 0),                  # ②
        # 中间步骤
        "per_item_commission_cny": per_item_commission,   # ③
        "base_freight_cny": base_freight,                 # ④
        "weight_freight_cny": weight_freight,             # ⑤
        "cost_price_cny": cost_price,                     # ⑥
        # 参数快照
        "params": {
            "per_item_commission_base": comm_base,
            "commission_exchange_rate": comm_exrate,
            "base_freight": base_freight,
            "weight_freight_rate": wt_rate,
            "commission_pct": commission,
            "return_loss_pct": return_loss,
            "coupon_pct": coupon,
            "ad_budget_pct": ad_budget,
            "target_margin_pct": margin,
            "rub_conversion_divisor": rub_div,
        },
        # 输出
        "selling_price_cny": selling_price_cny,           # ⑫ P(元)
        "selling_price_rub": selling_price_rub,           # ⑬ P(卢布)
        "commission_cny": commission_cny,
        "return_loss_cny": return_loss_cny,
        "coupon_cny": coupon_cny,
        "ad_cny": ad_cny,
        "profit_cny": profit_cny,
        "profit_rub": profit_rub,
        "actual_margin_pct": actual_margin,
        "total_deduction_pct": round(total_deduction_pct, 1),
    }


def calc_profit_quick(price_cny: float, weight_kg: float, settings: Optional[Dict[str, Any]] = None) -> dict:
    """快速版：只返回核心字段（用于列表展示）"""
    full = calc_profit(price_cny, weight_kg, settings)
    return {
        "cost_price_cny": full["cost_price_cny"],
        "selling_price_rub": full["selling_price_rub"],
        "profit_rub": full["profit_rub"],
        "margin_pct": full["actual_margin_pct"],
        "freight_cny": round(full["base_freight_cny"] + full["weight_freight_cny"], 2),
    }
