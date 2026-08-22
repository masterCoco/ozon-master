"""Ozon 高分标题 + 标签生成器 — 基于 9 法则教程

教程核心法则（按用户原文）：
  ① 基础名 — 标题开头用搜索量最高的通用品类词（进入搜索池的门票）
  ② 关键属性 — 补充区分核心属性：品牌 / 系列 / 型号
  ③ 购买动机 — 用短语点出真正打动人的地方（差异化优势）
  ④ 规格参数 — 尺寸/容量/重量/功率等放末尾（俄消费者搜索时常带数字参数）
  ⑤ 高转化结构公式 — 核心品类 + 关键属性 + 差异化优势 + (使用人群/场景)

避坑三大雷区：
  ❌ 无意义关键词堆砌（如『跑步男轻便透气耐磨舒适折扣热卖』）
  ❌ 过度夸张（全大写、大量感叹号）
  ❌ 遗漏关键信息（如卖背包不写容量）

特殊规则：
  - 多颜色/款式 → 必须写明"цвет на выбор"或"несколько вариантов"
  - 标题长度 50-200 字符（Ozon 实际允许至 500，但太长会稀释权重）

Ozon 标签/搜索关键词规则：
  - 每个标签 1-5 个词，是俄语短语而非单字
  - 覆盖 5 个维度：品类词 / 属性词 / 场景词 / 同义词 / 长尾词
  - 不与标题完全重复（标题已覆盖的词组合不重复加）
  - 不能堆砌无意义词或与商品无关的词
  - 符合俄罗斯真实搜索习惯（考虑变格、复数等语法形式）
"""
import httpx
import json
import re
from typing import Optional

from app.services.text_sanitizer import sanitize_listing_title, sanitize_keywords


# 高分标题教程注入到 prompt 的常量（俄文+中文对照）
TITLE_RULES = {
    "step1": {
        "title": "Шаг 1 · 明确商品的基础名称",
        "desc": "标题开头用搜索量最高的通用品类词",
        "examples": ["Электробритва", "Детский термос", "Женские кроссовки"],
    },
    "step2": {
        "title": "Шаг 2 · 补充用于区分的核心属性",
        "desc": "买家最想区分的是品牌，其次是系列或型号",
        "examples": ["Braun Series 5", "Nike Air Zoom"],
    },
    "step3": {
        "title": "Шаг 3 · 突出最重要的购买动机",
        "desc": "用短语点出真正打动人的地方（差异化优势）",
        "examples": ["для чувствительной кожи", "быстрый нагрев", "лёгкий дизайн"],
    },
    "step4": {
        "title": "Шаг 4 · 放入必要的规格参数",
        "desc": "尺寸/容量/重量/电池时长放末尾（俄消费者搜索常带数字参数）",
        "examples": ["1.7 л", "5000 мАч", "40 размер"],
    },
    "formula": {
        "title": "Формула · 高转化结构",
        "desc": "核心品类 + 关键属性 + 差异化优势 + (使用人群/场景)",
        "example": "Электрочайник Bosch, 1.7 л, нержавеющая сталь, быстрый нагрев, для дома и офиса",
    },
    "pitfalls": {
        "title": "三大雷区（必须避免）",
        "items": [
            "❌ 无意义的关键词堆砌（如『跑步男轻便透气耐磨舒适折扣热卖』）",
            "❌ 过度夸张写法（全大写或大量感叹号）",
            "❌ 遗漏关键信息（卖背包不写容量，卖充电器不写功率）",
        ],
    },
    "multivariant": {
        "title": "颜色/款式多版本规则",
        "rule": "Если товар доступен в нескольких цветах/вариантах — обязательно укажите «цвет на выбор» или «несколько вариантов».",
    },
}


def _format_image_analysis(ia: dict) -> str:
    """把 05 图片分析结果格式化成 prompt 片段。"""
    if not ia:
        return ""
    features = ia.get("features") or []
    style_tags = ia.get("style_tags") or []
    audience = ia.get("target_audience") or []
    desc = ia.get("description") or ""
    lines = ["═══════════════════════════════════════════════════",
             "【ВИЗУАЛЬНЫЙ АНАЛИЗ ИЗОБРАЖЕНИЯ (наиболее точный источник)】",
             "═══════════════════════════════════════════════════",
             "Эти данные получены нейросетевым анализом реальных фотографий товара. "
             "Они точнее, чем название/описание с платформы-источника, которое часто содержит маркетинговый шум.\n"]
    if features:
        lines.append("Ключевые визуальные признаки (features): " + ", ".join(str(x) for x in features))
    if style_tags:
        lines.append("Стиль/теги (style_tags): " + ", ".join(str(x) for x in style_tags))
    if audience:
        lines.append("Целевая аудитория (target_audience): " + ", ".join(str(x) for x in audience))
    if desc:
        lines.append("Описание изображения: " + str(desc))
    lines.append("")
    return "\n".join(lines)


