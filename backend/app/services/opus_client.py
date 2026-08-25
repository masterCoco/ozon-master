"""Opus AI 客户端 (文本 chat / 分析 / 视觉分析, OpenAI 兼容协议)

当前文本中转站: wawapii.com (Claude 系列模型). 默认 base 与 key 均可在
settings 表用 opus_base_url / opus_api_key 覆盖 (运行时读取, 不落库源码).

处理:
  - 文本聊天: /v1/chat/completions (关键词/分析/文案/场景识别)
  - 图片生成: 走独立的 visionary 客户端 (见 get_visionary_client)

替代原 apimart.ai 方案, 统一入口, 减少依赖.
"""

import os
import logging
import base64
import asyncio
import httpx
from typing import Optional, List, Dict

logger = logging.getLogger(__name__)

# Pillow 用于「参考图过大时压缩」，避免静默丢弃后退化为文生图（失真主因）。
# 后端 requirements.txt 已声明 Pillow；若运行环境未安装，则降级为「保留原 URL 直传」。
try:
    from PIL import Image
    import io as _io
    _HAS_PILLOW = True
except Exception:  # pragma: no cover
    _HAS_PILLOW = False

# 默认配置 (可通过 init 覆盖; 也可用环境变量兜底, 便于本地不落库调试)
# 2026-08-20: 文本中转站由 koozhan 切换到 wawapii.com (Claude 系列模型)
DEFAULT_BASE_URL = os.getenv("OPUS_BASE_URL", "https://wawapii.com/v1")
# 真实 key 不入库: 运行时从 settings 表 opus_api_key 读取, 此处仅占位兜底
DEFAULT_API_KEY = os.getenv("OPUS_API_KEY", "")
DEFAULT_TIMEOUT = 60.0
IMAGE_TIMEOUT = 180.0

# 生图专用中转站 (visionary, 异步任务模式)
# 可在 settings 表用 image_base_url / image_api_key 覆盖
VISIONARY_BASE_URL = os.getenv("VISIONARY_BASE_URL", "https://api.visionary.beer/v1")
# 真实 key 不入库: 运行时从 settings 表 image_api_key 读取, 此处仅占位兜底
VISIONARY_API_KEY = os.getenv("VISIONARY_API_KEY", "")

# 视觉分析默认与文本共用 wawapii.com (Claude 系列, 原生支持看图).
# 若 settings 表单独配置了 vision_api_key / vision_base_url, 则优先使用 (可选独立视觉端点).
VISION_BASE_URL = os.getenv("VISION_BASE_URL", "https://wawapii.com/v1")
# 真实 key 不入库: 运行时从 settings 表读取, 此处仅占位兜底
VISION_API_KEY = os.getenv("VISION_API_KEY", "")

# OpenAI 像素规格 -> visionary 的 size(宽高比)
SIZE_MAP = {
    "1024x1024": "1:1",
    "1024x1536": "2:3",
    "1536x1024": "3:2",
}
# visionary 直接支持的宽高比
VALID_ASPECTS = {
    "auto", "1:1", "4:3", "3:4", "3:2", "2:3", "16:9", "9:16",
    "21:9", "5:4", "4:5", "1:4", "4:1", "1:8", "8:1",
}
# 生图模型清单 (供前端下拉)
VISIONARY_MODELS = ["gpt-image-2", "nano-banana-pro", "nano-banana-pro-cl", "nano-banana-2-lite"]

# 各模型实际支持的 resolution（实测探测得出，visionary 对不支持的组合直接返回 400）
#   nano-banana-pro / -cl : 不支持 1K，最低 2K
#   nano-banana-2-lite    : 仅支持 1K
# 曾因无脑对所有模型传 resolution="1K" 导致选 nano-banana-pro 时 100% 生图失败
# （报 "当前模型不支持所选分辨率"），故在发请求前统一规范化。
MODEL_RESOLUTIONS = {
    "gpt-image-2": ("1K", "2K", "4K"),
    "nano-banana-pro": ("2K", "4K"),
    "nano-banana-pro-cl": ("2K", "4K"),
    "nano-banana-2-lite": ("1K",),
}

_RES_ORDER = ("1K", "2K", "4K")


def normalize_resolution(model: str, resolution: str) -> str:
    """把 resolution 修正为目标模型确实支持的档位。

    不支持时就近取该模型允许的最低档（控制成本），而不是直接失败。
    """
    allowed = MODEL_RESOLUTIONS.get(model)
    if not allowed:
        return resolution if resolution in _RES_ORDER else "1K"
    if resolution in allowed:
        return resolution
    return allowed[0]


