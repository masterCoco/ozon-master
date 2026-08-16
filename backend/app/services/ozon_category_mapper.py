"""Ozon 类目映射器 — 根据1688商品标题自动推荐 Ozon 类目ID

工作原理：
1. 内置 20+ 常见轻小件品类的 Ozon 类目ID 对照表
2. 根据商品标题/关键词，用关键词匹配 + 模糊匹配，返回 Top 3 推荐
3. 如果 Ozon API 凭证有效，会动态拉取真实类目树（fallback 到本地表）

Ozon 类目ID 来自 Ozon 卖家中心 https://seller.ozon.ru/app/products/
分类树：https://api.ozon.ru/category/tree
"""

import re
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass


@dataclass
class OzonCategory:
    """Ozon 类目信息"""
    category_id: int            # Ozon type_id（商品类型ID，用于 /v1/description-category/attribute）
    name_ru: str                # 俄语类目名
    name_cn: str                # 中文类目名
    keywords_cn: List[str]      # 触发关键词（中文）
    keywords_ru: List[str]      # 触发关键词（俄语）
    description: str = ""       # 描述
    commission_pct: float = 15  # 佣金率（默认15%）
    requires_cert: bool = False # 是否需要资质证书
    example_1688: List[str] = None  # 1688典型品类示例
    description_category_id: int = 0  # Ozon description_category_id（类目分类ID，与 type_id 配对使用）


# ============================================================
# Ozon 类目对照表（1688 → Ozon）
# 来源：Ozon Seller Center 公开类目树 + 卖家经验
# 注：部分ID可能需要根据你的店铺类目权限调整
# ============================================================

