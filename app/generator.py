import json
import re
from pathlib import PurePosixPath
from typing import Any


SHOPPING_FILES = {
    "backend/main.py": '''from uuid import uuid4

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
''',
    "backend/test_main.py": '''from fastapi.testclient import TestClient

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
''',
    "backend/requirements.txt": "fastapi\nuvicorn\npydantic\npytest\nhttpx\n",
    "frontend/package.json": json.dumps({
        "name": "marketday-store",
        "private": True,
        "version": "1.0.0",
        "type": "module",
        "scripts": {"dev": "vite", "build": "vite build", "preview": "vite preview"},
        "dependencies": {"@vitejs/plugin-react": "latest", "vite": "latest", "react": "latest", "react-dom": "latest", "lucide-react": "latest"},
        "devDependencies": {},
    }, indent=2) + "\n",
    "frontend/index.html": '''<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta name="theme-color" content="#f7f5ef" />
    <title>Marketday — Good things, thoughtfully found</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.jsx"></script>
  </body>
</html>
''',
    "frontend/vite.config.js": '''import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
''',
    "frontend/src/main.jsx": '''import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode><App /></React.StrictMode>
);
''',
    "frontend/src/App.jsx": '''import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowRight, Check, ChevronDown, Minus, Plus, Search, ShoppingBag, X } from "lucide-react";

const money = (amount) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(amount);

export default function App() {
  const [products, setProducts] = useState([]);
  const [category, setCategory] = useState("All");
  const [search, setSearch] = useState("");
  const [cart, setCart] = useState(() => {
    try { return JSON.parse(localStorage.getItem("marketday-cart") || "{}"); }
    catch { return {}; }
  });
  const [cartOpen, setCartOpen] = useState(false);
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/api/products")
      .then((response) => {
        if (!response.ok) throw new Error("Could not load the product catalog.");
        return response.json();
      })
      .then(setProducts)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { localStorage.setItem("marketday-cart", JSON.stringify(cart)); }, [cart]);

  const cartItems = useMemo(() => Object.entries(cart)
    .map(([id, quantity]) => ({ product: products.find((item) => item.id === id), quantity }))
    .filter((item) => item.product), [cart, products]);
  const cartCount = Object.values(cart).reduce((sum, quantity) => sum + quantity, 0);
  const total = cartItems.reduce((sum, item) => sum + item.product.price * item.quantity, 0);
  const categories = ["All", ...new Set(products.map((item) => item.category))];
  const visibleProducts = products
    .filter((product) => category === "All" || product.category === category)
    .filter((product) => !search.trim() || `${product.name} ${product.description}`.toLowerCase().includes(search.trim().toLowerCase()));

  function changeQuantity(id, amount) {
    setCart((current) => {
      const next = { ...current, [id]: (current[id] || 0) + amount };
      if (next[id] <= 0) delete next[id];
      return next;
    });
  }

  async function checkout() {
    if (!cartItems.length) return;
    setNotice("");
    try {
      const response = await fetch("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items: cartItems.map(({ product, quantity }) => ({ product_id: product.id, quantity })) }),
      });
      const order = await response.json();
      if (!response.ok) throw new Error(order.detail || "Checkout failed.");
      setCart({});
      setNotice(`Order ${order.order_id} confirmed — thank you!`);
    } catch (err) {
      setNotice(err.message);
    }
  }

  return (
    <div className="store">
      <div className="announcement">A little more thoughtful. A lot more delightful. <span>Free shipping over $75</span></div>
      <header className="topbar">
        <a className="wordmark" href="#" aria-label="Marketday home">marketday<span>.</span></a>
        <nav className="main-nav"><a href="#shop">Shop all</a><a href="#shop">New arrivals</a><a href="#story">Our story</a></nav>
        <div className="header-actions">
          <label className="searchbox"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Find something lovely" /></label>
          <button className="bag-button" onClick={() => setCartOpen(true)} aria-label={`Open bag, ${cartCount} items`}><ShoppingBag size={19} /><span>Bag</span><b>{cartCount}</b></button>
        </div>
      </header>

      <main>
        <section className="hero" id="story">
          <div className="hero-copy"><span className="kicker">THE EVERYDAY EDIT · NO. 04</span><h1>Good things,<br /><em>thoughtfully</em> found.</h1><p>Useful little joys for the way you live, work, and unwind.</p><a className="hero-link" href="#shop">Explore the collection <ArrowDown size={15} /></a></div>
          <div className="hero-art"><div className="sun"></div><div className="hero-caption">Objects for a<br />life well lived.</div><span className="hero-emoji">✳</span></div>
          <div className="hero-index">01 <span>/</span> 03</div>
        </section>

        <section className="shop-section" id="shop">
          <div className="section-heading"><div><span className="kicker">CURATED FOR YOU</span><h2>Find your new favorite.</h2></div><span className="result-count">{visibleProducts.length} lovely things</span></div>
          <div className="filters">
            <div className="category-list">{categories.map((item) => <button key={item} className={category === item ? "category active" : "category"} onClick={() => setCategory(item)}>{item}</button>)}</div>
            <button className="sort-button" onClick={() => setProducts((current) => [...current].sort((a, b) => a.price - b.price))}>Price: low to high <ChevronDown size={14} /></button>
          </div>
          {error && <div className="message error">{error}</div>}
          {loading ? <div className="loading">Finding good things for you…</div> : (
            <div className="product-grid">
              {visibleProducts.map((product) => <article className="product-card" key={product.id}>
                <div className={`product-art ${product.color}`}><span className="product-tag">A GOOD FIND</span><span className="product-emoji">{product.icon}</span><button aria-label={`Add ${product.name} to bag`} className="quick-add" onClick={() => { changeQuantity(product.id, 1); setNotice(`${product.name} added to your bag`); }}><Plus size={19} /></button></div>
                <div className="product-meta"><span>{product.category}</span><span>{money(product.price)}</span></div>
                <h3>{product.name}</h3><p>{product.description}</p>
              </article>)}
              {!visibleProducts.length && <div className="empty-products">Nothing found just yet. Try another search.</div>}
            </div>
          )}
        </section>

        <section className="promise"><span className="kicker">A FEW LITTLE PROMISES</span><div><p>Made to be kept.</p><p>Picked with purpose.</p><p>Always a good idea.</p></div><a href="#shop">A little about us <ArrowRight size={15} /></a></section>
      </main>
      <footer><a className="wordmark" href="#">marketday<span>.</span></a><span>Good things for everyday life.</span><span>© 2025 Marketday</span></footer>

      {notice && <div className="toast"><Check size={16} />{notice}<button onClick={() => setNotice("")} aria-label="Dismiss message"><X size={15} /></button></div>}
      {cartOpen && <div className="backdrop" onClick={() => setCartOpen(false)}><aside className="cart-drawer" onClick={(event) => event.stopPropagation()}>
        <div className="drawer-heading"><div><span className="kicker">YOUR LITTLE FINDS</span><h2>Your bag <span>({cartCount})</span></h2></div><button className="close-button" onClick={() => setCartOpen(false)} aria-label="Close bag"><X /></button></div>
        <div className="cart-lines">{cartItems.map(({ product, quantity }) => <div className="cart-line" key={product.id}><div className={`cart-thumb ${product.color}`}>{product.icon}</div><div className="cart-line-info"><strong>{product.name}</strong><span>{money(product.price)}</span><div className="quantity"><button onClick={() => changeQuantity(product.id, -1)} aria-label="Decrease quantity"><Minus size={13} /></button><span>{quantity}</span><button onClick={() => changeQuantity(product.id, 1)} aria-label="Increase quantity"><Plus size={13} /></button></div></div><button className="remove" onClick={() => setCart((current) => { const next = { ...current }; delete next[product.id]; return next; })} aria-label={`Remove ${product.name}`}><X size={15} /></button></div>)}
          {!cartItems.length && <div className="cart-empty"><ShoppingBag size={25} /><p>Your bag is taking a little break.</p><button onClick={() => setCartOpen(false)}>Explore the shop</button></div>}
        </div>
        {cartItems.length > 0 && <div className="checkout"><div className="subtotal"><span>Subtotal</span><strong>{money(total)}</strong></div><small>Shipping and taxes calculated at checkout.</small><button className="checkout-button" onClick={checkout}>Place your order <ArrowRight size={16} /></button></div>}
      </aside></div>}
    </div>
  );
}
''',
    "frontend/src/styles.css": ''':root{font-family:Inter,ui-sans-serif,system-ui,-apple-system,sans-serif;color:#27342c;background:#f8f7f2;font-synthesis:none;font-optical-sizing:auto}*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;min-width:320px}.announcement{height:32px;display:flex;align-items:center;justify-content:center;gap:8px;background:#283d34;color:#f8f7f2;font-size:10px;letter-spacing:.04em}.announcement span{color:#c4d2a9}.topbar{height:78px;display:grid;grid-template-columns:1fr 1fr 1fr;align-items:center;padding:0 6.5%;border-bottom:1px solid #e8e6dc}.wordmark{font-family:Georgia,serif;font-size:27px;font-weight:700;letter-spacing:-1.7px;color:#293d32;text-decoration:none}.wordmark span{color:#d4805d}.main-nav{display:flex;justify-content:center;gap:30px}.main-nav a,.hero-link{font-size:11px;color:#516057;text-decoration:none}.main-nav a:hover,.hero-link:hover{color:#c47758}.header-actions{display:flex;align-items:center;justify-content:flex-end;gap:22px}.searchbox{display:flex;align-items:center;gap:7px;color:#657269}.searchbox input{width:140px;border:0;outline:0;background:transparent;font:inherit;font-size:10px}.searchbox input::placeholder{color:#849087}.bag-button{display:flex;align-items:center;gap:6px;border:0;background:transparent;color:#33463b;font-size:11px;cursor:pointer}.bag-button b{width:18px;height:18px;display:grid;place-items:center;border-radius:50%;background:#e8cdbb;color:#573f33;font-size:9px}.hero{max-width:1280px;min-height:385px;margin:0 auto;padding:52px 7% 42px;display:grid;grid-template-columns:1fr 1fr;position:relative}.hero-copy{align-self:center;z-index:1}.kicker{color:#8e7765;font-size:9px;letter-spacing:.18em}.hero h1{margin:18px 0 12px;font-family:Georgia,serif;font-size:clamp(43px,6.1vw,76px);line-height:.98;font-weight:400;letter-spacing:-3px;color:#31443a}.hero h1 em{color:#c77d5d;font-weight:400}.hero-copy p{color:#727d73;font-size:12px}.hero-link{display:inline-flex;align-items:center;gap:9px;margin-top:18px;color:#364b3e;font-weight:600}.hero-art{position:relative;margin:0 0 8px 8%;min-height:285px;overflow:hidden;background:#e9dfcf}.hero-art:before{content:"";position:absolute;width:60%;height:65%;left:18%;bottom:-18%;border-radius:48% 48% 0 0;background:#c68969;transform:rotate(-8deg)}.sun{position:absolute;width:142px;height:142px;right:17%;top:12%;border-radius:50%;background:#f3c987}.hero-caption{position:absolute;left:8%;top:9%;font-family:Georgia,serif;font-size:18px;line-height:1.15;color:#5a6252}.hero-emoji{position:absolute;left:49%;bottom:16%;font-size:70px;color:#f3e5c4}.hero-index{position:absolute;right:7%;bottom:22px;color:#33483c;font-family:Georgia,serif;font-size:14px}.hero-index span{color:#b3b0a3}.shop-section{padding:42px 7% 76px;background:#fff}.section-heading{display:flex;align-items:end;justify-content:space-between;max-width:1120px;margin:auto}.section-heading h2{margin:7px 0 0;font:400 32px Georgia,serif;color:#304338;letter-spacing:-.7px}.result-count{color:#80867d;font-size:10px}.filters{max-width:1120px;margin:26px auto 19px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #eae9e2;padding-bottom:11px}.category-list{display:flex;gap:7px;flex-wrap:wrap}.category,.sort-button{border:0;background:transparent;color:#748076;font:inherit;font-size:10px;cursor:pointer}.category{padding:7px 12px;border-radius:20px}.category.active{background:#e9eee5;color:#354d3d}.sort-button{display:flex;align-items:center;gap:8px}.product-grid{max-width:1120px;margin:0 auto;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:29px 19px}.product-art{height:220px;position:relative;display:grid;place-items:center;overflow:hidden}.product-art:after{content:"";position:absolute;width:170px;height:170px;border:1px solid rgba(255,255,255,.55);border-radius:50%}.lavender{background:#e9e3ed}.peach{background:#f1e0d4}.mint{background:#dce7dc}.rose{background:#eadcdb}.butter{background:#eee8cf}.sky{background:#dce7e9}.product-tag{position:absolute;top:14px;left:14px;z-index:1;color:#566556;font-size:8px;letter-spacing:.12em}.product-emoji{z-index:1;font-size:77px;filter:drop-shadow(0 13px 10px rgba(77,65,47,.13));transition:transform .25s}.product-card:hover .product-emoji{transform:translateY(-5px) rotate(-4deg)}.quick-add{position:absolute;z-index:2;right:12px;bottom:12px;width:34px;height:34px;display:grid;place-items:center;border:0;border-radius:50%;background:#fff;color:#354b3c;cursor:pointer;box-shadow:0 2px 9px #44341d18}.quick-add:hover{background:#30483a;color:white}.product-meta{display:flex;justify-content:space-between;margin-top:13px;color:#798279;font-size:9px}.product-card h3{margin:7px 0 4px;color:#34443a;font:500 15px Georgia,serif}.product-card p{margin:0;color:#7f877e;font-size:10px}.empty-products,.loading{grid-column:1/-1;padding:40px;text-align:center;color:#718075;font-size:12px}.message{max-width:1120px;margin:10px auto;color:#a04e42;font-size:12px}.promise{padding:48px 8%;text-align:center;background:#edf0e8}.promise>div{display:flex;justify-content:center;gap:clamp(20px,7vw,100px);margin:18px 0 20px}.promise p{font:20px Georgia,serif;color:#405246}.promise>a{display:inline-flex;align-items:center;gap:6px;color:#6b786d;font-size:10px;text-decoration:none}footer{min-height:82px;display:flex;align-items:center;justify-content:space-between;padding:18px 7%;color:#81877e;font-size:10px}footer .wordmark{font-size:22px}.toast{position:fixed;z-index:10;right:22px;bottom:22px;display:flex;align-items:center;gap:9px;padding:12px 15px;background:#2c4638;color:white;border-radius:5px;font-size:11px;box-shadow:0 8px 26px #1e2b2233}.toast button,.close-button,.remove{display:grid;place-items:center;border:0;background:transparent;color:inherit;cursor:pointer}.toast button{margin-left:7px;color:#d4dfd6}.backdrop{position:fixed;z-index:20;inset:0;display:flex;justify-content:flex-end;background:#1a241d77}.cart-drawer{width:min(420px,100%);height:100%;display:flex;flex-direction:column;background:#fbfaf6;padding:25px}.drawer-heading{display:flex;align-items:center;justify-content:space-between;padding-bottom:18px;border-bottom:1px solid #e6e5dc}.drawer-heading h2{margin:7px 0 0;font:28px Georgia,serif;color:#314439}.drawer-heading h2 span{font:12px sans-serif;color:#859087}.close-button{color:#415246}.cart-lines{flex:1;overflow:auto}.cart-line{display:grid;grid-template-columns:68px 1fr 20px;gap:13px;padding:17px 0;border-bottom:1px solid #e9e7df}.cart-thumb{width:68px;height:68px;display:grid;place-items:center;font-size:30px}.cart-line-info{display:flex;flex-direction:column;align-items:flex-start;gap:5px;color:#37483c;font-size:11px}.cart-line-info>span{color:#7b847b;font-size:10px}.quantity{display:flex;align-items:center;gap:12px;margin-top:4px}.quantity button{display:grid;place-items:center;width:22px;height:22px;border:1px solid #dfe1d8;border-radius:50%;background:white;color:#435649;cursor:pointer}.quantity span{min-width:10px;text-align:center}.remove{align-self:start;color:#889187}.checkout{padding-top:18px;border-top:1px solid #e6e5dc}.subtotal{display:flex;justify-content:space-between;color:#435247;font-size:12px}.checkout>small{display:block;margin:8px 0 16px;color:#879087;font-size:9px}.checkout-button{width:100%;height:44px;display:flex;align-items:center;justify-content:center;gap:9px;border:0;background:#344d3d;color:#fff;font-size:11px;cursor:pointer}.cart-empty{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;color:#79847a}.cart-empty p{font:18px Georgia,serif}.cart-empty button{border:0;border-bottom:1px solid #788779;background:none;color:#405746;font-size:10px;cursor:pointer}@media(max-width:760px){.topbar{height:67px;grid-template-columns:1fr auto;padding:0 5%}.main-nav{display:none}.header-actions{gap:10px}.searchbox input{width:95px}.hero{min-height:300px;padding:36px 6%;grid-template-columns:1fr 1fr;gap:5px}.hero-art{min-height:210px;margin-left:0}.hero h1{font-size:clamp(36px,8vw,56px);letter-spacing:-2px}.sun{width:90px;height:90px}.hero-emoji{font-size:48px}.hero-caption{font-size:14px}.shop-section{padding:36px 5% 52px}.section-heading h2{font-size:26px}.product-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:22px 12px}.product-art{height:clamp(145px,35vw,220px)}.product-emoji{font-size:60px}.promise>div{flex-direction:column;gap:5px}.promise p{margin:5px}.sort-button{display:none}footer{padding:18px 5%;flex-wrap:wrap;gap:12px}}@media(max-width:430px){.announcement{font-size:8px}.hero{grid-template-columns:1fr;min-height:auto}.hero-copy{padding:15px 0 23px}.hero-art{min-height:190px;margin:0 0 24px}.hero-index{bottom:15px}.section-heading{align-items:start;gap:10px;flex-direction:column}.product-grid{gap:19px 10px}.product-art{height:155px}.product-card h3{font-size:13px}.product-card p{font-size:9px}.searchbox input{width:75px}footer span:nth-child(2){display:none}}
''',
}