class OpusClient:
    """统一 AI 客户端 — OpenAI 兼容协议 (文本 chat / 生图 共用同一套 HTTP 封装)

    文本中转站: wawapii.com (Claude 系列); 生图中转站: visionary (见 get_visionary_client)。
    """

    def __init__(
        self,
        api_key: str = DEFAULT_API_KEY,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    # ---- 文本聊天 ----

    async def chat(
        self,
        messages: List[Dict],
        model: str = "claude-haiku-4-5-20251001",
        temperature: float = 0.7,
        max_tokens: int = 4000,
        response_format: Optional[Dict] = None,
    ) -> str:
        """调用聊天接口, 返回文本内容

        Args:
            messages: [{"role": "system/user", "content": "..."}]
            model: 模型名称
            temperature: 温度
            max_tokens: 最大 token 数
            response_format: 可选 {"type": "json_object"} 强制 JSON 输出

        Returns:
            AI 回复的文本内容
        """
        url = f"{self.base_url}/chat/completions"
        payload: Dict = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            payload["response_format"] = response_format

        # 5xx (含 wawapii 中转站偶发 502 容量抖动) 自动重试; 4xx(鉴权/模型不存在) 立即报错
        last_err = None
        for attempt in range(3):
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, headers=self.headers, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    content = (
                        data.get("choices", [{}])[0].get("message", {}).get("content") or ""
                    ).strip()
                    # 中转站偶发返回 200 但内容为空 (容量抖动), 视为瞬态错误重试,
                    # 否则上层 chat_json 对空串做 json.loads 会抛 "Expecting value"
                    if not content:
                        last_err = f"Opus chat 返回空内容 (HTTP 200, 第 {attempt + 1} 次)"
                        await asyncio.sleep(1.5 * (attempt + 1))
                        continue
                    return content
                if resp.status_code >= 500:
                    last_err = f"Opus chat API 错误 {resp.status_code}: {resp.text[:300]}"
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                raise Exception(f"Opus chat API 错误 {resp.status_code}: {resp.text[:500]}")
        raise Exception(last_err or "Opus chat 重试失败")

    async def chat_json(
        self,
        messages: List[Dict],
        model: str = "claude-haiku-4-5-20251001",
        temperature: float = 0.7,
        max_tokens: int = 4000,
        retries: int = 3,
    ) -> Dict:
        """调用聊天接口并解析 JSON 返回

        自动处理:
        - markdown 代码块包裹的 JSON
        - 模型在 JSON 外多包裹说明文字 (提取首个 {...} 片段)
        - 空内容 / 偶发解析失败: 自动重试 (应对中转站容量抖动)
        """
        import json as _json

        last_err = None
        for attempt in range(retries):
            try:
                raw = await self.chat(
                    messages, model=model, temperature=temperature,
                    max_tokens=max_tokens, response_format={"type": "json_object"},
                )
                raw = (raw or "").strip()
                if not raw:
                    raise ValueError("模型返回空内容")
                # 去掉 markdown 代码块包裹
                if raw.startswith("```"):
                    parts = raw.split("```")
                    if len(parts) >= 2:
                        raw = parts[1]
                        if raw.startswith("json"):
                            raw = raw[4:]
                    raw = raw.strip()
                # 直接解析
                try:
                    return _json.loads(raw)
                except _json.JSONDecodeError:
                    # 提取嵌入在正文中的 JSON 片段 (首个 { 到最后一个 })
                    s = raw.find("{")
                    e = raw.rfind("}")
                    if s != -1 and e != -1 and e > s:
                        return _json.loads(raw[s:e + 1])
                    raise
            except Exception as e:
                last_err = e
                await asyncio.sleep(1.0 * (attempt + 1))
        raise Exception(f"JSON 解析失败: {last_err}")

    # ---- 图片生成 ----

    async def generate_image(
        self,
        prompt: str,
        model: str = "gpt-image-2",
        n: int = 1,
        size: str = "1024x1024",
        quality: str = "standard",
        resolution: str = "1K",
        reference_images: Optional[List[str]] = None,
        optimize_chinese_text: bool = False,
    ) -> List[Dict]:
        """文生图 / 图生图 (visionary 中转站, 异步任务模式)

        模型白名单校验: model 必须在 VISIONARY_MODELS 内, 否则回退 gpt-image-2,
        避免把未知/拼写错误的模型名直接发给 visionary 触发 4xx。

        流程: POST /images/generations 提交 -> 取 task_id
              -> GET /tasks/{id} 轮询 -> completed 态 result.images[0].url[0]
        返回: [{"url": "<visionary 签名 URL>", "model": "<model>"}]
              (调用方负责下载后上传 OSS 转为稳定公网 URL)

        参数:
          reference_images:    参考图 (公开 HTTPS URL 或 Base64 Data URI), visionary 支持图生图,
                              可实现「采集图 → AI 创作」的参考驱动生成
          resolution:          "1K" / "2K" / "4K" (nano-banana-2-lite 固定 1K)
          optimize_chinese_text: 仅 nano-banana-pro 生效, 开启中文文字增强
          quality:             gpt-image-2 用 auto/low/medium/high
        """
        # 模型白名单校验: 未知/拼写错误回退默认, 避免直接向 visionary 发 4xx
        if model not in VISIONARY_MODELS:
            logger.warning(f"生图模型 {model!r} 不在支持列表, 回退 gpt-image-2")
            model = "gpt-image-2"

        # 尺寸映射: OpenAI 像素规格 -> visionary 的 size(宽高比); 也支持直接传 "16:9" 等
        if size in SIZE_MAP:
            v_size = SIZE_MAP[size]
        elif size in VALID_ASPECTS:
            v_size = size
        else:
            v_size = "1:1"
        if resolution not in ("1K", "2K", "4K"):
            resolution = "1K"
        # 按目标模型能力修正分辨率（nano-banana-pro 不支持 1K，2-lite 仅支持 1K）
        fixed_resolution = normalize_resolution(model, resolution)
        if fixed_resolution != resolution:
            logger.info(f"分辨率 {resolution} 不被 {model} 支持，自动调整为 {fixed_resolution}")
            resolution = fixed_resolution
        n = max(1, min(int(n or 1), 4))
        reference_images = [r for r in (reference_images or []) if r]

        # 把公开 HTTP 参考图下载并转为 Base64 Data URI。
        # 原因：1688/alicdn 等图片有 referer 防盗链，visionary 服务器直接访问会拿到空图/403，
        #       后端下载（带正确 referer）后转 data URI 可稳定驱动图生图。
        async def _fetch_ref_as_datauri(url: str) -> str:
            from urllib.parse import urlparse
            parsed = urlparse(url)
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
            host = parsed.netloc.lower()
            if "1688" in host or "alicdn" in host or "alibaba" in host:
                headers["Referer"] = "https://detail.1688.com/"
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as c:
                r = await c.get(url, headers=headers)
                r.raise_for_status()
                if not r.content:
                    raise ValueError("empty body")
                content_type = (r.headers.get("content-type") or "image/jpeg").split(";")[0].strip()
                if not content_type.startswith("image/"):
                    content_type = "image/jpeg"
                return f"data:{content_type};base64,{base64.b64encode(r.content).decode()}"

        async def _resolve_reference(ref: str) -> str:
            if not isinstance(ref, str) or not ref.startswith("http"):
                return ref
            try:
                data_uri = await _fetch_ref_as_datauri(ref)
                # 体积护栏：参考图转 data URI 过大可能超出 visionary 请求体上限。
                # 旧逻辑：直接返回 "" 丢弃 → 所有参考图都过大时退化为「纯文生图」，
                # 模型完全不看产品、自由发挥改品类（实测 fail 45 分的主因之一）。
                # 新逻辑：优先用 Pillow 压缩到长边≤1024 再编码；压缩不可用则保留原 URL 直传，
                # 绝不静默丢弃（避免退化文生图）。
                if len(data_uri) > 8_000_000:
                    compressed = _compress_reference_datauri(data_uri) if _HAS_PILLOW else None
                    if compressed:
                        logger.info(f"参考图过大({len(data_uri)}B)已压缩为 {len(compressed)}B: {ref[:40]}")
                        return compressed
                    logger.warning(f"参考图过大({len(data_uri)}B)且无法压缩，保留原 URL 直传(不丢弃): {ref[:60]}")
                    return ref
                return data_uri
            except Exception as e:
                logger.warning(f"参考图下载失败，保留原URL继续尝试: {ref[:80]}... err={e}")
                return ref

        def _compress_reference_datauri(data_uri: str) -> Optional[str]:
            """把过大的参考图 data URI 压缩到长边≤1024 的 JPEG，体积大幅缩小。

            失败返回 None（调用方降级为「保留原 URL 直传」而非丢弃）。
            """
            try:
                header, b64 = data_uri.split(",", 1)
                raw = base64.b64decode(b64)
                img = Image.open(_io.BytesIO(raw))
                img = img.convert("RGB")  # JPEG 不支持透明/调色板，统一转 RGB
                w, h = img.size
                max_side = 1024
                scale = min(1.0, max_side / max(w, h))
                if scale < 1.0:
                    img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
                buf = _io.BytesIO()
                img.save(buf, format="JPEG", quality=82)
                out_b64 = base64.b64encode(buf.getvalue()).decode()
                return f"data:image/jpeg;base64,{out_b64}"
            except Exception as e:
                logger.warning(f"参考图压缩失败: {e}")
                return None

        if reference_images:
            reference_images = await asyncio.gather(*[_resolve_reference(r) for r in reference_images])
            reference_images = [r for r in reference_images if r]

        def build_payload(p: str) -> Dict:
            payload: Dict = {
                "model": model,
                "prompt": p,
                "size": v_size,
                "resolution": resolution,
            }
            if reference_images:
                payload["images"] = reference_images
            if model == "gpt-image-2":
                payload["quality"] = "auto" if quality in ("standard", "", None) else quality
            if model == "nano-banana-pro" and optimize_chinese_text:
                payload["optimizeChineseText"] = True
            return payload

        async def _submit(p: str) -> str:
            async with httpx.AsyncClient(timeout=IMAGE_TIMEOUT) as c:
                r = await c.post(
                    f"{self.base_url}/images/generations",
                    headers=self.headers,
                    json=build_payload(p),
                )
                if r.status_code not in (200, 202):
                    raise Exception(f"Visionary 生图提交失败 {r.status_code}: {r.text[:300]}")
                d = r.json()
                task = (d.get("data") or [{}])[0] if isinstance(d.get("data"), list) else d
                tid = (task.get("task_id") if isinstance(task, dict) else None) or d.get("task_id")
                if not tid:
                    raise Exception(f"Visionary 未返回 task_id: {r.text[:200]}")
                return tid

        async def _poll(tid: str) -> Dict:
            async with httpx.AsyncClient(timeout=IMAGE_TIMEOUT) as c:
                for _ in range(60):  # 最多 ~3 分钟 (每次 sleep 3s + retry_after)
                    await asyncio.sleep(3)
                    r = await c.get(f"{self.base_url}/tasks/{tid}", headers=self.headers)
                    if r.status_code != 200:
                        continue
                    td = r.json()
                    data = td.get("data", {}) if isinstance(td.get("data"), dict) else {}
                    status = data.get("status") or td.get("status")
                    if status in ("failed", "error"):
                        raise Exception(f"Visionary 任务 {tid} 失败: {td.get('error') or td.get('message')}")
                    if status == "completed":
                        imgs = (data.get("result") or {}).get("images", [])
                        if imgs:
                            url_field = imgs[0].get("url") or []
                            if isinstance(url_field, list) and url_field:
                                return {"url": url_field[0], "model": model}
                            if isinstance(url_field, str):
                                return {"url": url_field, "model": model}
                        raise Exception(f"Visionary 任务 {tid} 完成但无图片")
                    retry = data.get("retry_after")
                    if isinstance(retry, (int, float)):
                        await asyncio.sleep(max(0, min(retry, 10)))

                raise Exception(f"Visionary 任务 {tid} 轮询超时(>180s)")

        try:
            task_ids = await asyncio.gather(*[_submit(prompt) for _ in range(n)])
            results = await asyncio.gather(*[_poll(t) for t in task_ids])
            return list(results)
        except Exception as e:
            raise Exception(f"Visionary 生图失败: {e}") from e

    # ---- 预设 prompt 方法（供工作台各模块调用） ----

    async def recommend_keywords(self, product_title: str, product_desc: str = "") -> Dict:
        """AI 推荐关键词 + 热度分级

        Returns:
            {"keywords": [{"word": "焊接手套", "heat": "high", "reason": "..."}, ...]}
        """
        messages = [
            {
                "role": "system",
                "content": (
                    "你是 Ozon 俄罗斯电商平台的 SEO 关键词专家。"
                    "根据商品信息推荐俄语搜索关键词，并按搜索热度分为 high/medium/low 三级。"
                    "返回 JSON 格式，不要 markdown。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"商品标题: {product_title}\n"
                    f"商品描述: {(product_desc or '无')[:500]}\n\n"
                    "请推荐 10-15 个俄语 SEO 关键词，每个包含 word(关键词), heat(high/medium/low), reason(推荐理由)。\n"
                    "返回格式: {\"keywords\": [{\"word\": \"...\", \"heat\": \"...\", \"reason\": \"...\"}]}"
                ),
            },
        ]
        return await self.chat_json(messages, model="claude-haiku-4-5-20251001", temperature=0.8)

    async def analyze_product(self, product_title: str, product_desc: str = "") -> Dict:
        """产品分析: 特征 / 目标人群 / 风格标签

        Returns:
            {"features": [...], "target_audience": [...], "style_tags": [...], "description": "..."}
        """
        messages = [
            {
                "role": "system",
                "content": (
                    "你是电商产品分析专家。分析产品并输出结构化结果用于电商铺品。"
                    "用中文回答。返回 JSON 格式。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"商品标题: {product_title}\n"
                    f"商品描述: {(product_desc or '无')[:800]}\n\n"
                    "请分析并返回:\n"
                    "1. features: 主要特征列表(5-8条)\n"
                    "2. target_audience: 目标人群列表(5-8条)\n"
                    "3. style_tags: 风格标签列表(6-10个标签)\n"
                    "4. description: 一段精炼的产品描述(适合展示在详情页顶部)\n"
                    "JSON 格式返回."
                ),
            },
        ]
        return await self.chat_json(messages, model="claude-haiku-4-5-20251001", temperature=0.7)

    async def recognize_scenes(self, product_title: str, product_desc: str = "") -> Dict:
        """场景识别: 4 类场景 + 每类 Prompt

        Returns:
            {"scenes": [{"name": "...", "tags": [...], "prompt": "..."}, ...], "master_prompt": "..."}
        """
        messages = [
            {
                "role": "system",
                "content": (
                    "你是电商产品摄影专家。为商品设计 4 类拍摄场景，"
                    "每类给出场景名称、展示要点标签、以及英文 AI 生图 Prompt。"
                    "返回 JSON 格式。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"商品标题: {product_title}\n"
                    f"商品描述: {(product_desc or '无')[:600]}\n\n"
                "请严格设计 4 类场景, 每个场景必须包含 name/tags/prompt, 不能省略或为空:\n"
                "1. 商品主图展示 (hero shot)\n"
                "2. 工作场景展示 (usage scene)\n"
                "3. 细节特写展示 (detail close-up)\n"
                "4. 多角度对比展示 (multi-angle)\n\n"
                "每类返回 name(中文名称), tags(3-5个中文标签数组), prompt(英文生图提示词字符串)。\n"
                "另外必须给 master_prompt: 综合所有场景的核心描述(Prompt字符串), 用于生成主图。\n"
                "JSON 格式返回, 不要 markdown, scenes 数组长度必须为 4。"
                ),
            },
        ]
        result = await self.chat_json(messages, model="claude-haiku-4-5-20251001", temperature=0.85)
        scenes = result.get("scenes") or []
        if not isinstance(scenes, list) or len(scenes) < 4:
            raise ValueError(f"场景识别返回 scenes 数量不足: {len(scenes) if isinstance(scenes, list) else '非数组'}")
        for i, s in enumerate(scenes):
            if not s.get("name") or not s.get("prompt"):
                raise ValueError(f"第 {i+1} 个场景缺少 name 或 prompt")
        return result

    async def generate_copywriting(
        self,
        product_title: str,
        product_desc: str = "",
        keywords: str = "",
        style: str = "",
    ) -> Dict:
        """多语言营销文案: 中文 / 英文 / 俄文 标题+描述

        Returns:
            {"title_cn": "...", "title_en": "...", "title_ru": "...",
             "desc_cn": "...", "desc_en": "...", "desc_ru": "..."}
        """
        messages = [
            {
                "role": "system",
                "content": (
                    "你是跨境电商文案专家，精通中俄英三语。"
                    "为 Ozon 俄罗斯电商平台撰写营销文案。"
                    "要求: 标题吸引眼球、描述详细有说服力、关键词自然融入。"
                    "返回 JSON 格式，不要 markdown。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"商品标题: {product_title}\n"
                    f"商品描述: {(product_desc or '无')[:600]}\n"
                    f"关键词: {keywords or '自动提取'}\n"
                    f"风格: {style or '专业、可信赖'}\n\n"
                    "请生成三语文案:\n"
                    "- title_cn: 中文标题(30字内)\n"
                    "- title_en: English title (under 150 chars)\n"
                    "- title_ru: Русское название (60-140 символов)\n"
                    "- desc_cn: 中文详细描述(200-400字)\n"
                    "- desc_en: English detailed description (800-1500 chars)\n"
                    "- desc_ru: Русское подробное описание (1000-2500 символов)\n\n"
                    "JSON 格式返回."
                ),
            },
        ]
        result = await self.chat_json(messages, model="claude-opus-4-7", temperature=0.75, max_tokens=6000)
        required = {"title_cn", "title_en", "title_ru", "desc_cn", "desc_en", "desc_ru"}
        missing = required - set(result.keys())
        if missing:
            raise ValueError(f"文案生成返回字段不完整，缺少: {', '.join(missing)}")
        return result

    async def analyze_image(
        self,
        images: List[Dict],
        seed_keywords: str = "",
        interface: str = "default",
    ) -> Dict:
        """智能图片分析 (Vision 多模态)

        看图分析电商产品, 输出结构化结果, 并生成可直接用于文生图的英文 Prompt。
        解决「参考图只摆设」的根因: 把图片的视觉信息转化为生图提示词。

        默认走 wawapii.com (Claude 系列, 原生支持视觉输入); 也兼容 url 直链。

        Args:
            images: [{"b64_json": "..."}] 或 [{"url": "..."}], 最多 5 张
            seed_keywords: 可选, 引导热搜词/卖点方向的中文或俄文关键词
            interface: "default"(系统默认视觉模型 claude-haiku-4-5-20251001) | "opus"(深度分析 claude-opus-4-7)

        Returns:
            {"features": [...], "target_audience": [...], "style_tags": [...],
             "seed_prompt": "英文生图提示词", "description": "...", "model": "..."}
        """
        model = "claude-opus-4-7" if interface == "opus" else "claude-haiku-4-5-20251001"

        # 拼装多模态 content: 文本 + 图片
        content: List[Dict] = []
        if seed_keywords.strip():
            content.append({
                "type": "text",
                "text": f"种子关键词（引导方向）: {seed_keywords.strip()}",
            })
        for img in images[:5]:
            if img.get("b64_json"):
                raw_b64 = img["b64_json"]
                # 按实际二进制头判断 MIME, 避免把 PNG 误标成 image/jpeg 导致上游拒收
                ctype = detect_image_content_type(b64_to_bytes(raw_b64))
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{ctype};base64,{raw_b64}"},
                })
            elif img.get("url"):
                content.append({
                    "type": "image_url",
                    "image_url": {"url": img["url"]},
                })
        content.append({
            "type": "text",
            "text": (
                "请基于以上图片分析这个电商产品, 必须输出 JSON, 且以下字段都不能为空:\n"
                "1. features: 主要视觉特征/卖点列表, 5-8条字符串, 中文\n"
                "2. target_audience: 目标人群列表, 4-6条字符串, 中文\n"
                "3. style_tags: 风格标签列表, 6-10个字符串, 中文, 用于生图\n"
                "4. description: 一段精炼产品描述字符串, 中文, 适合详情页顶部, 至少30字\n"
                "5. seed_prompt: 一段英文 AI 生图 Prompt 字符串, 综合主图/场景/卖点, "
                "专业产品摄影风格, 不要含文字渲染要求\n"
                "JSON 格式返回, 不要 markdown, 不要省略任何字段。"
            ),
        })

        messages = [
            {
                "role": "system",
                "content": (
                    "你是跨境电商视觉分析专家, 擅长从产品图片中提炼电商卖点、"
                    "风格与拍摄要点, 并产出可落地的 AI 生图提示词。用中文回答(除 seed_prompt 用英文)。"
                ),
            },
            {"role": "user", "content": content},
        ]
        result = await self.chat_json(messages, model=model, temperature=0.7, max_tokens=2000)
        result["model"] = model
        # 校验视觉模型必须返回的核心字段，防止前端拿到空白成功
        required = {"features", "target_audience", "style_tags", "description", "seed_prompt"}
        missing = required - set(result.keys())
        if missing:
            raise ValueError(f"视觉分析返回字段不完整，缺少: {', '.join(missing)}")
        return result

    async def verify_image_consistency(
        self,
        reference_image: str,
        generated_image: str,
        product_title: str = "",
        interface: str = "default",
    ) -> Dict:
        """一致性校验: 判断 AI 生成图与真实产品参考图是否为「同一个产品」

        解决核心痛点: 生图模型容易把「焊接手套」画成「焊工人物场景」, 产品被换掉/篡改。
        本方法用视觉模型逐维度比对, 给出 0-100 分与可直接追加到 prompt 的修正指令。

        Args:
            reference_image: 真实产品参考图 (公网 URL 或 data URI)
            generated_image: AI 生成图 (公网 URL 或 data URI)
            product_title: 商品标题, 帮助模型判断品类是否被换掉
            interface: "default"(haiku 快) | "opus"(更准, 更贵)

        Returns:
            {"score": 0-100, "same_product": bool, "issues": [...],
             "fix_prompt": "英文修正指令", "verdict": "pass|warn|fail", "model": "..."}
        """
        model = "claude-opus-4-7" if interface == "opus" else "claude-haiku-4-5-20251001"

        content: List[Dict] = [
            {"type": "text", "text": "【图1 = 真实产品参考图】"},
            {"type": "image_url", "image_url": {"url": reference_image}},
            {"type": "text", "text": "【图2 = AI 生成图, 需要校验】"},
            {"type": "image_url", "image_url": {"url": generated_image}},
            {
                "type": "text",
                "text": (
                    f"商品标题: {product_title or '未提供'}\n\n"
                    "请判断【图2】展示的产品是否就是【图1】里的同一件商品。"
                    "重点比对: 品类是否被换掉、外形轮廓、主色与配色、材质质感、"
                    "LOGO/文字/标签、缝线与图案细节、部件数量。\n"
                    "背景、光线、拍摄角度、构图的差异属于允许范围, 不扣分。\n\n"
                    "必须输出 JSON, 字段不得为空:\n"
                    "1. score: 整数 0-100, 产品一致性得分 (100=完全同一件商品, 0=完全不同的产品)\n"
                    "2. same_product: true/false, 是否可判定为同一件商品\n"
                    "3. issues: 字符串数组, 列出图2 相比图1 被改变或失真的具体问题, 中文, "
                    "若无问题给空数组\n"
                    "4. fix_prompt: 一段英文指令字符串, 用于下次生图时纠正上述偏差 "
                    "(例如 'Keep the exact yellow-and-black split leather welding glove from the reference, "
                    "do not render a human worker'), 若无问题给空字符串\n"
                    "只返回 JSON, 不要 markdown。"
                ),
            },
        ]

        messages = [
            {
                "role": "system",
                "content": (
                    "你是电商图片质检专家, 专门校验 AI 生成图是否忠实还原了真实商品。"
                    "评分严格: 只要品类被换掉、主色改变、LOGO 丢失或产品被人物/场景抢走主体, "
                    "都必须给低于 60 分。用中文描述问题, fix_prompt 用英文。"
                ),
            },
            {"role": "user", "content": content},
        ]
        result = await self.chat_json(messages, model=model, temperature=0.2, max_tokens=1200)

        try:
            score = int(float(result.get("score", 0)))
        except Exception:
            score = 0
        score = max(0, min(score, 100))
        issues = result.get("issues") or []
        if not isinstance(issues, list):
            issues = [str(issues)]
        same = result.get("same_product")
        if not isinstance(same, bool):
            same = score >= 60

        return {
            "score": score,
            "same_product": same,
            "issues": [str(i) for i in issues][:8],
            "fix_prompt": str(result.get("fix_prompt") or "").strip(),
            "verdict": "pass" if score >= 75 else ("warn" if score >= 60 else "fail"),
            "model": model,
        }

    async def generate_tags(self, product_title: str, product_desc: str = "", count: int = 15) -> Dict:
        """生成商品热门标签 (中俄双语)

        Returns:
            {"tags": [{"cn": "焊接手套", ru": "сварочные перчатки"}, ...]}
        """
        messages = [
            {
                "role": "system",
                "content": (
                    "你是电商标签专家。为商品生成热门标签，中俄双语。"
                    "标签要覆盖: 品类词、属性词、使用场景词、人群词。"
                    "返回 JSON 格式。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"商品标题: {product_title}\n"
                    f"商品描述: {(product_desc or '无')[:400]}\n\n"
                    f"生成 {count} 个热门标签，每个含 cn(中文), ru(俄文)。\n"
                    '返回格式: {"tags": [{"cn": "...", "ru": "..."}]}'
                ),
            },
        ]
        result = await self.chat_json(messages, model="claude-haiku-4-5-20251001", temperature=0.9)
        tags = result.get("tags") or []
        if not isinstance(tags, list) or len(tags) == 0:
            raise ValueError(f"标签生成返回 tags 为空: {tags}")
        return result

    # ---- 健康检查 ----

    async def health_check(self) -> Dict:
        """测试 API 连通性"""
        try:
            result = await self.chat(
                [{"role": "user", "content": "Reply with exactly: OK"}],
                model="claude-haiku-4-5-20251001",
                max_tokens=10,
            )
            return {"ok": True, "message": "Opus API 连接正常", "response": result[:100]}
        except Exception as e:
            return {"ok": False, "message": f"Opus API 连接失败: {str(e)[:200]}"}


