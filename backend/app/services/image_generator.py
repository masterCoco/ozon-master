"""apimart.ai 图像生成服务

apimart.ai 是 OpenAI 兼容的 AI API 网关, 支持 500+ 模型.
基础 URL: https://api.apimart.ai/v1

核心能力:
1. 文生图 (text-to-image): gpt-image-2 / qwen-image-2.0
2. 图生图 (image-to-image, 参考图风格迁移): wan-2-7-image / Seedream 5.0 Pro
3. 异步任务 (大模型): GET /v1/tasks/{task_id} 轮询

常用模型:
- gpt-image-2: 同步返回, OpenAI SDK 兼容, 0.085 credits
- wan-2-7-image: 阿里万相 2.7, 支持参考图, 0.216 credits
- qwen-image-2.0: 通义千问, 中文友好
- Seedream 5.0 Pro: 字节豆包, 最多10张参考图

apimart 返回结构差异:
- 提交任务: {"code": 200, "data": [{"status": "submitted", "task_id": "..."}]}
- 轮询任务: {"code": 200, "data": {"status": "pending|processing|completed", ...}}
- 完成: {"code": 200, "data": {"status": "completed", "data": [{"b64_json":...}], "image_url": "...?"}}

Ozon listing 图片要求:
- 5-10 张, 1:1 或 4:3 比例最佳
- 第一张是主图, 其余是场景图/细节图/卖点图
"""
import os
import time
import json
import base64
import logging
import asyncio
import httpx
from typing import Optional, List, Dict

logger = logging.getLogger(__name__)


APIMART_BASE_URL = "https://api.apimart.ai/v1"
REQUEST_TIMEOUT = 60.0
ASYNC_TIMEOUT = 300.0  # 5 分钟超时


# 任务状态
TASK_STATUS_PENDING = "pending"
TASK_STATUS_PROCESSING = "processing"
TASK_STATUS_COMPLETED = "completed"
TASK_STATUS_FAILED = "failed"


# apimart 只有 gpt-image 系列接受 size="1024x1024" 像素串；
# nano-banana / wan / seedream 等走 aspect_ratio，传 size 会被上游拒:
#   "aspect_ratio only supports 1:1, 9:16, 16:9, 3:4, 4:3, 3:2, 2:3, 5:4, 4:5, 21:9, auto"
ASPECT_RATIO_WHITELIST = {"1:1", "9:16", "16:9", "3:4", "4:3", "3:2", "2:3", "5:4", "4:5", "21:9", "auto"}


def _is_pixel_size_model(model: str) -> bool:
    """该模型是否接受 size 像素串（目前只有 gpt-image 系列）"""
    m = (model or "").lower()
    return "gpt-image" in m or "gpt_image" in m


def size_to_aspect_ratio(size: str) -> str:
    """把 '1024x1024' 这类像素串换算成 apimart 支持的 aspect_ratio。

    已经是 'W:H' 且在白名单里的直接返回；无法整除到白名单比例时退回 'auto'，
    绝不把非法值丢给上游（否则任务会 failed 而不是报错，很难排查）。
    """
    s = (size or "").strip().lower()
    if not s:
        return "1:1"
    if s in ASPECT_RATIO_WHITELIST:
        return s
    if ":" in s:
        return s if s in ASPECT_RATIO_WHITELIST else "auto"
    if "x" not in s:
        return "auto"
    try:
        w, h = (int(p) for p in s.split("x", 1))
    except ValueError:
        return "auto"
    if w <= 0 or h <= 0:
        return "auto"
    from math import gcd
    g = gcd(w, h)
    ratio = f"{w // g}:{h // g}"
    if ratio in ASPECT_RATIO_WHITELIST:
        return ratio
    # 白名单里挑数值最接近的比例，避免直接 auto 丢失构图意图
    target = w / h
    best, best_diff = "auto", None
    for cand in ASPECT_RATIO_WHITELIST:
        if cand == "auto":
            continue
        cw, ch = (int(x) for x in cand.split(":"))
        diff = abs(cw / ch - target)
        if best_diff is None or diff < best_diff:
            best, best_diff = cand, diff
    return best


