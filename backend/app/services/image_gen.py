"""统一 AI 生图服务（全系统唯一生图入口）

所有生图链路（商品库画廊、AI 工作台、一键流水线自动生图）都委托本模块：
- generate_for_product(): 为商品生成 listing 组图 → OSS → 落库 product.images
- generate_raw():         裸文生图（工作台自由创作，不落库）

生图模型: visionary 中转站 (gpt-image-2 / nano-banana 系列), 支持文生图 + 图生图。
文本 chat/分析走独立的 wawapii 中转站 (Claude 系列), 两者客户端互相隔离。
配置来源: 生图读 settings 表 image_api_key / image_base_url; 文本读 opus_api_key / opus_base_url。
"""
import asyncio
import json
import logging
import re
import time
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import Settings as SettingsModel
from app.services.opus_client import MODEL_RESOLUTIONS, VISIONARY_MODELS

logger = logging.getLogger(__name__)


# ============================================================
# 生图花费埋点（对账）：每次生图事件落库，区分真实生图 / 缓存复用 / 预检拦截
# ============================================================
def _log_gen_event(db, **fields):
    """落库一次生图事件。失败仅告警，绝不影响主生图流程。"""
    try:
        from app.models import ImageGenLog
        db.add(ImageGenLog(**fields))
        db.commit()
    except Exception as e:
        logger.warning(f"[花费埋点] 写日志失败(已忽略): {e}")


# ============================================================
# 风格预设（文生图: 仅作为追加到提示词结尾的风格后缀）
# ============================================================
STYLE_PRESETS = {
    "white_bg": {
        "name": "纯白底电商图",
        "prompt_suffix": "Pure white background, studio lighting, product centered, e-commerce style, high detail, 4K",
    },
    "home_scene": {
        "name": "温馨家居场景",
        "prompt_suffix": "Warm natural lighting, cozy home interior, lifestyle photography, soft shadows",
    },
    "outdoor": {
        "name": "户外自然场景",
        "prompt_suffix": "Outdoor, golden hour lighting, cinematic, natural environment, depth of field",
    },
    "instagram": {
        "name": "Instagram风格",
        "prompt_suffix": "Warm tones, flat lay composition, trendy aesthetic, bokeh background, Instagram style",
    },
    "minimalist": {
        "name": "极简高级感",
        "prompt_suffix": "Minimalist, neutral gray background, clean composition, premium product photography",
    },
    "russia": {
        "name": "俄罗斯本土场景",
        "prompt_suffix": "Moscow cityscape background, winter atmosphere, snow, Russian architecture, cinematic",
    },
}


# ============================================================
# 专业电商 Listing 图角色定义（唯一来源）
# ============================================================
# 通用一致性前缀：所有角色都必须先声明“参考图即真实产品，不得篡改外观”
_CONSISTENCY_PREFIX = (
    "Use the provided reference image(s) as the EXACT product to sell. "
    "Keep the product's shape, color, material, texture, logos, labels, stitching, patterns and all visible details "
    "IDENTICAL to the reference. Do NOT invent a different product, do NOT change the design, "
    "do NOT add or remove parts. Only change the background, lighting, camera angle and composition. "
)

# ------------------------------------------------------------
# 真实度档位（PM 阶段2）：控制"保持一致"与"允许创作"的强度
#   strict   : 电商主图/详情图刚需，产品必须像素级还原，禁止人物与虚构道具
#   balanced : 默认，产品保持一致，允许换背景/光线/角度与合理道具
#   creative : 营销氛围图，允许场景化演绎，仅要求产品品类与主色一致
# ------------------------------------------------------------
FIDELITY_LEVELS = ("strict", "balanced", "creative")

_FIDELITY_PREFIX = {
    "strict": (
        _CONSISTENCY_PREFIX +
        "CRITICAL: the product in the output MUST be a pixel-faithful reproduction of the reference product. "
        "Do NOT add any human, hand, model, mascot, robot or fictional prop. "
        "Do NOT stylize, do NOT redesign, do NOT change proportions. "
        "The product must remain the single dominant subject filling the frame. "
    ),
    "balanced": _CONSISTENCY_PREFIX,
    "creative": (
        "Use the provided reference image(s) as the product identity source. "
        "Keep the same product category, overall shape and main colors as the reference, "
        "but you may present it in a richer marketing scene with props, models and atmosphere. "
    ),
}


def build_fidelity_prefix(fidelity: str = "balanced") -> str:
    """按真实度档位取一致性前缀（非法值回退 balanced）"""
    return _FIDELITY_PREFIX.get(fidelity if fidelity in FIDELITY_LEVELS else "balanced")


def _has_consistency_prefix(prompt: str) -> bool:
    """判断 prompt 是否已带任一档位的一致性声明，避免重复拼接"""
    head = (prompt or "")[:120].lower()
    return "reference image" in head and ("exact product" in head or "product identity" in head)


# ------------------------------------------------------------
# 失真根因治理（PM 阶段4）：禁止模型凭文字虚构产品外观
#
# 实测证据：商品标题 "华美盾短款牛皮电焊手套...- 阿里巴巴, премиум качество"
# 被原样拼进生图 prompt，模型据此在手套上写出「华美盾」字样、改成加长款，
# 一致性质检仅 45 分。根因是「文字描述与参考图打架，模型倾向听文字」。
#
# 治理原则：有参考图时，产品外观信息只能来自图像，绝不能来自文字。
# ------------------------------------------------------------

# 硬性负向指令：不允许出现参考图上并不存在的任何文字与品牌标识
_NO_INVENTED_TEXT_RULE = (
    "STRICT NEGATIVE CONSTRAINT: do NOT render any text, letters, words, Chinese characters, "
    "Cyrillic text, numbers, captions, watermark, brand name, trademark, sticker or logo, "
    "UNLESS that exact marking is already clearly visible on the reference product itself. "
    "Never invent branding, never add packaging text, never add promotional badges. "
)

# 输出清理指令（失真治理配套，解决「生成图自带 1688/Ali 水印」的质量硬伤）：
# 1688 采集图普遍带平台水印/边框/卖家 LOGO，而上面的保真前缀要求「labels/logos 保持一致」，
# 模型会据此把水印也当成要保留的元素 → 上架图携带中文水印，极不专业。
# 本指令明确：水印/边框/平台 LOGO 不属于「产品本身的标签」，必须清除，输出干净商拍图。
_REMOVE_WATERMARK_RULE = (
    "OUTPUT CLEANUP: the reference image is very likely a marketplace screengrab (1688 / AliExpress / "
    "Alibaba / Taobao) carrying a WATERMARK, border stamp, QR code, seller logo or promotional badge. "
    "These overlays are NOT part of the actual product — you MUST REMOVE them completely and produce a "
    "clean, professional product photo with a plain background and NO overlaid text, mark or platform logo. "
    "Keep only the real product (its shape, color, material, real sewn-in labels), never keep the "
    "marketplace watermark or any Chinese/Russian promotional text baked into the source. "
)

