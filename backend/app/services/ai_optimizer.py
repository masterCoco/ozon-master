"""AI翻译优化引擎 - DeepSeek/通义千问 + 本地增强模板

V9.14 修复：定价统一使用 profit_engine_v2.calc_profit()，废弃旧版 _calc_price()
"""
import httpx
import json
import re
from app.database import SessionLocal
from app.models import Product
from app.services.profit_engine_v2 import calc_profit

# 增强版俄语词汇库（按品类组织）
RU_TRANSLATIONS = {
    # 品类词
    "女装": "Женская одежда", "男装": "Мужская одежда", "童装": "Детская одежда",
    "手机壳": "Чехол для телефона", "手机": "Смартфон", "耳机": "Наушники",
    "充电器": "Зарядное устройство", "数据线": "Кабель", "蓝牙": "Bluetooth",
    "无线": "Беспроводной", "手表": "Часы", "包包": "Сумка", "鞋子": "Обувь",
    "手套": "Перчатки", "帽子": "Шапка", "围巾": "Шарф", "袜子": "Носки",
    # 属性词
    "新款": "Новая модель", "爆款": "Хит продаж", "厂家直供": "От производителя",
    "批发": "Оптом", "零售": "В розницу", "高性价比": "Высокое качество",
    "跨境": "Трансграничная торговля", "一件代发": "Дропшиппинг",
    "性价比": "Соотношение цена-качество", "高品质": "Премиум качество",
    "现货": "В наличии", "厂家直销": "Прямые поставки",
    "冬季": "Зимний", "夏季": "Летний", "防风": "Ветрозащитный",
    "防水": "Водонепроницаемый", "保暖": "Теплый", "透气": "Дышащий",
    "防滑": "Противоскользящий", "耐磨": "Износостойкий",
    "加绒": "С начесом", "加厚": "Утолщенный", "触屏": "Сенсорный",
    "工艺": "Мастерство", "材质": "Материал", "尺寸": "Размер",
    "包装": "Упаковка", "重量": "Вес", "颜色": "Цвет",
    "硅胶": "Силикон", "不锈钢": "Нержавеющая сталь",
    "铝合金": "Алюминиевый сплав", "皮革": "Кожа",
    "ABS": "ABS пластик", "PP": "Полипропилен",
    "粉色": "Розовый", "黑色": "Черный", "白色": "Белый",
    "红色": "Красный", "蓝色": "Синий", "绿色": "Зеленый",
    "黄色": "Желтый", "多色": "Разноцветный",
}