def infer_project_name(prompt: str) -> str:
    words = set(re.findall(r"[a-z]+", prompt.lower()))
    if words & {"shop", "shopping", "store", "ecommerce", "marketplace", "cart"}:
        return "Shopping App"
    if words & {"chatbot", "chat"}:
        return "Chatbot"
    if "gallery" in words and "photo" in words:
        return "Photo Gallery"
    if "task" in words and words & {"manager", "management"}:
        return "Task Manager"
    return "Generated Application"


def _generic_files(project_name: str, prompt: str) -> dict[str, str]:
    title = project_name or "My Application"
    prompt_json = json.dumps(prompt)
    title_json = json.dumps(title)
    return {
        "backend/main.py": f'''from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from uuid import uuid4

app = FastAPI(title={title_json})
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
items = []


class ItemInput(BaseModel):
    title: str = Field(min_length=1, max_length=160)


@app.get("/api/health")
def health():
    return {{"status": "ok"}}


@app.get("/api/items")
def list_items():
    return items


@app.post("/api/items", status_code=201)
def create_item(payload: ItemInput):
    item = {{"id": str(uuid4())[:8], "title": payload.title, "done": False}}
    items.append(item)
    return item


@app.patch("/api/items/{{item_id}}")
def toggle_item(item_id: str):
    item = next((entry for entry in items if entry["id"] == item_id), None)
    if item is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Item not found")
    item["done"] = not item["done"]
    return item


@app.delete("/api/items/{{item_id}}", status_code=204)
def delete_item(item_id: str):
    item = next((entry for entry in items if entry["id"] == item_id), None)
    if item is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Item not found")
    items.remove(item)
''',
        "backend/test_main.py": '''from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_create_list_toggle_and_delete_item():
    created = client.post("/api/items", json={"title": "First item"})
    assert created.status_code == 201
    item_id = created.json()["id"]
    assert any(item["id"] == item_id for item in client.get("/api/items").json())
    assert client.patch(f"/api/items/{item_id}").json()["done"] is True
    assert client.delete(f"/api/items/{item_id}").status_code == 204
''',
        "backend/requirements.txt": "fastapi\nuvicorn\npydantic\npytest\nhttpx\n",
        "frontend/package.json": json.dumps({
            "name": "generated-application",
            "private": True,
            "version": "1.0.0",
            "type": "module",
            "scripts": {"dev": "vite", "build": "vite build"},
            "dependencies": {"@vitejs/plugin-react": "latest", "vite": "latest", "react": "latest", "react-dom": "latest", "lucide-react": "latest"},
            "devDependencies": {},
        }, indent=2) + "\n",
        "frontend/index.html": '''<!doctype html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>My Application</title></head><body><div id="root"></div><script type="module" src="/src/main.jsx"></script></body></html>''',
        "frontend/vite.config.js": '''import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({ plugins: [react()], server: { proxy: { "/api": "http://127.0.0.1:8000" } } });
''',
        "frontend/src/main.jsx": '''import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";
createRoot(document.getElementById("root")).render(<App />);
''',
        "frontend/src/App.jsx": f'''import {{ useEffect, useState }} from "react";
import {{ Check, Plus, Trash2 }} from "lucide-react";

export default function App() {{
  const [items, setItems] = useState([]);
  const [itemTitle, setItemTitle] = useState("");
  const [error, setError] = useState("");
  async function refresh() {{
    const response = await fetch("/api/items");
    if (!response.ok) throw new Error("Could not load your items");
    setItems(await response.json());
  }}
  useEffect(() => {{ refresh().catch((err) => setError(err.message)); }}, []);
  async function addItem(event) {{
    event.preventDefault();
    if (!itemTitle.trim()) return;
    const response = await fetch("/api/items", {{ method: "POST", headers: {{ "Content-Type": "application/json" }}, body: JSON.stringify({{ title: itemTitle }}) }});
    if (!response.ok) {{ setError("Could not add that item"); return; }}
    setItemTitle("");
    await refresh();
  }}
  async function update(path, method) {{
    const response = await fetch(path, {{ method }});
    if (!response.ok) {{ setError("That change could not be saved"); return; }}
    await refresh();
  }}
  return <main><span className="eyebrow">YOUR NEW SPACE</span><h1>{title}</h1><p className="intro">{prompt_json}</p>
    <form onSubmit={{addItem}}><input value={{itemTitle}} onChange={{(event) => setItemTitle(event.target.value)}} placeholder="Add something to get started…" aria-label="New item" /><button aria-label="Add item"><Plus size={{18}} /></button></form>
    {{error && <p className="error">{{error}}</p>}}
    <section>{{items.map((item) => <article key={{item.id}}><button className={{item.done ? "check done" : "check"}} onClick={{() => update(`/api/items/${{item.id}}`, "PATCH")}} aria-label="Toggle item"><Check size={{16}} /></button><span className={{item.done ? "completed" : ""}}>{{item.title}}</span><button className="delete" onClick={{() => update(`/api/items/${{item.id}}`, "DELETE")}} aria-label="Delete item"><Trash2 size={{15}} /></button></article>)}}{{!items.length && <p className="empty">Your list is empty. Add your first item above.</p>}}</section>
  </main>;
}}
''',
        "frontend/src/styles.css": ''':root{font-family:Inter,system-ui,sans-serif;color:#26382d;background:#f3f5ef}*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px}main{width:min(620px,100%);padding:48px;background:white;border:1px solid #e0e8df;border-radius:16px;box-shadow:0 20px 70px #243d2b12}.eyebrow{font-size:10px;letter-spacing:.18em;color:#7a927c}h1{font:42px Georgia,serif;margin:12px 0;color:#304b36}.intro{font-size:13px;line-height:1.6;color:#78837a}form{display:flex;gap:8px;margin:27px 0}input{flex:1;min-width:0;padding:13px 15px;border:1px solid #dce5db;border-radius:8px;font:inherit;font-size:13px}form button{width:46px;border:0;border-radius:8px;background:#466c4e;color:white;cursor:pointer}article{display:flex;align-items:center;gap:12px;padding:13px 2px;border-bottom:1px solid #edf0ea;font-size:13px}.check,.delete{display:grid;place-items:center;border:1px solid #d7e1d7;border-radius:50%;background:white;color:#64776a;cursor:pointer}.check{width:25px;height:25px}.check.done{background:#60816a;color:white}.completed{text-decoration:line-through;color:#9da69e}.delete{margin-left:auto;border:0;color:#9b756e}.empty,.error{font-size:12px;color:#879188}.error{color:#af5148}@media(max-width:520px){main{padding:30px 22px}h1{font-size:34px}}
''',
    }