# ============================================================
# 单例 & 工厂函数
# ============================================================
# 文本(client) 单例 — koozhan / Opus 中转站 (chat / vision 分析)
_opus_client: Optional[OpusClient] = None
# 生图(client) 单例 — visionary 中转站 (与文本客户端隔离, 避免 base_url/key 互相覆盖)
_visionary_client: Optional[OpusClient] = None


def get_opus_client(api_key: str = "", base_url: str = "") -> OpusClient:
    """获取/创建文本(Opus/koozhan)客户端单例。生图请走 get_visionary_client。

    若调用方显式传入与当前实例不同的 api_key / base_url, 则重建单例,
    使「系统设置」里修改中转站 key 后即时生效, 无需重启后端。
    """
    global _opus_client
    if _opus_client is None:
        _opus_client = OpusClient(
            api_key=api_key or DEFAULT_API_KEY,
            base_url=base_url or DEFAULT_BASE_URL,
        )
        return _opus_client
    # 配置变更 → 重建（显式传入且不同于已缓存实例时）
    if (api_key and api_key != _opus_client.api_key) or (base_url and base_url != _opus_client.base_url):
        logger.info("文本客户端配置变更，重建单例以应用新的中转站设置")
        _opus_client = OpusClient(
            api_key=api_key or _opus_client.api_key,
            base_url=base_url or _opus_client.base_url,
        )
    return _opus_client