def apply_size_param(payload: dict, model: str, size: str) -> dict:
    """按模型family写入正确的尺寸字段（就地修改并返回 payload）"""
    if _is_pixel_size_model(model):
        payload["size"] = size
    else:
        payload["aspect_ratio"] = size_to_aspect_ratio(size)
    return payload


class ApimartImageGenerator:
    """apimart.ai 图像生成客户端"""

    def __init__(self, api_key: str, base_url: str = APIMART_BASE_URL, proxy: str = None):
        """
        proxy: 可选 HTTP 代理，如 http://127.0.0.1:7890
               api.apimart.ai 在国内会被 DNS 污染（解析到 Facebook/Dropbox 的 IP）导致直连超时，
               需要在「系统设置」里配 apimart_proxy 走代理访问。
        """
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.proxy = (proxy or "").strip() or None
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    def _client(self, timeout: float) -> httpx.AsyncClient:
        kwargs = {"timeout": timeout}
        if self.proxy:
            kwargs["proxy"] = self.proxy
        return httpx.AsyncClient(**kwargs)

    async def _request_async(self, method: str, path: str,
                             data: dict = None, timeout: float = REQUEST_TIMEOUT) -> dict:
        """异步 HTTP 请求"""
        url = f"{self.base_url}{path}"
        async with self._client(timeout) as client:
            try:
                resp = await client.request(method, url, headers=self.headers, json=data)
            except httpx.ConnectError as e:
                hint = ("（api.apimart.ai 国内被 DNS 污染，直连不通。"
                        "请在「系统设置」填写 apimart_proxy，如 http://127.0.0.1:7890）") if not self.proxy \
                    else f"（已配代理 {self.proxy}，请检查代理是否可用）"
                raise Exception(f"apimart 连接失败{hint}: {e}") from e
            if resp.status_code >= 400:
                err_text = resp.text[:500]
                logger.error(f"apimart 请求失败 {resp.status_code}: {err_text}")
                raise Exception(f"apimart API 错误 {resp.status_code}: {err_text}")
            return resp.json() if resp.text else {}

    async def _poll_task(self, task_id: str, timeout: float = ASYNC_TIMEOUT,
                         interval: float = 3.0) -> dict:
        """轮询异步任务直到完成

        返回结构: {"data": [{"b64_json": "..."}]} 或 task_data 本身
        """
        start = time.time()
        while time.time() - start < timeout:
            try:
                resp = await self._request_async("GET", f"/tasks/{task_id}", timeout=30)
            except Exception as e:
                logger.warning(f"轮询失败 (task={task_id}): {type(e).__name__}: {repr(e)}")
                await asyncio.sleep(interval)
                continue

            # apimart 返回: {"code": 200, "data": {"status": ..., ...}}
            task_data = resp.get("data", {})
            if not isinstance(task_data, dict):
                logger.warning(f"任务返回 data 不是 dict: {type(task_data)}")
                await asyncio.sleep(interval)
                continue

            status = task_data.get("status", "unknown")
            progress = task_data.get("progress", 0)
            logger.info(f"任务 {task_id} 状态: {status} 进度: {progress}%")

            if status in (TASK_STATUS_COMPLETED, "succeeded", "success"):
                # 实际完成结构 (从调试看):
                # task_data = {"status": "completed", "result": {"images": [{"url": [...], "expires_at": ...}]}, ...}
                result = task_data.get("result", {})

                # 模式 1: result.images[].url 是 URL 数组 (gpt-image-2)
                if isinstance(result, dict) and "images" in result:
                    images_list = result["images"]
                    normalized = []
                    for item in images_list:
                        if not isinstance(item, dict):
                            continue
                        # url 可能是字符串或列表 (取第一个)
                        url = item.get("url")
                        if isinstance(url, list):
                            url = url[0] if url else None
                        if url:
                            normalized.append({"url": url, "expires_at": item.get("expires_at")})
                        # 也可能直接含 b64_json
                        elif item.get("b64_json"):
                            normalized.append({"b64_json": item["b64_json"]})
                    if normalized:
                        return {"data": normalized}

                # 模式 2: 顶层 data 是 list (兼容)
                if "data" in task_data and isinstance(task_data["data"], list):
                    return {"data": task_data["data"]}

                # 模式 3: 顶层 images 是 list
                if "images" in task_data and isinstance(task_data["images"], list):
                    return {"data": task_data["images"]}

                # 兜底
                return {"data": [task_data]}

            if status == TASK_STATUS_FAILED:
                raise Exception(f"apimart 任务失败: {task_data.get('error', task_data)}")

            await asyncio.sleep(interval)

        raise TimeoutError(f"apimart 任务 {task_id} 超时 ({timeout}s)")

    async def _generate_with_auto_poll(self, resp: dict) -> List[Dict]:
        """从提交响应里识别并轮询异步任务, 返回最终图片列表"""
        logger.info(f"_generate_with_auto_poll 收到: top-level keys={list(resp.keys())}")
        # 模式 A: 顶层 task_id
        if resp.get("task_id"):
            logger.info(f"apimart 提交异步任务: {resp['task_id']}")
            completed = await self._poll_task(resp["task_id"])
            return completed.get("data", [])

        # 模式 B: data 数组里每项有 task_id
        data = resp.get("data", [])
        logger.info(f"_generate_with_auto_poll data 数量={len(data)}, data 类型={type(data).__name__}")
        if data and all(isinstance(item, dict) and item.get("task_id") for item in data):
            logger.info(f"apimart 提交 {len(data)} 个异步任务, 并行等待完成...")
            tasks = [self._poll_task(item["task_id"]) for item in data]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            all_images = []
            errors = []
            for r in results:
                if isinstance(r, Exception):
                    logger.error(f"异步任务失败: {r}")
                    errors.append(str(r))
                    continue
                all_images.extend(r.get("data", []))
            # 一张都没出来却不报错 = 假成功，上游会拿到 count:0 还以为跑通了。
            # 必须抛出去，这样 generate_text_to_image 的 fallback 才有机会接管。
            if not all_images and errors:
                raise Exception(f"全部 {len(errors)} 个生图任务失败: {errors[0][:300]}")
            return all_images

        # 同步模式: 直接返回 data
        return data

    async def generate_text_to_image(
        self,
        prompt: str,
        model: str = "nano-banana-ext",  # 默认 Google Nano Banana (便宜稳定,支持图生图)
        n: int = 1,
        size: str = "1024x1024",
        quality: str = "auto",  # apimart: auto/low/medium/high
        response_format: str = "url",  # apimart 返回 url (默认) 比 b64_json 更稳定
        enable_fallback: bool = True,  # 主模型失败时自动用 gpt-image-2 重试
    ) -> List[Dict]:
        """文生图 (text-to-image)

        自动处理同步/异步两种模式:
        - 同步: 直接返回 data 列表
        - 异步 (顶层 task_id 或 data 内 task_id): 自动轮询直到完成

        返回: [{"b64_json": "..."} or {"url": "..."}, ...]
        """
        payload = {
            "model": model,
            "prompt": prompt,
            "n": n,
        }
        # 尺寸字段按模型family走: gpt-image 用 size, 其余用 aspect_ratio
        apply_size_param(payload, model, size)
        # gpt-image-2 才支持 quality 和 response_format
        # nano-banana-ext 不支持这两个参数, 传了会报错
        if _is_pixel_size_model(model):
            payload["quality"] = quality
            payload["response_format"] = response_format

        try:
            resp = await self._request_async("POST", "/images/generations", payload)
            return await self._generate_with_auto_poll(resp)
        except Exception as e:
            # 主模型失败, 尝试 fallback 到 gpt-image-2 (apimart 上最稳定)
            err_msg = str(e)
            logger.warning(f"主模型 {model} 失败: {err_msg[:200]}")
            if not enable_fallback or model == "gpt-image-2":
                raise

            logger.info(f"启用 fallback: 改用 gpt-image-2 重试...")
            fallback_payload = {
                "model": "gpt-image-2",
                "prompt": prompt,
                "n": n,
                "size": size,  # gpt-image-2 收像素串
                "quality": quality,
                "response_format": response_format,
            }
            resp = await self._request_async("POST", "/images/generations", fallback_payload)
            images = await self._generate_with_auto_poll(resp)
            # 标记 fallback
            for img in images:
                if isinstance(img, dict):
                    img["_fallback"] = "gpt-image-2"
            return images

    async def generate_with_reference(
        self,
        prompt: str,
        reference_urls: List[str],
        model: str = "nano-banana-ext",  # Nano Banana 原生支持多图融合
        n: int = 1,
        size: str = "1024x1024",
        strength: float = 0.6,
    ) -> List[Dict]:
        """图生图 (image-to-image, 参考图风格迁移)

        参数:
            prompt: 描述要生成的图片
            reference_urls: 参考图URL列表 (公网可访问)
            model: 推荐 wan-2-7-image (支持参考图)
            n: 生成数量
            size: 图片尺寸
            strength: 参考强度 (0.0-1.0, 越大越像参考图)
        """
        payload = {
            "model": model,
            "prompt": prompt,
            "image_urls": reference_urls,  # apimart 用 image_urls 字段
            "n": n,
            "strength": strength,
        }
        apply_size_param(payload, model, size)
        # nano-banana 不支持 response_format
        if _is_pixel_size_model(model):
            payload["response_format"] = "b64_json"
        resp = await self._request_async("POST", "/images/generations", payload)
        return await self._generate_with_auto_poll(resp)

    async def generate_listing_pack(
        self,
        product_title_cn: str,
        product_title_ru: str,
        product_description_ru: str,
        category_hint: str = "",
        reference_urls: Optional[List[str]] = None,
        model: str = "nano-banana-ext",
        n_images: int = 5,
    ) -> List[Dict]:
        """为商品生成一组 listing 图片 (Ozon 标准 5-8 张)

        图片构成:
        1. 主图 (product hero) — 白底清晰商品图
        2. 场景图 (lifestyle) — 商品使用场景
        3. 卖点图 (feature highlight) — 突出核心功能
        4. 细节图 (detail close-up) — 材质/做工细节
        5. 包装图 (packaging) — 包装清单

        返回: [{prompt, b64_json/url, role}, ...]
        """
        prompts = build_listing_prompts(
            title_cn=product_title_cn,
            title_ru=product_title_ru,
            description_ru=product_description_ru,
            category_hint=category_hint,
        )

        # 并行生成所有图片 (节省时间)
        async def gen_one(i: int, p: Dict) -> Dict:
            try:
                if reference_urls and i == 0:
                    # 第一张主图: 用参考图风格 (Nano Banana 多图融合)
                    images = await self.generate_with_reference(
                        prompt=p["prompt"],
                        reference_urls=reference_urls,
                        model="nano-banana-ext",
                        n=1,
                        size="1024x1024",
                        strength=0.4,
                    )
                else:
                    # 其它图片: 文生图
                    images = await self.generate_text_to_image(
                        prompt=p["prompt"],
                        model=model,
                        n=1,
                        size="1024x1024",
                        quality="auto",
                    )

                if images:
                    return {
                        "role": p["role"],
                        "prompt": p["prompt"],
                        "image": images[0],
                    }
                return {"role": p["role"], "prompt": p["prompt"], "error": "生成返回空"}
            except Exception as e:
                logger.error(f"生成第 {i+1} 张图失败: {e}")
                return {"role": p["role"], "prompt": p["prompt"], "error": str(e)}

        tasks = [gen_one(i, p) for i, p in enumerate(prompts)]
        results = await asyncio.gather(*tasks)
        return results

    async def generate_style_pack(
        self,
        subject: str,
        reference_urls: List[str],
        n_images: int = 5,
        model: str = "nano-banana-ext",
        size: str = "1024x1024",
        strength: float = 0.55,
        style: Optional[Dict] = None,
        analyze_style: bool = True,
        analyze_model: str = "gpt-4o",
        extra_hint: str = "",
    ) -> Dict:
        """借鉴参考图风格，生成一组风格统一的商品图。

        和 generate_listing_pack 的关键区别:
          - listing_pack 只有第一张用参考图，后面 4 张是纯文生图 → 风格散
          - 这里每一张都带上同一批参考图 + 同一段 style DNA → 整组像一套

        参数:
            subject: 主体描述 (建议英文, 如 "modern white interior door")
            reference_urls: 参考图公网URL (apimart 侧要能直接下载, 本地图请先传OSS)
            n_images: 生成张数 1~6
            strength: 参考强度 0~1, 越大越贴近参考图
            style: 外部已分析好的 style DNA, 传了就不再调 vision
            analyze_style: 是否自动调 vision 分析风格

        返回: {"style": {...}, "images": [{role,label,prompt,image/error}, ...]}
        """
        if not reference_urls:
            raise ValueError("generate_style_pack 需要至少 1 张参考图")

        # 1) 抽风格 DNA。失败不阻断——参考图本身已经能带风格，DNA 只是加固
        style_dna = style
        if style_dna is None and analyze_style:
            try:
                style_dna = await self.analyze_reference_image(reference_urls[0], model=analyze_model)
                logger.info(f"风格分析完成: {str(style_dna)[:200]}")
            except Exception as e:
                logger.warning(f"风格分析失败, 改为仅靠参考图带风格: {e}")
                style_dna = None

        # 2) 同一段风格 + 不同镜头
        prompts = build_style_clone_prompts(
            subject=subject, style=style_dna, n_images=n_images, extra_hint=extra_hint
        )

        # 3) 每张都带参考图并行生成
        async def gen_one(idx: int, p: Dict) -> Dict:
            try:
                images = await self.generate_with_reference(
                    prompt=p["prompt"],
                    reference_urls=reference_urls,
                    model=model,
                    n=1,
                    size=size,
                    strength=strength,
                )
                if images:
                    return {**p, "image": images[0]}
                return {**p, "error": "生成返回空"}
            except Exception as e:
                logger.error(f"风格克隆第 {idx + 1} 张失败: {e}")
                return {**p, "error": str(e)}

        results = await asyncio.gather(*[gen_one(i, p) for i, p in enumerate(prompts)])
        ok = sum(1 for r in results if "image" in r)
        # 整组全灭说明是配置/参数问题而不是偶发，直接抛出来，别让上层拿着空数组报成功
        if ok == 0:
            first_err = next((r.get("error") for r in results if r.get("error")), "未知原因")
            raise Exception(f"风格克隆组图全部失败: {str(first_err)[:300]}")
        return {"style": style_dna, "images": list(results)}

    async def analyze_reference_image(self, image_url: str,
                                       model: str = "gpt-4o") -> Dict:
        """分析参考图, 提取设计风格描述 (用于生成相似风格的图)"""
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": (
                            "分析这张图片的设计风格, 用于参考生成新的电商商品图. "
                            "返回 JSON 格式 (不要 markdown 代码块), 包含:\n"
                            "- style: 视觉风格 (例: minimalist, modern, vibrant)\n"
                            "- colors: 主色调列表 (例: ['#FF6B35', '#004E89'])\n"
                            "- mood: 氛围情绪 (例: energetic, calm, premium)\n"
                            "- composition: 构图特点 (例: centered, rule-of-thirds)\n"
                            "- lighting: 光照特点 (例: studio softbox, natural sunlight)\n"
                            "- key_elements: 关键视觉元素列表\n"
                            "用中文回答, 简洁."
                        )},
                        {"type": "image_url", "image_url": {"url": image_url}},
                    ],
                }
            ],
            "max_tokens": 500,
            "temperature": 0.3,
            "stream": False,   # apimart 默认 SSE 流式, 不加会返回 data: chunk 导致 json 解析失败
        }
        resp = await self._request_async("POST", "/chat/completions", payload, timeout=60)
        content = resp["choices"][0]["message"]["content"]
        content = content.strip()
        if content.startswith("```"):
            parts = content.split("```")
            if len(parts) >= 2:
                content = parts[1]
                if content.startswith("json"):
                    content = content[4:]
        try:
            return json.loads(content.strip())
        except json.JSONDecodeError:
            return {"raw": content}

    async def check_balance(self) -> dict:
        """查询 API key 余额"""
        return await self._request_async("GET", "/balance")


