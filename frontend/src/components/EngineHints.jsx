// Ruhsattan okunan (veya elle girilen) motor bilgileri.
// Bosch birden fazla sürüm döndürdüğünde doğru olanı seçmek için kullanılır.
const FIELDS = [
  { key: "engine_code", label: "Motor kodu", placeholder: "DCX", hint: "Motor no'nun harf öneki" },
  { key: "power_kw", label: "Motor gücü (kW)", placeholder: "88", type: "number" },
  { key: "displacement_cc", label: "Silindir hacmi (cm³)", placeholder: "1598", type: "number" },
  { key: "year", label: "Model yılı", placeholder: "2015", type: "number" },
  { key: "fuel_type", label: "Yakıt", placeholder: "Dizel" },
];

export default function EngineHints({ hints, onChange, fromRegistration, highlight }) {
  const filled = FIELDS.filter((f) => hints[f.key]).length;
  return (
    <details className={`hints ${highlight ? "highlight" : ""}`} open={filled > 0 || highlight}>
      <summary>
        Motor bilgileri <span className="muted">({filled ? `${filled} alan dolu` : "isteğe bağlı"})</span>
        {fromRegistration && filled > 0 && <span className="badge">ruhsattan</span>}
      </summary>
      <p className="muted small">
        Bosch birden fazla sürüm bulursa bu bilgilerle doğru olan otomatik seçilir.
      </p>
      <div className="hint-grid">
        {FIELDS.map((f) => (
          <label key={f.key} className="hint-field">
            <span>{f.label}</span>
            <input
              type={f.type || "text"}
              value={hints[f.key] ?? ""}
              placeholder={f.placeholder}
              title={f.hint}
              onChange={(e) =>
                onChange({
                  ...hints,
                  [f.key]: f.key === "engine_code" ? e.target.value.toUpperCase() : e.target.value,
                })
              }
            />
          </label>
        ))}
      </div>
    </details>
  );
}
