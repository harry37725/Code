from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_create_list_toggle_and_delete_item():
    created = client.post("/api/items", json={"title": "First item"})
    assert created.status_code == 201
    item_id = created.json()["id"]
    assert any(item["id"] == item_id for item in client.get("/api/items").json())
    assert client.patch(f"/api/items/{item_id}").json()["done"] is True
    assert client.delete(f"/api/items/{item_id}").status_code == 204
