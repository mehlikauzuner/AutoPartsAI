import { useState } from "react";
import Icon from "./Icons.jsx";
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

function PartRow({ part, inQuote, onToggleQuote }) {
  const [open, setOpen] = useState(false);
  const extra = (part.oem?.length || 0) + (part.cross?.length || 0) > 0;
  return (
    <li className={inQuote ? "picked" : ""}>
      <button className={`pick ${inQuote ? "on" : ""}`} title={inQuote ? "Listeden çıkar" : "Teklif listesine ekle"} onClick={onToggleQuote}>
        <Icon name={inQuote ? "check" : "plus"} size={14} />
      </button>
      <span className="p-main">
        <span className="p-name">{translatePartName(part.name)}</span>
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

function SourceBlock({ source, category, quote, onToggleQuote }) {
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
      {source.groups?.filter((group) => !["diğer", "other"].includes(group.label.trim().toLocaleLowerCase("tr-TR"))).map((group) => (
        <details className="group" key={group.label} open>
          <summary>{group.label} ({group.parts.length}) <Icon name="chevron" size={16} /></summary>
          <ul className="parts">
            {group.parts.map((part, i) => {
              const key = `${source.source}|${part.part_number}`;
              return (
                <PartRow
                  key={`${part.part_number}-${i}`}
                  part={part}
                  inQuote={quote.some((q) => q.key === key)}
                  onToggleQuote={() =>
                    onToggleQuote({
                      key,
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

export default function CategoryPanel({ category, state, onRetry, onClose, quote, onToggleQuote }) {
  if (!category) return null;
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
      {(!state || state.loading) && (
        <p className="shimmer">Kaynaklar taranıyor: {category.sources.map((s) => s.name).join(", ")}…</p>
      )}
      {state?.error && (
        <p className="err">
          {state.error} <button className="text-btn" onClick={onRetry}>Tekrar dene</button>
        </p>
      )}
      {state?.data?.sources.map((source) => (
        <SourceBlock key={source.source} source={source} category={category} quote={quote} onToggleQuote={onToggleQuote} />
      ))}
        </div>
      </details>
    </section>
  );
}