OZON_CATEGORY_MAP: List[OzonCategory] = [
    # ============= 电子数码 =============
    OzonCategory(
        category_id=17028940,
        name_ru="Чехол для телефона",
        name_cn="手机壳",
        keywords_cn=["手机壳", "手机保护壳", "手机套", "手机背壳", "保护套"],
        keywords_ru=["чехол", "телефон", "смартфон"],
        description="手机保护壳/套",
        commission_pct=15,
        example_1688=["手机壳", "iPhone壳", "透明手机壳"],
    ),
    OzonCategory(
        category_id=17029190,
        name_ru="Беспроводные наушники",
        name_cn="蓝牙耳机",
        keywords_cn=["蓝牙耳机", "无线耳机", "TWS", "入耳式耳机", "头戴式耳机"],
        keywords_ru=["наушники", "bluetooth", "беспроводные"],
        description="无线蓝牙耳机",
        commission_pct=15,
        requires_cert=True,  # 电子产品需 EAC 认证
        example_1688=["蓝牙耳机", "TWS耳机"],
    ),
    OzonCategory(
        category_id=17029220,
        name_ru="Кабель для зарядки",
        name_cn="数据线/充电线",
        keywords_cn=["数据线", "充电线", "USB线", "Type-C", "Lightning"],
        keywords_ru=["кабель", "зарядка", "usb"],
        description="充电数据线",
        commission_pct=15,
        requires_cert=True,
        example_1688=["数据线", "Type-C", "苹果数据线"],
    ),
    OzonCategory(
        category_id=17029300,
        name_ru="Держатель для телефона",
        name_cn="手机支架",
        keywords_cn=["手机支架", "车载支架", "桌面支架", "懒人支架", "手机夹"],
        keywords_ru=["держатель", "крепление", "стойка"],
        description="手机/平板支架",
        commission_pct=15,
        example_1688=["手机支架", "车载支架"],
    ),
    OzonCategory(
        category_id=17028610,
        name_ru="Портативная колонка",
        name_cn="便携音箱",
        keywords_cn=["蓝牙音箱", "便携音箱", "小音箱", "USB音箱"],
        keywords_ru=["колонка", "динамик"],
        description="便携蓝牙音箱",
        commission_pct=15,
        requires_cert=True,
        example_1688=["蓝牙音箱", "USB音箱"],
    ),

    # ============= 美容配饰 =============
    OzonCategory(
        category_id=17032301,
        name_ru="Серьги",
        name_cn="耳环/耳钉",
        keywords_cn=["耳环", "耳钉", "耳坠", "耳饰", "S925"],
        keywords_ru=["серьги", "пирсинг"],
        description="耳饰",
        commission_pct=20,
        example_1688=["耳环", "耳钉", "首饰"],
    ),
    OzonCategory(
        category_id=17032310,
        name_ru="Кольцо",
        name_cn="戒指",
        keywords_cn=["戒指", "指环", "戒指套装"],
        keywords_ru=["кольцо"],
        description="戒指",
        commission_pct=20,
        example_1688=["戒指", "开口戒指"],
    ),
    OzonCategory(
        category_id=17032320,
        name_ru="Браслет",
        name_cn="手链/手镯",
        keywords_cn=["手链", "手镯", "手环", "红绳"],
        keywords_ru=["браслет"],
        description="手链/手镯",
        commission_pct=20,
        example_1688=["手链", "红绳手链"],
    ),
    OzonCategory(
        category_id=17032330,
        name_ru="Колье",
        name_cn="项链",
        keywords_cn=["项链", "锁骨链", "颈链", "吊坠"],
        keywords_ru=["колье", "подвеска"],
        description="项链",
        commission_pct=20,
        example_1688=["项链", "锁骨链"],
    ),
    OzonCategory(
        category_id=17032120,
        name_ru="Резинка для волос",
        name_cn="发圈/发饰",
        keywords_cn=["发圈", "大肠发圈", "发夹", "头绳", "发箍", "鲨鱼夹"],
        keywords_ru=["резинка", "заколка"],
        description="发圈发夹",
        commission_pct=20,
        example_1688=["发圈", "发夹", "鲨鱼夹"],
    ),

    # ============= 服装鞋帽 =============
    # ⚠️ type_id 来自 Ozon 真实 API /v1/description-category/tree（2026-08-16 验证有效）
    # 旧 ID 17030600 已失效（levels_category_not_found），已替换为真实 type_id
    OzonCategory(
        category_id=888258667,
        name_ru="Перчатки, рукавицы защитные",
        name_cn="防护手套/焊接手套",
        keywords_cn=["手套", "焊接手套", "防护手套", "劳保手套", "焊工手套", "防火手套", "防割手套", "工作手套"],
        keywords_ru=["перчатки защитные", "перчатки сварочные", "рабочие перчатки", "защитные перчатки"],
        description="防护手套/焊接劳保手套（建筑装修>防护消防设备下）",
        commission_pct=18,
        example_1688=["焊接防护手套", "牛皮电焊手套", "劳保防割手套"],
        description_category_id=72163739,
    ),
    OzonCategory(
        category_id=93171,
        name_ru="Перчатки",
        name_cn="通用手套",
        keywords_cn=["触屏手套", "针织手套", "保暖手套", "骑行手套", "皮手套"],
        keywords_ru=["перчатки"],
        description="通用手套（服装>配件下）",
        commission_pct=15,
        example_1688=["触屏手套", "保暖手套"],
        description_category_id=15621031,
    ),
    OzonCategory(
        category_id=17030400,
        name_ru="Носки",
        name_cn="袜子",
        keywords_cn=["袜子", "船袜", "中筒袜", "运动袜", "棉袜"],
        keywords_ru=["носки"],
        description="袜子",
        commission_pct=18,
        example_1688=["袜子", "船袜", "运动袜"],
    ),
    OzonCategory(
        category_id=17031900,
        name_ru="Солнцезащитные очки",
        name_cn="太阳镜/墨镜",
        keywords_cn=["太阳镜", "墨镜", "偏光镜", "护目镜"],
        keywords_ru=["очки", "солнцезащитные"],
        description="太阳镜",
        commission_pct=18,
        example_1688=["太阳镜", "墨镜", "偏光太阳镜"],
    ),

    # ============= 玩具文具 =============
    OzonCategory(
        category_id=70000,
        name_ru="Настольные игры",
        name_cn="益智玩具",
        keywords_cn=["益智玩具", "魔方", "拼图", "积木", "数独", "鲁班锁", "华容道"],
        keywords_ru=["игра", "головоломка", "пазл"],
        description="益智玩具/桌面游戏",
        commission_pct=15,
        example_1688=["益智玩具", "魔方", "拼图"],
    ),
    OzonCategory(
        category_id=7703,
        name_ru="Конструктор",
        name_cn="积木/拼装",
        keywords_cn=["积木", "拼装", "磁力片", "拼搭", "磁力棒"],
        keywords_ru=["конструктор", "лего"],
        description="积木拼装",
        commission_pct=15,
        example_1688=["磁力片", "积木"],
    ),
    OzonCategory(
        category_id=17034600,
        name_ru="Канцелярские товары",
        name_cn="文具",
        keywords_cn=["文具", "笔", "笔记本", "便利贴", "修正带", "荧光笔", "文件袋"],
        keywords_ru=["канцелярия", "ручка", "блокнот"],
        description="文具用品",
        commission_pct=15,
        example_1688=["中性笔", "笔记本", "文具套装"],
    ),
    OzonCategory(
        category_id=17034610,
        name_ru="Стикеры",
        name_cn="贴纸",
        keywords_cn=["贴纸", "手账贴纸", "胶带", "装饰贴"],
        keywords_ru=["стикеры", "наклейки"],
        description="贴纸/手账",
        commission_pct=15,
        example_1688=["贴纸", "手账贴纸"],
    ),

    # ============= 家居生活 =============
    OzonCategory(
        category_id=17035200,
        name_ru="Органайзер",
        name_cn="收纳盒/收纳",
        keywords_cn=["收纳", "收纳盒", "收纳箱", "整理盒", "储物", "鞋盒", "内衣收纳"],
        keywords_ru=["органайзер", "хранение"],
        description="收纳整理",
        commission_pct=15,
        example_1688=["收纳盒", "整理收纳", "鞋盒"],
    ),
    OzonCategory(
        category_id=17035500,
        name_ru="Кухонные принадлежности",
        name_cn="厨房用品",
        keywords_cn=["厨房", "硅胶", "铲子", "清洁刷", "削皮器", "调料盒", "开瓶器"],
        keywords_ru=["кухня", "кухонные"],
        description="厨房用品",
        commission_pct=15,
        example_1688=["硅胶铲", "厨房收纳", "调料盒"],
    ),
    OzonCategory(
        category_id=17036000,
        name_ru="Товары для уборки",
        name_cn="清洁用品",
        keywords_cn=["清洁", "洗碗刷", "百洁布", "吸尘器", "清洁刷", "洗脸巾"],
        keywords_ru=["уборка", "чистка"],
        description="清洁用品",
        commission_pct=15,
        example_1688=["清洁刷", "洗碗刷"],
    ),
    OzonCategory(
        category_id=17036200,
        name_ru="Освещение",
        name_cn="灯具",
        keywords_cn=["灯", "小夜灯", "氛围灯", "台灯", "LED灯"],
        keywords_ru=["свет", "лампа", "ночник"],
        description="灯具照明",
        commission_pct=15,
        example_1688=["小夜灯", "氛围灯", "LED台灯"],
    ),
    OzonCategory(
        category_id=17036100,
        name_ru="Декор для дома",
        name_cn="家居装饰",
        keywords_cn=["家居", "装饰", "香薰", "花瓶", "摆件"],
        keywords_ru=["декор", "интерьер"],
        description="家居装饰",
        commission_pct=18,
        example_1688=["香薰", "装饰摆件"],
    ),

    # ============= 美容个护 =============
    OzonCategory(
        category_id=17033000,
        name_ru="Кисти для макияжа",
        name_cn="化妆刷/美妆工具",
        keywords_cn=["化妆刷", "美妆蛋", "粉扑", "睫毛夹", "修眉刀", "化妆镜"],
        keywords_ru=["кисточки", "макияж"],
        description="美妆工具",
        commission_pct=20,
        example_1688=["化妆刷", "美妆蛋", "化妆镜"],
    ),
    OzonCategory(
        category_id=17033100,
        name_ru="Аксессуары для ногтей",
        name_cn="美甲用品",
        keywords_cn=["美甲", "穿戴甲", "指甲贴", "美甲贴纸", "美甲工具", "美甲锉",
                     "指甲钳", "指甲刀", "指甲剪", "指甲护理", "修甲", "指甲套装",
                     "美甲套装", "剪甲器", "指甲修剪"],
        keywords_ru=["ногти", "маникюр", "педикюр", "кусачки для ногтей", "ножницы для ногтей"],
        description="美甲/指甲护理用品",
        commission_pct=20,
        example_1688=["穿戴甲", "美甲贴片", "美甲贴纸", "指甲钳套装", "指甲刀"],
    ),
    OzonCategory(
        category_id=17033200,
        name_ru="Косметички",
        name_cn="化妆包",
        keywords_cn=["化妆包", "化妆袋", "旅行化妆包"],
        keywords_ru=["косметичка"],
        description="化妆包",
        commission_pct=20,
        example_1688=["化妆包"],
    ),

    # ============= 运动户外 =============
    OzonCategory(
        category_id=17037200,
        name_ru="Спортивная защита",
        name_cn="运动护具",
        keywords_cn=["运动护具", "护腕", "护肘", "护膝", "护腰", "护腿板", "护踝"],
        keywords_ru=["защита", "спорт"],
        description="运动护具",
        commission_pct=15,
        example_1688=["运动护具", "护腕", "护肘"],
    ),

    # ============= 汽车用品 =============
    OzonCategory(
        category_id=17038000,
        name_ru="Автоаксессуары",
        name_cn="汽车用品",
        keywords_cn=["汽车", "车载", "车用", "停车牌", "汽车钥匙扣", "座椅挂钩", "车载支架"],
        keywords_ru=["авто", "автомобиль"],
        description="汽车配件",
        commission_pct=15,
        example_1688=["车载支架", "汽车钥匙扣", "停车牌"],
    ),

    # ============= 宠物用品 =============
    OzonCategory(
        category_id=17039000,
        name_ru="Товары для животных",
        name_cn="宠物用品",
        keywords_cn=["宠物", "猫", "狗", "宠物梳", "宠物玩具", "宠物食盆", "牵引绳"],
        keywords_ru=["животные", "питомец", "кошка", "собака"],
        description="宠物用品",
        commission_pct=15,
        example_1688=["宠物梳", "宠物玩具", "宠物食盆"],
    ),

    # ============= 解压玩具 =============
    OzonCategory(
        category_id=7702,
        name_ru="Игрушки-антистресс",
        name_cn="解压玩具",
        keywords_cn=["解压", "捏捏乐", "指尖陀螺", "无限魔方", "减压"],
        keywords_ru=["антистресс", "сквиш"],
        description="解压玩具",
        commission_pct=15,
        example_1688=["捏捏乐", "指尖陀螺", "解压神器"],
    ),
]


