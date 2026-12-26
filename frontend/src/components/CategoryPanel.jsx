import { lazy, Suspense, useEffect, useState } from "react";
import Icon from "./Icons.jsx";
const ShelfModal = lazy(() => import("./ShelfModal.jsx")); // 3D yalnızca açılınca yüklenir
import { matchStock, normCode, shortLocation, stockFor } from "../warehouseApi.js";
import { translatePartName } from "../translatePartName.js";

// Bir parça kategorisinin (ör. Fren sistemi) tüm kaynaklardan gelen sonuçları.
const STATUS = {
  ok: { text: "bulundu", cls: "ok" },
  ambiguous: { text: "kasa tipini seçin", cls: "warn" },
  empty: { text: "sonuç yok", cls: "muted" },
  planned: { text: "yakında", cls: "muted" },
  error: { text: "ulaşılamadı", cls: "bad" },
};

export function CopyButton({ value }) {
  const [done, setDone] = useState(false);
  return (
    <button
      className="copy"
      title="Parça numarasını kopyala"
      onClick={() => {
        navigator.clipboard?.writeText(value);
        setDone(true);
        setTimeout(() => setDone(false), 1200);
      }}
    >
      <Icon name={done ? "check" : "copy"} size={14} />
    </button>
  );
}

function PartRow({ part, inQuote, onToggleQuote, stock = [], onShowStock }) {
  const [open, setOpen] = useState(false);
  const extra = (part.oem?.length || 0) + (part.cross?.length || 0) > 0;
  return (
    <li className={inQuote ? "picked" : ""}>
      <button className={`pick ${inQuote ? "on" : ""}`} title={inQuote ? "Listeden çıkar" : "Teklif listesine ekle"} onClick={onToggleQuote}>
        <Icon name={inQuote ? "check" : "plus"} size={14} />
      </button>
      <span className="p-main">
        <span className="p-name">{translatePartName(part.name)}</span>
        {stock.length > 0 && (
          <button className="stock-badge" onClick={() => onShowStock(part, stock)} title="Depodaki yerini 3D göster">
            <Icon name="box" size={13} /> Rafta: {shortLocation(stock[0])}{stock.length > 1 ? ` +${stock.length - 1}` : ""} · {stock.reduce((n, it) => n + it.qty, 0)} ad.
          </button>
        )}
        {(part.info || part.cross_from) && (
          <small className="p-info">
            {part.cross_from && <em className="xref">{part.cross_from} karşılığı</em>}
            {part.info}
          </small>
        )}
        {extra && (
          <button className="text-btn tiny" onClick={() => setOpen(!open)}>
            {open ? "OEM / çapraz kodları gizle" : `OEM ${part.oem?.length || 0} · çapraz ${part.cross?.length || 0}`}
          </button>
        )}
        {open && (
          <small className="codes">
            {part.oem?.length > 0 && <span><b>OEM:</b> {part.oem.join(", ")}</span>}
            {part.cross?.length > 0 && <span><b>Çapraz:</b> {part.cross.join(", ")}</span>}
          </small>
        )}
      </span>
      {part.url ? (
        <a className="p-no mono" href={part.url} target="_blank" rel="noreferrer">{part.part_number}</a>
      ) : (
        <span className="p-no mono">{part.part_number}</span>
      )}
      <CopyButton value={part.part_number} />
    </li>
  );
}

