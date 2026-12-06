import { useEffect, useState } from "react";
import { Check, Plus, Trash2 } from "lucide-react";

export default function App() {
  const [items, setItems] = useState([]);
  const [itemTitle, setItemTitle] = useState("");
  const [error, setError] = useState("");
  const itemsLeft = items.filter((item) => !item.done).length;
  async function refresh() {
    const response = await fetch("/api/items");
    if (!response.ok) throw new Error("Could not load your items");
    setItems(await response.json());
  }
  useEffect(() => { refresh().catch((err) => setError(err.message)); }, []);
  async function addItem(event) {
    event.preventDefault();
    if (!itemTitle.trim()) return;
    const response = await fetch("/api/items", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: itemTitle }) });
    if (!response.ok) { setError("Could not add that item"); return; }
    setItemTitle("");
    await refresh();
  }
  async function update(path, method) {
    const response = await fetch(path, { method });
    if (!response.ok) { setError("That change could not be saved"); return; }
    await refresh();
  }
  return <main><span className="eyebrow">YOUR NEW SPACE</span><h1>{{PROJECT_NAME}}</h1><p className="intro">A clear place for everything you want to get done.</p>
    <form onSubmit={addItem}><input value={itemTitle} onChange={(event) => setItemTitle(event.target.value)} placeholder="Add something to get started…" aria-label="New item" /><button aria-label="Add item"><Plus size={18} /></button></form>
    {error && <p className="error">{error}</p>}
    <div className="list-summary"><span>{itemsLeft} items left</span><span>{items.length - itemsLeft} completed</span></div>
    <section>{items.map((item) => <article key={item.id}><button className={item.done ? "check done" : "check"} onClick={() => update(`/api/items/${item.id}`, "PATCH")} aria-label="Toggle item" aria-pressed={item.done}><Check size={16} /></button><span className={item.done ? "completed" : ""}>{item.title}</span><button className="delete" onClick={() => update(`/api/items/${item.id}`, "DELETE")} aria-label="Delete item"><Trash2 size={15} /></button></article>)}{!items.length && <p className="empty">Your list is empty. Add your first item above.</p>}</section>
  </main>;
}
