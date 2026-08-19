"""Opus (koozhan.com) AI 客户端

OpenAI 兼容协议的中转站, 统一处理:
  - 文本聊天: /v1/chat/completions (关键词/分析/文案/场景识别)
  - 图片生成: /v1/images/generations (GPT Image 2 等)

替代原 apimart.ai 方案, 统一入口, 减少依赖.
"""

import logging
import base64
import httpx
from typing import Optional, List, Dict

logger = logging.getLogger(__name__)

# 默认配置 (可通过 init 覆盖)
DEFAULT_BASE_URL = "https://koozhan.com/v1"
DEFAULT_API_KEY = "sk-dz-37X9bxjb4sKcq3KfCbR9goDtejDLtG5KpCWyjpvUmWom6X1"
DEFAULT_TIMEOUT = 60.0
IMAGE_TIMEOUT = 120.0


class OpusClient:
    """Opus/koozhan.com AI 客户端 — OpenAI 兼容协议"""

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
        model: str = "gpt-4o-mini",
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

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, headers=self.headers, json=payload)
            if resp.status_code != 200:
                raise Exception(f"Opus chat API 错误 {resp.status_code}: {resp.text[:500]}")
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    async def chat_json(
        self,
        messages: List[Dict],
        model: str = "gpt-4o-mini",
        temperature: float = 0.7,
        max_tokens: int = 4000,
    ) -> Dict:
        """调用聊天接口并解析 JSON 返回

        自动处理 markdown 代码块包裹的 JSON.
        """
        import json as _json

        raw = await self.chat(
            messages, model=model, temperature=temperature,
            max_tokens=max_tokens, response_format={"type": "json_object"},
        )
        raw = raw.strip()
        if raw.startswith("```"):
            parts = raw.split("```")
            if len(parts) >= 2:
                raw = parts[1]
                if raw.startswith("json"):
                    raw = raw[4:]
        return _json.loads(raw.strip())

    # ---- 图片生成 ----

    async def generate_image(
        self,
        prompt: str,
        model: str = "gpt-image-2",
        n: int = 1,
        size: str = "1024x1024",
        quality: str = "standard",
    ) -> List[Dict]:
        """文生图

        Returns:
            [{"url": "..."} or {"b64_json": "..."}, ...]
        """
        url = f"{self.base_url}/images/generations"
        payload = {
            "model": model,
            "prompt": prompt,
            "n": n,
            "size": size,
            "quality": quality,
        }

        async with httpx.AsyncClient(timeout=IMAGE_TIMEOUT) as client:
            resp = await client.post(url, headers=self.headers, json=payload)
            if resp.status_code != 200:
                raise Exception(f"Opus image API 错误 {resp.status_code}: {resp.text[:500]}")
            data = resp.json()

        images = []
        for img in data.get("data", []):
            if img.get("url"):
                images.append({"url": img["url"]})
            elif img.get("b64_json"):
                images.append({"b64_json": img["b64_json"]})
        return images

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
        return await self.chat_json(messages, model="gpt-4o-mini", temperature=0.8)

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
        return await self.chat_json(messages, model="gpt-4o-mini", temperature=0.7)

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
                    "请设计 4 类场景:\n"
                    "1. 商品主图展示 (hero shot)\n"
                    "2. 工作场景展示 (usage scene)\n"
                    "3. 细节特写展示 (detail close-up)\n"
                    "4. 多角度对比展示 (multi-angle)\n\n"
                    "每类返回 name(名称), tags(3-5个中文标签), prompt(英文生图提示词)。\n"
                    "另外给一个 master_prompt: 综合所有场景的核心描述(Prompt)，用于生成主图。\n"
                    "JSON 格式返回."
                ),
            },
        ]
        return await self.chat_json(messages, model="gpt-4o-mini", temperature=0.85)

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
        return await self.chat_json(messages, model="gpt-4o", temperature=0.75, max_tokens=6000)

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
        return await self.chat_json(messages, model="gpt-4o-mini", temperature=0.9)

    # ---- 健康检查 ----

    async def health_check(self) -> Dict:
        """测试 API 连通性"""
        try:
            result = await self.chat(
                [{"role": "user", "content": "Reply with exactly: OK"}],
                model="gpt-4o-mini",
                max_tokens=10,
            )
            return {"ok": True, "message": "Opus API 连接正常", "response": result[:100]}
        except Exception as e:
            return {"ok": False, "message": f"Opus API 连接失败: {str(e)[:200]}"}


# ============================================================
# 单例 & 工厂函数
# ============================================================
_client: Optional[OpusClient] = None


def get_opus_client(api_key: str = "", base_url: str = "") -> OpusClient:
    """获取/创建 Opus 客户端单例"""
    global _client
    if _client is None:
        _client = OpusClient(
            api_key=api_key or DEFAULT_API_KEY,
            base_url=base_url or DEFAULT_BASE_URL,
        )
    return _client


def init_opus_client(api_key: str = DEFAULT_API_KEY, base_url: str = DEFAULT_BASE_URL) -> OpusClient:
    """初始化全局 Opus 客户端"""
    global _client
    _client = OpusClient(api_key=api_key, base_url=base_url)
    return _client


# ============================================================
# 工具函数 (与原 image_generator 兼容)
# ============================================================

def b64_to_bytes(b64_data: str) -> bytes:
    """base64 字符串转 bytes (支持 data: 前缀)"""
    if "," in b64_data:
        b64_data = b64_data.split(",", 1)[1]
    return base64.b64decode(b64_data)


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
