from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="Marketday Store API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

PRODUCTS = [
    {"id": "p-001", "name": "Studio Headphones", "category": "Tech", "price": 89.00, "description": "Immersive sound, all-day comfort.", "icon": "🎧", "color": "lavender"},
    {"id": "p-002", "name": "Everyday Tote", "category": "Accessories", "price": 38.00, "description": "A sturdy carry-all for everywhere.", "icon": "👜", "color": "peach"},
    {"id": "p-003", "name": "Ceramic Pour-over", "category": "Home", "price": 46.00, "description": "A slower, better morning ritual.", "icon": "☕", "color": "mint"},
    {"id": "p-004", "name": "Cloud Knit Sweater", "category": "Style", "price": 74.00, "description": "Soft layers for cooler days.", "icon": "🧶", "color": "rose"},
    {"id": "p-005", "name": "Desk Light Mini", "category": "Home", "price": 59.00, "description": "Warm light for focused evenings.", "icon": "💡", "color": "butter"},
    {"id": "p-006", "name": "Travel Bottle", "category": "Accessories", "price": 28.00, "description": "Keep your favorite drink close.", "icon": "🧴", "color": "sky"},
]
PRODUCT_BY_ID = {product["id"]: product for product in PRODUCTS}


class OrderItem(BaseModel):
    product_id: str
    quantity: int = Field(ge=1, le=99)


class OrderRequest(BaseModel):
    items: list[OrderItem] = Field(min_length=1)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/products")
def list_products(category: str | None = None, search: str | None = None):
    results = PRODUCTS
    if category and category.lower() != "all":
        results = [product for product in results if product["category"].lower() == category.lower()]
    if search:
        term = search.casefold()
        results = [product for product in results if term in product["name"].casefold() or term in product["description"].casefold()]
    return results


@app.post("/api/orders", status_code=201)
def create_order(order: OrderRequest):
    lines = []
    for item in order.items:
        product = PRODUCT_BY_ID.get(item.product_id)
        if product is None:
            raise HTTPException(status_code=404, detail=f"Unknown product: {item.product_id}")
        lines.append({
            "product_id": product["id"],
            "name": product["name"],
            "quantity": item.quantity,
            "unit_price": product["price"],
            "subtotal": round(product["price"] * item.quantity, 2),
        })
    total = round(sum(line["subtotal"] for line in lines), 2)
    return {"order_id": str(uuid4())[:8], "items": lines, "total": total, "status": "confirmed"}
