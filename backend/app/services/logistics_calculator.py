"""Ozon物流成本计算器 — 重量+体积双维精准计算

基于Ozon FBS/FBO真实费率：
- 体积重换算: 长×宽×高(cm) / 5000 = 体积重(kg)
- 计费重量 = max(实际重量, 体积重)
- 不同区域有不同费率表
- 支持跨境头程+尾程分段计算
"""

from typing import Optional
import math

# ============================================================
# Ozon 物流费率表（2024-2025 参考值，可在设置中覆盖）
# ============================================================

# ============================================================
# Ozon Partner 物流渠道对照表（2026年杭州仓发货参考）
# 整合自 Ozon 卖家后台实际可用的6大渠道
# ============================================================
OZON_LOGISTICS_CHANNELS = {
    "gbs": {
        "name": "GBS (Ozon Partner 空运)",
        "type": "空运+末端",
        "first_kg_fee": 38.0,     # 首重费(元) 含0.5kg
        "first_kg": 0.5,
        "per_kg": 28.0,           # 续重元/kg
        "ops_fee": 3.0,           # 操作费
        "last_mile_base": 18.0,   # 末端基价(元)
        "last_mile_per_kg": 10.0, # 末端续重(元/kg)
        "days": "7-14天",
        "coverage": "俄罗斯全境",
        "hint": "Ozon官方推荐，覆盖全境"
    },
    "hecny": {
        "name": "Hecny (Ozon Partner 空运)",
        "type": "空运+末端",
        "first_kg_fee": 35.0,
        "first_kg": 0.5,
        "per_kg": 26.0,
        "ops_fee": 3.0,
        "last_mile_base": 16.0,
        "last_mile_per_kg": 9.0,
        "days": "8-15天",
        "coverage": "主要城市",
        "hint": "价格略低于GBS"
    },
    "unitrade": {
        "name": "UNITRADE (陆运+末端)",
        "type": "陆运+末端",
        "first_kg_fee": 28.0,
        "first_kg": 0.5,
        "per_kg": 15.0,           # 陆运续重便宜！
        "ops_fee": 2.0,
        "last_mile_base": 12.0,
        "last_mile_per_kg": 7.0,
        "days": "15-25天",
        "coverage": "俄西地区",
        "hint": "大件/重货首选，单价最低"
    },
    "cdek": {
        "name": "CDEK 直发",
        "type": "空运全程",
        "first_kg_fee": 45.0,
        "first_kg": 0.5,
        "per_kg": 35.0,
        "ops_fee": 4.0,
        "last_mile_base": 22.0,
        "last_mile_per_kg": 14.0,
        "days": "5-10天",
        "coverage": "全境覆盖好",
        "hint": "时效最快，适合急件"
    },
    "epacket": {
        "name": "Ozon e邮宝",
        "type": "邮政小包",
        "first_kg_fee": 22.0,
        "first_kg": 0.3,           # e邮宝首重仅0.3kg
        "per_kg": 20.0,
        "ops_fee": 2.0,
        "last_mile_base": 10.0,
        "last_mile_per_kg": 8.0,
        "days": "15-25天",
        "coverage": "全境（邮政）",
        "hint": "轻小件首选，500g以内最优"
    },
    "economy": {
        "name": "Ozon 陆运经济",
        "type": "铁路+末端",
        "first_kg_fee": 20.0,
        "first_kg": 0.5,
        "per_kg": 11.0,
        "ops_fee": 2.0,
        "last_mile_base": 8.0,
        "last_mile_per_kg": 5.0,
        "days": "20-35天",
        "coverage": "俄西地区",
        "hint": "最省钱但最慢，适合非时效品"
    },
}

# 物流渠道推荐逻辑：重量 → 最佳渠道
def recommend_channel(weight_kg: float, is_urgent: bool = False) -> str:
    """根据重量自动推荐最优物流渠道"""
    if is_urgent:
        return "cdek" if weight_kg <= 2.0 else "gbs"
    if weight_kg <= 0.3:
        return "epacket"       # 超轻：e邮宝最省
    elif weight_kg <= 0.5:
        return "epacket"       # 轻小件：e邮宝
    elif weight_kg <= 1.0:
        return "unitrade"      # 中等：陆运优势明显
    elif weight_kg <= 2.0:
        return "unitrade"      # 偏重：陆运
    else:
        return "economy"       # 重货：陆运经济