# ============================================================
# 风格克隆组图 (Style Clone Pack)
# ============================================================
# 6 种镜头预设。风格由参考图统一决定，这里只负责"换镜头"，
# 所以每条只写机位/构图，绝不写风格词——风格词统一由 style DNA 段注入，
# 避免各张图自带风格描述互相打架导致组图看起来不像一套。
STYLE_CLONE_SHOTS = [
    {
        "role": "hero",
        "label": "主图 · 正面",
        "shot": "Straight-on front view, product centered and filling 80% of the frame, "
                "perfectly symmetrical composition.",
    },
    {
        "role": "angle",
        "label": "45度侧角",
        "shot": "Three-quarter view at a 45-degree angle, showing both the front face and one side, "
                "slight top-down perspective.",
    },
    {
        "role": "detail",
        "label": "材质细节",
        "shot": "Extreme close-up macro shot of the surface material, texture and edge craftsmanship, "
                "shallow depth of field with the rest falling out of focus.",
    },
    {
        "role": "scene",
        "label": "使用场景",
        "shot": "The product placed in a realistic in-use environment, "
                "environmental context visible around it, natural depth.",
    },
    {
        "role": "topdown",
        "label": "俯视平铺",
        "shot": "Top-down flat lay shot looking directly down at the product, "
                "neatly arranged, generous negative space around it.",
    },
    {
        "role": "group",
        "label": "多角度组合",
        "shot": "Multiple units of the same product arranged together at varying angles and depths, "
                "showing the range from several viewpoints in one frame.",
    },
]