function SourceBlock({ vin, source, category, quote, onToggleQuote, stockMatches, onlyStock, onShowStock }) {
  const status = STATUS[source.status] || STATUS.empty;
  return (
    <div className={`source ${source.status}`}>
      <div className="source-head">
        <strong>{source.name}</strong>
        <span className={`badge ${status.cls}`}>
          {source.status === "ok" && source.count ? `${source.count} parça` : status.text}
        </span>
        {source.cache_hit && <span className="badge muted">önbellek</span>}
        {source.subtitle && <span className="muted small">{source.subtitle}</span>}
        {source.url && (
          <a className="text-btn ext" href={source.url} target="_blank" rel="noreferrer">
            Kaynakta aç <Icon name="external" size={13} />
          </a>
        )}
      </div>
      {source.notice && <p className="muted small">{source.notice}</p>}
      {source.groups?.filter((group) => source.source === "bosch" || !["diğer", "other"].includes(group.label.trim().toLocaleLowerCase("tr-TR"))).map((group, groupIndex) => (
        <details className="group" key={groupIndex} open>
          <summary>{group.label} ({group.parts.length}) <Icon name="chevron" size={16} /></summary>
          <ul className="parts">
            {group.parts.map((part, i) => {
              const key = JSON.stringify([vin, category.key, source.source, group.label, groupIndex, part.part_number, i]);
              const oem = source.source === "teknorot" && part.oem?.[0]?.trim().replace(/\*+$/, "").trim();
              const stock = stockFor(part, stockMatches);
              if (onlyStock && !stock.length) return null;
              return (
                <PartRow
                  key={`${part.part_number}-${i}`}
                  part={part}
                  stock={stock}
                  onShowStock={onShowStock}
                  inQuote={quote.some((q) => q.key === key)}
                  onToggleQuote={() =>
                    onToggleQuote({
                      key,
                      vin,
                      query: oem || part.part_number,
                      query_type: source.source === "bosch" ? "Bosch no" : oem ? "OEM" : "Parça no",
                      category: category.title,
                      group: group.label,
                      source: source.name,
                      brand: part.brand || source.name,
                      name: translatePartName(part.name),
                      part_number: part.part_number,
                      cross_from: part.cross_from || "",
                      url: part.url || "",
                    })
                  }
                />
              );
            })}
          </ul>
        </details>
      ))}
    </div>
  );
}

/** Bir kategorideki tüm parça kodları (OEM, çapraz, parça no): depo eşleştirmesi için. */
function partCodes(data) {
  const codes = new Set();
  for (const source of data?.sources || []) {
    for (const group of source.groups || []) {
      for (const part of group.parts || []) {
        for (const c of [part.part_number, ...(part.oem || []), ...(part.cross || [])]) if (normCode(c)) codes.add(c);
      }
    }
  }
  return [...codes];
}

export default function CategoryPanel({ vin, category, state, onRetry, onClose, quote, onToggleQuote }) {
  const [stockMatches, setStockMatches] = useState(null);
  const [onlyStock, setOnlyStock] = useState(false);
  const [shelf, setShelf] = useState(null); // { title, stock }
  useEffect(() => {
    const codes = partCodes(state?.data);
    if (!codes.length) return;
    matchStock(codes).then(setStockMatches).catch(() => setStockMatches(null));
  }, [state?.data]);
  if (!category) return null;
  const inStock = new Set(Object.values(stockMatches || {}).flat().map((it) => it.id)).size;
  const showStock = (part, stock) => setShelf({ title: `${part.name || part.part_number} · ${part.part_number}`, stock });
  return (
    <section className="result-section">
      <button className="icon-btn remove-category" onClick={onClose} title={category.title + " seçimini kaldır"}>
        <Icon name="x" size={18} />
      </button>
      <details open>
        <summary>
          <Icon name={category.icon} size={21} />
          {category.title}
          <Icon name="chevron" size={18} />
        </summary>
        <div className="result-body">
      {inStock > 0 && (
        <div className="stock-filter">
          <span><Icon name="box" size={15} /> Bu kategoride depoda {inStock} ürün var.</span>
          <button className={`chip-toggle ${onlyStock ? "on" : ""}`} onClick={() => setOnlyStock(!onlyStock)}>
            {onlyStock ? "Tümünü göster" : "Sadece depodakileri göster"}
          </button>
        </div>
      )}
      {(!state || state.loading) && (
        <p className="shimmer">Kaynaklar taranıyor: {category.sources.map((s) => s.name).join(", ")}…</p>
      )}
      {state?.error && (
        <p className="err">
          {state.error} <button className="text-btn" onClick={onRetry}>Tekrar dene</button>
        </p>
      )}
      {state?.data?.sources.map((source) => (
        <SourceBlock vin={vin} key={source.source} source={source} category={category} quote={quote} onToggleQuote={onToggleQuote}
                     stockMatches={stockMatches} onlyStock={onlyStock} onShowStock={showStock} />
      ))}
      {shelf && <Suspense fallback={null}><ShelfModal title={shelf.title} stock={shelf.stock} onClose={() => setShelf(null)} /></Suspense>}
        </div>
      </details>
    </section>
  );
}