def calc_channel_freight_cny(chargeable_kg: float, channel: str = "epacket") -> dict:
    """按Ozon Partner渠道计算全程运费（人民币）"""
    ch = OZON_LOGISTICS_CHANNELS.get(channel, OZON_LOGISTICS_CHANNELS["epacket"])
    
    # 干线 = 首重费 + 续重 + 操作费
    freight = ch["first_kg_fee"] + ch["ops_fee"]
    if chargeable_kg > ch["first_kg"]:
        extra = chargeable_kg - ch["first_kg"]
        freight += math.ceil(extra * 10) / 10 * ch["per_kg"]
    
    # 末端
    last_mile = ch["last_mile_base"]
    if chargeable_kg > 1.0:
        extra_lm = chargeable_kg - 1.0
        last_mile += math.ceil(extra_lm * 10) / 10 * ch["last_mile_per_kg"]
    
    total = round(freight + last_mile, 2)
    
    return {
        "channel": channel,
        "channel_name": ch["name"],
        "type": ch["type"],
        "freight_cny": total,
        "freight_rub": round(total * 12.0, 2),
        "days": ch["days"],
        "coverage": ch["coverage"],
        "hint": ch["hint"],
    }


# 跨境头程（中国→俄罗斯，按重量阶梯）
FIRST_MILE_RATES = {
    "air_economy": {
        "name": "空运经济",
        "base_per_kg": 45.0,  # ¥/kg 含燃油
        "min_charge": 25.0,   # 最低收费 ¥
        "days": "8-15天",
        "description": "适合轻小件，性价比最高"
    },
    "air_express": {
        "name": "空运快线",
        "base_per_kg": 65.0,
        "min_charge": 35.0,
        "days": "5-10天",
        "description": "时效快，适合测款"
    },
    "railway": {
        "name": "铁路货运",
        "base_per_kg": 18.0,
        "min_charge": 15.0,
        "days": "20-35天",
        "description": "大批量最省钱"
    }
}

# Ozon FBO 尾程费率（按区域+计费重量阶梯）
# 单位：卢布
FBO_LAST_MILE_RATES = {
    "zone_1": {  # 莫斯科及周边
        "name": "莫斯科地区",
        "base_handling": 35.0,       # 基础操作费
        "per_kg_0_0_5": 0.0,         # 0-0.5kg 附加费
        "per_kg_0_5_1": 25.0,        # 0.5-1kg
        "per_kg_1_5": 35.0,          # 1-5kg
        "per_kg_5_plus": 30.0,       # 5kg+
        "storage_per_liter_day": 0.07,  # 仓储费/升/天
    },
    "zone_2": {  # 中部地区
        "name": "中部地区",
        "base_handling": 45.0,
        "per_kg_0_0_5": 0.0,
        "per_kg_0_5_1": 35.0,
        "per_kg_1_5": 50.0,
        "per_kg_5_plus": 40.0,
        "storage_per_liter_day": 0.05,
    },
    "zone_3": {  # 远东/边远
        "name": "远东地区",
        "base_handling": 55.0,
        "per_kg_0_0_5": 15.0,
        "per_kg_0_5_1": 50.0,
        "per_kg_1_5": 65.0,
        "per_kg_5_plus": 55.0,
        "storage_per_liter_day": 0.03,
    },
}