# 标题噪声：平台后缀、营销词、采集残留 —— 这些词进 prompt 会直接被模型画成画面元素
_TITLE_NOISE_RE = [
    re.compile(r"\s*[-–—|]\s*(阿里巴巴|1688|淘宝|天猫|京东|拼多多|亚马逊|速卖通|"
               r"alibaba|taobao|tmall|aliexpress|amazon)\s*$", re.I),
    re.compile(r"(阿里巴巴|1688|淘宝|天猫|京东|拼多多|速卖通)", re.I),
    re.compile(r"(премиум\s*качество|высокое\s*качество|premium\s*quality)", re.I),
    re.compile(r"(包邮|正品|爆款|热卖|特价|促销|清仓|厂家直销|一件代发|批发|现货|"
               r"新款|专柜|旗舰店|官方|授权)", re.I),
    re.compile(r"[【】\[\]（）()《》&quot;&quot;''!！?？*~]+"),
    re.compile(r"\s{2,}"),
]


def sanitize_product_title(title: str) -> str:
    """清洗商品标题，供「无参考图」的纯文生图场景使用。

    只做减法：剔除平台后缀、营销词、采集残留与标点噪声。
    注意：即使清洗过，有参考图时也不应把标题拼进 prompt（品牌名无法可靠识别，
    一旦漏进去模型就会把品牌字样画到产品上）。
    """
    t = (title or "").strip()
    if not t:
        return ""
    for rx in _TITLE_NOISE_RE:
        t = rx.sub(" ", t)
    return t.strip(" ,，、-–—|").strip()


def compose_listing_prompt(
    role_prompt: str,
    *,
    has_reference: bool,
    fidelity: str = "balanced",
    scene_prompt: str = "",
    clean_title: str = "",
    extra_fix: str = "",
) -> str:
    """组装最终发给生图模型的 prompt（生成与预览共用，保证「预览即实发」）。

    失真治理的核心规则：**有参考图时绝不把商品标题拼进 prompt。**

    标题形如 "华美盾短款牛皮电焊手套...- 阿里巴巴, премиум качество"，
    其中品牌名、平台后缀、关键词堆砌都会被模型当作绘制指令。实测两次独立生图
    分别得 45 / 35 分，质检均报「手套上凭空出现中文字符/品牌 LOGO」「品类被改」。
    图生图场景下产品外观只能由参考图决定，文字只负责场景 / 灯光 / 构图。
    """
    base_prompt = role_prompt or ""
    if base_prompt.startswith(_CONSISTENCY_PREFIX):
        base_prompt = base_prompt[len(_CONSISTENCY_PREFIX):]

    if has_reference:
        # 图生图：产品外观 100% 由参考图决定，禁止任何产品描述文字进入
        if not _has_consistency_prefix(base_prompt):
            base_prompt = build_fidelity_prefix(fidelity) + base_prompt
        parts = [base_prompt, scene_prompt, _NO_INVENTED_TEXT_RULE, _REMOVE_WATERMARK_RULE]
    else:
        # 纯文生图：无图可依只能靠文字，但标题必须先清洗（去品牌/平台/营销词）
        parts = [base_prompt, clean_title, scene_prompt]

    prompt = ", ".join(p.strip() for p in parts if p and p.strip())
    if extra_fix:
        prompt = f"{prompt}. CORRECTION FROM QC: {extra_fix}"
    return prompt


def detect_title_leak(prompt: str, raw_title: str) -> dict:
    """自检：prompt 里是否泄漏了商品标题的文字片段。

    品牌名（如「华美盾」）一旦漏进 prompt，模型就会把它当作要绘制的文字，
    直接印到产品上。这个检测让「标题已隔离」变成可验证的事实，而非承诺。
    """
    leaked = []
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}|[А-Яа-яЁё]{3,}", raw_title or ""):
        if seg in (prompt or "") and seg not in leaked:
            leaked.append(seg)
    return {"clean": not leaked, "leaked": leaked}


# 生图失败归因：区分「账号额度」「参数非法」「超时」，让前端给出可行动提示
def classify_gen_error(msg: str) -> str:
    raw = msg or ""
    m = raw.lower()
    if "额度" in raw or "quota" in m or "insufficient" in m or "balance" in m or " 403" in m or "403:" in m:
        return "quota"
    if "不支持" in raw or "invalid_request" in m or "400:" in m:
        return "invalid_param"
    if "timeout" in m or "超时" in raw or "timed out" in m:
        return "timeout"
    if "401" in m or "unauthorized" in m or "api key" in m:
        return "auth"
    return "unknown"


_ERROR_HINTS = {
    "quota": "生图中转站（visionary）API Key 额度已用尽，需充值或更换 Key 后才能继续生图。"
             "此为账号余额问题，与生图参数无关。",
    "invalid_param": "生图参数被模型拒绝（常见于分辨率/尺寸与所选模型不匹配），请换模型或分辨率重试。",
    "timeout": "生图任务超时，通常是中转站排队拥塞，可稍后重试或减少生成数量。",
    "auth": "生图 API Key 无效或未配置，请到设置页检查。",
    "unknown": "",
}


def build_error_payload(msg: str) -> dict:
    """把原始异常信息转成结构化错误，便于前端精确提示而不是笼统「生成失败」"""
    et = classify_gen_error(msg)
    return {"error_type": et, "error": msg, "hint": _ERROR_HINTS.get(et, "")}


def preview_listing_prompts(
    db: Session,
    product_id: int,
    style_key: str = "white_bg",
    custom_prompt: str = "",
    custom_prompts: Optional[List[str]] = None,
    n_images: int = 5,
    use_reference: bool = True,
    reference_images: Optional[List[str]] = None,
    fidelity: str = "balanced",
    model: str = "gpt-image-2",
) -> dict:
    """零成本预览：返回「实际会发给模型」的 prompt，不调用生图接口、不消耗额度。

    用途：在额度不足或不想浪费额度时，直接确认商品标题（尤其品牌名）
    是否已被隔离在 prompt 之外 —— 这是失真治理最核心的一条。
    """
    from app.models import Product

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"success": False, "error": f"商品 #{product_id} 不存在"}

    if fidelity not in FIDELITY_LEVELS:
        fidelity = "balanced"
    n_images = max(1, min(int(n_images or 5), 8))

    raw_title = product.title_ru or product.title_cn or ""
    clean_title = sanitize_product_title(raw_title)
    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["white_bg"])
    scene_prompt = custom_prompt or style["prompt_suffix"]

    if custom_prompts and isinstance(custom_prompts, list) and len(custom_prompts) > 0:
        roles = [{"role": f"ai_{i}", "label": f"AI{i + 1}", "prompt": str(p)}
                 for i, p in enumerate(custom_prompts[:n_images])]
    else:
        roles = ROLE_PROMPTS[:n_images]

    if reference_images:
        refs = [r for r in reference_images if r]
    elif use_reference:
        refs = _collect_reference_images(product)
    else:
        refs = []

    final_model, switched_from = pick_reference_model(model, bool(refs))
    items = []
    for r in roles:
        p = compose_listing_prompt(
            r["prompt"], has_reference=bool(refs), fidelity=fidelity,
            scene_prompt=scene_prompt, clean_title=clean_title,
        )
        leak = detect_title_leak(p, raw_title)
        items.append({
            "role": r["role"], "label": r.get("label") or r["role"],
            "prompt": p, "length": len(p),
            "title_leak": leak["leaked"], "title_isolated": leak["clean"],
        })

    all_clean = all(i["title_isolated"] for i in items)
    return {
        "success": True,
        "product_id": product_id,
        "raw_title": raw_title,
        "clean_title": clean_title,
        "model": final_model,
        "model_switched_from": switched_from,
        "resolution_note": f"{final_model} 支持的分辨率: "
                           f"{'/'.join(MODEL_RESOLUTIONS.get(final_model, ('1K',)))}",
        "fidelity": fidelity,
        "reference_count": len(refs),
        "reference_images": refs[:3],
        "prompts": items,
        "title_isolated": all_clean,
        "message": ("✅ 商品标题（含品牌名）已完全隔离在 prompt 之外，产品外观只由参考图决定"
                    if all_clean and refs else
                    "⚠️ prompt 中仍出现标题文字片段，模型可能把这些字画到产品上"
                    if not all_clean else
                    "⚠️ 未找到参考图，当前为纯文生图，无法保证与原产品一致"),
    }

