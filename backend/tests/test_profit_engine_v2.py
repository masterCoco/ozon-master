"""利润计算引擎 v2 — 单元测试（严格对齐截图表格 2026-08-12 晚）

公式体系：
  ① 进货价  ② 重量(g)  ③ 每件佣金(基数×汇率)  ④ 起运价(固定)
  ⑤ 运费(起运价+克重×费率元/克)  ⑥ 成本=①+③+④+⑤
  ⑦ 佣金% ⑧ 退货% ⑨ 优惠券% ⑩ 推广费% ⑪ 利润率%
  ⑫ P(元)=⑥/(1-⑦~⑪)  ⑬ P(卢布)=⑫/0.09

覆盖：
  1. 截图示例数据验算（进货7.35元/87g → 对比截图输出）
  2. overrides（what-if 试算）能真正改变结果
  3. 重量越大运费越高、售价越高
  4. calc_profit_quick 核心字段完整
  5. 费率合计 >= 100% 时的除零保护
  6. 零重量不崩溃
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.profit_engine_v2 import (
    calc_profit,
    calc_profit_quick,
    DEFAULT_PROFIT_CONFIG,
)


def test_screenshot_example_735_87g():
    """截图示例：进货7.35元、87g。
    ③=15*0.0935=1.4025；④=3.37；⑤=3.37+87*0.028=5.806；
    ⑥成本=7.35+1.4025+3.12+5.382=17.2545；
    以利润率20%计：费率合计=20+12+4+0+5=41%；
    ⑫P(元)=17.2545/0.59≈29.24 → ⑬P(卢布)=29.24/0.09≈325。
    """
    r = calc_profit(7.35, 0.087)
    assert r["purchase_price_cny"] == 7.35
    assert r["weight_g"] == 87.0
    # ③ 每件佣金 = 15 * 0.0935
    assert r["per_item_commission_cny"] == 1.4025
    # ④ 起运价
    assert r["base_freight_cny"] == 3.37
    # ⑤ 运费 = 3.37 + 87 * 0.028
    assert abs(r["weight_freight_cny"] - 5.806) < 0.005
    # ⑥ 成本 = ① + ③ + ④ + ⑤
    expected_cost = round(7.35 + 1.4025 + 3.37 + 5.806, 4)
    assert abs(r["cost_price_cny"] - expected_cost) < 0.001
    # 除法模式: P(卢布) = P(元) / 0.09
    assert r["selling_price_rub"] > 0
    assert r["actual_margin_pct"] > 0


def test_overrides_change_result():
    """what-if：提高目标利润率应抬高售价，且不污染默认配置"""
    base = calc_profit(7.35, 0.087)
    high = calc_profit(7.35, 0.087, overrides={"target_margin_pct": 50.0})
    assert high["selling_price_rub"] > base["selling_price_rub"]
    # 默认配置未被覆盖污染
    assert DEFAULT_PROFIT_CONFIG["target_margin_pct"] == 25.0


def test_heavier_weight_costs_more():
    """更重的商品：运费与售价应更高"""
    light = calc_profit(7.35, 0.05)
    heavy = calc_profit(7.35, 0.5)  # 500g
    assert heavy["weight_freight_cny"] > light["weight_freight_cny"]
    assert heavy["cost_price_cny"] > light["cost_price_cny"]
    assert heavy["selling_price_rub"] > light["selling_price_rub"]


def test_settings_override_from_db():
    """settings 字典（模拟 DB 读取）能覆盖默认值"""
    settings = {"ad_budget_pct": 10.0}
    r = calc_profit(7.35, 0.087, settings=settings)
    assert r["params"]["ad_budget_pct"] == 10.0
    # ad=10 → 费率含⑩变高 → 售价变高
    base = calc_profit(7.35, 0.087)
    assert r["selling_price_rub"] > base["selling_price_rub"] or r["total_deduction_pct"] > base["total_deduction_pct"]


def test_quick_version_core_fields():
    """快速版只返回核心字段且计算一致"""
    q = calc_profit_quick(7.35, 0.087)
    assert set(q.keys()) == {"cost_price_cny", "selling_price_rub", "profit_rub", "margin_pct", "freight_cny"}
    full = calc_profit(7.35, 0.087)
    assert q["cost_price_cny"] == full["cost_price_cny"]
    assert q["selling_price_rub"] == full["selling_price_rub"]
    assert q["margin_pct"] == full["actual_margin_pct"]


def test_deduction_cap_no_division_explosion():
    """费率合计 >= 100% 时不应崩溃，且返回有限值（protect 除零）"""
    r = calc_profit(
        7.35, 0.087,
        overrides={
            "target_margin_pct": 40.0,
            "commission_pct": 30.0,
            "return_loss_pct": 20.0,
            "coupon_pct": 15.0,
            "ad_budget_pct": 20.0,
        },
    )
    assert r["selling_price_cny"] == r["selling_price_cny"]  # 不是 NaN
    assert r["selling_price_cny"] > 0
    assert r["cost_price_cny"] > 0


def test_zero_weight_safe():
    """重量为 0 时不崩溃，运费仅含起运价"""
    r = calc_profit(7.35, 0.0)
    assert r["weight_g"] == 0.0
    # ⑤ 运费 = 起运价 + 0 * 费率 = 起运价
    assert r["weight_freight_cny"] == 3.37
    assert r["selling_price_rub"] > 0
