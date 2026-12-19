import { useEffect, useMemo, useState } from "react";
import { getPricingStatus, getQuote } from "../api.js";
import Icon from "./Icons.jsx";
import { translatePartName } from "../translatePartName.js";
import { printSection } from "../print.js";

// Toptancı fiyat teklifi: seçilen kategorilerdeki parçaların tüm tanımlı toptancılardaki fiyatları.
// Her parça için stokta olan en ucuz teklif önerilir (toptancı + şube); kullanıcı değiştirip yazdırır.
const PRICE_CATEGORIES = ["on-takim", "fren", "filtre", "silecek", "aku"];
const branchText = (o) =>
  o?.in_stock_at?.length ? o.in_stock_at.join(", ") : o?.branches?.length ? "stokta yok" : "şube bilgisi yok";
const tl = (v) => (v ?? 0).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " ₺";

export default function PriceQuote({ vin, categories, selected, request, vehicleTitle, registration }) {
  const [status, setStatus] = useState(null);
  const [state, setState] = useState(null); // { loading } | { error } | { data }
  const [choice, setChoice] = useState({}); // query -> offer index
  const [qty, setQty] = useState({}); // query -> adet
  const [skip, setSkip] = useState({}); // query -> teklife dahil değil

  useEffect(() => {
    getPricingStatus().then(setStatus).catch(() => setStatus(null));
  }, []);
  useEffect(() => {
    setState(null);
    setChoice({});
    setQty({});
    setSkip({});
  }, [vin]);

  const keys = (selected.length ? selected : PRICE_CATEGORIES).filter((k) => PRICE_CATEGORIES.includes(k));

  async function load() {
    setState({ loading: true });
    try {
      setState({ data: await getQuote({ ...request, vin, categories: keys }) });
    } catch (e) {
      setState({ error: e.message });
    }
  }

  const items = state?.data?.items || [];
  const lines = useMemo(
    () =>
      items
        .filter((it) => it.offers.length && !skip[it.query])
        .map((it) => {
          const offer = it.offers[choice[it.query] ?? it.best_index ?? 0];
          const n = qty[it.query] ?? 1;
          return { it, offer, n, total: offer.price_with_vat * n };
        }),
    [items, choice, qty, skip]
  );
  const grand = lines.reduce((s, l) => s + l.total, 0);
  const titles = keys.map((k) => categories.find((c) => c.key === k)?.title || k).join(", ");

  return (
    <section className="panel price-panel">
      <div className="panel-head">
        <span className="cat-icon"><Icon name="tag" size={22} /></span>
        <div>
          <h3>Fiyat teklifi · toptancılar</h3>
          <small className="muted">
            {titles} · KDV'li maliyet ·{" "}
            {(status?.suppliers || []).map((s) => `${s.name}${s.configured ? "" : " (hesap yok)"}`).join(", ")}
          </small>
        </div>
        <div className="head-actions">
          <button className="ghost" onClick={load} disabled={state?.loading || status?.credentials_configured === false}>
            <Icon name="refresh" size={16} /> {state?.data ? "Yenile" : "Fiyatları getir"}
          </button>
          {lines.length > 0 && (
            <button className="primary" onClick={() => printSection("price")}>
              <Icon name="print" size={16} /> Yazdır
            </button>
          )}
        </div>
      </div>

      {status?.credentials_configured === false && (
        <p className="muted small">
          Hiçbir toptancı hesabı tanımlı değil. Proje klasöründeki <code>.env</code> dosyasında şifre satırlarını
          (ör. <code>YKS_SIFRE=</code>) doldurun.
        </p>
      )}
      {!state && status?.credentials_configured && (
        <p className="muted small">
          Seçili kategorilerdeki parçaların fiyatları tanımlı tüm toptancılardan sorgulanır; stokta olan en ucuz teklif önerilir (OEM ve Bosch numaralarıyla). Kategori seçmezseniz ön takım,
          fren, filtre, silecek ve akü fiyatlanır. Not: Sorgu sırasında aynı kullanıcıyla tarayıcıda açık bayi oturumu kapanabilir.
        </p>
      )}
      {state?.loading && <p className="shimmer">Bayide parçalar aranıyor… parça sayısına göre 1–2 dakika sürebilir.</p>}
      {state?.error && <p className="err">{state.error}</p>}

      {state?.data && (
        <div className="print-area">
          <div className="print-only quote-header">
            <h2>Fiyat Teklifi</h2>
            <div>{new Date().toLocaleDateString("tr-TR")}</div>
            <div><b>Araç:</b> {vehicleTitle || state.data.vehicle || "—"}</div>
            <div><b>Şaşe no:</b> <span className="mono">{vin}</span>{registration?.plate ? <> · <b>Plaka:</b> {registration.plate}</> : null}</div>
          </div>

          <table className="quote-table price-table">
            <thead>
              <tr>
                <th className="no-print" />
                <th>Parça</th>
                <th>Marka / stok kodu</th>
                <th>Toptancı · stoklu şube</th>
                <th className="num">Birim (KDV'li)</th>
                <th>Adet</th>
                <th className="num">Tutar</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => {
                const idx = choice[it.query] ?? it.best_index ?? 0;
                const offer = it.offers[idx];
                const off = skip[it.query] || !offer;
                const n = qty[it.query] ?? 1;
                return (
                  <tr key={it.query} className={off ? "off" : ""}>
                    <td className="no-print">
                      <input
                        type="checkbox"
                        checked={!off}
                        disabled={!offer}
                        onChange={() => setSkip({ ...skip, [it.query]: !skip[it.query] })}
                        title="Teklife dahil et"
                      />
                    </td>
                    <td>
                      <strong>{it.group}</strong> <span className="muted">· {it.category}</span>
                      <small className="p-info">{it.query_type}: <span className="mono">{it.query}</span></small>
                    </td>
                    <td>
                      {offer ? (
                        <>
                          <select
                            className="no-print"
                            value={idx}
                            onChange={(e) => setChoice({ ...choice, [it.query]: +e.target.value })}
                          >
                            {it.offers.map((o, i) => (
                              <option key={`${o.supplier}-${o.stock_code}`} value={i}>
                                {o.stock_code} · {o.supplier} — {tl(o.price_with_vat)}
                                {i === it.best_index ? " (önerilen)" : i === 0 ? " (en ucuz)" : ""}
                              </option>
                            ))}
                          </select>
                          <span className="print-only">{offer.stock_code}</span>
                          <small className="p-info">{translatePartName(offer.name)}{offer.badges?.length ? ` · ${offer.badges.join(", ")}` : ""}{offer.unit !== "ad." ? ` · birim: ${offer.unit}` : ""}</small>
                        </>
                      ) : (
                        <span className="muted">Bayide bulunamadı</span>
                      )}
                    </td>
                    <td>
                      {offer ? (
                        <>
                          <strong>{offer.supplier}</strong>
                          <small className={`p-info ${offer.in_stock_at?.length ? "in-stock" : ""}`}>{branchText(offer)}</small>
                        </>
                      ) : "—"}
                    </td>
                    <td className="num">{offer ? tl(offer.price_with_vat) : "—"}</td>
                    <td>
                      {offer && (
                        <>
                          <input
                            className="no-print"
                            type="number"
                            min="1"
                            value={n}
                            onChange={(e) => setQty({ ...qty, [it.query]: Math.max(1, +e.target.value || 1) })}
                          />
                          <span className="print-only">{n}</span>
                        </>
                      )}
                    </td>
                    <td className="num">{offer && !off ? tl(offer.price_with_vat * n) : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr>
                <td className="no-print" />
                <td colSpan={5}><strong>Toplam ({lines.length} kalem, KDV dahil)</strong></td>
                <td className="num"><strong>{tl(grand)}</strong></td>
              </tr>
            </tfoot>
          </table>
          {state.data.suppliers?.some((s) => s.status === "error") && (
            <p className="err small no-print">
              {state.data.suppliers.filter((s) => s.status === "error").map((s) => `${s.name}: ${s.error}`).join(" · ")}
            </p>
          )}
          <p className="muted small">
            {state.data.notice} Toptancılar: {(state.data.suppliers || []).map((s) => s.name).join(", ")}.
          </p>
        </div>
      )}
    </section>
  );
}