ROLE_PROMPTS = [
    {
        "role": "hero",
        "label": "白底主图",
        "prompt": (
            _CONSISTENCY_PREFIX +
            "Professional e-commerce hero shot, pure white background (#FFFFFF), "
            "studio softbox lighting from 45 degrees top-left and top-right, "
            "product perfectly centered, sharp clean edges, high-resolution product photography style, 4K quality"
        ),
    },
    {
        "role": "hero_45",
        "label": "45度角展示",
        "prompt": (
            _CONSISTENCY_PREFIX +
            "Same exact product shown from a 45-degree three-quarter angle view, "
            "pure white background, professional studio lighting, product photography, "
            "show the side profile and front together, centered composition"
        ),
    },
    {
        "role": "detail_texture",
        "label": "材质细节特写",
        "prompt": (
            _CONSISTENCY_PREFIX +
            "Extreme close-up macro shot of the exact product material texture and surface detail, "
            "shallow depth of field, pure white or light gray background, "
            "product photography detail shot style"
        ),
    },
    {
        "role": "detail_feature",
        "label": "功能卖点特写",
        "prompt": (
            _CONSISTENCY_PREFIX +
            "Close-up showing the key functional feature of this exact product in action, "
            "real-world usage close-up, clean background, professional product demonstration photo"
        ),
    },
    {
        "role": "lifestyle_work",
        "label": "工作场景使用",
        "prompt": (
            _CONSISTENCY_PREFIX +
            "Person wearing/using this exact product in a realistic work environment, "
            "natural lighting, candid action shot showing practical use, "
            "lifestyle product photography, authentic usage scenario"
        ),
    },
    {
        "role": "lifestyle_scene",
        "label": "生活场景氛围",
        "prompt": (
            _CONSISTENCY_PREFIX +
            "This exact product placed in a natural lifestyle setting that matches its use case, "
            "warm ambient lighting, shallow depth of field, surrounding props related to the product category, "
            "editorial/lifestyle magazine photography style, aspirational mood"
        ),
    },
    {
        "role": "size_ref",
        "label": "尺寸比例参考",
        "prompt": (
            _CONSISTENCY_PREFIX +
            "This exact product held in an average adult hand for size reference, "
            "or placed next to common objects for scale comparison, "
            "clean light background, natural hand pose, product photography scale reference style"
        ),
    },
    {
        "role": "packaging_set",
        "label": "组合套装展示",
        "prompt": (
            _CONSISTENCY_PREFIX +
            "This exact product displayed as a complete set with accessories and packaging, "
            "flat lay or organized arrangement on white/light surface, "
            "top-down or slight angle view, e-commerce bundle display style, "
            "show everything included in the purchase"
        ),
    },
]


# ============================================================
# 配置 / 客户端
# ============================================================
def _load_oss_config(db: Session) -> dict:
    keys = [
        "oss_access_key_id", "oss_access_key_secret",
        "oss_bucket_name", "oss_endpoint",
    ]
    result = {}
    for key in keys:
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        result[key] = s.value if s and s.value else ""
    return result


def get_opus_from_db(db: Session):
    """从 settings 表读取 Opus 配置构建客户端（设置优先, 内置默认兜底）"""
    from app.services.opus_client import get_opus_client, DEFAULT_API_KEY, DEFAULT_BASE_URL
    cfg = {}
    for key in ("opus_api_key", "opus_base_url"):
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        cfg[key] = s.value if s and s.value else ""
    return get_opus_client(
        api_key=cfg.get("opus_api_key") or DEFAULT_API_KEY,
        base_url=cfg.get("opus_base_url") or DEFAULT_BASE_URL,
    )


def get_image_client(db: Session):
    """生图专用客户端: visionary 中转站 (异步任务模式).

    从 settings 读 image_base_url / image_api_key, 缺省用 opus_client 内置的
    VISIONARY_BASE_URL / VISIONARY_API_KEY。 文本(chat/分析/场景识别)走独立的 koozhan 客户端,
    两者互不干扰。
    """
    from app.services.opus_client import get_visionary_client, VISIONARY_API_KEY, VISIONARY_BASE_URL
    cfg = {}
    for key in ("image_api_key", "image_base_url"):
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        cfg[key] = s.value if s and s.value else ""
    return get_visionary_client(
        api_key=cfg.get("image_api_key") or VISIONARY_API_KEY,
        base_url=cfg.get("image_base_url") or VISIONARY_BASE_URL,
    )


def get_default_image_model(db: Session) -> str:
    """读取 settings 表的 image_model 作为生图默认模型。

    设置页面可改该值（无需改代码），调用方未显式指定 model 时回退到这里。
    若设置值不在白名单内（被手改坏），回退到 gpt-image-2。
    """
    s = db.query(SettingsModel).filter(SettingsModel.key == "image_model").first()
    val = s.value if s and s.value else ""
    if val not in VISIONARY_MODELS:
        return "gpt-image-2"
    return val


# ------------------------------------------------------------
# 参考图模式的模型优选（失真治理配套）
#
# gpt-image-2 偏「文生图」，拿到参考图也倾向按 prompt 重画一件新产品；
# nano-banana 系列基于 Gemini 图像编辑，对「保持同一件产品」的还原度明显更好。
# 因此有参考图时，把弱保持模型自动升级为图像编辑型模型。
# ------------------------------------------------------------
_WEAK_REFERENCE_MODELS = ("gpt-image-2",)
_PREFERRED_REFERENCE_MODEL = "nano-banana-pro"


