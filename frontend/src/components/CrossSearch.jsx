import { useState } from "react";
import { crossReference } from "../api.js";
import Icon from "./Icons.jsx";
import { CopyButton } from "./CategoryPanel.jsx";
import { translatePartName } from "../translatePartName.js";

// Parça numarasıyla çapraz referans: Bosch / OEM / rakip numarasından TRW, Brembo, Teknorot karşılıkları.
export default function CrossSearch() {
  const [code, setCode] = useState("");
  const [state, setState] = useState(null);

  async function run(e) {
    e?.preventDefault();
    if (code.trim().length < 3) return;
    setState({ loading: true });
    try {
      setState({ data: await crossReference(code.trim()) });
    } catch (err) {
      setState({ error: err.message });
    }
  }

  return (
    <section className="cross">
      <label className="field-title" htmlFor="part-code">Parça numarası</label>
      <form className="vin-box" onSubmit={run}>
        <Icon name="swap" size={20} />
        <input
          id="part-code"
          value={code}
          onChange={(e) => setCode(e.target.value.toUpperCase())}
          placeholder="Örn. 0 986 424 042"
          spellCheck={false}
          className="mono"
        />
        <button className="primary" disabled={code.trim().length < 3 || state?.loading}><Icon name="search" size={17} /> Muadil bul</button>
      </form>
      {state?.loading && <p className="shimmer">TRW, Brembo ve Teknorot katalogları taranıyor…</p>}
      {state?.error && <p className="err">{state.error}</p>}
      {state?.data && (
        <div className="panel">
          <p className="muted small">
            <span className="mono">{state.data.normalized}</span> için {state.data.total} muadil bulundu.
          </p>
          {state.data.sources.map((s) => (
            <div key={s.source} className={`source ${s.status}`}>
              <div className="source-head">
                <strong>{s.name}</strong>
                <span className={`badge ${s.status === "ok" ? "ok" : s.status === "error" ? "bad" : "muted"}`}>
                  {s.status === "ok" ? `${s.items.length} ürün` : s.status === "error" ? "ulaşılamadı" : "sonuç yok"}
                </span>
              </div>
              {s.notice && <p className="muted small">{s.notice}</p>}
              <ul className="parts">
                {s.items.map((item) => (
                  <li key={item.code} className="no-pick">
                    <span className="p-main">
                      <span className="p-name">{item.brand} · {translatePartName(item.name)}</span>
                      {item.specs?.length > 0 && <small className="p-info">{item.specs.join(" · ")}</small>}
                    </span>
                    <a className="p-no mono" href={item.url} target="_blank" rel="noreferrer">{item.code}</a>
                    <CopyButton value={item.code} />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
