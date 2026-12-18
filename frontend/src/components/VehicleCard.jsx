const LABELS = {
  vin: "Şasi no",
  brand: "Marka",
  model: "Model",
  year: "Model yılı",
  engine: "Motor",
  fuel_type: "Yakıt",
  power_kw: "Motor gücü (kW)",
  displacement_cc: "Silindir hacmi (cm³)",
  engine_number: "Motor no",
  engine_code: "Motor kodu",
  selected: "Seçilen sürüm",
};

export default function VehicleCard({ title, vehicle, verified, cacheHit }) {
  const entries = Object.entries(vehicle || {}).filter(
    ([, v]) => v !== null && v !== undefined && v !== "" && typeof v !== "object"
  );
  if (!entries.length) return null;

  return (
    <div className={`vehicle-card ${verified ? "verified" : ""}`}>
      <div className="vehicle-card-head">
        <h3>{title}</h3>
        {verified && <span className="badge ok">Bosch</span>}
        {cacheHit && <span className="badge">önbellekten</span>}
      </div>
      <dl>
        {entries.map(([key, value]) => (
          <div key={key}>
            <dt>{LABELS[key] || key}</dt>
            <dd className={key === "vin" ? "mono" : ""}>{String(value)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
