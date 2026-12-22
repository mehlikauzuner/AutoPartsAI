import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { checkHealth, getCategories, getCategoryParts, getRecentRegistrations, searchParts, updateRegistration, uploadRegistration } from "./api.js";
import { cleanVin, vinProblem } from "./vin.js";
import CatalogHeader from "./components/CatalogHeader.jsx";
import Icon from "./components/Icons.jsx";
import CategoryPanel from "./components/CategoryPanel.jsx";
import QuoteBar from "./components/QuoteBar.jsx";
import CrossSearch from "./components/CrossSearch.jsx";
import StatsModal from "./components/StatsModal.jsx";
import PriceQuote from "./components/PriceQuote.jsx";
import RegistrationReview from "./components/RegistrationReview.jsx";
const Warehouse = lazy(() => import("./components/Warehouse.jsx")); // 3D (Three.js) yalnızca depo açılınca yüklenir

function loadQuote() {
  try {
    return JSON.parse(localStorage.getItem("autoparts-quote") || "[]");
  } catch {
    return [];
  }
}

// Ana ekran akışı:
// 1) Şasi no yaz veya ruhsat fotoğrafı yükle  2) Araç Bosch'ta tanımlanır (gerekirse sürüm seçilir)
// 3) Parça butonlarından istenenler seçilir; her biri kendi kaynaklarından (Bosch, Niken, Teknorot…) veri getirir.

const EMPTY_HINTS = { engine_code: "", power_kw: "", displacement_cc: "", year: "", fuel_type: "" };
const HINT_FIELDS = [
  { key: "engine_code", label: "Motor kodu", ph: "DCX" },
  { key: "power_kw", label: "kW", ph: "88", type: "number" },
  { key: "year", label: "Model yılı", ph: "2015", type: "number" },
  { key: "fuel_type", label: "Yakıt", ph: "Dizel" },
  { key: "displacement_cc", label: "cm³", ph: "1598", type: "number" },
];
const OCR_FIELDS = [
  ["plate", "Plaka"], ["brand", "Marka"], ["model", "Model"], ["model_year", "Model yılı"],
  ["engine_number", "Motor no"], ["fuel_type", "Yakıt"], ["displacement_cc", "Silindir (cm³)"], ["power_kw", "Güç (kW)"],
];

function splitVehicle(name = "") {
  const [title, ...rest] = name.split(/\s*•\s*/);
  return { title, details: rest };
}

function hintsFromRegistration(r) {
  return {
    engine_code: r.engine_code || "",
    power_kw: r.power_kw ?? "",
    displacement_cc: r.displacement_cc ?? "",
    year: r.model_year ?? "",
    fuel_type: r.fuel_type || "",
  };
}

