import { useEffect, useState } from "react";

// Niken "Ampulümü Bul" sonuçları: far, sis, sinyal gibi konumlara göre ampul tipleri.
function BulbTable({ bulbs }) {
  return (
    <table className="bulbs">
      <tbody>
        {bulbs.map((b) => (
          <tr key={b.position}>
            <td>{b.position}</td>
            <td>
              {b.shop_url ? (
                <a href={b.shop_url} target="_blank" rel="noreferrer" className="bulb-tag" title="Niken mağazasında gör">
                  {b.bulb}
                </a>
              ) : (
                <span className="bulb-tag">{b.bulb}</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function BulbsPanel({ state }) {
  const [picked, setPicked] = useState(null);
  useEffect(() => setPicked(null), [state?.data]);
  if (!state) return null;
  const { loading, error, data } = state;
  // Kasa tipine göre farklı sonuç geldiyse kullanıcı seçer; ek istek gerekmez (tüm kasalar zaten geldi).
  const variant = data?.status === "ambiguous" ? data.variants.find((v) => v.model === picked) : null;

  return (
    <div className="bulbs-panel">
      <div className="bulbs-head">
        <h3>Ampul tipleri</h3>
        <span className="badge">Niken</span>
        {data?.cache_hit && <span className="badge">önbellekten</span>}
      </div>

      {loading && (
        <div className="loading small">
          <div className="spinner" /> Niken'den ampul bilgisi alınıyor…
        </div>
      )}
      {error && <p className="muted small">{error}</p>}

      {data?.status === "ok" && (
        <>
          <p className="muted small">
            {data.query.brand} {data.model} · {data.year_range}
          </p>
          <BulbTable bulbs={data.bulbs} />
        </>
      )}

      {data?.status === "ambiguous" && (
        <>
          <p className="muted small">{data.notice}</p>
          <div className="body-choices">
            {data.variants.map((v) => (
              <button
                key={v.model}
                className={`chip-btn ${picked === v.model ? "on" : ""}`}
                onClick={() => setPicked(v.model)}
              >
                {v.model}
              </button>
            ))}
          </div>
          {variant && (
            <>
              <p className="muted small">{variant.year_range}</p>
              <BulbTable bulbs={variant.bulbs} />
            </>
          )}
        </>
      )}

      {data?.status === "not_found" && <p className="muted small">{data.notice}</p>}
    </div>
  );
}
