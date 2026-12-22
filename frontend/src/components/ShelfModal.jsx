import { useEffect, useState } from "react";
import Icon from "./Icons.jsx";
import Shelf3D from "./Shelf3D.jsx";
import { getLayout, listStock } from "../warehouseApi.js";

// Araç ekranında "Depoda" rozetine tıklanınca: ürünün rafını 3D olarak gösterir.
export default function ShelfModal({ title, stock, onClose }) {
  const [layout, setLayout] = useState(null);
  const [items, setItems] = useState([]);
  const [active, setActive] = useState(stock[0]);

  useEffect(() => {
    Promise.all([getLayout(), listStock()]).then(([l, list]) => { setLayout(l); setItems(list); }).catch(() => {});
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal shelf-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <h3>{title}</h3>
            <small className="muted">Depoda {stock.reduce((s, it) => s + it.qty, 0)} adet</small>
          </div>
          <button className="icon-btn" onClick={onClose}><Icon name="x" size={18} /></button>
        </div>
        <div className="shelf-locs">
          {stock.map((it) => (
            <button key={it.id} className={`loc-btn ${active?.id === it.id ? "on" : ""}`} onClick={() => setActive(it)}>
              <strong>{it.location}</strong>
              <span>{[it.brand, it.name].filter(Boolean).join(" ")} · {it.qty} adet</span>
            </button>
          ))}
        </div>
        {layout && (
          <Shelf3D
            layout={layout}
            items={items}
            highlight={active && { rack_id: active.rack_id, level: active.level, slot: active.slot, label: `${active.name || active.oem || "Ürün"} · ${active.rack_name} · K${active.level} · G${active.slot}` }}
            height={460}
          />
        )}
      </div>
    </div>
  );
}