def _style_dna_to_prompt_fragment(style: Optional[Dict]) -> str:
    """把 vision 分析出的 style DNA 压成一段英文风格描述。

    这段会被原样拼到每一条 prompt 上，是"整组图风格统一"的关键：
    同一段风格文字 + 同一批参考图 → 6 张图看起来才像一套。
    """
    if not isinstance(style, dict) or not style:
        return ""

    # analyze_reference_image 解析失败时会退化成 {"raw": "..."}，直接用原文
    if "raw" in style and len(style) == 1:
        return f"Visual style to follow: {str(style['raw'])[:400]}."

    bits = []
    if style.get("style"):
        bits.append(f"overall style {style['style']}")
    if style.get("mood"):
        bits.append(f"mood {style['mood']}")
    if style.get("lighting"):
        bits.append(f"lighting {style['lighting']}")
    if style.get("composition"):
        bits.append(f"composition {style['composition']}")

    colors = style.get("colors")
    if isinstance(colors, (list, tuple)) and colors:
        bits.append("color palette " + ", ".join(str(c) for c in list(colors)[:5]))
    elif isinstance(colors, str) and colors.strip():
        bits.append(f"color palette {colors.strip()}")

    elements = style.get("key_elements")
    if isinstance(elements, (list, tuple)) and elements:
        bits.append("recurring visual elements: " + ", ".join(str(e) for e in list(elements)[:5]))
    elif isinstance(elements, str) and elements.strip():
        bits.append(f"recurring visual elements: {elements.strip()}")

    if not bits:
        return ""
    return ("Match this exact visual style across the whole set — " + "; ".join(bits) + ". "
            "Keep the same lighting setup, background treatment and color grading in every image.")