async def optimize_product(product_id: int, settings: dict) -> dict:
    """AI优化商品：俄语标题、描述、关键词、定价"""
    db = SessionLocal()
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            return {"success": False, "error": "商品不存在"}

        ai_key = settings.get("ai_api_key", "")
        ai_model = settings.get("ai_model", "qwen-plus")
        ai_host = settings.get("ai_api_host", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        exchange_rate = float(settings.get("exchange_rate", 12.0))
        target_margin = float(settings.get("target_margin", 30.0))
        logistics_cost = float(settings.get("default_logistics", 500.0))

        # ★ V9.14 修复：定价统一走 profit_engine_v2.calc_profit()
        #    构建 settings 字典传给 v2 引擎（从 DB settings 映射到 v2 参数名）
        v2_settings = {
            "per_item_commission_base": float(settings.get("per_item_commission_base", 15.0)),
            "commission_exchange_rate": float(settings.get("commission_exchange_rate", 0.0935)),
            "base_freight": float(settings.get("base_freight", 3.37)),
            "weight_freight_rate": float(settings.get("weight_freight_rate", 0.028)),
            "commission_pct": float(settings.get("commission_pct", 12.0)),
            "return_loss_pct": float(settings.get("return_loss_pct", 4.0)),
            "coupon_pct": float(settings.get("coupon_pct", 0.0)),
            "ad_budget_pct": float(settings.get("ad_budget_pct", 5.0)),
            "target_margin_pct": float(settings.get("target_margin_pct", 25.0)),
            "rub_conversion_divisor": float(settings.get("rub_conversion_divisor", 0.09)),
        }
        pf = calc_profit(product.price_cny or 0, product.weight_kg or 0, v2_settings)

        # 构建AI提示词
        prompt = _build_optimize_prompt(product, target_margin, logistics_cost, exchange_rate)

        if ai_key and ai_key.strip():
            result = await _call_deepseek(prompt, ai_key, ai_model, ai_host)
        else:
            result = _smart_local_optimize(product, target_margin, logistics_cost, exchange_rate)

        # ★ V9.14：优先使用 v2 引擎算出的正确价格；AI 返回的 price_rub 仅作参考
        ai_price_rub = result.get("price_rub")
        if ai_price_rub and abs(ai_price_rub - pf["selling_price_rub"]) / max(pf["selling_price_rub"], 1) < 0.3:
            # AI 价格与 v2 偏差 < 30%，取 AI 的（AI 可能考虑了竞品因素）
            price_rub = round(ai_price_rub, 0)
        else:
            # 偏差过大或 AI 没返回，用 v2 标准公式
            price_rub = pf["selling_price_rub"]

        title_ru = result.get("title_ru", "")
        description_ru = result.get("description_ru", "")
        keywords = result.get("keywords", "")
        # ★ 中文翻译（供运营审核俄语内容）
        title_ru_cn = result.get("title_ru_cn", "")
        description_ru_cn = result.get("description_ru_cn", "")
        keywords_cn = result.get("keywords_cn", "")

        # 更新数据库
        # 注意：以下文案字段遵循「已有则保留」原则——AI 工作台(06文案/07标签/生图)
        # 生成的俄语文案质量更高，AI 补全(本函数)只在字段为空时填充，避免覆盖好内容。
        # 价格/划线价始终按最新成本重算（定价是动态的，不受此保护）。
        if not product.title_ru:
            product.title_ru = title_ru
        if not product.description_ru:
            product.description_ru = description_ru
        product.price_rub = round(price_rub, 0)
        product.old_price_rub = round(price_rub * 1.2) if price_rub else 0
        if not product.keywords:
            product.keywords = keywords
        if not product.title_ru_cn:
            product.title_ru_cn = title_ru_cn
        if not product.description_ru_cn:
            product.description_ru_cn = description_ru_cn
        if not product.keywords_cn:
            product.keywords_cn = keywords_cn
        # AI优化完成后状态改为 optimized（用户点优化后应立即看到"已优化"）
        product.status = "optimized"
        # ★ V9.15：利润率直接从 v2 引擎取（准确值）
        product.profit_margin = pf["actual_margin_pct"]
        db.commit()

        return {
            "success": True,
            "product_id": product_id,
            "title_ru": title_ru,
            "description_ru": description_ru,
            "price_rub": round(price_rub, 2),
            "keywords": keywords,
            "title_ru_cn": title_ru_cn,
            "description_ru_cn": description_ru_cn,
            "keywords_cn": keywords_cn,
            "profit_margin": product.profit_margin,
            "method": "ai" if (ai_key and ai_key.strip()) else "local",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        db.close()


def _build_optimize_prompt(product, target_margin, logistics_cost, exchange_rate) -> str:
    """构建AI优化提示词 — V2 专业版：高质量俄语电商文案"""
    specs_str = ""
    if product.specs:
        specs_items = []
        for k, v in product.specs.items():
            k_ru = RU_TRANSLATIONS.get(k, k)
            v_ru = RU_TRANSLATIONS.get(v, v)
            specs_items.append(f"  {k_ru}: {v}")
        specs_str = "\n".join(specs_items)

    title_hint = product.title_cn or "товар"
    if len(title_hint) > 120:
        title_hint = title_hint[:120] + "..."

    return f"""Ты — эксперт Ozon-селлер с 5-летним опытом. Твоя задача: превратить китайский товар из 1688 в ПРЕВОСХОДНУЮ карточку товара для российского маркетплейса Ozon.

【ИСХОДНЫЕ ДАННЫЕ】
Название (CN): {title_hint}
Описание (CN): {(product.description_cn or '')[:600]}
Характеристики:
{specs_str or '  —'}
Закупочная цена: {product.price_cny or 0} ¥
Вес: {product.weight_kg or '~0.3'} кг

【ФОРМАТ ОТВЕТА — ОБЯЗАТЕЛЬНО все 7 полей!】
Верни ТОЛЬКО валидный JSON (без markdown). Структура:
{{
    "title_ru": "русское название 60-140 символов",
    "description_ru": "полное описание 1000-2500 символов",
    "keywords": "10-15 ключевых слов через запятую",
    "price_rub": 0,
    "title_ru_cn": "китайский перевод названия",
    "description_ru_cn": "китайский перевод описания",
    "keywords_cn": "перевод ключевых слов"
}}
⚠️ ВАЖНО: поля title_ru_cn, description_ru_cn, keywords_cn — ОБЯЗАТЕЛЬНЫ! Без них JSON неполный!

【ТРЕБОВАНИЯ К СОДЕРЖАНИЮ】

1. title_ru (название):
   - Формата: [Главное ключевое слово] + [Тип/Бренд] + [2-3 уникальных преимущества]
   - Длина: 60–140 символов
   - Пример: «Перчатки сварочные кожаные утеплённые огнестойкие рабочие зимние»
   - НЕ используй заглавные буквы для всего текста — только первое слово и собственные названия

2. description_ru (описание):
   Это САМАЯ ВАЖНАЯ часть. Напиши ПОЛНОЕ продающее описание по этой структуре:

   Параграф 1 (2-3 предложения): Для кого этот товар? Какую проблему решает? Почему он нужен прямо сейчас?
   Параграф 2 (4-6 bullet-пунктов с эмодзи): Главные преимущества. Каждый пункт — конкретная выгода, а не общая фраза.
      Правильно: «Выдерживает температуру до -30°C — руки не мёрзнут даже на улице зимой»
      Неправильно: «Тёплый и качественный»
   Параграф 3: Технические характеристики в виде списка (материал, размеры, вес, особенности).
   Параграф 4: Сфера применения — где и кто использует этот товар (строители, сварщики, автомобилисты...).
   Параграф 5: Комплектация и условия использования/ухода.

   ОБЪЁМ: минимум 1000 символов, оптимально 1500–2500 символов. Чем подробнее — тем выше конверсия!

3. keywords (ключевые слова):
   - 10–15 ключевых слов через запятую
   - Включай РАЗНООБРАЗНЫЕ типы:
     a) Основное название товара (2-3 варианта)
     b) Синонимы и народные названия
     c) Применение/сфера («для сварки», «рабочие», «зимние»)
     d) Характеристики-модификаторы («кожаные», «утеплённые», «огнестойкие»)
     e) Длинные хвосты (3-4 слова) — это даёт дешёвый трафик
   - ЗАПРЕЩАЕТСЯ повторять одно и то же слово более 2 раз!
   - Пример хорошего набора: «сварочные перчатки, кожаные перчатки, рабочие перчатки, перчатки для сварщика, защитные перчатки, спилковые перчатки, утеплённые рабочие перчатки, перчатки МБС, огнестойкие перчатки, строительные перчатки, зимние рабочие перчатки мужские»

4. price_rub: целое число (рублей)

5. ★ ПЕРЕВОД НА КИТАЙСКИЙ (обязательное поле!):
   - title_ru_cn: точный перевод title_ru на китайский
   - description_ru_cn: полный перевод description_ru на китайский (сохраняя структуру)
   - keywords_cn: перевод ключевых слов на китайский, через запятую
   Перевод должен быть ТОЧНЫМ — по нему оператор проверяет качество русского текста!
"""


async def _call_deepseek(prompt: str, api_key: str, model: str, api_host: str = "") -> dict:
    """调用大模型 API（兼容 OpenAI 协议，支持 DeepSeek / 千问 / 自定义 host）"""
    # 1. 确定基础 URL：优先用传入的 api_host
    if not api_host:
        if "deepseek" in model.lower():
            api_host = "https://api.deepseek.com/v1"
        else:
            api_host = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    # 2. 去掉末尾斜杠，统一拼接 /chat/completions
    api_host = api_host.rstrip("/")
    url = f"{api_host}/chat/completions"

    # 3. 智能 model 校验：若 host 是千问但 model 写成了 deepseek-chat，自动切换
    is_qwen_host = ("dashscope" in api_host) or ("maas" in api_host) or ("aliyuncs" in api_host)
    if is_qwen_host and "deepseek" in model.lower():
        model = "qwen-plus"
    if (not is_qwen_host) and ("qwen" in model.lower() or "tongyi" in model.lower()):
        # model 是千问但 host 不是千问，可能配错了，走 deepseek 兜底
        if "deepseek" not in api_host:
            api_host = "https://dashscope.aliyuncs.com/compatible-mode/v1"
            url = f"{api_host}/chat/completions"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Ты — эксперт Ozon-селлер и профессиональный копирайтер с 5-летним опытом. Пишешь продающие карточки товаров на русском языке для российских покупателей. Отвечай ТОЛЬКО валидным JSON. Описания должны быть подробными, конкретными и убедительными. ★ ОБЯЗАТЕЛЬНО возвращай все 7 полей JSON, включая китайский перевод (title_ru_cn, description_ru_cn, keywords_cn) — это обязательно!"},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.75,
        "max_tokens": 6000,  # ★ V9.16 加大：长描述(1000-2500字符)+中文翻译需要足够token
    }

    async with httpx.AsyncClient(timeout=90) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code == 200:
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return _parse_ai_response(content)
        else:
            raise Exception(f"AI API返回错误 {resp.status_code}: {resp.text[:200]}")


def _parse_ai_response(content: str) -> dict:
    """解析AI返回的JSON"""
    content = content.strip()
    # 去掉markdown代码块
    if content.startswith("```"):
        parts = content.split("```")
        if len(parts) >= 2:
            content = parts[1]
            if content.startswith("json"):
                content = content[4:]
    content = content.strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # 尝试用正则提取key-value（含翻译字段）
        result = {}
        for key in ["title_ru", "description_ru", "keywords", "price_rub",
                     "title_ru_cn", "description_ru_cn", "keywords_cn"]:
            pat = rf'"{key}"\s*:\s*'
            m = re.search(pat + r'"([^"]*)"', content, re.DOTALL)
            if not m:
                m = re.search(pat + r'([^,}\n]+)', content)
            if m:
                val = m.group(1).strip().strip('"')
                if key == "price_rub":
                    try:
                        result[key] = round(float(val), 2)
                    except ValueError:
                        result[key] = 999
                else:
                    result[key] = val
        return result


def _smart_local_optimize(product, target_margin, logistics_cost, exchange_rate) -> dict:
    """智能本地优化（无需AI API）- 增强版"""
    title_cn = product.title_cn or "Товар"

    # 1. 生成俄语标题：逐词替换 + 语义组合
    title_ru = _cn_to_ru_title(title_cn)

    # 2. 生成描述
    desc_ru = _generate_ru_description(title_cn, product.specs, product.description_cn)

    # 3. 提取关键词
    keywords = _extract_keywords(title_cn, product.specs)

    # 4. 定价 — ★ V9.14 统一走 profit_engine_v2
    v2_local = {
        "per_item_commission_base": 15.0, "commission_exchange_rate": 0.0935,
        "base_freight": 3.37, "weight_freight_rate": 0.028,
        "commission_pct": 12.0, "return_loss_pct": 4.0,
        "coupon_pct": 0.0, "ad_budget_pct": 5.0,
        "target_margin_pct": min(target_margin, 50),  # 防止传入百分数导致异常
        "rub_conversion_divisor": 0.09,
    }
    pf = calc_profit(product.price_cny or 0, product.weight_kg or 0, v2_local)
    price_rub = pf["selling_price_rub"]

    from app.services.text_sanitizer import sanitize_keywords, sanitize_description
    return {
        "title_ru": sanitize_listing_title(title_ru, max_len=150),
        "description_ru": sanitize_description(desc_ru),
        "keywords": sanitize_keywords(", ".join(keywords[:10])),
        "price_rub": price_rub,
        # 本地模式翻译：直接用原始中文信息作为翻译参考
        "title_ru_cn": title_cn or "",
        "description_ru_cn": product.description_cn or "",
        "keywords_cn": "、".join(keywords[:10]),
    }


def _cn_to_ru_title(title_cn: str) -> str:
    """中文标题转俄语标题"""
    # 替换已知词汇
    result = title_cn
    for cn, ru in sorted(RU_TRANSLATIONS.items(), key=lambda x: -len(x[0])):
        if cn in result:
            result = result.replace(cn, ru)

    # 如果替换后还是中文为主，加前缀
    if any('\u4e00' <= c <= '\u9fff' for c in result):
        result = f"Качественный товар: {result}"

    from app.services.text_sanitizer import sanitize_listing_title
    return sanitize_listing_title(result, max_len=150)


def _generate_ru_description(title_cn: str, specs: dict, desc_cn: str) -> str:
    """生成俄语描述"""
    # 提取品类关键词
    category_word = ""
    for cn_word in ["手套", "手机壳", "耳机", "包包", "鞋子", "手表", "充电器", "数据线"]:
        if cn_word in (title_cn or ""):
            category_word = RU_TRANSLATIONS.get(cn_word, cn_word)
            break

    specs_lines = ""
    if specs:
        for k, v in list(specs.items())[:6]:
            k_ru = RU_TRANSLATIONS.get(str(k), k)
            v_ru = RU_TRANSLATIONS.get(str(v), v)
            specs_lines += f"- {k_ru}: {v_ru}\n"

    return f"""{category_word or 'Качественный товар'} | Быстрая доставка из Китая

【ПРЕИМУЩЕСТВА】
- Высокое качество материалов
- Современный дизайн
- Доступная цена от производителя
- Быстрая отправка со склада
- Подходит для повседневного использования

【ХАРАКТЕРИСТИКИ】
{specs_lines or '- От производителя'}
- Доступны различные цвета и размеры

【КОМПЛЕКТАЦИЯ】
- 1 шт. в упаковке
- Индивидуальная упаковка

【ДОСТАВКА】
- Срок: 10-15 дней по России
- Возможен возврат 14 дней
- Отслеживание заказа"""


def _extract_keywords(title_cn: str, specs: dict) -> list:
    """提取俄语关键词（不再预置 ozon / доставка из китая 等垃圾 token）"""
    keywords = []

    for cn, ru in RU_TRANSLATIONS.items():
        if cn in (title_cn or ""):
            keywords.append(ru.lower())

    if specs:
        for k, v in specs.items():
            k_ru = RU_TRANSLATIONS.get(str(k), "")
            v_ru = RU_TRANSLATIONS.get(str(v), "")
            if k_ru:
                keywords.append(k_ru.lower())
            if v_ru:
                keywords.append(v_ru.lower())

    # 通用电商关键词
    keywords.extend(["качество", "недорого", "новинка", "скидка"])

    return list(set(keywords))  # 去重


def _calc_price(price_cny, exchange_rate: float, margin: float, logistics: float,
                per_item_fee: float = 1.35, coupon_pct: float = 0.0,
                return_loss_pct: float = 0.04) -> float:
    """
    反向定价公式（按用户业务规则 v1.0 2026-07-30）

        卖价 = (货物成本 + 每件佣金 + 运费) / (1 - 平台佣金 - 退货货损率 - 优惠券占比 - 利润率)

    各项参数：
        price_cny         — 1688 进货价（人民币元）
        exchange_rate     — 人民币 -> 卢布的汇率
        margin            — 目标利润率（小数形式，如 0.50 表示 50%）
        logistics         — 卢布运费（不含佣金）
        per_item_fee      — 每件固定佣金（卢布，默认 1.35 = 15元固定 × 0.09 汇率）
        coupon_pct        — 优惠券占比（小数，默认 0）
        return_loss_pct   — 退货货损率（小数，默认 0.04）
    """
    if not price_cny or price_cny <= 0:
        return 0
    cost_rub = price_cny * exchange_rate + per_item_fee + logistics
    divisor = 1.0 - margin - return_loss_pct - coupon_pct
    if divisor <= 0:
        divisor = 0.05
    price_rub = cost_rub / divisor
    return round(price_rub, 2)


def _calc_profit_margin(price_cny, price_rub, exchange_rate, logistics,
                        per_item_fee: float = 1.35, coupon_pct: float = 0.0,
                        return_loss_pct: float = 0.04) -> float:
    """
    根据反向定价公式反推实际利润率（验证用）
    """
    if not price_cny or not price_rub or price_rub <= 0:
        return 0
    cost_rub = price_cny * exchange_rate + per_item_fee + logistics
    # 实际利润率 = (卖价 - 成本) / 卖价 - 扣减率
    return round((price_rub - cost_rub) / price_rub - return_loss_pct - coupon_pct, 1)
