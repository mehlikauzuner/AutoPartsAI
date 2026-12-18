// Bosch sürümlerini listeler; ruhsat bilgisi varsa puana göre sıralı gelir
// ve uyan / çelişen bilgiler etiket olarak gösterilir.
export default function CandidatePicker({ notice, candidates, ranked, current, onPick, onCancel }) {
  const rows = ranked?.length
    ? ranked
    : candidates.map((name) => ({ name, score: 0, reasons: [], conflicts: [], strong_match: false }));
  const best = rows[0];
  const recommend =
    best?.strong_match && (rows.length === 1 || best.score - rows[1].score >= 2) ? best.name : null;

  return (
    <div className="candidates">
      <div className="candidates-head">
        <h2>2. Doğru araç sürümünü seçin</h2>
        {onCancel && (
          <button className="link" onClick={onCancel}>Vazgeç</button>
        )}
      </div>
      {notice && <p className="muted">{notice}</p>}
      {ranked?.length > 0 && (
        <p className="muted">Ruhsattaki motor bilgilerine göre sıralandı.</p>
      )}
      <ul>
        {rows.map((r) => (
          <li key={r.name}>
            <button
              className={`${r.name === recommend ? "recommended" : ""} ${r.name === current ? "current" : ""}`}
              onClick={() => onPick(r.name)}
            >
              <span className="cand-main">
                <span>{r.name}</span>
                {(r.reasons?.length > 0 || r.conflicts?.length > 0) && (
                  <span className="chips">
                    {r.reasons.map((x) => (
                      <span key={x} className="chip ok">✓ {x}</span>
                    ))}
                    {r.conflicts.map((x) => (
                      <span key={x} className="chip bad">✗ {x}</span>
                    ))}
                  </span>
                )}
              </span>
              <span className="cand-side">
                {r.name === recommend && <span className="badge ok">Önerilen</span>}
                {r.name === current && <span className="badge">Seçili</span>}
                <span className="arrow">→</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
