import { useMemo, useState } from "react";
import { translatePartName } from "../translatePartName.js";

// Bosch kategorilerini kullanıcının ilgilendiği gruplara ayırır.
const GROUPS = [
  { key: "filtre", label: "Filtreler", test: /filtre/i },
  { key: "fren", label: "Fren", test: /fren/i },
  { key: "silecek", label: "Silecek", test: /silecek/i },
  { key: "aydinlatma", label: "Ampul / Aydınlatma", test: /aydınlatma|aydinlatma|ampul/i },
  { key: "ontakim", label: "Ön takım", test: /ön takım|on takim|direksiyon|süspansiyon|amortisör/i },
];
const ALL = "all";

function normalize(text) {
  return (text || "").toLocaleLowerCase("tr-TR");
}

function groupOf(category) {
  return GROUPS.find((g) => g.test.test(category))?.key || "diger";
}

export default function PartsResults({ result, selectedCandidate, bulbsSlot }) {
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState("focus");
  const [open, setOpen] = useState(() => new Set());
  const [copied, setCopied] = useState(null);

  const counts = useMemo(() => {
    const c = {};
    for (const cat of result.categories || []) {
      const g = groupOf(cat.category);
      c[g] = (c[g] || 0) + cat.parts.length;
    }
    return c;
  }, [result]);

  const categories = useMemo(() => {
    const q = normalize(query.trim());
    let all = result.categories || [];
    if (tab === "focus") all = all.filter((c) => groupOf(c.category) !== "diger");
    else if (tab !== ALL) all = all.filter((c) => groupOf(c.category) === tab);
    if (!q) return all;
    return all
      .map((cat) => {
        const catMatch = normalize(cat.category).includes(q);
        const parts = catMatch
          ? cat.parts
          : cat.parts.filter((p) => normalize(p.name).includes(q) || normalize(p.part_number).includes(q));
        return { ...cat, parts };
      })
      .filter((cat) => cat.parts.length);
  }, [result, query, tab]);

  const total = categories.reduce((n, c) => n + c.parts.length, 0);
  const focusCount = GROUPS.reduce((n, g) => n + (counts[g.key] || 0), 0);
  const allCount = Object.values(counts).reduce((a, b) => a + b, 0);

  function toggle(name) {
    setOpen((prev) => {
      const next = new Set(prev);
      next.has(name) ? next.delete(name) : next.add(name);
      return next;
    });
  }

  async function copy(text) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(text);
      setTimeout(() => setCopied(null), 1200);
    } catch {
      /* pano izni yoksa sessizce geç */
    }
  }

  const showBulbs = bulbsSlot && (tab === "focus" || tab === "aydinlatma");

  return (
    <div className="results">
      <div className="results-head">
        <div>
          <h2>3. Uyumlu parçalar</h2>
          <p className="muted">
            {total} parça · {categories.length} kategori
            {selectedCandidate ? ` · ${selectedCandidate}` : ""}
          </p>
        </div>
        <input
          className="search"
          placeholder="Parça, kategori veya numara ara…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>

      <div className="tabs">
        <button className={tab === "focus" ? "on" : ""} onClick={() => setTab("focus")}>
          Seçili gruplar <span>{focusCount}</span>
        </button>
        {GROUPS.map((g) => (
          <button key={g.key} className={tab === g.key ? "on" : ""} onClick={() => setTab(g.key)} disabled={!counts[g.key] && g.key !== "aydinlatma"}>
            {g.label} <span>{counts[g.key] || 0}</span>
          </button>
        ))}
        <button className={tab === ALL ? "on" : ""} onClick={() => setTab(ALL)}>
          Tümü <span>{allCount}</span>
        </button>
      </div>

      {showBulbs && bulbsSlot}

      {!categories.length && <div className="empty small">Eşleşen parça yok.</div>}

      <div className="categories">
        {categories.map((cat) => {
          const isOpen = open.has(cat.category) || query.trim().length > 0;
          return (
            <div key={cat.category} className={`category ${isOpen ? "open" : ""}`}>
              <button className="category-head" onClick={() => toggle(cat.category)}>
                <span>{cat.category}</span>
                <span className="count">{cat.parts.length}</span>
              </button>
              {isOpen && (
                <table>
                  <thead>
                    <tr>
                      <th>Parça</th>
                      <th>Bosch no</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cat.parts.map((p) => (
                      <tr key={`${p.part_number}-${p.name}`}>
                        <td>{translatePartName(p.name)}</td>
                        <td>
                          <button className="copy mono" onClick={() => copy(p.part_number)} title="Kopyala">
                            {copied === p.part_number ? "Kopyalandı" : p.part_number}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          );
        })}
      </div>

      {result.notice && <p className="notice">{result.notice}</p>}
      {result.catalog_url && (
        <a className="link" href={result.catalog_url} target="_blank" rel="noreferrer">
          Bosch kataloğunda aç ↗
        </a>
      )}
    </div>
  );
}
