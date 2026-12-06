from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_catalog_search_and_category_filter():
    assert len(client.get("/api/products").json()) >= 5
    assert all(item["category"] == "Home" for item in client.get("/api/products?category=Home").json())
    assert all("Headphones" in item["name"] for item in client.get("/api/products?search=headphones").json())


def test_checkout_calculates_order_total():
    response = client.post("/api/orders", json={"items": [{"product_id": "p-001", "quantity": 2}]})
    assert response.status_code == 201
    assert response.json()["total"] == 178.0
    assert response.json()["status"] == "confirmed"


def test_checkout_rejects_unknown_product():
    response = client.post("/api/orders", json={"items": [{"product_id": "missing", "quantity": 1}]})
    assert response.status_code == 404
