import { useMemo, useState } from "react";
import Icon from "./Icons.jsx";
import { buildSets } from "../sets.js";
import { translatePartName } from "../translatePartName.js";

function PartRow({ part }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(part.part_number);
      setCopied(true);
      setTimeout(() => setCopied(false), 1200);
    } catch {
      /* pano izni yoksa geç */
    }
  }
  return (
    <div className="part-row">
      <span className="part-name">{translatePartName(part.name)}</span>
      <button className={`part-no ${copied ? "copied" : ""}`} onClick={copy} title="Parça numarasını kopyala">
        {copied ? <Icon name="check" size={14} /> : null}
        {part.part_number}
      </button>
    </div>
  );
}

function BulbList({ bulbs }) {
  if (!bulbs) return null;
  const { loading, error, data } = bulbs;
  if (loading) return <div className="slot-empty shimmer">Niken'den ampul tipleri alınıyor…</div>;
  if (error) return <div className="slot-empty">{error}</div>;
  if (!data) return null;
  if (data.status === "not_found") return <div className="slot-empty">{data.notice}</div>;
  const variants = data.status === "ambiguous" ? data.variants : [{ model: data.model, bulbs: data.bulbs }];
  return (
    <div className="bulb-block">
      {variants.map((v) => (
        <div key={v.model}>
          {variants.length > 1 && <div className="slot-label">{v.model}</div>}
          <div className="bulb-grid">
            {v.bulbs.map((b) => (
              <a key={b.position} className="bulb" href={b.shop_url || undefined} target="_blank" rel="noreferrer">
                <span>{b.position}</span>
                <strong>{b.bulb}</strong>
              </a>
            ))}
          </div>
        </div>
      ))}
      <div className="source-note">Ampul tipleri: Niken</div>
    </div>
  );
}

function SetCard({ set, bulbs }) {
  const filled = set.slots.filter((s) => s.parts.length);
  const isBulb = set.key === "ampul";
  const empty = !set.count && !(isBulb && bulbs);
  return (
    <section className={`set-card ${empty ? "empty" : ""}`}>
      <header>
        <span className={`set-icon ${set.key}`}>
          <Icon name={set.icon} size={20} />
        </span>
        <div>
          <h3>{set.title}</h3>
          <p>{set.subtitle}</p>
        </div>
        {set.count > 0 && <span className="set-count">{set.count}</span>}
      </header>

      {isBulb && <BulbList bulbs={bulbs} />}

      {set.slots.map((slot) =>
        slot.parts.length ? (
          <div className="slot" key={slot.label}>
            <div className="slot-label">{slot.label}</div>
            {slot.parts.map((p) => (
              <PartRow key={p.part_number + p.name} part={p} />
            ))}
          </div>
        ) : null
      )}

      {set.other.length > 0 && (
        <div className="slot">
          {(filled.length > 0 || isBulb) && <div className="slot-label">{isBulb ? "Bosch ampulleri" : "Diğer"}</div>}
          {set.other.map((p) => (
            <PartRow key={p.part_number + p.name} part={p} />
          ))}
        </div>
      )}

      {empty && <div className="slot-empty">Bosch kataloğunda bu araç için parça bulunamadı.</div>}
    </section>
  );
}

export default function ResultSets({ result, bulbs }) {
  const { sets, rest } = useMemo(() => buildSets(result.categories), [result]);
  const [showRest, setShowRest] = useState(false);
  const [query, setQuery] = useState("");
  const restParts = rest.reduce((n, c) => n + c.parts.length, 0);
  const q = query.trim().toLocaleLowerCase("tr-TR");
  const restFiltered = rest
    .map((c) => ({
      ...c,
      parts: q
        ? c.parts.filter((p) => `${c.category} ${p.name} ${p.part_number}`.toLocaleLowerCase("tr-TR").includes(q))
        : c.parts,
    }))
    .filter((c) => c.parts.length);

  return (
    <div className="result-sets">
      <div className="set-grid">
        {sets.map((s) => (
          <SetCard key={s.key} set={s} bulbs={s.key === "ampul" ? bulbs : null} />
        ))}
      </div>

      {restParts > 0 && (
        <div className="rest">
          <button className="rest-toggle" onClick={() => setShowRest(!showRest)}>
            <Icon name="chevron" size={16} className={showRest ? "rot" : ""} />
            Diğer uyumlu parçalar <span>{restParts}</span>
          </button>
          {showRest && (
            <div className="rest-body">
              <input
                className="rest-search"
                placeholder="Diğer parçalarda ara…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              {restFiltered.map((c) => (
                <div className="slot" key={c.category}>
                  <div className="slot-label">{c.category}</div>
                  {c.parts.map((p) => (
                    <PartRow key={p.part_number + p.name} part={p} />
                  ))}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
