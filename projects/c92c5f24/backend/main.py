from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from uuid import uuid4

app = FastAPI(title="Generated Application")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
items = []


class ItemInput(BaseModel):
    title: str = Field(min_length=1, max_length=160)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/items")
def list_items():
    return items


@app.post("/api/items", status_code=201)
def create_item(payload: ItemInput):
    item = {"id": str(uuid4())[:8], "title": payload.title, "done": False}
    items.append(item)
    return item


@app.patch("/api/items/{item_id}")
def toggle_item(item_id: str):
    item = next((entry for entry in items if entry["id"] == item_id), None)
    if item is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Item not found")
    item["done"] = not item["done"]
    return item


@app.delete("/api/items/{item_id}", status_code=204)
def delete_item(item_id: str):
    item = next((entry for entry in items if entry["id"] == item_id), None)
    if item is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Item not found")
    items.remove(item)
