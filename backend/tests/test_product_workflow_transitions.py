import time

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Product


def test_extension_import_returns_imported_workflow():
    source_url = f"https://detail.1688.com/offer/workflow-{time.time_ns()}"
    product_id = None
    payload = {
        "products": [
            {
                "title": "保温杯",
                "source_url": source_url,
                "images": [],
            }
        ]
    }

    try:
        with TestClient(app) as client:
            response = client.post("/api/products/import-from-extension", json=payload)

        assert response.status_code == 200
        body = response.json()
        product_id = body["product_ids"][0]
        assert body["workflow"]["stage"] == "imported"
        assert body["workflow"]["next_action"]["key"] == "ai_workbench"

        db = SessionLocal()
        try:
            product = db.query(Product).filter(Product.id == product_id).first()
            assert product.status == "draft"
            assert product.ai_status == "pending"
        finally:
            db.close()
    finally:
        if product_id:
            db = SessionLocal()
            try:
                product = db.query(Product).filter(Product.id == product_id).first()
                if product:
                    db.delete(product)
                    db.commit()
            finally:
                db.close()