def pick_reference_model(model: str, has_reference: bool) -> tuple:
    """有参考图时优选保持力更强的模型。

    Returns:
        (最终使用的 model, 被替换掉的原 model 或 "")
    """
    if not has_reference or not model:
        return model, ""
    if model in _WEAK_REFERENCE_MODELS and _PREFERRED_REFERENCE_MODEL in VISIONARY_MODELS:
        return _PREFERRED_REFERENCE_MODEL, model
    return model, ""


def _get_uploader(db: Session):
    """获取 OSS uploader（配置缺失时返回错误信息）"""
    from app.services.oss_uploader import OSSUploader
    cfg = _load_oss_config(db)
    missing = [k for k in ("oss_access_key_id", "oss_access_key_secret",
                           "oss_bucket_name", "oss_endpoint") if not cfg.get(k, "").strip()]
    if missing:
        return None, f"缺少配置: {', '.join(missing)}. 请先在「系统设置」中配置."
    return OSSUploader(
        access_key_id=cfg["oss_access_key_id"],
        access_key_secret=cfg["oss_access_key_secret"],
        bucket_name=cfg["oss_bucket_name"],
        endpoint=cfg["oss_endpoint"],
    ), None


# ============================================================
# 工具: 从商品已采集图里抽取参考图 URL (供 visionary 图生图)
# ============================================================
def _collect_reference_images(product, max_refs: int = 3) -> List[str]:
    """取商品 images 中「非 AI 生成」的公开 URL 作为参考图 (最多 max_refs 张)

    1688 采集图带中文水印/防盗链, visionary 服务端拉取可能失败; 这里只做「提取」,
    实际能否作为参考由 visionary 决定(失败则该张图生图失败, 不影响其他张)。
    """
    urls: List[str] = []
    imgs = product.images or []
    if isinstance(imgs, str):
        try:
            imgs = json.loads(imgs)
        except Exception:
            imgs = [imgs]
    for e in imgs:
        if isinstance(e, dict) and e.get("source") == "ai":
            continue  # 跳过 AI 生成的图, 避免自我参考
        u = e.get("url") if isinstance(e, dict) else e
        if u and isinstance(u, str) and u.startswith("http"):
            if u not in urls:
                urls.append(u)
        if len(urls) >= max_refs:
            break
    return urls


def _build_gen_signature(style_key, custom_prompt, custom_prompts, model, resolution, fidelity, size, reference_urls) -> str:
    """生图参数签名：同签名视为『同一批图』，可复用缓存避免重复花额度。"""
    import hashlib
    parts = [
        "v1", str(style_key or ""), str(custom_prompt or ""),
        "|".join(str(p) for p in (custom_prompts or [])),
        str(model or ""), str(resolution or ""), str(fidelity or ""), str(size or ""),
        "|".join(sorted(str(r) for r in (reference_urls or []))),
    ]
    return hashlib.md5("::".join(parts).encode("utf-8")).hexdigest()[:12]


def _find_cached_ai_images(product, sig: str, n: int) -> List[dict]:
    """从 product.images 里找同签名、稳定(OSS)的已生成 AI 图，最多返回 n 张。"""
    import json as _json
    imgs = product.images or []
    if isinstance(imgs, str):
        try:
            imgs = _json.loads(imgs)
        except Exception:
            imgs = []
    if not isinstance(imgs, list):
        return []
    out = [
        e for e in imgs
        if isinstance(e, dict) and e.get("source") == "ai"
        and e.get("gen_sig") == sig and not e.get("temp")
        and str(e.get("url", "")).startswith("http")
    ]
    return out[:n]


# ============================================================
# 一致性质检（PM 阶段2）：生成图 vs 真实产品图，打分 + 修正建议
# ============================================================
def get_vision_from_db(db: Session):
    """视觉质检客户端：复用 settings 的 opus(文本/视觉) 配置"""
    from app.services.opus_client import get_vision_client
    cfg = {}
    for key in ("opus_api_key", "opus_base_url"):
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        cfg[key] = s.value if s and s.value else ""
    return get_vision_client(
        api_key=cfg.get("opus_api_key"),
        base_url=cfg.get("opus_base_url"),
    )


async def verify_consistency(
    db: Session,
    reference_image: str,
    generated_image: str,
    product_title: str = "",
    interface: str = "default",
) -> dict:
    """校验一张生成图是否忠实还原了参考图里的真实产品

    两张图都会先由后端下载转 data URI（绕过 1688/visionary 防盗链），
    否则视觉模型拉不到图会把所有图判成不一致。

    Returns:
        {"ok": bool, "score", "same_product", "issues", "fix_prompt", "verdict", "error"}
    """
    from app.services.opus_client import fetch_image_as_datauri

    if not reference_image or not generated_image:
        return {"ok": False, "error": "缺少参考图或生成图，无法校验", "score": 0, "verdict": "skip"}

    try:
        ref_uri, gen_uri = await asyncio.gather(
            fetch_image_as_datauri(reference_image),
            fetch_image_as_datauri(generated_image),
        )
    except Exception as e:
        logger.warning(f"一致性校验取图失败: {e}")
        return {"ok": False, "error": f"取图失败: {e}", "score": 0, "verdict": "skip"}

    try:
        client = get_vision_from_db(db)
        res = await client.verify_image_consistency(
            reference_image=ref_uri,
            generated_image=gen_uri,
            product_title=product_title,
            interface=interface,
        )
        res["ok"] = True
        return res
    except Exception as e:
        logger.warning(f"一致性校验失败: {e}")
        return {"ok": False, "error": f"校验失败: {e}", "score": 0, "verdict": "skip"}


def _normalize_images(raw) -> List[dict]:
    """把 product.images 归一成 [{"url","source",...}] 结构（历史数据里混着裸字符串）"""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = [raw] if raw else []
    if not isinstance(raw, list):
        return []
    out: List[dict] = []
    for e in raw:
        if isinstance(e, str) and e:
            out.append({"url": e, "source": "unknown"})
        elif isinstance(e, dict) and e.get("url"):
            e.setdefault("source", "unknown")
            out.append(e)
    return out