# Ozon 平台佣金率（按类目）
OZON_COMMISSION_RATES = {
    "electronics_accessories": 0.10,   # 电子配件
    "phone_cases": 0.10,              # 手机壳
    "headphones": 0.12,               # 耳机
    "home_kitchen": 0.08,             # 家居厨房
    "bathroom": 0.10,                 # 浴室
    "storage": 0.10,                  # 收纳
    "clothing_socks": 0.10,           # 袜子内衣
    "gloves": 0.10,                   # 手套
    "hair_accessories": 0.10,         # 发饰
    "eyewear": 0.12,                  # 眼镜
    "stationery": 0.08,               # 文具
    "toys": 0.10,                     # 玩具
    "jewelry": 0.12,                  # 首饰
    "auto_accessories": 0.10,         # 汽车配件
    "default": 0.12,                  # 默认
}


def calc_volumetric_weight(length_cm: float, width_cm: float, height_cm: float) -> float:
    """计算体积重量 (kg) = 长×宽×高(cm) / 5000"""
    if length_cm <= 0 or width_cm <= 0 or height_cm <= 0:
        return 0.0
    return round((length_cm * width_cm * height_cm) / 5000.0, 3)


def calc_chargeable_weight(actual_kg: float, length_cm: float = 0, width_cm: float = 0, height_cm: float = 0) -> dict:
    """计算计费重量（取实际重量和体积重的较大值）"""
    vol_kg = calc_volumetric_weight(length_cm, width_cm, height_cm)
    chargeable = max(actual_kg, vol_kg) if vol_kg > 0 else actual_kg
    is_volumetric = vol_kg > actual_kg if vol_kg > 0 else False
    
    return {
        "actual_weight_kg": actual_kg,
        "volumetric_weight_kg": vol_kg,
        "chargeable_weight_kg": round(chargeable, 3),
        "is_volumetric": is_volumetric,
        "volume_liters": round((length_cm * width_cm * height_cm) / 1000.0, 2) if length_cm > 0 else 0,
    }


def calc_first_mile_cost_cny(chargeable_kg: float, method: str = "air_economy") -> dict:
    """计算头程运费（中国→俄罗斯，人民币）"""
    rate = FIRST_MILE_RATES.get(method, FIRST_MILE_RATES["air_economy"])
    cost = max(rate["base_per_kg"] * chargeable_kg, rate["min_charge"])
    return {
        "method": method,
        "method_name": rate["name"],
        "cost_cny": round(cost, 2),
        "cost_rub": round(cost * 12.0, 2),  # 默认汇率12
        "days": rate["days"],
    }


def calc_ozon_last_mile_rub(chargeable_kg: float, zone: str = "zone_1", package_volume_liters: float = 0) -> dict:
    """计算Ozon尾程派送费（卢布）"""
    rate = FBO_LAST_MILE_RATES.get(zone, FBO_LAST_MILE_RATES["zone_1"])
    
    # 按重量阶梯计算
    remaining = chargeable_kg
    delivery_fee = rate["base_handling"]
    
    # 0-0.5kg 段
    seg = min(remaining, 0.5)
    delivery_fee += seg * rate["per_kg_0_0_5"]
    remaining -= seg
    
    # 0.5-1kg 段
    if remaining > 0:
        seg = min(remaining, 0.5)
        delivery_fee += seg * rate["per_kg_0_5_1"]
        remaining -= seg
    
    # 1-5kg 段
    if remaining > 0:
        seg = min(remaining, 4.0)
        delivery_fee += seg * rate["per_kg_1_5"]
        remaining -= seg
    
    # 5kg以上
    if remaining > 0:
        delivery_fee += remaining * rate["per_kg_5_plus"]
    
    # 体积附加费（超过一定比例的泡货）
    volume_surcharge = 0.0
    if chargeable_kg > 0 and package_volume_liters > 0:
        density = chargeable_kg / package_volume_liters  # kg/升
        if density < 0.15:  # 泡货（很轻但很大）
            volume_surcharge = round(package_volume_liters * 5.0, 1)  # 5卢布/升
    
    return {
        "zone": zone,
        "zone_name": rate["name"],
        "base_handling": rate["base_handling"],
        "weight_delivery_fee": round(delivery_fee - rate["base_handling"], 2),
        "volume_surcharge": volume_surcharge,
        "total_delivery_rub": round(delivery_fee + volume_surcharge, 2),
        "storage_per_day_rub": round(package_volume_liters * rate["storage_per_liter_day"], 2) if package_volume_liters > 0 else 0,
    }


