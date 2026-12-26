import { useState } from "react";
import Icon from "./Icons.jsx";
import { printSection } from "../print.js";
import { translatePartName } from "../translatePartName.js";

// Seçilen parçalar: teklif / sipariş listesi. CSV olarak indirilebilir veya yazdırılabilir (PDF).
function toCsv(rows, vehicle) {
  const head = ["Kategori", "Grup", "Kaynak", "Marka", "Parça adı", "Parça no", "Çapraz kaynağı", "Adet"];
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = [
    `# Araç: ${vehicle?.name || ""} | Şaşe: ${vehicle?.vin || ""}`,
    head.map(esc).join(";"),
    ...rows.map((r) => [r.category, r.group, r.source, r.brand, translatePartName(r.name), r.part_number, r.cross_from, r.qty || 1].map(esc).join(";")),
  ];
  return "\ufeff" + lines.join("\n"); // Excel'de Türkçe karakterler için BOM
}

export default function QuoteBar({ items, setItems, vehicle, amounts = {} }) {
  const [open, setOpen] = useState(false);
  const [customerEmail, setCustomerEmail] = useState("");
  const [emailError, setEmailError] = useState("");
  if (!items.length) return null;

  function download() {
    const blob = new Blob([toCsv(items, vehicle)], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `teklif-${vehicle?.vin || "arac"}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function sendByEmail() {
    const recipient = customerEmail.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient)) {
      setEmailError("Geçerli bir e-posta adresi girin.");
      return;
    }
    setEmailError("");
    const subject = `Parça listesi${vehicle?.name ? ` · ${vehicle.name}` : ""}`;
    const lines = [
      "Merhaba,",
      "",
      `${vehicle?.name || "Araç"} için istenen parça listesi:`,
      "",
      ...items.map((item, index) =>
        `${index + 1}. ${translatePartName(item.name)} | Marka: ${item.brand || "-"} | Parça no: ${item.part_number} | Adet: ${item.qty || 1}`
      ),
      "",
      "İyi günler.",
    ];
    const mailtoRecipient = encodeURIComponent(recipient).replace(/%40/gi, "@");
    window.location.href = `mailto:${mailtoRecipient}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(lines.join("\n"))}`;
  }

  return (
    <>
      <div className="quote-bar">
        <span><strong>{items.length}</strong> parça teklif listesinde</span>
        <button className="primary" onClick={() => setOpen(true)}>Listeyi aç</button>
      </div>
      {open && (
        <div className="modal-back" onClick={() => setOpen(false)}>
          <div className="modal quote" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <h3>Teklif listesi</h3>
                <small className="muted">{vehicle?.name} · <span className="mono">{vehicle?.vin}</span> · {new Date().toLocaleDateString("tr-TR")}</small>
              </div>
              <button className="icon-btn no-print" onClick={() => setOpen(false)}><Icon name="x" size={18} /></button>
            </div>
            <table className="quote-table">
              <thead>
                <tr><th>Parça</th><th>Marka</th><th>Parça no</th><th>Adet</th><th className="num">Tutar</th><th className="no-print" /></tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.key}>
                    <td>
                      {translatePartName(r.name)}
                      <small className="muted"> · {r.category} / {r.group}{r.cross_from ? ` · ${r.cross_from} karşılığı` : ""}</small>
                    </td>
                    <td>{r.brand}</td>
                    <td className="mono">{r.part_number}</td>
                    <td>
                      <input
                        type="number"
                        min="1"
                        value={r.qty || 1}
                        onChange={(e) => setItems(items.map((x) => (x.key === r.key ? { ...x, qty: Math.max(1, +e.target.value || 1) } : x)))}
                      />
                    </td>
                    <td className="num">{amounts[r.key] || "—"}</td>
                    <td className="no-print">
                      <button className="icon-btn" title="Çıkar" onClick={() => setItems(items.filter((x) => x.key !== r.key))}>
                        <Icon name="x" size={16} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="email-share no-print">
              <div>
                <label htmlFor="customer-email">Müşteri e-posta adresi</label>
                <input
                  id="customer-email"
                  type="email"
                  autoComplete="email"
                  placeholder="ornek@firma.com"
                  value={customerEmail}
                  onChange={(event) => {
                    setCustomerEmail(event.target.value);
                    setEmailError("");
                  }}
                  onKeyDown={(event) => event.key === "Enter" && sendByEmail()}
                />
                {emailError && <small className="err">{emailError}</small>}
                <small className="muted">Parça listesi posta uygulamanızda taslak olarak açılır.</small>
              </div>
              <button className="ghost" onClick={sendByEmail}>E-posta ile gönder</button>
            </div>
            <div className="modal-actions no-print">
              <button className="ghost" onClick={() => setItems([])}>Listeyi temizle</button>
              <button className="ghost" onClick={download}>CSV / Excel indir</button>
              <button className="primary" onClick={() => printSection("list")}>Yazdır / PDF</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