async def audit_product_images(
    db: Session,
    product_id: int,
    min_score: int = 60,
    only_ai: bool = True,
    force: bool = False,
) -> dict:
    """存量图库一致性体检.

    历史生成的 AI 图可能早于质检功能上线, 库里已经混入"不是这件商品"的失真图,
    上架审核时才被发现。本方法把商品第一张真实采集图当基准, 对 AI 图逐张打分,
    并把 qc_score / qc_verdict / qc_issues 写回 product.images, 让前端能直接标红。

    Args:
        only_ai: 只体检 source='ai' 的图（原始采集图无需体检）
        force: 已有 qc_score 的图是否重新体检

    Returns:
        {"success", "product_id", "reference", "checked", "passed", "failed",
         "avg_score", "min_score", "items": [...], "message"}
    """
    from sqlalchemy.orm.attributes import flag_modified

    from app.models import Product

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"success": False, "error": f"商品 {product_id} 不存在"}

    images = _normalize_images(product.images)
    if not images:
        return {"success": False, "error": "该商品还没有任何图片"}

    # 基准图: 第一张非 AI 的真实采集图; 全是 AI 图则无法体检（没有"真产品"可比）
    reference = next((i["url"] for i in images if i.get("source") != "ai"), "")
    if not reference:
        return {
            "success": False,
            "error": "找不到原始采集图作为基准，无法判断 AI 图是否还原了真实产品",
        }

    targets = [
        (idx, img) for idx, img in enumerate(images)
        if (not only_ai or img.get("source") == "ai")
        and img.get("url") != reference
        and (force or img.get("qc_score") is None)
    ]
    if not targets:
        return {
            "success": True, "product_id": product_id, "reference": reference,
            "checked": 0, "passed": 0, "failed": 0, "avg_score": None,
            "min_score": min_score, "items": [],
            "message": "没有需要体检的图片（AI 图均已有评分，可用 force=true 强制复检）",
        }

    title = product.title_ru or product.title_cn or ""
    results = await asyncio.gather(*[
        verify_consistency(db, reference, img["url"], product_title=title)
        for _, img in targets
    ])

    items = []
    scored = []
    for (idx, img), qc in zip(targets, results):
        if qc.get("ok"):
            img["qc_score"] = qc.get("score")
            img["qc_verdict"] = qc.get("verdict")
            img["qc_issues"] = qc.get("issues") or []
            img["qc_fix_prompt"] = qc.get("fix_prompt") or ""
            scored.append(qc.get("score") or 0)
        items.append({
            "index": idx,
            "url": img["url"],
            "role": img.get("role"),
            "ok": qc.get("ok", False),
            "score": qc.get("score"),
            "verdict": qc.get("verdict"),
            "issues": qc.get("issues") or [],
            "fix_prompt": qc.get("fix_prompt") or "",
            "error": qc.get("error", ""),
        })

    try:
        product.images = images
        flag_modified(product, "images")
        db.commit()
    except Exception as e:
        db.rollback()
        logger.error(f"体检结果写回 product.images 失败: {e}")

    failed = [i for i in items if i["score"] is not None and i["score"] < min_score]
    avg = round(sum(scored) / len(scored)) if scored else None
    msg = f"体检完成：共 {len(items)} 张"
    if avg is not None:
        msg += f"，一致性均分 {avg}"
    if failed:
        msg += f"，{len(failed)} 张低于 {min_score} 分建议剔除"
    else:
        msg += "，全部达标"

    return {
        "success": True,
        "product_id": product_id,
        "reference": reference,
        "checked": len(items),
        "passed": len([i for i in items if i["score"] is not None and i["score"] >= min_score]),
        "failed": len(failed),
        "avg_score": avg,
        "min_score": min_score,
        "items": items,
        "message": msg,
    }


# ============================================================
# 核心能力: 为商品生成 listing 组图（生成 → OSS → 落库）
# ============================================================
VALID_IMAGE_SIZES = {
    "1024x1024", "1024x1536", "1536x1024",
    "1:1", "3:2", "2:3", "16:9", "9:16", "4:3", "3:4",
}