def calc_total_logistics(
    weight_kg: float,
    length_cm: float = 0, width_cm: float = 0, height_cm: float = 0,
    zone: str = "zone_1",
    first_mile_method: str = "air_economy",
    exchange_rate: float = 12.0,
    packaging_cost_rub: float = 15.0,  # 包装材料费
    channel: str = "",  # Ozon Partner 渠道（gbs/hecny/unitrade/cdek/epacket/economy）
) -> dict:
    """计算完整物流成本（全链路）。支持两种模式：
    - 传统模式: first_mile + last_mile 分段
    - 渠道模式: 指定 Ozon Partner 渠道，一口价全程
    """
    
    # 1. 计费重量
    cw = calc_chargeable_weight(weight_kg, length_cm, width_cm, height_cm)
    
    # 2. 如果指定了 Partner 渠道，用渠道一口价
    if channel and channel in OZON_LOGISTICS_CHANNELS:
        ch_freight = calc_channel_freight_cny(cw["chargeable_weight_kg"], channel)
        total_rub = round(ch_freight["freight_rub"] + packaging_cost_rub, 2)
        is_lightweight = cw["chargeable_weight_kg"] <= 0.3
        
        return {
            **cw,
            "channel_mode": True,
            "channel": ch_freight,
            "first_mile": {"method": channel, "method_name": ch_freight["channel_name"], "cost_cny": ch_freight["freight_cny"], "cost_rub": ch_freight["freight_rub"], "days": ch_freight["days"]},
            "last_mile": {"zone": "channel", "zone_name": "渠道一口价", "total_delivery_rub": 0},
            "packaging_cost_rub": packaging_cost_rub,
            "total_logistics_rub": total_rub,
            "is_lightweight": is_lightweight,
            "suggested_method": recommend_channel(cw["chargeable_weight_kg"]),
            "cost_breakdown": {
                "渠道一口价": ch_freight["freight_rub"],
                "包装材料": packaging_cost_rub,
            },
            "all_channels": get_all_channel_costs(cw["chargeable_weight_kg"]),
        }
    
    # 3. 传统分段模式
    first_mile = calc_first_mile_cost_cny(cw["chargeable_weight_kg"], first_mile_method)
    first_mile_rub = first_mile["cost_rub"]
    
    last_mile = calc_ozon_last_mile_rub(
        cw["chargeable_weight_kg"], zone, cw["volume_liters"]
    )
    
    total_rub = round(first_mile_rub + last_mile["total_delivery_rub"] + packaging_cost_rub, 2)
    is_lightweight = cw["chargeable_weight_kg"] <= 0.3 and (cw["volume_liters"] <= 1.5 or cw["volume_liters"] == 0)
    
    return {
        **cw,
        "channel_mode": False,
        "first_mile": first_mile,
        "last_mile": last_mile,
        "packaging_cost_rub": packaging_cost_rub,
        "total_logistics_rub": total_rub,
        "is_lightweight": is_lightweight,
        "suggested_method": "air_economy" if cw["chargeable_weight_kg"] <= 0.3 else "railway",
        "cost_breakdown": {
            "头程(中国→俄罗斯)": first_mile_rub,
            "尾程(Ozon派送)": last_mile["total_delivery_rub"],
            "包装材料": packaging_cost_rub,
            "体积附加费": last_mile["volume_surcharge"],
        },
        "all_channels": get_all_channel_costs(cw["chargeable_weight_kg"]),
    }


def get_all_channel_costs(chargeable_kg: float) -> list:
    """对比所有6大渠道的运费（用于选品决策）"""
    result = []
    for ch_key in ["epacket", "gbs", "hecny", "unitrade", "cdek", "economy"]:
        cost = calc_channel_freight_cny(chargeable_kg, ch_key)
        result.append({
            "channel": ch_key,
            "name": cost["channel_name"],
            "cost_cny": cost["freight_cny"],
            "cost_rub": cost["freight_rub"],
            "days": cost["days"],
            "hint": cost["hint"],
        })
    # 按价格排序
    result.sort(key=lambda x: x["cost_cny"])
    return result