export default function App() {
  const [apiUp, setApiUp] = useState(null);
  const [categories, setCategories] = useState([]);
  const [input, setInput] = useState("");
  const [hints, setHints] = useState(EMPTY_HINTS);
  const [showHints, setShowHints] = useState(false);
  const [error, setError] = useState("");

  // Araç durumu: idle | reading | review | identifying | pick | needHints | ready | failed
  const [stage, setStage] = useState("idle");
  const [reviewSaving, setReviewSaving] = useState(false);
  const [vin, setVin] = useState("");
  const [registration, setRegistration] = useState(null);
  const [photo, setPhoto] = useState(null);
  const [identify, setIdentify] = useState(null); // Bosch yanıtı
  const [selected, setSelected] = useState([]);    // seçilen kategori anahtarları (seçim sırasıyla)
  const [panels, setPanels] = useState({});        // key -> { loading, error, data }
  const [dragging, setDragging] = useState(false);
  const [mode, setMode] = useState("vehicle"); // vehicle | cross | depot
  const [quote, setQuote] = useState(loadQuote);
  const [recent, setRecent] = useState([]);
  const [showStats, setShowStats] = useState(false);
  const fileRef = useRef(null);

  useEffect(() => {
    checkHealth().then(setApiUp);
    getCategories().then(setCategories).catch(() => setCategories([]));
    getRecentRegistrations().then(setRecent).catch(() => setRecent([]));
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem("autoparts-quote", JSON.stringify(quote));
    } catch {
      /* depolama kapalıysa liste yalnızca bu oturumda kalır */
    }
  }, [quote]);

  function toggleQuote(item) {
    setQuote((q) => (q.some((x) => x.key === item.key) ? q.filter((x) => x.key !== item.key) : [...q, { ...item, qty: 1 }]));
  }

  function openRecent(reg) {
    const h = hintsFromRegistration(reg);
    setRegistration(reg);
    setPhoto(null);
    setHints(h);
    setInput(reg.vin);
    setMode("vehicle");
    identifyVehicle(reg.vin, { h });
  }

  function reset() {
    setStage("idle");
    setReviewSaving(false);
    setVin("");
    setInput("");
    setRegistration(null);
    setPhoto(null);
    setIdentify(null);
    setSelected([]);
    setPanels({});
    setHints(EMPTY_HINTS);
    setShowHints(false);
    setError("");
  }

  async function identifyVehicle(targetVin, { candidate, h = hints } = {}) {
    setVin(targetVin);
    setStage("identifying");
    setError("");
    setSelected([]);
    setPanels({});
    try {
      const res = await searchParts(targetVin, { candidate, hints: h });
      if (res.kind === "needs_hints") {
        setIdentify({ message: res.message });
        setStage("needHints");
        setShowHints(true);
      } else if (res.kind === "ambiguous") {
        setIdentify({ candidates: res.candidates, ranked: res.ranked, message: res.message });
        setStage("pick");
      } else {
        setIdentify(res.data);
        setStage("ready");
      }
    } catch (e) {
      setError(e.message);
      setStage("failed");
    }
  }

  function submitVin(e) {
    e?.preventDefault();
    const value = cleanVin(input);
    const problem = vinProblem(value);
    if (problem) {
      setError(`Şasi numarası: ${problem}`);
      return;
    }
    setRegistration(null);
    setPhoto(null);
    identifyVehicle(value);
  }

  async function upload(file) {
    if (!file) return;
    setPhoto(URL.createObjectURL(file));
    setRegistration(null);
    setIdentify(null);
    setSelected([]);
    setPanels({});
    setError("");
    setStage("reading");
    try {
      const reg = await uploadRegistration(file);
      const h = hintsFromRegistration(reg);
      setRegistration(reg);
      setHints(h);
      setInput(reg.vin);
      setStage("review");
    } catch (e) {
      const partial = e.data?.detail?.registration;
      if (partial) {
        setRegistration(partial);
        setHints(hintsFromRegistration(partial));
        setInput(partial.vin || "");
        setStage("review");
      } else {
        setStage("failed");
      }
      setError(e.message);
    }
  }

  async function confirmRegistration(changes) {
    const targetVin = cleanVin(changes.vin);
    const problem = vinProblem(targetVin);
    if (problem) {
      setError(`Şasi numarası: ${problem}`);
      return;
    }
    if (!registration?.registration_id) {
      setError("Ruhsat kaydı bulunamadı. Fotoğrafı yeniden yükleyin.");
      return;
    }

    setReviewSaving(true);
    setError("");
    try {
      const confirmed = await updateRegistration(registration.registration_id, { ...changes, vin: targetVin });
      const nextHints = hintsFromRegistration(confirmed);
      setRegistration(confirmed);
      setHints(nextHints);
      setInput(targetVin);
      setReviewSaving(false);
      identifyVehicle(targetVin, { h: nextHints });
    } catch (e) {
      setError(e.message);
      setReviewSaving(false);
    }
  }

  async function loadCategory(key) {
    setPanels((p) => ({ ...p, [key]: { loading: true } }));
    try {
      const data = await getCategoryParts(key, vin, {
        hints,
        brand: registration?.brand,
        model: registration?.model,
        type_code: registration?.type_code,
      });
      setPanels((p) => ({ ...p, [key]: { data } }));
    } catch (e) {
      setPanels((p) => ({ ...p, [key]: { error: e.message } }));
    }
  }

  function toggleCategory(key) {
    if (selected.includes(key)) {
      setSelected(selected.filter((k) => k !== key));
      return;
    }
    setSelected([...selected, key]);
    if (!panels[key]?.data && !panels[key]?.loading) loadCategory(key);
  }

  const busy = stage === "reading" || stage === "identifying";
  const vehicleName = identify?.vehicle?.selected;
  const hasVehicle = stage !== "idle";

  return (
    <div className={mode === "depot" ? "shell depot-view" : mode === "cross" || !hasVehicle ? "shell catalog" : "shell vehicle-view"}>
      <header className="bar">
        <button className="brand" onClick={reset} title="Yeni arama">
          <Icon name="nut" size={32} /> <span>AutoParts<b>AI</b></span>
        </button>
        <nav className="modes">
          <button className={mode === "vehicle" ? "on" : ""} onClick={() => setMode("vehicle")}>
            <Icon name="car" size={16} /> Araçtan ara
          </button>
          <button className={mode === "cross" ? "on" : ""} onClick={() => setMode("cross")}>
            <Icon name="swap" size={16} /> Muadil ara
          </button>
          <button className={mode === "depot" ? "on" : ""} onClick={() => setMode("depot")}>
            <Icon name="box" size={16} /> Depo
          </button>
        </nav>
        <div className="bar-right">
          <button className="ghost" onClick={() => setShowStats(true)} title="Ruhsat okuma başarımı">
            <Icon name="chart" size={16} /> Başarım
          </button>
          {hasVehicle && mode === "vehicle" && (
            <button className="ghost" onClick={reset}>
              <Icon name="plus" size={16} /> Yeni araç
            </button>
          )}
          <span className={`dot ${apiUp ? "up" : apiUp === false ? "down" : ""}`} title={apiUp ? "API bağlı" : "API kapalı"} />
        </div>
      </header>

      <main className="page">
        {apiUp === false && (
          <div className="banner">
            Sunucuya bağlanılamadı. Bağlantıyı kontrol edip sayfayı yenileyin.
          </div>
        )}

        {mode !== "depot" && (mode === "cross" || !hasVehicle) && <CatalogHeader cross={mode === "cross"} />}
        {mode === "cross" && <CrossSearch />}
        {mode === "depot" && <Suspense fallback={<p className="shimmer">Depo yükleniyor…</p>}><Warehouse /></Suspense>}

        {mode === "vehicle" && <>
        {(!hasVehicle || stage === "failed") && (
          <section className="entry">
            <label className="field-title" htmlFor="vin">Şasi numarası (VIN)<small>{cleanVin(input).length} / 17</small></label>
            <form className="vin-box" onSubmit={submitVin}>
              <Icon name="car" size={20} />
              <input
                id="vin"
                value={input}
                onChange={(e) => setInput(e.target.value.toUpperCase())}
                placeholder="17 karakterli şasi numarası"
                spellCheck={false}
                autoComplete="off"
                maxLength={25}
                className="mono"
              />
              <button type="button" className={`icon-btn ${showHints ? "on" : ""}`} onClick={() => setShowHints(!showHints)} aria-expanded={showHints} title="Motor bilgisi">
                <Icon name="sliders" />
              </button>
              <button type="submit" className="primary" disabled={busy || !cleanVin(input)}>
                <Icon name="search" size={17} /> Aracı bul
              </button>
            </form>

            {showHints && <HintRow hints={hints} setHints={setHints} />}

            <div className="or"><span>ya da</span></div>

            <button
              className={`drop ${dragging ? "over" : ""}`}
              onClick={() => fileRef.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                upload(e.dataTransfer.files?.[0]);
              }}
            >
              <Icon name="upload" size={24} />
              <strong>Ruhsat fotoğrafı yükle</strong>
              <span>Sürükleyin veya seçin · JPG, PNG, HEIC</span>
            </button>
            <input
              ref={fileRef}
              type="file"
              accept="image/*,.heic"
              hidden
              onChange={(e) => {
                upload(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
            {error && <p className="err">{error}</p>}
            {!hasVehicle && recent.length > 0 && (
              <div className="recent">
                <h3>Son okunan ruhsatlar</h3>
                {recent.map((r) => (
                  <button key={r.registration_id} className="recent-item" onClick={() => r.vin && openRecent(r)} disabled={!r.vin}>
                    <Icon name="list" size={16} />
                    <span>{[r.brand, r.model, r.model_year].filter(Boolean).join(" ") || "Araç"}</span>
                    <span className="mono muted">{r.vin || "şasi okunamadı"}</span>
                    {r.plate && <span className="muted">{r.plate}</span>}
                  </button>
                ))}
              </div>
            )}
          </section>
        )}

        {stage === "review" && registration && (
          <RegistrationReview
            registration={registration}
            photo={photo}
            error={error}
            saving={reviewSaving}
            onConfirm={confirmRegistration}
            onCancel={reset}
            onEdit={() => setError("")}
          />
        )}

        {/* 2) Araç kartı */}
        {hasVehicle && stage !== "review" && (
          <section className="vehicle-card">
            {photo && <img src={photo} alt="Ruhsat" className="thumb" />}
            <div className="vc-body">
              <div className="vc-top">
                <span className="vc-icon"><Icon name="car" size={22} /></span>
                <div>
                  <h2>{vehicleName ? splitVehicle(vehicleName).title : registration?.brand ? `${registration.brand} ${registration.model || ""}` : "Araç"}</h2>
                  <div className="vin-line mono">{vin || registration?.vin || "—"}</div>
                </div>
              </div>
              {vehicleName && (
                <div className="chips">{splitVehicle(vehicleName).details.map((d) => <span key={d}>{d}</span>)}</div>
              )}
              {registration && (
                <details className="vehicle-details">
                  <summary>Ruhsat bilgileri <Icon name="chevron" size={16} /></summary>
                  <div className="kv">
                  {OCR_FIELDS.map(([k, label]) =>
                    registration[k] ? (
                      <div key={k} className={registration.low_confidence_fields?.includes(k) ? "warn" : ""}>
                        <span>{label}</span>
                        <strong>{String(registration[k])}</strong>
                      </div>
                    ) : null
                  )}
                  </div>
                </details>
              )}
              {stage === "reading" && <p className="shimmer">Ruhsat okunuyor…</p>}
              {stage === "identifying" && <p className="shimmer">Bosch kataloğunda araç tanımlanıyor… İlk arama 20–40 sn sürebilir.</p>}
              {stage === "pick" && (
                <Picker data={identify} onPick={(name) => identifyVehicle(vin, { candidate: name })} />
              )}
              {stage === "needHints" && (
                <div className="need-hints">
                  <p>{identify?.message}</p>
                  <HintRow hints={hints} setHints={setHints} />
                  <button className="primary" onClick={() => identifyVehicle(vin)}>Tekrar ara</button>
                </div>
              )}
              {stage === "ready" && identify?.candidates?.length > 1 && (
                <button className="text-btn" onClick={() => setStage("pick")}>Farklı sürüm seç</button>
              )}
            </div>
          </section>
        )}

        <div className="parts-layout">
        {hasVehicle && stage !== "failed" && stage !== "review" && (
          <details className={selected.length ? "categories" : "categories browse"} open>
            <summary>Hangi parçalar lazım?<small>{selected.length ? `${selected.length} seçili` : `${categories.length} kategori`}</small><Icon name="chevron" size={18} /></summary>
            <div className="category-list">
              {!selected.length && (
                <div className="category-columns" aria-hidden="true">
                  <span>Kategori</span><span>Parçalar</span><span>Kataloglar</span>
                </div>
              )}
              {categories.map((c) => {
                const on = selected.includes(c.key);
                return (
                  <button
                    key={c.key}
                    className={`cat ${on ? "on" : ""}`}
                    aria-pressed={on}
                    disabled={stage !== "ready"}
                    onClick={() => toggleCategory(c.key)}
                  >
                    <span className="cat-icon"><Icon name={c.icon} size={24} /></span>
                    <span className="cat-text">
                      <strong>{c.title}</strong>
                      <small>{c.subtitle}</small>
                    </span>
                    <span className="cat-sources">
                      {c.sources.map((s) => (
                        <em key={s.id} className={s.planned ? "planned" : ""}>{s.name}{s.planned ? " · yakında" : ""}</em>
                      ))}
                    </span>
                    <span className="cat-check">{!selected.length ? <Icon name="chevron" size={17} /> : on && <Icon name="check" size={14} />}</span>
                  </button>
                );
              })}
            </div>
            {stage !== "ready" && <p className="muted small">Araç tanımlanınca kategori seçebilirsiniz.</p>}
          </details>
        )}

        <div className="part-results">
        {/* 4) Sonuçlar */}
        {selected.map((key) => (
          <CategoryPanel
            key={key}
            category={categories.find((c) => c.key === key)}
            state={panels[key]}
            onRetry={() => loadCategory(key)}
            onClose={() => toggleCategory(key)}
            quote={quote}
            onToggleQuote={toggleQuote}
          />
        ))}
        </div>
        </div>

        {/* Fiyat teklifi (bayi) */}
        {stage === "ready" && (
          <PriceQuote
            vin={vin}
            categories={categories}
            selected={selected}
            vehicleTitle={vehicleName ? splitVehicle(vehicleName).title : [registration?.brand, registration?.model].filter(Boolean).join(" ")}
            registration={registration}
            request={{
              ...hints,
              year: hints.year || registration?.model_year,
              brand: registration?.brand,
              model: registration?.model,
              type_code: registration?.type_code,
            }}
          />
        )}

        </>}
      </main>

      <QuoteBar
        items={quote}
        setItems={setQuote}
        vehicle={{ vin: vin || registration?.vin, name: vehicleName ? splitVehicle(vehicleName).title : [registration?.brand, registration?.model].filter(Boolean).join(" ") }}
      />
      {showStats && <StatsModal onClose={() => setShowStats(false)} />}

    </div>
  );
}

function HintRow({ hints, setHints }) {
  return (
    <div className="hint-row">
      {HINT_FIELDS.map((f) => (
        <label key={f.key}>
          <span>{f.label}</span>
          <input
            type={f.type || "text"}
            placeholder={f.ph}
            value={hints[f.key] ?? ""}
            onChange={(e) =>
              setHints({ ...hints, [f.key]: f.key === "engine_code" ? e.target.value.toUpperCase() : e.target.value })
            }
          />
        </label>
      ))}
    </div>
  );
}

function Picker({ data, onPick }) {
  const rows = data?.ranked?.length
    ? data.ranked
    : (data?.candidates || []).map((name) => ({ name, reasons: [], conflicts: [], score: 0 }));
  const best = rows[0];
  const recommend = best?.strong_match && (rows.length === 1 || best.score - rows[1].score >= 2) ? best.name : null;
  return (
    <div className="picker">
      <p>{data?.message || "Birden fazla sürüm var."} Hangisi sizin aracınız?</p>
      <div className="options">
        {rows.map((r) => {
          const v = splitVehicle(r.name);
          return (
            <button key={r.name} className={`option ${r.name === recommend ? "rec" : ""}`} onClick={() => onPick(r.name)}>
              <div className="option-main">
                <strong>{v.title}</strong>
                <span>{v.details.join(" · ")}</span>
                {(r.reasons?.length > 0 || r.conflicts?.length > 0) && (
                  <span className="chips">
                    {r.reasons.map((x) => <em key={x} className="ok">✓ {x}</em>)}
                    {r.conflicts.map((x) => <em key={x} className="bad">✗ {x}</em>)}
                  </span>
                )}
              </div>
              {r.name === recommend && <span className="rec-badge">Önerilen</span>}
              <Icon name="chevron" size={18} />
            </button>
          );
        })}
      </div>
    </div>
  );
}
