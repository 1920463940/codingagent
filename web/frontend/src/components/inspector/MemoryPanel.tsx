import { Plus, Search, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { client } from "../../api/client";
import type { MemoryRecord } from "../../api/types";

export function MemoryPanel() {
  const [items, setItems] = useState<MemoryRecord[]>([]);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");

  const refresh = async () => {
    const data = await client.listMemory();
    setItems(data.items);
  };

  useEffect(() => {
    refresh().catch((reason) => setError(reason.message));
  }, []);

  const add = async () => {
    const clean = text.trim();
    if (!clean) return;
    await client.addMemory(clean);
    setText("");
    await refresh();
  };

  const search = async (semantic = false) => {
    const data = query.trim() ? await client.searchMemory(query, semantic) : await client.listMemory();
    setItems(data.items);
  };

  const clearAll = async () => {
    if (!window.confirm("Clear all memories?")) return;
    await client.clearMemory();
    await refresh();
  };

  return (
    <div className="memory-panel">
      {error && <div className="notice error">{error}</div>}
      <div className="input-row">
        <input value={text} onChange={(event) => setText(event.target.value)} placeholder="Add memory" />
        <button className="icon-button" type="button" aria-label="Add memory" onClick={add}>
          <Plus size={15} />
        </button>
      </div>
      <div className="input-row three">
        <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search memory" />
        <button className="icon-button" type="button" aria-label="Keyword search" onClick={() => search(false)}>
          <Search size={15} />
        </button>
        <button className="ghost-button" type="button" onClick={() => search(true)}>
          Semantic
        </button>
      </div>
      <button className="ghost-button danger-text" type="button" onClick={clearAll}>
        Clear memories
      </button>
      <div className="record-list">
        {items.map((item) => (
          <article className="record-item" key={item.id}>
            <div>
              <strong>{item.id}</strong>
              <p>{item.text}</p>
              {typeof item.similarity === "number" && <small>similarity {item.similarity.toFixed(3)}</small>}
            </div>
            <button
              className="icon-button"
              type="button"
              aria-label={`Delete memory ${item.id}`}
              onClick={() => client.deleteMemory(item.id).then(refresh)}
            >
              <Trash2 size={15} />
            </button>
          </article>
        ))}
        {!items.length && <div className="empty-state">No memories.</div>}
      </div>
    </div>
  );
}