async def generate_for_product(
    db: Session,
    product_id: int,
    style_key: str = "white_bg",
    custom_prompt: str = "",
    custom_prompts: Optional[List[str]] = None,
    n_images: int = 5,
    sku_id: Optional[str] = None,
    model: str = "gpt-image-2",
    use_reference: bool = True,
    resolution: str = "2K",
    optimize_chinese_text: bool = False,
    reference_images: Optional[List[str]] = None,
    size: str = "1024x1024",
    fidelity: str = "balanced",
    verify: bool = False,
    min_score: int = 60,
    max_retries: int = 1,
    force: bool = False,
) -> dict:
    """为商品生成一组 listing 图并上传 OSS、追加到 product.images

    优化点:
      - model 可选 (gpt-image-2 / nano-banana-pro / nano-banana-2-lite / nano-banana-pro-cl)
      - 参考图优先级: 显式传入 reference_images > use_reference 自动采集商品图 > 无
      - use_reference=True 时, 自动把商品已采集图(非 AI 图)作为参考图传给 visionary,
        实现「采集图 → AI 创作」的参考驱动生成 (PRD F4)
      - OSS 未配置时降级: 仍生成图, 直接用 visionary 临时 URL 落库(标注 temp), 不阻断生图

    Returns:
        {"success", "product_id", "generated", "expected", "urls", "style", "message", "oss": bool}
    """
    import json as _json
    from app.services.opus_client import b64_to_bytes, detect_image_content_type
    from app.services.oss_uploader import make_product_object_key
    from app.models import Product

    # 未显式指定 model 时, 回退到 settings 表的 image_model 默认值
    model = model or get_default_image_model(db)

    n_images = max(1, min(int(n_images or 5), 8))
    if size not in VALID_IMAGE_SIZES:
        size = "1024x1024"
    if fidelity not in FIDELITY_LEVELS:
        fidelity = "balanced"
    try:
        min_score = max(0, min(int(min_score), 100))
    except Exception:
        min_score = 60

    # 花费埋点：记录本次生图事件（真实生图 / 缓存命中 / 预检拦截），用于后续对账
    _t0 = time.time()

    def _emit(event_type, n_generated=0, cached_count=0, success=True, error_type="", error_msg=""):
        _log_gen_event(
            db,
            product_id=product_id,
            event_type=event_type,
            model=model,
            resolution=resolution,
            size=size,
            fidelity=fidelity,
            use_reference=bool(use_reference),
            n_requested=n_images,
            n_generated=n_generated,
            cached_count=cached_count,
            duration_ms=int((time.time() - _t0) * 1000),
            success=success,
            error_type=error_type,
            error_msg=str(error_msg or "")[:500],
        )

    uploader, err = _get_uploader(db)
    oss_available = uploader is not None
    if not oss_available:
        logger.warning(f"OSS 未配置, 生成的图将直接使用 visionary 临时 URL 落库: {err}")

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"success": False, "error": f"商品 #{product_id} 不存在"}

    # === 省钱护栏：生图前预检（放闸）===
    # 痛点：标题为空 / 无参考图 时直接花额度生图，模型失去产品身份、自由发挥画成别的产品，钱白花。
    _title_check = (product.title_ru or product.title_cn or "").strip()
    if not _title_check:
        _emit("precheck_block", success=False, error_type="empty_title", error_msg="标题为空被拦截，未花额度")
        return {"success": False, "error":
            "商品标题为空：请先在「营销文案」生成俄语标题（或填写中文标题）后再生图。"
            "否则模型失去产品身份会画成别的产品，白白花额度。"}
    # use_reference 但没有任何参考图 => 退化为纯文生图（画错品类），直接拦截
    if use_reference and not reference_images:
        _refs_check = _collect_reference_images(product)
        if not _refs_check:
            _emit("precheck_block", success=False, error_type="no_reference", error_msg="无参考图被拦截，未花额度")
            return {"success": False, "error":
                "未找到可用参考图：use_reference=true 但商品没有采集图，图生图将退化为纯文生图"
                "导致产品被换掉、额度白花。请先采集商品图，或显式传 reference_images，或关闭 use_reference 用纯文生图。"}

    title_ru = product.title_ru or product.title_cn or "product"
    # 清洗后的标题仅用于「无参考图」的纯文生图兜底；有参考图时一律不进 prompt
    clean_title = sanitize_product_title(title_ru)
    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["white_bg"])
    # 场景 prompt 只描述背景/灯光/构图，不描述产品本身
    scene_prompt = custom_prompt or style["prompt_suffix"]

    # 角色列表: 优先用自定义 prompts（千问/工作台生成的完整 prompt），否则用默认电商角色
    if custom_prompts and isinstance(custom_prompts, list) and len(custom_prompts) > 0:
        roles = [{"role": f"ai_{i}", "label": f"AI{i + 1}", "prompt": str(p)}
                 for i, p in enumerate(custom_prompts[:n_images])]
    else:
        roles = ROLE_PROMPTS[:n_images]

    # 参考图优先级: 显式传入 > 自动采集(use_reference) > 无
    # 注意: generate-listing-v2 路由会透传 reference_images, 必须在此消费, 否则 TypeError
    if reference_images:
        reference_urls: List[str] = [r for r in reference_images if r]
    elif use_reference:
        reference_urls = _collect_reference_images(product)
    else:
        reference_urls = []

    # 有参考图时把弱保持模型升级为图像编辑型模型，从源头减少「重画成另一件产品」
    model, model_switched_from = pick_reference_model(model, bool(reference_urls))
    if model_switched_from:
        logger.info(f"[保真] 检测到参考图，生图模型 {model_switched_from} → {model}（保持产品一致）")

    client = get_image_client(db)
    # 质检需要一张真实产品图作基准；无参考图时无法判断"是否同一件产品"，直接跳过
    verify_enabled = bool(verify and reference_urls)
    verify_base = reference_urls[0] if reference_urls else ""

    def _compose_prompt(role: dict, extra_fix: str = "") -> str:
        return compose_listing_prompt(
            role["prompt"],
            has_reference=bool(reference_urls),
            fidelity=fidelity,
            scene_prompt=scene_prompt,
            clean_title=clean_title,
            extra_fix=extra_fix,
        )

    # 收集底层失败原因，便于最终返回结构化错误（额度/参数/超时）而不是笼统"生成失败"
    call_errors: List[str] = []

    async def _call_model(prompt: str, role_name: str):
        try:
            images = await client.generate_image(
                prompt=prompt,
                model=model,
                n=1,
                size=size,
                resolution=resolution,
                reference_images=reference_urls or None,
                optimize_chinese_text=optimize_chinese_text,
            )
            if not images:
                logger.warning(f"生图 {role_name} 返回空")
                call_errors.append(f"{role_name}: 模型返回空结果")
                return None
            img_data = images[0]
            return img_data.get("url") or img_data.get("b64_json")
        except Exception as e:
            logger.error(f"生成 {role_name} 失败: {e}")
            call_errors.append(f"{role_name}: {e}")
            return None

    async def _gen_raw(idx: int, role: dict):
        """生成单张图 + 可选一致性质检（不达标按修正建议重生成，最多 max_retries 次）

        重生成时把质检的具体偏差(issues)一并拼进修正指令，让模型有的放矢，
        而非只依赖简短的 fix_prompt；多轮取一致性分数最高者。

        Returns: {"raw": url/b64 或 None, "qc": dict 或 None, "attempts": int}
        """
        raw = await _call_model(_compose_prompt(role), role["role"])
        if not raw:
            return {"raw": None, "qc": None, "attempts": 1}
        if not verify_enabled:
            return {"raw": raw, "qc": None, "attempts": 1}

        qc = await verify_consistency(db, verify_base, raw, product_title=title_ru)
        best = {"raw": raw, "qc": qc, "score": qc.get("score", 0) if qc.get("ok") else 0}
        attempts = 1
        for attempt in range(1, max_retries + 1):
            if not (qc.get("ok") and best["score"] < min_score):
                break
            # 修正指令 = 模型给的 fix_prompt + 质检列出的具体偏差(issues)，让重生成更精准
            fix = qc.get("fix_prompt") or ""
            issues = qc.get("issues") or []
            if issues:
                fix = (fix + " | Also strictly avoid these deviations from the reference: "
                       + "; ".join(issues)).strip(" |")
            logger.info(
                f"[QC] {role['role']} 一致性 {best['score']} < {min_score}，"
                f"第 {attempt} 次按修正建议重生成：{fix[:160]}"
            )
            retry_raw = await _call_model(_compose_prompt(role, extra_fix=fix), role["role"])
            if not retry_raw:
                break
            attempts += 1
            qc2 = await verify_consistency(db, verify_base, retry_raw, product_title=title_ru)
            if qc2.get("ok") and qc2.get("score", 0) > best["score"]:
                best = {"raw": retry_raw, "qc": qc2, "score": qc2.get("score", 0)}
                qc = qc2
        return {"raw": best["raw"], "qc": best["qc"], "attempts": attempts}

    # === 省钱护栏：同参数命中缓存则不重复生图 ===
    # 同样商品 + 同样风格/参考图/模型/分辨率，上次已生成过稳定(OSS)图，直接复用，不花额度。
    cache_sig = _build_gen_signature(
        style_key, custom_prompt, custom_prompts, model, resolution, fidelity, size, reference_urls
    )
    if not force:
        cached = _find_cached_ai_images(product, cache_sig, n_images)
        if cached:
            logger.info(f"[缓存命中] product={product_id} sig={cache_sig} 复用 {len(cached)} 张，跳过生图")
            _emit("cache_hit", n_generated=len(cached), cached_count=len(cached), success=True)
            return {
                "success": True, "product_id": product_id,
                "generated": len(cached), "expected": n_images,
                "urls": [c["url"] for c in cached],
                "images": [{"url": c["url"], "role": c.get("role"),
                            "qc_score": c.get("qc_score"), "qc_verdict": c.get("qc_verdict"),
                            "qc_issues": c.get("qc_issues") or []} for c in cached],
                "style": style["name"], "model": model, "model_switched_from": model_switched_from,
                "oss": oss_available, "used_reference": bool(reference_urls),
                "reference_count": len(reference_urls), "fidelity": fidelity,
                "verified": False, "qc": None, "total_images": len(product.images or []),
                "cached": True,
                "message": f"命中本地缓存，复用 {len(cached)} 张已生成图（未重复花额度）",
                "error": "", "error_type": "", "error_detail": "", "hint": "",
            }

    # 并行生成: 串行会 N×60s 超时挂死, 并行后总耗时≈单张
    gen_results = await asyncio.gather(*[_gen_raw(i, r) for i, r in enumerate(roles)])
    raw_list = [g["raw"] for g in gen_results]
    qc_list = [g["qc"] for g in gen_results]

    # OSS uploader 是同步阻塞的（oss2）, 上传保持串行, 避免并发踩同一 client
    generated = []
    for idx, (b64_or_url, role) in enumerate(zip(raw_list, roles)):
        qc = qc_list[idx]
        if not b64_or_url:
            continue
        before = len(generated)
        try:
            if oss_available:
                upload_res = None
                if b64_or_url.startswith("http"):
                    upload_res = uploader.upload_from_url(b64_or_url)
                else:
                    img_bytes = b64_to_bytes(b64_or_url)
                    content_type = detect_image_content_type(img_bytes)
                    ext = "png" if content_type == "image/png" else "jpg"
                    object_key = make_product_object_key(product_id, idx + 100, ext=ext)  # +100 避免和原图冲突
                    upload_res = uploader.upload_image(img_bytes, object_key, content_type)

                if upload_res.get("success") and upload_res.get("url"):
                    generated.append({"url": upload_res["url"], "role": role["role"]})
                else:
                    logger.error(f"上传 {role['role']} 失败: {upload_res}, 回退使用原始 URL")
                    generated.append({"url": b64_or_url, "role": role["role"], "temp": True})
            else:
                # 无 OSS: 直接用 visionary 临时 URL (会过期, 仅预览/测试用)
                generated.append({"url": b64_or_url, "role": role["role"], "temp": True})
        except Exception as e:
            logger.error(f"处理 {role['role']} 异常: {e}, 回退使用原始 URL")
            generated.append({"url": b64_or_url, "role": role["role"], "temp": True})
        # 把质检结论挂到刚入列的那张图上（前端据此显示分数徽章、落库留痕）
        if qc and qc.get("ok") and len(generated) > before:
            generated[-1]["qc_score"] = qc.get("score")
            generated[-1]["qc_verdict"] = qc.get("verdict")
            generated[-1]["qc_issues"] = qc.get("issues") or []

    # 追加到 product.images（不覆盖原图）, AI 图标注 source='ai'
    if generated:
        existing = product.images or []
        if isinstance(existing, str):
            try:
                existing = _json.loads(existing)
            except Exception:
                existing = [existing]
        if not isinstance(existing, list):
            existing = []
        norm_existing = []
        for e in existing:
            if isinstance(e, str):
                norm_existing.append({"url": e, "source": "unknown", "role": None, "sku_id": None})
            elif isinstance(e, dict) and e.get("url"):
                e.setdefault("source", "unknown")
                e.setdefault("role", None)
                e.setdefault("sku_id", None)
                norm_existing.append(e)
        existing_urls = {e.get("url") for e in norm_existing}
        new_objs = []
        for g in generated:
            if g["url"] in existing_urls:
                continue
            obj = {"url": g["url"], "source": "ai", "role": g.get("role"), "sku_id": sku_id,
                   "gen_sig": cache_sig}
            if g.get("qc_score") is not None:
                obj["qc_score"] = g["qc_score"]
                obj["qc_verdict"] = g.get("qc_verdict")
            new_objs.append(obj)
        merged = norm_existing + new_objs
        product.images = merged[:15]  # 最多 15 张
        db.commit()

    expected = len(roles)
    ok = len(generated)
    # 归因：额度耗尽 / 参数非法 / 超时 各自给出可行动提示，避免只看到"生成失败"
    err_payload = build_error_payload(call_errors[0]) if call_errors else {
        "error_type": "", "error": "", "hint": ""}
    if ok == 0:
        if err_payload.get("hint"):
            message = err_payload["hint"]
        else:
            message = "生图全部失败，请确认生图中转站(visionary)配置有效且网络可达后重试"
    elif ok < expected:
        message = f"部分成功：生成 {ok}/{expected} 张（其余失败已跳过，可重试补齐）"
    else:
        message = f"成功生成 {ok} 张 listing 图片"
    if oss_available:
        message += "，已上传 OSS"
    else:
        message += "（OSS 未配置，当前为 visionary 临时 URL，请到「系统设置」配置阿里 OSS 后重新生成以归档稳定公网链接）"
    if reference_urls:
        message += f"，已使用 {len(reference_urls)} 张采集图作为参考"

    # 质检汇总：让前端与用户一眼看出"这批图像不像真产品"
    scored = [g for g in generated if g.get("qc_score") is not None]
    qc_summary = None
    if scored:
        avg = round(sum(g["qc_score"] for g in scored) / len(scored))
        failed = [g for g in scored if g["qc_score"] < min_score]
        qc_summary = {
            "checked": len(scored),
            "avg_score": avg,
            "passed": len(scored) - len(failed),
            "failed": len(failed),
            "min_score": min_score,
        }
        message += f"；一致性质检均分 {avg}"
        if failed:
            message += f"，{len(failed)} 张仍低于 {min_score} 分（建议改用严格档或换参考图重试）"

    _emit("generate", n_generated=ok, success=ok > 0,
          error_type=err_payload.get("error_type", "") if ok == 0 else "",
          error_msg=message if ok == 0 else "")
    return {
        "success": ok > 0,
        "product_id": product_id,
        "generated": ok,
        "expected": expected,
        "urls": [g["url"] for g in generated],
        "images": [
            {
                "url": g["url"],
                "role": g.get("role"),
                "qc_score": g.get("qc_score"),
                "qc_verdict": g.get("qc_verdict"),
                "qc_issues": g.get("qc_issues") or [],
            }
            for g in generated
        ],
        "style": style["name"],
        "model": model,
        "model_switched_from": model_switched_from,
        "oss": oss_available,
        "used_reference": bool(reference_urls),
        "reference_count": len(reference_urls),
        "fidelity": fidelity,
        "verified": verify_enabled,
        "qc": qc_summary,
        "total_images": len(product.images or []) if product.images else 0,
        "message": message,
        "error": "" if ok > 0 else message,
        "error_type": err_payload.get("error_type", "") if ok == 0 else "",
        "error_detail": err_payload.get("error", "") if ok < expected else "",
        "hint": err_payload.get("hint", "") if ok < expected else "",
    }


