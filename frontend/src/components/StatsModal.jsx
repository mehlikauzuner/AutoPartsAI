import { useEffect, useState } from "react";
import { evaluateOcr, getOcrStats } from "../api.js";
import Icon from "./Icons.jsx";

// Sistem başarımı: ruhsat OCR'sinin alan bazında okuma oranı ve (onaylanan kayıtlara göre) doğruluğu.
const LABELS = {
  vin: "Şase no", engine_number: "Motor no", brand: "Marka", trade_name: "Ticari adı", model_year: "Model yılı",
  fuel_type: "Yakıt", displacement_cc: "Silindir hacmi", power_kw: "Motor gücü", plate: "Plaka",
};
const pct = (v) => (v === null || v === undefined ? "—" : `%${Math.round(v * 100)}`);

export default function StatsModal({ onClose }) {
  const [state, setState] = useState({ loading: true });
  useEffect(() => {
    getOcrStats().then((data) => setState({ data })).catch((e) => setState({ error: e.message }));
  }, []);
  const d = state.data;
  async function evaluate() {
    setState({ ...state, running: true });
    try {
      setState({ data: await evaluateOcr() });
    } catch (e) {
      setState({ error: e.message });
    }
  }
  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <h3>Ruhsat okuma başarımı</h3>
            <small className="muted">Doğruluk, kullanıcının onayladığı/düzelttiği kayıtlara göre hesaplanır.</small>
          </div>
          <button className="icon-btn" onClick={onClose}><Icon name="x" size={18} /></button>
        </div>
        {state.loading && <p className="shimmer">Hesaplanıyor…</p>}
        {state.error && <p className="err">{state.error}</p>}
        {d && (
          <>
            <div className="kv stats-kv">
              <div><span>Okunan ruhsat</span><strong>{d.registrations}</strong></div>
              <div><span>Onaylı kayıt</span><strong>{d.confirmed}</strong></div>
              <div><span>Genel doğruluk</span><strong>{pct(d.overall_accuracy)}</strong></div>
              <div><span>Ort. okuma süresi</span><strong>{d.avg_ocr_seconds ? `${d.avg_ocr_seconds} sn` : "—"}</strong></div>
            </div>
            <table className="quote-table">
              <thead><tr><th>Alan</th><th>Okuma oranı</th><th>Doğruluk</th><th>Kontrol edilen</th></tr></thead>
              <tbody>
                {d.fields.map((f) => (
                  <tr key={f.field}>
                    <td>{LABELS[f.field] || f.field}</td>
                    <td><Bar value={f.read_rate} /></td>
                    <td><Bar value={f.accuracy} /></td>
                    <td>{f.checked}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="modal-actions">
              <span className="muted small">Kayıtlı ruhsat görsellerini güncel OCR ile yeniden okuyup ölçer.</span>
              <button className="primary" onClick={evaluate} disabled={state.running}>
                {state.running ? "Ölçülüyor…" : "Yeniden ölç"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function Bar({ value }) {
  if (value === null || value === undefined) return <span className="muted">—</span>;
  return (
    <span className="meter"><span style={{ width: `${Math.round(value * 100)}%` }} /><em>{pct(value)}</em></span>
  );
}
