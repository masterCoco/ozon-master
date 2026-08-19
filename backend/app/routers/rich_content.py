"""富内容(Rich Content) API 路由

端点:
- POST /api/products/{product_id}/rich-content   构建并发布富内容(支持 dry_run 预演)
- GET  /api/products/{product_id}/rich-content   查询富内容状态 + 预览 JSON
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.services import ozon_rich_content as rc_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/products", tags=["富内容 Rich Content"])


@router.post("/{product_id}/rich-content")
async def publish_rich_content(
    product_id: int,
    dry_run: bool = Query(False, description="预演模式：构建JSON+上传Media但不提交审核"),
    db: Session = Depends(get_db),
):
    """构建并发布富内容到 Ozon

    - dry_run=true: 只组装并返回 JSON + 上传图片到 Media，便于验证，不进审核队列
    - dry_run=false(默认): 真正提交 /v2/product/content/update，进入人工审核
    """
    try:
        result = await rc_service.publish_rich_content(product_id, db, dry_run=dry_run)
    except Exception as e:
        logger.exception("发布富内容异常")
        return {"success": False, "error": f"服务异常: {type(e).__name__}: {e}"}
    return result


@router.get("/{product_id}/rich-content")
async def get_rich_content(product_id: int, db: Session = Depends(get_db)):
    """查询富内容状态与预览"""
    return rc_service.get_rich_content_status(product_id, db)