def _build_prompt(product) -> str:
    """根据商品信息构造 prompt，注入 9 法则 + 20 标签规则。

    如果 product.image_analysis 存在，优先把它作为标题/标签的权威依据
    （比采集标题 CN 更准确），并明确提示模型"优先相信视觉分析"。
    """
    specs_str = ""
    if getattr(product, "specs", None):
        specs_items = []
        for k, v in list((product.specs or {}).items())[:8]:
            specs_items.append(f"  - {k}: {v}")
        specs_str = "\n".join(specs_items)

    title_cn = product.title_cn or ""
    desc_cn = (product.description_cn or "")[:400]
    cat_name = product.category or ""

    ia_block = _format_image_analysis(getattr(product, "image_analysis", None) or {})
    priority_note = (
        "\nВАЖНО: ВИЗУАЛЬНЫЙ АНАЛИЗ используй ТОЛЬКО для ДОПОЛНЕНИЯ визуальными деталями "
        "(цвет, материал, стиль, фактура), НО БАЗОВЫЙ ТИП/КАТЕГОРИЯ ТОВАРА должны СОВПАДАТЬ "
        "с исходным названием (title_cn / title_ru). Если анализ изображения ПРОТИВОРЕЧИТ названию "
        "(например, на фото наушники, а в названии перчатки) — ВСЕГДА следуй названию и считай "
        "анализ ошибочным. Не подменяй суть товара визуальным анализом.\n"
        if ia_block else ""
    )

    return f"""Ты — профессиональный SEO-копирайтер для российского маркетплейса Ozon. Твоя задача — сгенерировать 3 варианта высококонверсионного названия товара + 20 поисковых тегов, строго следуя правилам Ozon.

═══════════════════════════════════════════════════
【ПРАВИЛА ЗАГОЛОВКОВ (9 законов)】
═══════════════════════════════════════════════════

ЗАКОН 1 — База: начни с самого общего высокочастотного слова категории.
ЗАКОН 2 — Ключевые атрибуты: бренд / серия / модель.
ЗАКОН 3 — Главный мотив покупки: кратко подчеркни преимущество.
ЗАКОН 4 — Параметры в конце: ёмкость, размер, вес, мощность.
ЗАКОН 5 — Формула: [Категория] + [Бренд] + [Преимущество] + (Аудитория).
ЗАКОН 6 — Анти-спам: без складирования, без капслока, без "!!!".
ЗАКОН 7 — Многоцветность: добавь "цвет на выбор" если применимо.
ЗАКОН 8 — Длина: 50-200 символов (оптимум 80-150).
ЗАКОН 9 — Естественность: читается как нормальное русское предложение.

═══════════════════════════════════════════════════
【ПРАВИЛА ТЕГОВ (20 поисковых запросов)】
═══════════════════════════════════════════════════

Сгенерируй РОВНО 20 тегов — это поисковые запросы, по которым покупатели найдут товар. Каждый тег — короткая фраза на русском (1-5 слов).

РАСПРЕДЕЛЕНИЕ ТЕГОВ ПО 5 КАТЕГОРИЯМ:

1) category (категорийные, 4 шт) — самые общие высокочастотные слова:
   Пример: "электрочайник", "чайник электрический", "термопот", "кипятильник"

2) attribute (атрибутные, 5 шт) — материал/цвет/функция/бренд:
   Пример: "нержавеющая сталь", "стеклянный чайник", "Bosch чайник"

3) scenario (сценарные, 4 шт) — для кого/зачем/где использовать:
   Пример: "чайник для офиса", "домашний чайник", "подарок на новоселье"

4) synonym (синонимы и формы, 4 шт) — разные способы сказать то же самое:
   Пример: "самовар", "водонагреватель", "прибор для кипячения"

5) longtail (длиннохвостые, 3 шт) — конкретные 3-5 словные запросы:
   Пример: "электрочайник 1.7 литра купить", "чайник bosch цена москва"

ПРАВИЛА ТЕГОВ:
- Все на русском (транслит брендов ОК: "Bosch", "Nike")
- Без спама: не повторяй одно и то же слово 5+ раз
- Без мусора: "купить", "цена", "москва" — только в longtail
- Учитывай русскую грамматику (падежи, множественное число)
- Не дублируй точные фразы из заголовка

{ia_block}
═══════════════════════════════════════════════════
【ИСХОДНЫЕ ДАННЫЕ (для справки, меньший приоритет)】
═══════════════════════════════════════════════════
Название (CN): {title_cn}
Описание (CN): {desc_cn}
Категория: {cat_name}
Характеристики:
{specs_str or '  (не указаны)'}
{priority_note}
═══════════════════════════════════════════════════
【ЗАДАНИЕ】
═══════════════════════════════════════════════════
Сгенерируй 3 варианта заголовка + 20 тегов.

Верни ТОЛЬКО валидный JSON (без markdown, без ```):

{{
  "variants": [
    {{
      "id": "v1_conservative",
      "title": "Куртка зимняя мужская Northland Polar, ветрозащитная, для города",
      "strategy": "консервативный",
      "char_count": 65,
      "highlights": ["Northland Polar", "ветрозащитная", "для города"],
      "law_applied": ["Закон 1-5"]
    }},
    {{
      "id": "v2_motivation",
      "title": "...",
      "strategy": "мотивация",
      "char_count": 0,
      "highlights": [],
      "law_applied": []
    }},
    {{
      "id": "v3_params",
      "title": "...",
      "strategy": "параметры",
      "char_count": 0,
      "highlights": [],
      "law_applied": []
    }}
  ],
  "tags": [
    {{"value": "электрочайник", "type": "category"}},
    {{"value": "чайник электрический", "type": "category"}},
    {{"value": "нержавеющая сталь", "type": "attribute"}},
    {{"value": "чайник для офиса", "type": "scenario"}},
    {{"value": "водонагреватель", "type": "synonym"}},
    {{"value": "электрочайник 1.7 литра купить", "type": "longtail"}}
  ],
  "current_ru_title": "{product.title_ru or ''}",
  "tips": "одна короткая рекомендация"
}}
"""