def _read_model_files(content: Any) -> dict[str, str]:
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    if not isinstance(content, str):
        content = str(content)
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The model response did not contain a JSON object")
    data = json.loads(content[start:end + 1])
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        raise ValueError("The model response must include a files object")
    if not all(isinstance(path, str) and isinstance(text, str) for path, text in files.items()):
        raise ValueError("Generated file paths and contents must be strings")
    return files


def validate_generated_files(files: dict[str, str]) -> dict[str, str]:
    if len(files) > 40:
        raise ValueError("The generated project exceeds the 40-file limit")
    validated = {}
    for file_path, content in files.items():
        path = PurePosixPath(file_path)
        if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
            raise ValueError(f"Unsafe generated file path: {file_path}")
        if path.parts[0].startswith(".") or path.suffix.lower() in {".pem", ".key"}:
            raise ValueError(f"Disallowed generated file path: {file_path}")
        if len(content.encode("utf-8")) > 100_000:
            raise ValueError(f"Generated file is too large: {file_path}")
        validated[path.as_posix()] = content
    required = {"README.md", "backend/main.py", "backend/test_main.py", "frontend/package.json", "frontend/src/App.jsx", "frontend/src/main.jsx"}
    missing = required - validated.keys()
    if missing:
        raise ValueError(f"Generated project is missing required files: {', '.join(sorted(missing))}")
    return validated