def get_visionary_client(api_key: str = "", base_url: str = "") -> OpusClient:
    """获取/创建生图(visionary)客户端单例, 与文本客户端完全隔离。

    重要: 生图与文本走不同中转站 (visionary vs koozhan), 必须各自持有独立实例,
    否则先创建的全局单例会覆盖对方的 base_url / api_key, 导致生图打到错误域名。
    同 get_opus_client, 修改设置后自动重建。
    """
    global _visionary_client
    if _visionary_client is None:
        _visionary_client = OpusClient(
            api_key=api_key or VISIONARY_API_KEY,
            base_url=base_url or VISIONARY_BASE_URL,
        )
        return _visionary_client
    if (api_key and api_key != _visionary_client.api_key) or (base_url and base_url != _visionary_client.base_url):
        logger.info("生图客户端配置变更，重建单例以应用新的中转站设置")
        _visionary_client = OpusClient(
            api_key=api_key or _visionary_client.api_key,
            base_url=base_url or _visionary_client.base_url,
        )
    return _visionary_client


def init_opus_client(api_key: str = DEFAULT_API_KEY, base_url: str = DEFAULT_BASE_URL) -> OpusClient:
    """强制初始化全局文本(Opus)客户端（忽略缓存，立即生效）"""
    global _opus_client
    _opus_client = OpusClient(api_key=api_key, base_url=base_url)
    return _opus_client