async def _call_qwen(prompt: str, api_key: str, model: str, api_host: str) -> dict:
    """调用千问（兼容 OpenAI 协议）"""
    api_host = api_host.rstrip("/")
    url = f"{api_host}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Ты профессиональный копирайтер Ozon. Отвечай ТОЛЬКО валидным JSON без markdown."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 2500,
    }
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code != 200:
            raise Exception(f"AI API 返回 {resp.status_code}: {resp.text[:200]}")
        content = resp.json()["choices"][0]["message"]["content"]
        return _parse_response(content)


def _sanitize_result(result: dict, product) -> dict:
    """清洗 AI/本地生成的标题与标签，剔除平台/营销/垃圾 token。"""
    variants = result.get("variants") or []
    for v in variants:
        clean = sanitize_listing_title(v.get("title", ""))
        v["title"] = clean
        v["char_count"] = len(clean)

    tags = result.get("tags") or []
    if tags:
        raw_values = [str(t.get("value", "")) for t in tags]
        cleaned_str = sanitize_keywords(", ".join(raw_values))
        cleaned_values = [x.strip() for x in cleaned_str.split(",") if x.strip()] if cleaned_str else []
        type_map = {}
        for t in tags:
            val = str(t.get("value", "")).strip().lower()
            if val and val not in type_map:
                type_map[val] = t.get("type", "category")
        result["tags"] = [
            {"value": v, "type": type_map.get(v.lower(), "category")}
            for v in cleaned_values[:20]
        ]

    result["current_ru_title"] = sanitize_listing_title(product.title_ru or "")
    return result