def build_style_clone_prompts(
    subject: str,
    style: Optional[Dict] = None,
    n_images: int = 5,
    extra_hint: str = "",
) -> List[Dict]:
    """按参考图风格，为同一主体构造 n 张不同镜头的 prompt。

    参数:
        subject: 要生成的主体，如 "modern white interior door" (建议英文)
        style: analyze_reference_image 的返回，可为 None (纯靠参考图带风格)
        n_images: 1~6
        extra_hint: 额外补充，如材质/颜色要求
    """
    subject = (subject or "product").strip()
    n = max(1, min(int(n_images or 5), len(STYLE_CLONE_SHOTS)))
    style_frag = _style_dna_to_prompt_fragment(style)
    hint = f" {extra_hint.strip()}." if extra_hint and extra_hint.strip() else ""

    prompts = []
    for shot in STYLE_CLONE_SHOTS[:n]:
        prompt = (
            f"Professional commercial product photograph of {subject}. "
            f"{shot['shot']} "
            f"{style_frag}{hint} "
            f"High resolution, sharp focus, photo-realistic, no text, no watermark, no logo."
        )
        prompts.append({
            "role": shot["role"],
            "label": shot["label"],
            "prompt": " ".join(prompt.split()),  # 压掉多余空白
        })
    return prompts