# 视觉分析(client) 单例 — 独立中转站 (koozhan / 其他支持视觉的 Claude 代理)
# 与文本(wawapii)、生图(visionary) 完全隔离, 三者 base_url/key 互不影响.
_vision_client: Optional[OpusClient] = None


def get_vision_client(api_key: str = "", base_url: str = "") -> OpusClient:
    """获取/创建视觉分析客户端单例 (支持看图多模态).

    默认与文本共用 wawapii.com (Claude 系列, 原生支持视觉);
    若 settings 表单独配置了 vision_api_key / vision_base_url 则优先使用.
    设置变更时自动重建.
    """
    global _vision_client
    if _vision_client is None:
        _vision_client = OpusClient(
            api_key=api_key or VISION_API_KEY,
            base_url=base_url or VISION_BASE_URL,
        )
        return _vision_client
    if (api_key and api_key != _vision_client.api_key) or (base_url and base_url != _vision_client.base_url):
        logger.info("视觉客户端配置变更，重建单例以应用新的中转站设置")
        _vision_client = OpusClient(
            api_key=api_key or _vision_client.api_key,
            base_url=base_url or _vision_client.base_url,
        )
    return _vision_client


# ============================================================
# 工具函数 (与原 image_generator 兼容)
# ============================================================

def b64_to_bytes(b64_data: str) -> bytes:
    """base64 字符串转 bytes (支持 data: 前缀)"""
    if "," in b64_data:
        b64_data = b64_data.split(",", 1)[1]
    return base64.b64decode(b64_data)


