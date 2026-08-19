"""AI 工作台 API 路由

统一入口, 整合 6 大模块:
  - POST /keywords     AI 智能关键词推荐 + 热度分级
  - POST /analyze      产品分析 (特征/人群/风格标签)
  - POST /scenes       场景识别 (4类场景 + Prompt)
  - POST /copywriting  多语言营销文案 (中/英/俄)
  - POST /tags         商品热门标签
  - POST /generate-image 图片生成 (Opus/GPT Image 2)
  - GET  /health       健康检查 / 配置读取
"""

import json
import logging
from typing import Optional, List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.database import get_db, SessionLocal
from app.models import Settings as SettingsModel, Product

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-workbench", tags=["AI工作台"])


# ============================================================
# 请求模型
# ============================================================

class KeywordsRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""


class AnalyzeRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""


class ScenesRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""


class CopywritingRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""
    keywords: str = ""
    style: str = ""


class TagsRequest(BaseModel):
    product_id: Optional[int] = None
    title: str = ""
    desc: str = ""
    count: int = 15


class GenerateImageRequest(BaseModel):
    prompt: str = ""
    model: str = "gpt-image-2"
    n: int = 1
    size: str = "1024x1024"
    quality: str = "standard"


# ============================================================
# 辅助: 加载 Opus 配置
# ============================================================

def _load_opus_config(db: Session) -> dict:
    """从 settings 表读取 opus 配置"""
    keys = ["opus_api_key", "opus_base_url"]
    result = {}
    for key in keys:
        s = db.query(SettingsModel).filter(SettingsModel.key == key).first()
        result[key] = s.value if s and s.value else ""
    return result


def _get_opus_client(db: Session):
    """获取 Opus 客户端实例"""
    from app.services.opus_client import get_opus_client, DEFAULT_API_KEY, DEFAULT_BASE_URL
    cfg = _load_opus_config(db)
    api_key = cfg.get("opus_api_key") or DEFAULT_API_KEY
    base_url = cfg.get("opus_base_url") or DEFAULT_BASE_URL
    return get_opus_client(api_key=api_key, base_url=base_url)


def _resolve_product(req, db: Session) -> tuple:
    """从请求中解析商品信息, 返回 (title, desc)

    如果传了 product_id 且商品存在, 优先用商品库的真实数据;
    否则用请求体中的 title/desc.
    """
    title = req.title or ""
    desc = req.desc or ""

    if getattr(req, 'product_id', None):
        product = db.query(Product).filter(Product.id == req.product_id).first()
        if product:
            title = product.title_ru or product.title_cn or title
            desc = product.description_ru or product.description_cn or desc

    return title, desc


# ============================================================
# 端点实现
# ============================================================

@router.get("/health")
async def health_check(db: Session = Depends(get_db)):
    """健康检查 + 当前配置状态"""
    client = _get_opus_client(db)
    cfg = _load_opus_config(db)
    health = await client.health_check()
    return {
        "opus": health,
        "has_api_key": bool(cfg.get("opus_api_key")),
        "base_url": cfg.get("opus_base_url", "(default)"),
    }


@router.post("/keywords")
async def ai_keywords(req: KeywordsRequest, db: Session = Depends(get_db)):
    """03 - AI 智能关键词推荐 + 热度分级"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.recommend_keywords(title, desc)
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"关键词推荐失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/analyze")
async def ai_analyze(req: AnalyzeRequest, db: Session = Depends(get_db)):
    """04 - 产品分析 (特征/目标人群/风格标签)"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.analyze_product(title, desc)
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"产品分析失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/scenes")
async def ai_scenes(req: ScenesRequest, db: Session = Depends(get_db)):
    """05 - 场景识别 (4 类场景卡片 + Prompt)"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.recognize_scenes(title, desc)
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"场景识别失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/copywriting")
async def ai_copywriting(req: CopywritingRequest, db: Session = Depends(get_db)):
    """营销文案 (中俄英三语标题+描述)"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.generate_copywriting(
            title=title,
            product_desc=desc,
            keywords=req.keywords,
            style=req.style,
        )
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"文案生成失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/tags")
async def ai_tags(req: TagsRequest, db: Session = Depends(get_db)):
    """商品热门标签 (中俄双语)"""
    client = _get_opus_client(db)
    title, desc = _resolve_product(req, db)

    if not title.strip():
        return {"success": False, "error": "请提供商品标题或选择商品"}

    try:
        result = await client.generate_tags(title, desc, count=req.count)
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"标签生成失败: {e}")
        return {"success": False, "error": str(e)[:300]}


@router.post("/generate-image")
async def generate_image(req: GenerateImageRequest, db: Session = Depends(get_db)):
    """图片生成 (GPT Image 2 等)"""
    client = _get_opus_client(db)

    if not req.prompt.strip():
        return {"success": False, "error": "prompt 不能为空"}

    try:
        images = await client.generate_image(
            prompt=req.prompt,
            model=req.model,
            n=req.n,
            size=req.size,
            quality=req.quality,
        )
        return {
            "success": len(images) > 0,
            "model": req.model,
            "count": len(images),
            "images": images,
        }
    except Exception as e:
        logger.error(f"图片生成失败: {e}")
        return {"success": False, "error": str(e)[:300]}