def _readme(project_name: str, prompt: str) -> str:
    return f"""# {project_name}

Generated application

## What this builds

{prompt}

## Run locally

Backend, from the project root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn main:app --app-dir backend --reload --port 8000
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite. The frontend proxies `/api` requests to the FastAPI server.

## Tests

```bash
python -m pip install pytest httpx fastapi
cd backend && python -m pytest -q
```
"""


def generate_project_files(prompt: str, project_name: str, model=None) -> tuple[dict[str, str], str, str | None]:
    if not project_name or project_name == "Generated Application":
        project_name = infer_project_name(prompt)
    warning = None
    if model is not None:
        try:
            response = model.invoke(
                "You are a senior full-stack engineer. Build a complete, runnable React + Vite frontend "
                "and FastAPI backend for the user's app. Implement real app-specific behavior, not a "
                "placeholder or README-only scaffold. Include API, responsive polished UI, README, "
                "backend/requirements.txt, backend/test_main.py with meaningful behavior tests, "
                "frontend/package.json, frontend/index.html, frontend/vite.config.js, "
                "frontend/src/main.jsx, frontend/src/App.jsx, frontend/src/styles.css. "
                "Return only a JSON object shaped as {\"files\":{\"relative/path\":\"full file contents\"}}. "
                "Use only relative paths inside backend/ and frontend/ plus README.md. Do not include "
                "secrets, environment files, shell scripts, or deployment steps that execute arbitrary code. "
                "Keep each file under 100 KB and the project to at most 40 files. "
                f"Project name: {project_name}\\nUser request: {prompt}"
            )
            generated = validate_generated_files(_read_model_files(response.content))
            return generated, "llm", None
        except Exception as exc:
            warning = f"LLM code generation failed; used a local functional starter instead ({type(exc).__name__}: {exc})"

    keywords = set(re.findall(r"[a-z]+", prompt.lower()))
    if keywords & {"shop", "shopping", "store", "ecommerce", "e-commerce", "marketplace", "cart"}:
        files = dict(SHOPPING_FILES)
        mode = "shopping_template"
    else:
        files = _generic_files(project_name, prompt)
        mode = "generic_template"
    files["README.md"] = _readme(project_name, prompt)
    return validate_generated_files(files), mode, warning
