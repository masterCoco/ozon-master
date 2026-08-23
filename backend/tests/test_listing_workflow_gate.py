def test_ready_product_is_listable_in_review(client):
    response = client.get("/api/products/1/workflow")

    assert response.status_code == 200
    assert response.json()["can_open_listing"] is True


def test_listing_error_returns_structured_blockers(client):
    response = client.post("/api/listing", json={"product_id": 2})
    body = response.json()

    assert body["success"] is False
    assert body["blockers"]
