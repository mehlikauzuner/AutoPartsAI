import { useRef, useState } from "react";
import { cleanVin, vinProblem } from "../vin.js";

export default function VehicleInput({ vin, onVinChange, onUpload, onSearch, loading, children }) {
  const fileRef = useRef(null);
  const [dragOver, setDragOver] = useState(false);
  const [preview, setPreview] = useState(null);
  const cleaned = cleanVin(vin);
  const problem = cleaned ? vinProblem(cleaned) : null;

  function handleFile(file) {
    if (!file) return;
    setPreview(URL.createObjectURL(file));
    onUpload(file);
  }

  return (
    <div className="vehicle-input">
      <h2>1. Araç bilgisi</h2>

      <div
        className={`dropzone ${dragOver ? "over" : ""}`}
        onClick={() => fileRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          handleFile(e.dataTransfer.files?.[0]);
        }}
      >
        {preview ? (
          <img src={preview} alt="Ruhsat önizleme" />
        ) : (
          <>
            <strong>Ruhsat fotoğrafı yükleyin</strong>
            <span>Sürükleyip bırakın veya tıklayın</span>
          </>
        )}
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          hidden
          onChange={(e) => handleFile(e.target.files?.[0])}
        />
      </div>

      <div className="or">veya</div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSearch();
        }}
      >
        <label htmlFor="vin">Şasi numarası</label>
        <input
          id="vin"
          className="vin"
          value={vin}
          onChange={(e) => onVinChange(e.target.value.toUpperCase())}
          placeholder="WVWZZZ3CZFE504355"
          maxLength={25}
          autoComplete="off"
          spellCheck={false}
        />
        <div className="vin-meta">
          <span className={problem ? "bad" : cleaned ? "good" : ""}>
            {cleaned ? problem || "Biçim geçerli" : "17 karakter, I/O/Q yok"}
          </span>
          <span>{cleaned.length}/17</span>
        </div>
        {children}
        <button type="submit" disabled={!!loading || !!problem || !cleaned}>
          {loading === "bosch" ? "Aranıyor…" : "Bosch ile aracı doğrula"}
        </button>
      </form>
    </div>
  );
}