def estimate_package_size(keyword: str, weight_kg: float) -> dict:
    """根据品类关键词估算包装尺寸（当实际尺寸未知时）"""
    # 典型轻小件包装尺寸估算: (长cm, 宽cm, 高cm, 典型单重kg)
    PACKAGE_SIZE_DB = {
        "手机壳": (18, 10, 1.5, 0.05),
        "数据线": (15, 8, 2, 0.04),
        "耳机": (12, 8, 4, 0.08),
        "蓝牙耳机": (12, 8, 4, 0.08),
        "支架": (15, 10, 5, 0.10),
        "硅胶": (12, 8, 3, 0.08),
        "收纳": (25, 18, 8, 0.12),
        "浴室": (15, 10, 5, 0.10),
        "袜子": (20, 12, 3, 0.05),
        "手套": (22, 15, 3, 0.06),
        "发饰": (12, 8, 2, 0.02),
        "发": (12, 8, 2, 0.02),
        "太阳镜": (16, 8, 5, 0.05),
        "眼镜": (16, 8, 5, 0.05),
        "墨镜": (16, 8, 5, 0.05),
        "贴纸": (20, 15, 1, 0.05),
        "文具": (20, 15, 2, 0.05),
        "笔": (15, 5, 1.5, 0.02),
        "笔记本": (21, 15, 1, 0.08),
        "玩具": (10, 8, 5, 0.04),
        "解压": (8, 6, 3, 0.04),
        "陀螺": (8, 6, 3, 0.04),
        "戒指": (5, 5, 2, 0.01),
        "耳环": (5, 5, 2, 0.01),
        "项链": (8, 6, 2, 0.02),
        "手链": (8, 6, 2, 0.02),
        "首饰": (8, 6, 2, 0.02),
        "汽车": (15, 10, 5, 0.06),
        "车载": (12, 8, 4, 0.06),
        "相机": (12, 8, 5, 0.08),
        "充电": (15, 8, 2, 0.04),
        "快充": (15, 8, 2, 0.04),
        "保护膜": (20, 12, 0.5, 0.01),
    }
    
    for k, (l, w, h, typical_w) in PACKAGE_SIZE_DB.items():
        if k in keyword:
            return {"length_cm": l, "width_cm": w, "height_cm": h, 
                    "estimated_weight_kg": typical_w, "source": "品类估算"}
    
    # 默认轻小件包装
    return {"length_cm": 15, "width_cm": 10, "height_cm": 3, 
            "estimated_weight_kg": weight_kg, "source": "默认估算"}


def get_commission_rate(category_keyword: str) -> float:
    """根据品类关键词获取佣金率"""
    COMMISSION_KEYWORDS = {
        "手机壳": "phone_cases", "手机套": "phone_cases",
        "数据线": "electronics_accessories", "充电": "electronics_accessories",
        "耳机": "headphones", "蓝牙": "headphones",
        "支架": "electronics_accessories",
        "硅胶": "home_kitchen", "厨房": "home_kitchen",
        "收纳": "storage", "整理": "storage",
        "浴室": "bathroom",
        "袜子": "clothing_socks", "袜": "clothing_socks",
        "手套": "gloves",
        "发": "hair_accessories", "头饰": "hair_accessories",
        "太阳镜": "eyewear", "眼镜": "eyewear", "墨镜": "eyewear",
        "贴纸": "stationery", "文具": "stationery", "笔": "stationery",
        "玩具": "toys", "解压": "toys",
        "戒指": "jewelry", "耳环": "jewelry", "项链": "jewelry", "首饰": "jewelry",
        "汽车": "auto_accessories", "车载": "auto_accessories",
    }
    
    for k, cat in COMMISSION_KEYWORDS.items():
        if k in category_keyword:
            return OZON_COMMISSION_RATES.get(cat, OZON_COMMISSION_RATES["default"])
    
    return OZON_COMMISSION_RATES["default"]