async def fetch_image_as_datauri(url: str, max_bytes: int = 6 * 1024 * 1024) -> str:
    """把公网图片下载并转 Base64 Data URI（带防盗链 Referer）

    视觉模型（wawapii/Claude）直接读 1688/alicdn 链接会被防盗链拦掉拿到空图，
    一致性校验必须先由后端下载再内联，否则质检会全部误判。
    非 http 链接（已是 data URI）原样返回。
    """
    if not isinstance(url, str) or not url.startswith("http"):
        return url
    from urllib.parse import urlparse
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    if "1688" in host or "alicdn" in host or "alibaba" in host:
        headers["Referer"] = "https://detail.1688.com/"
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as c:
        r = await c.get(url, headers=headers)
        r.raise_for_status()
        if not r.content:
            raise ValueError(f"下载图片为空: {url[:80]}")
        if len(r.content) > max_bytes:
            raise ValueError(f"图片过大({len(r.content)}B)，超出校验上限")
        ctype = (r.headers.get("content-type") or "").split(";")[0].strip()
        if not ctype.startswith("image/"):
            ctype = detect_image_content_type(r.content)
        return f"data:{ctype};base64,{base64.b64encode(r.content).decode()}"


def detect_image_content_type(b64_data: bytes) -> str:
    """根据图片二进制判断 MIME"""
    if b64_data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if b64_data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b64_data[:4] == b"GIF8":
        return "image/gif"
    if b64_data[:4] == b"RIFF" and b64_data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"
