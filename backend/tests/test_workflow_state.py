from app.models import Product
from app.services.workflow_state import evaluate_product


def test_imported_product_is_not_optimized_when_status_is_stale():
    product = Product(status="optimized", ai_status="pending", title_cn="杯子")

    snapshot = evaluate_product(product)

    assert snapshot.stage == "imported"
    assert snapshot.next_action["key"] == "ai_workbench"


def test_ready_product_can_open_listing():
    product = Product(
        status="ready",
        ai_status="done",
        title_ru="Кружка",
        price_rub=100,
        images=[{"url": "https://oss.example/a.jpg", "source": "ai"}],
        ozon_type_id=1,
        ozon_attributes={
            "manual": [{"id": 1, "values": [{"value": "Белый"}]}]
        },
    )

    snapshot = evaluate_product(product)

    assert snapshot.stage in {"image_ready", "review"}
    assert snapshot.can_open_listing is True


def test_missing_oss_is_warning_not_silent_success():
    product = Product(
        status="optimized",
        ai_status="done",
        title_ru="Кружка",
        price_rub=100,
        images=[
            {
                "url": "https://visionary.example/temp.jpg",
                "source": "ai",
                "temp": True,
            }
        ],
        ozon_type_id=1,
        ozon_attributes={
            "manual": [{"id": 1, "values": [{"value": "Белый"}]}]
        },
    )

    snapshot = evaluate_product(product)

    assert any("OSS" in item for item in snapshot.warnings)
