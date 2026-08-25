"""俄文标题合规校验（Ozon 上架前质量门）

纯启发式、零成本，不调用任何外部 API。规则以 Ozon 实际为准，
这里只拦截高频易错项：超长被截断、过短信息不足、含中文、含慎用词/绝对化用语。
"""

import re

# Ozon name 字段官方上限 200 字符（超出会被截断/拒绝）
OZON_TITLE_MAX = 200
# 推荐区间：太短信息不足，太长不利搜索展示
OZON_TITLE_RECOMMEND_MAX = 140
OZON_TITLE_MIN = 5

# 常见 Ozon 慎用词（品牌侵权 / 绝对化用语 / 促销噱头），命中给 warn
_FORBIDDEN_HINTS = [
    "оригинал", "original", "100%", "лучший", "best", "самый",
    "новый", "new", "уникальный", "cheap", "дешев", "бесплат", "free",
]

# 标题应为俄文；含明显中文/英文长单词给 warn
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{3,}")


def validate_title_ru(title: str) -> dict:
    """校验俄文标题合规度（零成本）。

    Returns:
        {"valid": bool, "level": "ok"|"warn"|"error",
         "issues": [str], "suggestions": [str], "length": int}
    """
    issues: list = []
    suggestions: list = []
    raw = (title or "").strip()
    length = len(raw)

    if length == 0:
        return {"valid": False, "level": "error", "issues": ["标题为空"],
                "suggestions": ["请先生成俄语标题"], "length": 0}
    if length > OZON_TITLE_MAX:
        issues.append(f"标题 {length} 字符超过 Ozon 上限 {OZON_TITLE_MAX}，上架会被截断或拒绝")
    elif length > OZON_TITLE_RECOMMEND_MAX:
        issues.append(f"标题 {length} 字符偏长（建议 ≤ {OZON_TITLE_RECOMMEND_MAX}），不利搜索展示")
    if length < OZON_TITLE_MIN:
        issues.append(f"标题过短（{length} 字符），信息不足不利转化")

    if raw != title:
        issues.append("标题首尾含空格，建议去除")
        suggestions.append("去除首尾空格")

    if _CJK_RE.search(raw):
        issues.append("标题含中文字符，Ozon 标题应为俄文")

    low = raw.lower()
    for w in _FORBIDDEN_HINTS:
        if w in low:
            issues.append(f"含慎用词『{w}』（品牌侵权/绝对化用语，Ozon 可能拒审）")
            break

    level = "error" if any(("超过" in i) or ("为空" in i) for i in issues) else (
        "warn" if issues else "ok")
    valid = level != "error"
    return {"valid": valid, "level": level, "issues": issues,
            "suggestions": suggestions, "length": length}
