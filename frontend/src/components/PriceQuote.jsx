import { useEffect, useState } from "react";
import { getPricingStatus, getQuote } from "../api.js";
import Icon from "./Icons.jsx";
import { translatePartName } from "../translatePartName.js";
import { printSection } from "../print.js";

const branchText = (o) =>
  o?.in_stock_at?.length ? o.in_stock_at.join(", ") : o?.branches?.length ? "stokta yok" : "şube bilgisi yok";
const tl = (v) => (v ?? 0).toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " ₺";

export default function PriceQuote({ vin, quote, request, vehicleTitle, registration, onQuoteAmounts }) {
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
    onQuoteAmounts?.({});
  }, [vin]);

  const selected = quote
    .filter((item) => (!item.vin || item.vin === vin) && (item.query || item.part_number))
    .map((item) => ({
      ...item,
      vin,
      query: item.query || item.part_number,
      query_type: item.query_type || (item.source === "Bosch" ? "Bosch no" : "Parça no"),
    }));

  async function load() {
    setState({ loading: true });
    try {
      setState({ data: await getQuote({ ...request, vin, items: selected }) });
    } catch (e) {
      setState({ error: e.message });
    }
  }

  const items = state?.data?.items || [];
  const lines = items.filter((it) => (it.offers.length || it.market) && !skip[it.key]).map((it) => {
    const offer = it.offers[choice[it.key] ?? it.best_index ?? 0] ?? it.market;
    const n = qty[it.key] ?? selected.find((part) => part.key === it.key)?.qty ?? 1;
    return {
      it,
      offer,
      n,
      total: it.market
        ? [it.market.minimum * n, it.market.maximum * n]
        : [offer.price_with_vat * n, offer.price_with_vat * n],
    };
  });
  const grand = lines.reduce(
    ([minimum, maximum], line) => [minimum + line.total[0], maximum + line.total[1]],
    [0, 0],
  );

  useEffect(() => {
    if (!state?.data) return;
    const amounts = {};
    for (const item of state.data.items || []) {
      const offerIndex = choice[item.key] ?? item.best_index ?? 0;
      const offer = item.offers[offerIndex] ?? item.market;
      const count = qty[item.key] ?? quote.find((part) => part.key === item.key)?.qty ?? 1;
      if (!offer || skip[item.key]) {
        amounts[item.key] = skip[item.key] ? "Hariç" : "—";
      } else if (item.market && !item.offers[offerIndex]) {
        amounts[item.key] = `${tl(item.market.minimum * count)} – ${tl(item.market.maximum * count)}`;
      } else {
        amounts[item.key] = tl(offer.price_with_vat * count);
      }
    }
    onQuoteAmounts?.(amounts);
  }, [state?.data, choice, qty, skip, quote, onQuoteAmounts]);

  return (
    <section className="panel price-panel">
      <div className="panel-head">
        <span className="cat-icon"><Icon name="tag" size={22} /></span>
        <div>
          <h3>Fiyat teklifi</h3>
          <small className="muted">
            {selected.length} seçili ürün · KDV'li maliyet ·{" "}
            {(status?.suppliers || []).map((s) => `${s.name}${s.configured ? "" : " (hesap yok)"}`).join(", ")}
          </small>
        </div>
        <div className="head-actions">
          <button className="ghost" onClick={load} disabled={!selected.length || state?.loading}>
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
          Toptancı hesabı tanımlı değil. Sektör aralıkları yaklaşık referans olarak gösterilir.
        </p>
      )}
      {!state && status?.credentials_configured && (
        <p className="muted small">
          {selected.length ? "Yalnızca seçili ürünler sorgulanır." : "Fiyat almak için ürünleri teklif listesine ekleyin."}
        </p>
      )}
      {state?.loading && <p className="shimmer">Seçili parçaların fiyatları aranıyor…</p>}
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
                const idx = choice[it.key] ?? it.best_index ?? 0;
                const supplierOffer = it.offers[idx];
                const isMarket = !supplierOffer && !!it.market;
                const offer = supplierOffer ?? it.market;
                const off = skip[it.key] || !offer;
                const n = qty[it.key] ?? selected.find((part) => part.key === it.key)?.qty ?? 1;
                return (
                  <tr key={it.key} className={off ? "off" : ""}>
                    <td className="no-print">
                      <input
                        type="checkbox"
                        checked={!off}
                        disabled={!offer}
                        onChange={() => setSkip({ ...skip, [it.key]: !skip[it.key] })}
                        title="Teklife dahil et"
                      />
                    </td>
                    <td>
                      <strong>{it.name}</strong> · {it.group} <span className="muted">· {it.category}</span>
                      <small className="p-info">{it.query_type}: <span className="mono">{it.query}</span></small>
                    </td>
                    <td>
                      {offer ? (
                        <>
                          <select
                            className="no-print"
                            value={idx}
                            onChange={(e) => setChoice({ ...choice, [it.key]: +e.target.value })}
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
                        <span className="muted">{it.market ? "Sektör fiyat aralığı" : "Bayide bulunamadı"}</span>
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
                    <td className="num">{offer ? (isMarket ? `${tl(offer.minimum)} – ${tl(offer.maximum)}` : tl(offer.price_with_vat)) : "—"}</td>
                    <td>
                      {offer && (
                        <>
                          <input
                            className="no-print"
                            type="number"
                            min="1"
                            value={n}
                            onChange={(e) => setQty({ ...qty, [it.key]: Math.max(1, +e.target.value || 1) })}
                          />
                          <span className="print-only">{n}</span>
                        </>
                      )}
                    </td>
                    <td className="num">{offer && !off ? (isMarket ? `${tl(offer.minimum * n)} – ${tl(offer.maximum * n)}` : tl(offer.price_with_vat * n)) : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr>
                <td className="no-print" />
                <td colSpan={5}><strong>Toplam ({lines.length} kalem, KDV dahil)</strong></td>
                <td className="num"><strong>{tl(grand[0])} – {tl(grand[1])}</strong></td>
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