# ============================================================
# 类目匹配逻辑
# ============================================================

def suggest_categories(
    title: str,
    keyword: str = "",
    top_n: int = 5,
) -> List[Dict]:
    """根据商品标题/关键词推荐 Ozon 类目

    Args:
        title: 商品标题（中文，来自1688）
        keyword: 品类关键词（用户搜索时输入的）
        top_n: 返回前N个推荐

    Returns:
        [
            {
                "category_id": 17028940,
                "name_ru": "Чехол для телефона",
                "name_cn": "手机壳",
                "score": 95,
                "matched_keywords": ["手机壳"],
                "commission_pct": 15,
                "requires_cert": False,
                "description": "手机保护壳/套",
            },
            ...
        ]
    """
    if not title and not keyword:
        return []

    text = f"{title} {keyword}".lower()
    results = []

    for cat in OZON_CATEGORY_MAP:
        score = 0
        matched = []

        # 中文关键词匹配（精确匹配权重高）
        for kw in cat.keywords_cn:
            if kw in text:
                # 关键词越长权重越高（更具体）
                weight = len(kw) * 3
                # 主品类词（出现在keyword里）权重更高
                if kw in (keyword or "").lower():
                    weight += 30
                score += weight
                matched.append(kw)

        # 俄语关键词匹配（如果标题含俄语）
        for kw in cat.keywords_ru:
            if kw in text:
                score += len(kw) * 2
                matched.append(kw)

        # 1688典型示例匹配
        if cat.example_1688:
            for ex in cat.example_1688:
                if ex in text:
                    score += 15
                    if ex not in matched:
                        matched.append(ex)

        if score > 0:
            results.append({
                "category_id": cat.category_id,
                "description_category_id": cat.description_category_id,
                "name_ru": cat.name_ru,
                "name_cn": cat.name_cn,
                "score": score,
                "matched_keywords": matched[:5],
                "commission_pct": cat.commission_pct,
                "requires_cert": cat.requires_cert,
                "description": cat.description,
            })

    # 按分数排序
    results.sort(key=lambda x: x["score"], reverse=True)

    # 标记置信度
    if results:
        top_score = results[0]["score"]
        for r in results:
            if r["score"] >= top_score * 0.8 and r["score"] >= 20:
                r["confidence"] = "high"
            elif r["score"] >= 15:
                r["confidence"] = "medium"
            else:
                r["confidence"] = "low"

    # PM 对接 问题1 修复：兜底类目 — 全部匹配失败时返回"其他商品"
    if not results:
        results.append({
            "category_id": 17027445,
            "name_ru": "Прочие товары",
            "name_cn": "其他商品",
            "score": 1,
            "matched_keywords": [],
            "commission_pct": 15,
            "requires_cert": False,
            "description": "默认兜底类目（未匹配到具体类目时使用）",
            "confidence": "fallback",
        })

    return results[:top_n]


def get_category_by_id(category_id: int) -> Optional[OzonCategory]:
    """根据 Ozon 类目ID 获取类目详情"""
    for cat in OZON_CATEGORY_MAP:
        if cat.category_id == category_id:
            return cat
    return None


def list_all_categories() -> List[Dict]:
    """列出所有内置类目（供前端展示）"""
    return [
        {
            "category_id": cat.category_id,
            "name_ru": cat.name_ru,
            "name_cn": cat.name_cn,
            "keywords_cn": cat.keywords_cn,
            "commission_pct": cat.commission_pct,
            "requires_cert": cat.requires_cert,
            "description": cat.description,
            "example_1688": cat.example_1688 or [],
        }
        for cat in OZON_CATEGORY_MAP
    ]


async def fetch_real_category_tree() -> Optional[Dict]:
    """如果 Ozon API 凭证有效，动态拉取真实类目树

    Returns: 类目树字典，失败返回None
    """
    try:
        from app.services.ozon_api import OzonAPIClient
        client = OzonAPIClient()
        if not client.is_configured():
            return None
        tree = await client.get_category_tree()
        return tree
    except Exception:
        return None
