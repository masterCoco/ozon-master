"""Canonical product workflow state and listing readiness checks."""

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.services.image_filter import is_valid_product_image


@dataclass
class WorkflowSnapshot:
    stage: str
    label: str
    next_action: dict[str, Any]
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    can_open_listing: bool = False
    can_submit_listing: bool = False
    last_operation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "label": self.label,
            "next_action": self.next_action,
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
            "can_open_listing": self.can_open_listing,
            "can_submit_listing": self.can_submit_listing,
            "last_operation": self.last_operation,
        }


def _normalized_images(product: Any) -> list[dict[str, Any]]:
    raw_images = getattr(product, "images", None)
    if isinstance(raw_images, str):
        try:
            import json

            raw_images = json.loads(raw_images)
        except (TypeError, ValueError):
            raw_images = [raw_images]
    if not isinstance(raw_images, list):
        return []

    result = []
    seen = set()
    for image in raw_images:
        if isinstance(image, str):
            item = {"url": image}
        elif isinstance(image, dict):
            item = image
        else:
            continue
        url = str(item.get("url") or "").strip()
        if not url or url in seen or not is_valid_product_image(url):
            continue
        seen.add(url)
        result.append(item)
    return result


def _has_ozon_attributes(product: Any) -> bool:
    attrs = getattr(product, "ozon_attributes", None)
    if not isinstance(attrs, dict):
        return False

    manual = attrs.get("manual") or []
    if any(item.get("values") for item in manual if isinstance(item, dict)):
        return True

    mapped = attrs.get("mapped") or []
    return any(
        isinstance(item, dict)
        and (
            item.get("value_id") is not None
            or bool(str(item.get("value") or "").strip())
        )
        for item in mapped
    )


def _last_listing_operation(product: Any) -> dict[str, Any] | None:
    records = list(getattr(product, "listing_records", None) or [])
    if not records:
        return None
    record = max(
        records,
        key=lambda item: getattr(item, "created_at", None) or 0,
    )
    return {
        "status": getattr(record, "listing_status", None),
        "error": getattr(record, "error_message", None),
        "record_id": getattr(record, "id", None),
    }


def _image_warnings(images: list[dict[str, Any]]) -> list[str]:
    warnings = []
    for image in images:
        url = str(image.get("url") or "")
        host = (urlparse(url).hostname or "").lower()
        if image.get("temp") or host.endswith("visionary.example") or "temporary" in host:
            warnings.append("图片当前仅为临时 URL，未配置 OSS 时不可长期上架")
            break
    return warnings


def listing_blockers(product: Any) -> list[str]:
    """Return the same hard requirements used before submitting to Ozon."""
    blockers = []
    title = getattr(product, "title_ru", None) or getattr(product, "title_cn", None)
    if not title or not str(title).strip():
        blockers.append("缺少商品标题")
    if not getattr(product, "price_rub", None):
        blockers.append("缺少售价")

    if not _normalized_images(product):
        blockers.append("无有效商品图片（至少 1 张）")

    if not (
        getattr(product, "ozon_type_id", None)
        or getattr(product, "ozon_category_id", None)
    ):
        blockers.append("缺少 Ozon 类目")

    if not _has_ozon_attributes(product):
        blockers.append("未填写任何 Ozon 属性")
    return blockers


def evaluate_product(product: Any) -> WorkflowSnapshot:
    """Calculate the user-facing workflow snapshot from persisted product facts."""
    last_operation = _last_listing_operation(product)
    status = getattr(product, "status", None)
    ai_status = getattr(product, "ai_status", None)
    blockers = listing_blockers(product)
    warnings = _image_warnings(_normalized_images(product))

    if status == "listed" or (
        last_operation and last_operation.get("status") == "success"
    ):
        return WorkflowSnapshot(
            "listed",
            "已上架",
            {"key": "none", "label": "已完成"},
            warnings=warnings,
            can_open_listing=True,
            last_operation=last_operation,
        )

    if last_operation and last_operation.get("status") == "pending":
        return WorkflowSnapshot(
            "listing_pending",
            "已提交，等待 Ozon 处理",
            {"key": "wait_listing", "label": "等待 Ozon 处理"},
            warnings=warnings,
            can_open_listing=True,
            last_operation=last_operation,
        )

    if ai_status == "running":
        return WorkflowSnapshot(
            "optimizing",
            "AI处理中",
            {"key": "wait", "label": "等待处理"},
            warnings=warnings,
            last_operation=last_operation,
        )

    if ai_status in ("pending", None) and status != "listed":
        return WorkflowSnapshot(
            "imported",
            "已入库待 AI",
            {"key": "ai_workbench", "label": "去 AI 优化"},
            warnings=warnings,
            last_operation=last_operation,
        )

    if ai_status == "failed":
        return WorkflowSnapshot(
            "failed",
            "AI失败",
            {"key": "retry_ai", "label": "重试 AI 优化"},
            blockers=["AI补全失败"],
            warnings=warnings,
            last_operation=last_operation,
        )

    if blockers:
        return WorkflowSnapshot(
            "optimized",
            "待补字段",
            {"key": "listing_review", "label": "进入上架审核"},
            blockers=blockers,
            warnings=warnings,
            can_open_listing=True,
            last_operation=last_operation,
        )

    return WorkflowSnapshot(
        "review",
        "待审核上架",
        {"key": "listing_review", "label": "进入上架审核"},
        warnings=warnings,
        can_open_listing=True,
        can_submit_listing=True,
        last_operation=last_operation,
    )


def next_action(snapshot: WorkflowSnapshot) -> dict[str, Any]:
    return snapshot.next_action
