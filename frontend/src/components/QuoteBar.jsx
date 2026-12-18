import { useState } from "react";
import Icon from "./Icons.jsx";
import { printSection } from "../print.js";

// Seçilen parçalar: teklif / sipariş listesi. CSV olarak indirilebilir veya yazdırılabilir (PDF).
function toCsv(rows, vehicle) {
  const head = ["Kategori", "Grup", "Kaynak", "Marka", "Parça adı", "Parça no", "Çapraz kaynağı", "Adet"];
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = [
    `# Araç: ${vehicle?.name || ""} | Şase: ${vehicle?.vin || ""}`,
    head.map(esc).join(";"),
    ...rows.map((r) => [r.category, r.group, r.source, r.brand, r.name, r.part_number, r.cross_from, r.qty || 1].map(esc).join(";")),
  ];
  return "\ufeff" + lines.join("\n"); // Excel'de Türkçe karakterler için BOM
}

export default function QuoteBar({ items, setItems, vehicle }) {
  const [open, setOpen] = useState(false);
  if (!items.length) return null;

  function download() {
    const blob = new Blob([toCsv(items, vehicle)], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `teklif-${vehicle?.vin || "arac"}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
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
                <tr><th>Parça</th><th>Marka</th><th>Parça no</th><th>Adet</th><th className="no-print" /></tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.key}>
                    <td>
                      {r.name}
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
                    <td className="no-print">
                      <button className="icon-btn" title="Çıkar" onClick={() => setItems(items.filter((x) => x.key !== r.key))}>
                        <Icon name="x" size={16} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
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