def _parse_response(content: str) -> dict:
    """解析千问返回的 JSON（标题候选 + 标签）"""
    content = content.strip()
    # 去掉 markdown 围栏
    if content.startswith("```"):
        parts = content.split("```")
        if len(parts) >= 2:
            content = parts[1]
            if content.lower().startswith("json"):
                content = content[4:]
    content = content.strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # 兜底：正则抓 variants 数组
        m = re.search(r'"variants"\s*:\s*\[(.*?)\]', content, re.DOTALL)
        variants = []
        if m:
            block = m.group(1)
            items = re.findall(r'\{[^{}]*"title"\s*:\s*"([^"]+)"[^{}]*\}', block)
            for i, t in enumerate(items[:3]):
                variants.append({
                    "id": f"v{i+1}",
                    "title": t,
                    "strategy": ["консервативный", "мотивация", "параметры"][i] if i < 3 else "",
                    "char_count": len(t),
                    "highlights": [],
                    "law_applied": [],
                })
        # 兜底：正则抓 tags 数组
        tags = []
        tm = re.search(r'"tags"\s*:\s*\[(.*?)\]', content, re.DOTALL)
        if tm:
            tag_block = tm.group(1)
            tag_items = re.findall(r'"value"\s*:\s*"([^"]+)"', tag_block)
            for t in tag_items[:20]:
                tags.append({"value": t, "type": "category"})
        return {"variants": variants, "tags": tags, "tips": ""}


def _local_generate(product) -> dict:
    """本地兜底：无 AI Key 时用模板生成 3 个候选标题 + 20 个标签"""
    title_cn = product.title_cn or "Товар"

    # 本地兜底也做简单中→俄翻译，避免标题以中文提交到 Ozon
    from app.services.ai_optimizer import RU_TRANSLATIONS
    base_ru = title_cn.replace("新款", "").replace("爆款", "").strip()
    for cn, ru in sorted(RU_TRANSLATIONS.items(), key=lambda x: -len(x[0])):
        if cn in base_ru:
            base_ru = base_ru.replace(cn, ru)
    if any('\u4e00' <= c <= '\u9fff' for c in base_ru):
        base_ru = f"Качественный товар: {base_ru}"
    base = base_ru.strip()[:80]

    weight = ""
    if product.weight_kg:
        weight = f", {int(product.weight_kg * 1000)} г"
    margin = ", выгодная цена"

    # 本地标签生成
    tags = []
    # 品类词
    for cn, ru in RU_TRANSLATIONS.items():
        if cn in (title_cn or ""):
            tags.append({"value": ru.lower(), "type": "category"})
    if not tags:
        tags.append({"value": "товар", "type": "category"})
    # 本地兜底不再硬塞 ozon/доставка/премиум 等垃圾 token，后续统一走 _sanitize_result
    if product.specs:
        for k, v in list(product.specs.items())[:3]:
            k_ru = RU_TRANSLATIONS.get(str(k), str(k))
            v_ru = RU_TRANSLATIONS.get(str(v), str(v))
            tags.append({"value": k_ru.lower(), "type": "attribute"})
            tags.append({"value": v_ru.lower(), "type": "attribute"})
    # 场景词
    tags.append({"value": "для повседневного использования", "type": "scenario"})
    tags.append({"value": "для дома", "type": "scenario"})
    tags.append({"value": "подарок", "type": "scenario"})
    # 同义词
    tags.append({"value": "недорого", "type": "synonym"})
    tags.append({"value": "выгодная цена", "type": "synonym"})
    tags.append({"value": "в наличии", "type": "synonym"})
    # 长尾
    tags.append({"value": f"{base.lower()} купить", "type": "longtail"})
    tags.append({"value": f"{base.lower()} цена", "type": "longtail"})
    tags.append({"value": f"{base.lower()} ozon", "type": "longtail"})
    # 去重，截取 20
    seen = set()
    unique_tags = []
    for t in tags:
        if t["value"] not in seen:
            seen.add(t["value"])
            unique_tags.append(t)

    return {
        "variants": [
            {
                "id": "v1_conservative",
                "title": f"{base}, премиум качество{weight}",
                "strategy": "консервативный",
                "char_count": len(f"{base}, премиум качество{weight}"),
                "highlights": ["премиум качество"],
                "law_applied": ["Закон 1+3"],
            },
            {
                "id": "v2_motivation",
                "title": f"{base}, идеально для повседневного использования{weight}",
                "strategy": "мотивация",
                "char_count": len(f"{base}, идеально для повседневного использования{weight}"),
                "highlights": ["для повседневного использования"],
                "law_applied": ["Закон 1+3"],
            },
            {
                "id": "v3_params",
                "title": f"{base}{weight}{margin}, несколько вариантов",
                "strategy": "параметры",
                "char_count": len(f"{base}{weight}{margin}, несколько вариантов"),
                "highlights": ["несколько вариантов"],
                "law_applied": ["Закон 4+7"],
            },
        ],
        "tags": unique_tags[:20],
        "current_ru_title": product.title_ru or "",
        "tips": "未配置 AI，使用本地模板。建议配置千问 API 获得更精准生成。",
    }