# ============================================================
# 裸文生图（工作台自由创作, 不落库）
# ============================================================
async def generate_raw(
    db: Session,
    prompt: str,
    n: int = 1,
    size: str = "1024x1024",
    quality: str = "standard",
    upload_to_oss: bool = True,
    product_id: Optional[int] = None,
    model: str = "gpt-image-2",
    reference_images: Optional[List[str]] = None,
    resolution: str = "1K",
    optimize_chinese_text: bool = False,
    use_reference: bool = True,
    fidelity: str = "balanced",
    verify: bool = False,
    min_score: int = 60,
    max_retries: int = 1,
) -> dict:
    """自由文生图 / 图生图.

    默认 upload_to_oss=True: 生成后逐张上传 OSS 并产出公网 URL（Ozon 上品需要稳定公网 URL，
    visionary 返回的临时 URL 会过期、b64 不入 OSS，都不能直接给 Ozon）。
    product_id 给定时，上传成功的图追加到 product.images（source='ai'），
    让「去上架审核」能直接带图。

    reference_images: 可选参考图(公开 URL 或 Base64 Data URI), 传入即启用图生图。
    use_reference=True 且未显式传 reference_images 时，自动用商品采集图作参考。

    Returns:
        {"success", "model", "count", "images": [{"url"}], "uploaded_to_oss"}
    """
    from app.models import Product

    if not (prompt or "").strip():
        return {"success": False, "error": "prompt 不能为空"}

    # 未显式指定 model 时, 回退到 settings 表的 image_model 默认值
    model = model or get_default_image_model(db)

    n = max(1, min(int(n or 1), 4))
    if size not in VALID_IMAGE_SIZES:
        size = "1024x1024"
    if resolution not in ("1K", "2K", "4K"):
        resolution = "1K"

    # 参考图优先级：显式传入 > use_reference 自动采集商品原图 > 无
    reference_images = [r for r in (reference_images or []) if r]
    product_title = ""
    if product_id:
        product = db.query(Product).filter(Product.id == product_id).first()
        if product:
            product_title = product.title_ru or product.title_cn or ""
            if not reference_images and use_reference:
                reference_images = _collect_reference_images(product, max_refs=3)

    # 有参考图时按真实度档位强制补一致性声明，避免"白底高清主图"这类短 prompt 让模型自由发挥；
    # 同时追加负向指令，禁止模型凭空写出品牌字样/水印（实测失真主因之一）
    if reference_images:
        if not _has_consistency_prefix(prompt):
            prompt = build_fidelity_prefix(fidelity) + prompt
        if "NEGATIVE CONSTRAINT" not in prompt:
            prompt = f"{prompt}, {_NO_INVENTED_TEXT_RULE}"
        if "OUTPUT CLEANUP" not in prompt:
            prompt = f"{prompt}, {_REMOVE_WATERMARK_RULE}"

    # 与 listing 模式一致：有参考图则升级为图像编辑型模型
    model, model_switched_from = pick_reference_model(model, bool(reference_images))
    if model_switched_from:
        logger.info(f"[保真] 自由生图检测到参考图，模型 {model_switched_from} → {model}")

    client = get_image_client(db)
    try:
        images = await client.generate_image(
            prompt=prompt,
            model=model,
            n=n,
            size=size,
            quality=quality,
            resolution=resolution,
            reference_images=reference_images or None,
            optimize_chinese_text=optimize_chinese_text,
        )
    except Exception as e:
        logger.error(f"自由生图失败: {e}")
        payload = build_error_payload(str(e))
        return {
            "success": False,
            "error": payload["hint"] or f"自由生图失败: {e}",
            "error_type": payload["error_type"],
            "error_detail": str(e),
            "hint": payload["hint"],
        }
    if not images:
        return {"success": False, "error": "Opus 返回空结果", "error_type": "unknown"}

    # 默认上传 OSS 并产出公网 URL（Ozon 不可用临时/内联图）
    oss_images = images
    if upload_to_oss:
        uploader, err = _get_uploader(db)
        if err:
            # 无 OSS 配置时退化为返回原始结果（仍可预览，但不能上架）
            logger.warning(f"OSS 未配置，自由生图返回原始结果: {err}")
            return {
                "success": True, "model": model, "count": len(images),
                "images": images, "uploaded_to_oss": False, "oss_error": err,
            }
        import json as _json
        import base64 as _b64
        from app.services.oss_uploader import make_product_object_key
        from app.services.opus_client import detect_image_content_type
        from app.models import Product

        oss_images = []
        for idx, img in enumerate(images):
            raw = img.get("url") or img.get("b64_json")
            if not raw:
                continue
            try:
                if raw.startswith("http"):
                    up = uploader.upload_from_url(raw)
                else:
                    b64 = raw.split(",", 1)[1] if "," in raw else raw
                    img_bytes = _b64.b64decode(b64)
                    ct = detect_image_content_type(img_bytes)
                    ext = "png" if ct == "image/png" else "jpg"
                    key = make_product_object_key(product_id or 0, idx + 200, ext=ext)
                    up = uploader.upload_image(img_bytes, key, ct)
                if up.get("success") and up.get("url"):
                    oss_images.append({"url": up["url"], "source": "ai"})
                else:
                    oss_images.append(img)  # 上传失败保留原始，至少能预览
            except Exception as e:
                logger.error(f"自由生图 OSS 上传失败: {e}")
                oss_images.append(img)

        # 一致性质检（需有参考图）：先质检再落库，图上带分数，前端可直接筛掉低分图
        if verify and reference_images:
            base_ref = reference_images[0]
            qc_results = await asyncio.gather(*[
                verify_consistency(db, base_ref, o.get("url") or o.get("b64_json") or "",
                                   product_title=product_title)
                for o in oss_images
            ], return_exceptions=True)
            for o, q in zip(oss_images, qc_results):
                if isinstance(q, dict) and q.get("ok"):
                    o["qc_score"] = q.get("score")
                    o["qc_verdict"] = q.get("verdict")
                    o["qc_issues"] = q.get("issues") or []

        # 若给定商品，把 OSS 公网 URL 追加到 product.images
        if product_id:
            try:
                product = db.query(Product).filter(Product.id == product_id).first()
                if product:
                    existing = product.images or []
                    if isinstance(existing, str):
                        try:
                            existing = _json.loads(existing)
                        except Exception:
                            existing = [existing]
                    if not isinstance(existing, list):
                        existing = []
                    norm = []
                    for e in existing:
                        if isinstance(e, str):
                            norm.append({"url": e, "source": "unknown"})
                        elif isinstance(e, dict) and e.get("url"):
                            e.setdefault("source", "unknown")
                            norm.append(e)
                    have = {e.get("url") for e in norm}
                    new = []
                    for o in oss_images:
                        if not o.get("url") or o["url"] in have:
                            continue
                        item = {"url": o["url"], "source": "ai"}
                        if o.get("qc_score") is not None:
                            item["qc_score"] = o["qc_score"]
                            item["qc_verdict"] = o.get("qc_verdict")
                        new.append(item)
                    product.images = (norm + new)[:15]
                    db.commit()
            except Exception as e:
                logger.error(f"自由生图回写 product.images 失败: {e}")

    scored = [o for o in oss_images if o.get("qc_score") is not None]
    qc_summary = None
    if scored:
        avg = round(sum(o["qc_score"] for o in scored) / len(scored))
        failed = [o for o in scored if o["qc_score"] < min_score]
        qc_summary = {
            "checked": len(scored), "avg_score": avg,
            "passed": len(scored) - len(failed), "failed": len(failed),
            "min_score": min_score,
        }

    return {
        "success": len(oss_images) > 0,
        "model": model,
        "model_switched_from": model_switched_from,
        "count": len(oss_images),
        "images": oss_images,
        "uploaded_to_oss": upload_to_oss,
        "fidelity": fidelity,
        "verified": bool(verify and reference_images),
        "used_reference": bool(reference_images),
        "reference_count": len(reference_images),
        "qc": qc_summary,
    }
