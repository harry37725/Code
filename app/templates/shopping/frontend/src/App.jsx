import { useEffect, useMemo, useState } from "react";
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
        <a className="wordmark" href="#" aria-label="{{PROJECT_NAME}} home">{{PROJECT_NAME}}<span>.</span></a>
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
      <footer><a className="wordmark" href="#">{{PROJECT_NAME}}<span>.</span></a><span>Good things for everyday life.</span><span>© 2025</span></footer>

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