async def _call_opus_json(prompt: str, api_key: str, base_url: str) -> dict:
    """兜底 AI 后端：当 qwen(ai_api_key) 未配置或失败时，复用系统主用 opus(wawapii) 后端。

    opus_api_key 当前有效且稳定，而 ai_api_key(qwen) 长期为空会导致标题掉回本地模板垃圾。
    本函数让标题生成与描述生成(同样走 opus)使用同一套可用后端，消除「标题垃圾 / 描述正常」的不一致。

    注意：opus 挂掉时必须是「快速失败」——用短超时 + 不重试，避免标题接口卡 3 分钟才降级。
    短超时(20s)对 haiku 模型足够，且失败即走本地模板兜底，不影响上架流程可用性。
    """
    from app.services.opus_client import OpusClient

    if not api_key:
        raise ValueError("opus key 未配置")
    # 独立实例 + 短超时，不污染全局单例的 60s 超时，也不触发 3 次重试
    client = OpusClient(api_key=api_key, base_url=base_url or "", timeout=20.0)
    messages = [
        {"role": "system", "content": "Ты профессиональный копирайтер Ozon. Отвечай ТОЛЬКО валидным JSON без markdown."},
        {"role": "user", "content": prompt},
    ]
    return await client.chat_json(
        messages,
        model="claude-haiku-4-5-20251001",
        temperature=0.7,
        max_tokens=2500,
        retries=1,
    )


async def generate_ozon_title(product, settings: dict) -> dict:
    """主入口：生成 3 个候选俄语标题 + 20 个 Ozon 搜索标签

    后端优先级（解决「标题走死 key 掉本地模板」根因）：
      1. ai_api_key(qwen) 可用 → 用 qwen
      2. 否则 opus_api_key(wawapii, 当前有效) 可用 → 用 opus（与描述生成同后端）
      3. 都没有 → 本地模板兜底

    Args:
        product: Product 模型实例
        settings: 配置字典（ai_api_key / ai_model / ai_api_host / opus_api_key / opus_base_url）

    Returns:
        {
          "success": True,
          "variants": [{id, title, strategy, char_count, highlights, law_applied}],
          "tags": [{value, type}],   # 20 个标签，type: category/attribute/scenario/synonym/longtail
          "current_ru_title": str,
          "tips": str,
          "method": "ai" | "ai-opus" | "local",
          "rules": {step1..multivariant}
        }
    """
    ai_key = (settings.get("ai_api_key") or "").strip()
    ai_model = settings.get("ai_model") or "qwen-plus"
    ai_host = settings.get("ai_api_host") or "https://dashscope.aliyuncs.com/compatible-mode/v1"
    opus_key = (settings.get("opus_api_key") or "").strip()
    opus_url = settings.get("opus_base_url") or "https://wawapii.com/v1"

    try:
        if ai_key:
            prompt = _build_prompt(product)
            result = await _call_qwen(prompt, ai_key, ai_model, ai_host)
            method = "ai"
        elif opus_key:
            # ai_api_key 空时，复用系统主用 opus 后端，避免掉回本地模板垃圾
            prompt = _build_prompt(product)
            result = await _call_opus_json(prompt, opus_key, opus_url)
            method = "ai-opus"
        else:
            result = _local_generate(product)
            method = "local"
    except Exception as e:
        # qwen 失败但 opus 可用 → 用 opus 兜底；都没有 → 本地模板
        if ai_key and opus_key:
            try:
                result = await _call_opus_json(_build_prompt(product), opus_key, opus_url)
                method = "ai-opus-fallback"
            except Exception:
                result = _local_generate(product)
                result["tips"] = f"AI 调用失败，已降级本地模板: {str(e)[:80]}"
                method = "local-fallback"
        else:
            result = _local_generate(product)
            result["tips"] = f"AI 调用失败，已降级本地模板: {str(e)[:80]}"
            method = "local-fallback"

    result = _sanitize_result(result, product)

    return {
        "success": True,
        "variants": result.get("variants", []),
        "tags": result.get("tags", []),
        "current_ru_title": result.get("current_ru_title", ""),
        "tips": result.get("tips", ""),
        "method": method,
        "rules": TITLE_RULES,
    }