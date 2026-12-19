import { useEffect, useState } from "react";
import { cleanVin, vinProblem } from "../vin.js";

const FIELDS = [
  { key: "vin", label: "Şaşe No", required: true, mono: true },
  { key: "plate", label: "Plaka" },
  { key: "brand", label: "Marka" },
  { key: "trade_name", label: "Ticari adı" },
  { key: "type_code", label: "Tipi / tip kodu" },
  { key: "model_year", label: "Model yılı", type: "number" },
  { key: "engine_number", label: "Motor no" },
  { key: "engine_code", label: "Motor kodu" },
  { key: "power_kw", label: "Motor gücü (kW)", type: "number" },
  { key: "displacement_cc", label: "Silindir hacmi (cm³)", type: "number" },
  { key: "fuel_type", label: "Yakıt cinsi" },
  { key: "vehicle_class", label: "Araç sınıfı" },
  { key: "body_type", label: "Cinsi" },
  { key: "color", label: "Rengi" },
];

export default function RegistrationReview({ registration, photo, error, saving, onConfirm, onCancel, onEdit }) {
  const [draft, setDraft] = useState(() => makeDraft(registration));
  const vin = cleanVin(draft.vin || "");
  const vinError = vin ? vinProblem(vin) : "Şaşe numarasını girin.";

  useEffect(() => setDraft(makeDraft(registration)), [registration]);

  function change(key, value) {
    onEdit?.();
    setDraft((current) => ({ ...current, [key]: value }));
  }

  function submit(event) {
    event.preventDefault();
    if (vinError) return;
    const changes = { ...draft, vin };
    for (const key of ["model_year", "power_kw", "displacement_cc"]) {
      changes[key] = changes[key] === "" ? null : Number(changes[key]);
    }
    onConfirm(changes);
  }

  return (
    <section className="registration-review">
      <div className="review-heading">
        <div>
          <p className="eyebrow">PARÇA ARAMASINDAN ÖNCE</p>
          <h2>Ruhsat bilgilerini kontrol edin</h2>
          <p className="muted">Okunan alanları düzeltin. Emin olmadığınız bilgileri boş bırakabilirsiniz.</p>
        </div>
        <span className="review-count">{FIELDS.filter((field) => draft[field.key] !== "").length} alan okundu</span>
      </div>

      <div className="review-layout">
        <div className="review-photo-wrap">
          {photo ? (
            <img className="review-photo" src={photo} alt="Yüklenen ruhsat fotoğrafı" />
          ) : (
            <div className="review-photo-empty">Ruhsat fotoğrafı bu oturumda yok.</div>
          )}
          <p className="muted small">Kontrol için yalnızca araç bilgileri bölümüne bakın.</p>
        </div>

        <form className="review-form" onSubmit={submit}>
          <div className="review-fields">
            {FIELDS.map((field) => {
              const confidence = registration.field_confidence?.[field.key];
              const lowConfidence = registration.low_confidence_fields?.includes(field.key)
                || (confidence !== undefined && confidence < 0.65);
              const missing = draft[field.key] === "";
              return (
                <label className={`review-field ${lowConfidence || (field.required && missing) ? "needs-check" : ""}`} key={field.key}>
                  <span>
                    {field.label}{field.required ? " · gerekli" : ""}
                    <small>{missing ? "Okunamadı" : confidence === undefined ? "Kontrol edin" : `%${Math.round(confidence * 100)} güven`}</small>
                  </span>
                  <input
                    type={field.type || "text"}
                    inputMode={field.type === "number" ? "numeric" : undefined}
                    value={draft[field.key] ?? ""}
                    onChange={(event) => change(field.key, event.target.value)}
                    placeholder={field.required ? "17 karakterli VIN" : "Okunamadıysa boş bırakın"}
                    className={field.mono ? "mono" : ""}
                    maxLength={field.key === "vin" ? 25 : undefined}
                  />
                </label>
              );
            })}
          </div>

          {vinError && <p className="review-error">{vinError}</p>}
          {error && <p className="review-error">{error}</p>}
          <div className="review-actions">
            <button type="button" className="review-cancel" onClick={onCancel} disabled={saving}>Yeni ruhsat seç</button>
            <button type="submit" className="primary" disabled={saving || !!vinError}>
              {saving ? "Kaydediliyor…" : "Onayla ve araç aramaya geç"}
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}

function makeDraft(registration) {
  return Object.fromEntries(FIELDS.map(({ key }) => [key, registration?.[key] ?? ""]));
}