def build_listing_prompts(
    title_cn: str,
    title_ru: str,
    description_ru: str,
    category_hint: str = "",
) -> List[Dict]:
    """构造 5 张 listing 图片的 prompt"""
    desc_clean = (description_ru or "").replace("✅", "").replace("\n", " ")[:300]

    return [
        {
            "role": "hero",
            "prompt": (
                f"Professional e-commerce product hero shot of a {title_ru or title_cn}. "
                f"Pure white background, soft studio lighting, centered composition, "
                f"high clarity, 4K, photo-realistic. "
                f"Key features highlighted: {desc_clean}. "
                f"{category_hint} Style: minimalist, premium, commercial photography."
            ),
        },
        {
            "role": "lifestyle",
            "prompt": (
                f"Lifestyle scene showing a {title_ru or title_cn} in real use. "
                f"Warm natural lighting, cozy home environment, modern interior. "
                f"Person using the product casually. "
                f"4K, photo-realistic, lifestyle photography."
            ),
        },
        {
            "role": "feature",
            "prompt": (
                f"Feature highlight illustration for {title_ru or title_cn}. "
                f"Split layout: left side shows product, right side shows 3 key benefits with icons. "
                f"Modern infographic style, bold colors, clear typography. "
                f"Based on: {desc_clean[:200]}. "
                f"4K, vector style, commercial design."
            ),
        },
        {
            "role": "detail",
            "prompt": (
                f"Close-up macro shot of {title_ru or title_cn} material and craftsmanship details. "
                f"Sharp focus on texture, stitching, edges. "
                f"Studio macro photography, shallow depth of field, 4K, photo-realistic."
            ),
        },
        {
            "role": "package",
            "prompt": (
                f"Package contents display for {title_ru or title_cn}. "
                f"Floating composition showing the product, accessories, manual, and packaging box. "
                f"White background, soft shadow, premium unboxing style. "
                f"4K, commercial product photography."
            ),
        },
    ]


# ============================================================
# 单例
# ============================================================
_default_generator: Optional[ApimartImageGenerator] = None


def init_default_generator(api_key: str) -> ApimartImageGenerator:
    """初始化全局默认 generator"""
    global _default_generator
    _default_generator = ApimartImageGenerator(api_key=api_key)
    return _default_generator


def get_generator() -> ApimartImageGenerator:
    """获取默认 generator"""
    if _default_generator is None:
        raise RuntimeError("apimart generator 未初始化, 请先调用 init_default_generator")
    return _default_generator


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