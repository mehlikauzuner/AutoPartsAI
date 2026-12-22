import { useEffect, useRef, useState } from "react";
import Icon from "./Icons.jsx";
import Shelf3D from "./Shelf3D.jsx";
import {
  addStock, deleteStock, downloadStockCsv, emptySlot, findBarcode, getLayout, getMovements, listStock,
  moveStock, renameRack, setLayout, updateStock,
} from "../warehouseApi.js";

// Depo ekranı: raf düzeni, barkod/OEM ile ürün ekleme, arama, kritik stok, taşıma,
// hareket geçmişi, Excel'e aktarma ve 3D raf görünümü.
const EMPTY = { barcode: "", oem: "", name: "", brand: "", qty: 1, min_qty: "" };
const KIND = {
  giriş: { sign: "+", cls: "in" },
  çıkış: { sign: "", cls: "out" },
  taşıma: { sign: "", cls: "move" },
  silme: { sign: "", cls: "out" },
};
const spot = (it) => ({
  rack_id: it.rack_id, level: it.level, slot: it.slot,
  label: `${it.name || it.oem || "Ürün"} · ${it.rack_name} · K${it.level} · G${it.slot}`,
});
const when = (iso) =>
  new Date(iso).toLocaleString("tr-TR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

export default function Warehouse() {
  const [layout, setLayoutState] = useState(null);
  const [items, setItems] = useState([]);
  const [movements, setMovements] = useState([]);
  const [error, setError] = useState("");
  const [form, setForm] = useState(EMPTY);
  const [loc, setLoc] = useState(null); // ürün eklenecek yer { rack_id, level, slot }
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState({ q: "", low: false }); // uygulanan arama
  const [focus, setFocus] = useState(null); // 3D'de vurgulanan göz
  const [moving, setMoving] = useState(null); // taşınan ürün
  const [showSetup, setShowSetup] = useState(false);
  const [tab, setTab] = useState("stock"); // stock | moves
  const barcodeRef = useRef(null);
  const searchRef = useRef(null);

  async function refresh(next = search) {
    try {
      const [l, list, moves] = await Promise.all([getLayout(), listStock(next.q, { low: next.low }), getMovements(40)]);
      setLayoutState(l);
      setItems(list);
      setMovements(moves);
      setError("");
      return list;
    } catch (e) {
      setError(e.message);
      return [];
    }
  }
  useEffect(() => { refresh(); }, []);

  const racks = layout?.racks || [];
  const rack = racks.find((r) => r.id === loc?.rack_id);
  const summary = layout?.summary || {};

  async function runSearch(e, next) {
    e?.preventDefault();
    const s = next || { ...search, q: query.trim() };
    setSearch(s);
    const list = await refresh(s);
    if (s.q && list.length) setFocus(spot(list[0])); // ilk sonucu 3D'de göster
    if (s.q && !list.length) setFocus(null);
  }
  function clearSearch() {
    setQuery("");
    runSearch(null, { q: "", low: false });
    searchRef.current?.focus();
  }

  async function lookupBarcode() {
    const code = form.barcode.trim();
    if (!code) return;
    try {
      const found = await findBarcode(code);
      if (found.length) {
        const it = found[0];
        setForm((f) => ({ ...f, oem: it.oem, name: it.name, brand: it.brand, min_qty: it.min_qty || "" }));
        setLoc({ rack_id: it.rack_id, level: it.level, slot: it.slot });
        setFocus(spot(it));
        setNotice(`Bu barkod zaten kayıtlı: ${found.map((x) => `${x.location} (${x.qty} adet)`).join(", ")}. Aynı yere eklerseniz adet artar.`);
      } else {
        setNotice("Yeni ürün: OEM / parça numarasını ve adını girin, sonra rafını seçin.");
      }
    } catch (e) {
      setNotice(e.message);
    }
  }

  async function suggestSlot() {
    try {
      const s = await emptySlot();
      if (!s) return setNotice("Boş göz kalmadı. Raf düzeninden raf veya göz ekleyin.");
      setLoc({ rack_id: s.rack_id, level: s.level, slot: s.slot });
      setNotice(`Önerilen boş yer: ${s.location}`);
    } catch (e) {
      setNotice(e.message);
    }
  }

  async function submit(e) {
    e.preventDefault();
    if (!loc) {
      setNotice("Rafı, katı ve gözü seçin (listeden, 3D görünümde göze tıklayarak ya da \"Boş göz öner\" ile).");
      return;
    }
    try {
      const it = await addStock({ ...loc, ...form, qty: Number(form.qty) || 1, min_qty: Number(form.min_qty) || 0 });
      setNotice(`${it.name || it.oem || it.barcode} → ${it.location} (toplam ${it.qty} adet)`);
      setForm(EMPTY);
      setFocus(spot(it));
      await refresh();
      barcodeRef.current?.focus();
    } catch (err) {
      setNotice(err.message);
    }
  }

  async function changeQty(it, delta) {
    try {
      await updateStock(it.id, { qty: Math.max(0, it.qty + delta), reason: delta < 0 ? "Satış / çıkış" : "Stok eklendi" });
      await refresh();
    } catch (e) {
      setError(e.message);
    }
  }

  async function setMin(it) {
    const v = window.prompt(`${it.name || it.oem} için kritik stok (bu adede inince uyarı verilir, 0 = kapalı):`, it.min_qty || 0);
    if (v === null) return;
    try {
      await updateStock(it.id, { min_qty: Math.max(0, Number(v) || 0) });
      await refresh();
    } catch (e) {
      setError(e.message);
    }
  }

  async function remove(it) {
    if (!window.confirm(`${it.name || it.oem} depodan silinsin mi?`)) return;
    try {
      await deleteStock(it.id);
      setFocus(null);
      await refresh();
    } catch (e) {
      setError(e.message);
    }
  }

  async function onSlotClick(l) {
    if (moving) {
      try {
        const it = await moveStock(moving.id, l);
        setNotice(`${it.name || it.oem} taşındı → ${it.location}`);
        setMoving(null);
        setFocus(spot(it));
        await refresh();
      } catch (e) {
        setNotice(e.message);
      }
      return;
    }
    setLoc({ rack_id: l.rack_id, level: l.level, slot: l.slot });
    setNotice(`Seçilen yer: ${l.rack_name} · Kat ${l.level} · Göz ${l.slot}`);
  }

  const setField = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const setLocField = (k) => (e) => {
    const v = Number(e.target.value);
    if (k === "rack_id") setLoc(v ? { rack_id: v, level: 1, slot: 1 } : null);
    else setLoc({ ...loc, [k]: v });
  };

  if (layout && !racks.length) {
    return <LayoutSetup layout={layout} onSaved={() => refresh()} first />;
  }

  return (
    <div className="depot">
      <div className="depot-head">
        <div>
          <h1>Depo</h1>
          <p className="muted">
            {racks.length} raf · {summary.kinds ?? 0} çeşit ürün · {summary.pieces ?? 0} adet
            {summary.low > 0 && <> · <b className="low-text">{summary.low} ürün azaldı</b></>}
          </p>
        </div>
        <div className="head-actions">
          <button className="ghost" onClick={() => downloadStockCsv(items)} disabled={!items.length} title="Listelenen ürünleri Excel (CSV) olarak indir">
            <Icon name="list" size={16} /> Excel'e aktar
          </button>
          <button className="ghost" onClick={() => setShowSetup(!showSetup)}>
            <Icon name="sliders" size={16} /> Raf düzeni
          </button>
        </div>
      </div>

      <form className="depot-search" onSubmit={runSearch}>
        <Icon name="search" size={19} />
        <input
          ref={searchRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Depoda ara: ürün adı, marka, OEM / parça no veya barkod"
        />
        {search.q && <button type="button" className="text-btn" onClick={clearSearch}>Temizle</button>}
        <button type="submit" className="primary"><Icon name="search" size={16} /> Ara</button>
      </form>

      {error && <p className="err">{error}</p>}
      {showSetup && layout && <LayoutSetup layout={layout} onSaved={() => { setShowSetup(false); refresh(); }} />}

      <div className="depot-grid">
        <div className="depot-left">
          <form className="panel depot-form" onSubmit={submit}>
            <h3><Icon name="plus" size={18} /> Ürün ekle</h3>
            <label className="wide">
              <span>Barkod <small className="muted">(okuyucuyla okutun, Enter)</small></span>
              <input
                ref={barcodeRef}
                value={form.barcode}
                onChange={setField("barcode")}
                onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); lookupBarcode(); } }}
                onBlur={lookupBarcode}
                className="mono"
                placeholder="8680000000000"
              />
            </label>
            <label className="wide">
              <span>OEM / parça no <small className="muted">(birden çoksa virgülle)</small></span>
              <input value={form.oem} onChange={setField("oem")} className="mono" placeholder="77367379, F-431" />
            </label>
            <label><span>Ürün adı</span><input value={form.name} onChange={setField("name")} placeholder="Rot başı" /></label>
            <label><span>Marka</span><input value={form.brand} onChange={setField("brand")} placeholder="Teknorot" /></label>
            <label><span>Adet</span><input type="number" min="1" value={form.qty} onChange={setField("qty")} /></label>
            <label>
              <span>Kritik stok <small className="muted">(isteğe bağlı)</small></span>
              <input type="number" min="0" value={form.min_qty} onChange={setField("min_qty")} placeholder="ör. 2" />
            </label>
            <div className="loc-pick wide">
              <span className="loc-title">
                Konum <small className="muted">(listeden, 3D'de göze tıklayarak ya da öneriyle)</small>
                <button type="button" className="text-btn tiny" onClick={suggestSlot}>Boş göz öner</button>
              </span>
              <div className="loc-row">
                <select value={loc?.rack_id || ""} onChange={setLocField("rack_id")}>
                  <option value="">Raf seçin</option>
                  {racks.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                </select>
                <select value={loc?.level || ""} onChange={setLocField("level")} disabled={!rack}>
                  {rack && Array.from({ length: rack.levels }, (_, i) => <option key={i} value={i + 1}>Kat {i + 1}</option>)}
                </select>
                <select value={loc?.slot || ""} onChange={setLocField("slot")} disabled={!rack}>
                  {rack && Array.from({ length: rack.slots }, (_, i) => <option key={i} value={i + 1}>Göz {i + 1}</option>)}
                </select>
              </div>
            </div>
            <button type="submit" className="primary wide" disabled={!(form.barcode || form.oem)}>
              <Icon name="check" size={16} /> Rafa ekle
            </button>
            {notice && <p className="muted small wide">{notice}</p>}
          </form>

          <section className="panel">
            <div className="tabs">
              <button className={tab === "stock" ? "on" : ""} onClick={() => setTab("stock")}>
                <Icon name="list" size={16} /> Stok {search.q ? `· "${search.q}" (${items.length})` : `(${items.length})`}
              </button>
              <button className={tab === "moves" ? "on" : ""} onClick={() => setTab("moves")}>
                <Icon name="refresh" size={16} /> Son hareketler
              </button>
            </div>

            {tab === "stock" && (
              <>
                <div className="stock-filters">
                  <button className={`chip-toggle ${!search.low ? "on" : ""}`} onClick={() => runSearch(null, { ...search, low: false })}>Tümü</button>
                  <button className={`chip-toggle warn ${search.low ? "on" : ""}`} onClick={() => runSearch(null, { ...search, low: true })}>
                    Azalanlar {summary.low ? `(${summary.low})` : ""}
                  </button>
                </div>
                {!items.length && (
                  <p className="muted small">
                    {search.q || search.low ? "Aramaya uyan ürün yok." : "Depoda henüz ürün yok. Soldan ürün ekleyin."}
                  </p>
                )}
                <ul className="stock-list">
                  {items.map((it) => (
                    <li key={it.id} className={`${it.qty === 0 ? "out" : ""} ${moving?.id === it.id ? "moving" : ""}`}>
                      <div className="s-main">
                        <strong>
                          {it.name || "Adsız ürün"}
                          {it.low && <em className="low-badge">Azaldı</em>}
                        </strong>
                        <small className="muted">{[it.brand, it.oem && `OEM ${it.oem}`, it.barcode && `Barkod ${it.barcode}`].filter(Boolean).join(" · ")}</small>
                        <span className="s-actions">
                          <button className="loc-btn" onClick={() => setFocus(spot(it))} title="3D'de göster">
                            <Icon name="search" size={13} /> {it.location}
                          </button>
                          <button className="text-btn tiny" onClick={() => setMoving(moving?.id === it.id ? null : it)}>
                            {moving?.id === it.id ? "Taşımayı iptal et" : "Taşı"}
                          </button>
                          <button className="text-btn tiny" onClick={() => setMin(it)}>
                            Kritik: {it.min_qty || "—"}
                          </button>
                        </span>
                      </div>
                      <div className="s-qty">
                        <button className="icon-btn" onClick={() => changeQty(it, -1)} disabled={it.qty === 0} title="1 adet çıkar (satış)">−</button>
                        <span>{it.qty}</span>
                        <button className="icon-btn" onClick={() => changeQty(it, 1)} title="1 adet ekle">+</button>
                      </div>
                      <button className="icon-btn" onClick={() => remove(it)} title="Sil"><Icon name="x" size={15} /></button>
                    </li>
                  ))}
                </ul>
              </>
            )}

            {tab === "moves" && (
              <ul className="moves">
                {!movements.length && <li className="muted small">Henüz hareket yok.</li>}
                {movements.map((m) => (
                  <li key={m.id}>
                    <span className={`mv-kind ${KIND[m.kind]?.cls || ""}`}>{m.kind}</span>
                    <span className="mv-main">
                      <strong>{m.label}</strong>
                      <small className="muted">{m.reason}{m.kind !== "taşıma" && m.location ? ` · ${m.location}` : ""}</small>
                    </span>
                    <span className="mv-delta">
                      {m.delta ? `${m.delta > 0 ? "+" : ""}${m.delta}` : ""}
                      {m.qty_after !== null && m.kind !== "silme" && <small className="muted"> → {m.qty_after}</small>}
                    </span>
                    <small className="muted mv-time">{when(m.created_at)}</small>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <div className="depot-right">
          {moving && (
            <div className="move-banner">
              <Icon name="box" size={16} /> <b>{moving.name || moving.oem}</b> taşınıyor: 3D görünümde yeni göze tıklayın.
              <button className="text-btn" onClick={() => setMoving(null)}>İptal</button>
            </div>
          )}
          <Shelf3D
            layout={layout}
            items={items.length || !search.q ? items : []}
            highlight={focus}
            selected={moving ? null : loc}
            selectable
            onSelect={onSlotClick}
            height={560}
          />
          <p className="muted small">
            Sürükleyerek döndürün, tekerlekle yakınlaşın. Yeşil: seçilen yer · Kırmızı: gösterilen ürün.
            {search.q || search.low ? " 3D görünümde yalnız listelenen ürünler var." : ""}
          </p>
        </div>
      </div>
    </div>
  );
}

function LayoutSetup({ layout, onSaved, first = false }) {
  const r0 = layout.racks?.[0];
  const [v, setV] = useState({ rack_count: layout.racks?.length || 4, levels: r0?.levels || 4, slots: r0?.slots || 5 });
  const [msg, setMsg] = useState("");
  const [names, setNames] = useState(() => Object.fromEntries((layout.racks || []).map((r) => [r.id, r.name])));

  async function save(e) {
    e.preventDefault();
    try {
      await setLayout(Number(v.rack_count), Number(v.levels), Number(v.slots));
      for (const r of layout.racks || []) {
        if (names[r.id] && names[r.id] !== r.name) await renameRack(r.id, names[r.id]);
      }
      onSaved();
    } catch (err) {
      setMsg(err.message);
    }
  }
  const field = (k, label, max) => (
    <label>
      <span>{label}</span>
      <input type="number" min="1" max={max} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
    </label>
  );
  return (
    <form className={`panel layout-setup ${first ? "first" : ""}`} onSubmit={save}>
      <h3><Icon name="sliders" size={18} /> {first ? "Dükkânınızın raf düzeni" : "Raf düzeni"}</h3>
      {first && <p className="muted">Kaç rafınız var, her rafta kaç kat ve her katta kaç göz var? Sonra değiştirebilirsiniz.</p>}
      <div className="layout-fields">
        {field("rack_count", "Raf sayısı", 60)}
        {field("levels", "Kat (her raf)", 12)}
        {field("slots", "Göz (her kat)", 20)}
      </div>
      {!first && layout.racks?.length > 0 && (
        <div className="rack-names">
          {layout.racks.map((r) => (
            <label key={r.id}>
              <span>{r.used_slots ? `${r.used_slots} dolu göz` : "boş"}</span>
              <input value={names[r.id] || ""} onChange={(e) => setNames({ ...names, [r.id]: e.target.value })} />
            </label>
          ))}
        </div>
      )}
      <button className="primary" type="submit"><Icon name="check" size={16} /> Kaydet</button>
      {msg && <p className="err">{msg}</p>}
    </form>
  );
}
