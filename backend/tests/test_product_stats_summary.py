import time

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Product


def test_stats_summary_exposes_workflow_counts():
    imported_url = f"https://detail.1688.com/offer/stats-imported-{time.time_ns()}"
    review_url = f"https://detail.1688.com/offer/stats-review-{time.time_ns()}"

    with TestClient(app) as client:
        before = client.get("/api/products/stats/summary").json()

        db = SessionLocal()
        try:
            imported = Product(
                source_url=imported_url,
                title_cn="待 AI 商品",
                status="draft",
                ai_status="pending",
            )
            review = Product(
                source_url=review_url,
                title_ru="Кружка",
                status="ready",
                ai_status="done",
                price_rub=100,
                images=[{"url": "https://oss.example/a.jpg", "source": "ai"}],
                ozon_type_id=1,
                ozon_attributes={
                    "manual": [{"id": 1, "values": [{"value": "Белый"}]}]
                },
            )
            db.add_all([imported, review])
            db.commit()

            after = client.get("/api/products/stats/summary").json()
            assert after["workflow"]["imported"] == before["workflow"]["imported"] + 1
            assert after["workflow"]["review"] == before["workflow"]["review"] + 1
        finally:
            db.close()
            cleanup = SessionLocal()
            try:
                for source_url in (imported_url, review_url):
                    product = (
                        cleanup.query(Product)
                        .filter(Product.source_url == source_url)
                        .first()
                    )
                    if product:
                        cleanup.delete(product)
                cleanup.commit()
            finally:
                cleanup.close()
