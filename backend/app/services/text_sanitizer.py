"""上架文本清洗 — 把采集/AI 生成的标题、关键词、描述在上架前与写入时去污染。

与 image_gen.sanitize_product_title 不同：
- 那里是为了不让模型把文字「画」进图片（防失真）。
- 这里是为了 Ozon 上架质量：去掉平台后缀、营销套话、垃圾搜索词、异常括号，
  让标题/标签/描述更干净，从而提升上架成功率与搜索曝光。

设计原则（与「生成即保真」一致——根因预防，而非事后补救）：
1. 输出层兜底：ozon_lister 构建 payload 时必过清洗（无论存储是否被污染）。
2. 源头清洗：ai_optimizer / ai_completer / 工作台保存 写入时即清洗。
3. 存量治理：一次性脚本清洗历史脏数据。
"""
import re

# 平台后缀（出现在标题末尾的采集残留，连其后所有内容一起删）
_PLATFORM_SUFFIX_RE = re.compile(
    r"\s*[-–—|/\\]\s*(阿里巴巴|1688|淘宝|天猫|京东|拼多多|速卖通|"
    r"alibaba|taobao|tmall|aliexpress|amazon|1688\.com|alibaba\.com|"
    r"made[- ]?in[- ]?china)\b.*$",
    re.I,
)
# 平台名（出现在任意位置）
_PLATFORM_NAME_RE = re.compile(
    r"(阿里巴巴|1688|淘宝|天猫|京东|拼多多|速卖通|"
    r"alibaba|taobao|tmall|aliexpress|amazon)",
    re.I,
)
# 营销/质量套话（俄语/英语/中文）—— 仅用于标题与关键词，不用于描述
_MARKETING_RE = re.compile(
    r"(премиум\s*качество|высокое\s*качество|premium\s*quality|high\s*quality|"
    r"отличное\s*качество|"
    r"包邮|正品|爆款|热卖|特价|促销|清仓|厂家直销|一件代发|批发|现货|新款|专柜|"
    r"旗舰店|官方|授权|原厂|高品质|优质|热销|厂家|直销|源头)",
    re.I,
)
# 中文/全角异常括号：保留内部文字，替换为半角括号或删除
_BRACKET_MAP = {
    "【": "(", "】": ")", "《": "<", "》": ">",
    "「": "'", "」": "'", "『": "'", "』": "'",
}
_BRACKET_RE = re.compile(r"[【】\[\]（）()《》「」『』]")
_WS_RE = re.compile(r"\s{2,}")
# CJK 与全角符号（俄语上架描述里的中文/全角全是源数据残留噪声，应清除）
_CJK_RE = re.compile(r"[\u3000-\u303f\uff00-\uffef\u4e00-\u9fff]+")

# 关键词垃圾 token（整段匹配即丢弃）
_KEYWORD_JUNK_RE = re.compile(
    r"^(ozon|ozon\s*ru|доставка\s*из\s*китая|премиум\s*качество|высокое\s*качество|"
    r"новая\s*модель|новый|new\b|规格|参数|详情|fn\d+|free\s*shipping|fast\s*delivery|"
    r"china|китай|made\s*in\s*china|скидка|распродажа|хит\s*продаж|популярный)$",
    re.I,
)


def sanitize_listing_title(title: str, max_len: int = 500) -> str:
    """清洗上架标题：去平台后缀/平台名/营销套话/异常括号，压缩空白。"""
    t = (title or "").strip()
    if not t:
        return ""
    t = _PLATFORM_SUFFIX_RE.sub(" ", t)
    t = _PLATFORM_NAME_RE.sub(" ", t)
    t = _MARKETING_RE.sub(" ", t)
    t = _BRACKET_RE.sub(" ", t)
    t = _WS_RE.sub(" ", t)
    t = t.strip(" ,，、-–—|/\\")
    return t[:max_len].strip()


def sanitize_keywords(keywords: str) -> str:
    """清洗俄语搜索标签：拆词 -> 去污染 -> 丢垃圾 token -> 丢纯中文 -> 去重。"""
    raw = (keywords or "").strip()
    if not raw:
        return ""
    parts = re.split(r"[;,，；]+", raw)
    seen, out = set(), []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        p = _PLATFORM_NAME_RE.sub(" ", p)
        p = _MARKETING_RE.sub(" ", p)
        p = _BRACKET_RE.sub(" ", p)
        p = _WS_RE.sub(" ", p).strip(" ,，、-")
        if not p:
            continue
        if _KEYWORD_JUNK_RE.match(p):
            continue
        # 含中文的搜索词在俄语市场无效（纯中文或中英混排均为噪声），丢弃
        if any("\u4e00" <= c <= "\u9fff" for c in p):
            continue
        low = p.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(p)
    return ", ".join(out)


def sanitize_description(desc: str, max_len: int = 5000) -> str:
    """清洗描述：括号半角化 + 清除中文/全角残留 + 压缩空白。

    本系统是「中文采集 → 俄文上架」链路，description_ru 里出现的中文/全角字符
    都是源数据残留噪声，对俄语买家无意义，应清除并清理由此产生的分隔符残骸。
    """
    d = (desc or "").strip()
    if not d:
        return ""
    chars = []
    for ch in d:
        chars.append(_BRACKET_MAP.get(ch, ch))
    d = "".join(chars)
    d = _BRACKET_RE.sub(" ", d)          # 残留的半角/全角括号删除
    d = _CJK_RE.sub(" ", d)              # 中文/全角残留清除
    d = re.sub(r"\s*[-–—|/:·]\s*", " ", d)  # 清掉被删中文留下的分隔符残骸
    d = _WS_RE.sub(" ", d)
    return d.strip(" ,，、-/|")[:max_len]
