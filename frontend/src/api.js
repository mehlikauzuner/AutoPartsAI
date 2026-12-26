// FastAPI uç noktalarıyla konuşan küçük yardımcılar.

function errorMessage(data, fallback) {
  const detail = data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join(" · ");
  if (detail?.message) return detail.message;
  return fallback;
}

export async function checkHealth() {
  try {
    const res = await fetch("/health");
    return res.ok;
  } catch {
    return false;
  }
}

export async function uploadRegistration(file) {
  const body = new FormData();
  body.append("file", file);
  const res = await fetch("/vehicles/upload-registration", { method: "POST", body });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const error = new Error(errorMessage(data, "Ruhsat okunamadı."));
    error.data = data; // 422'de kısmi okuma (detail.registration) gelir
    throw error;
  }
  return data;
}

/** Ruhsat kontrol ekranında düzeltilen alanları kaydeder ve kaydı onaylar. */
export async function updateRegistration(id, changes) {
  const res = await fetch(`/registrations/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const error = new Error(errorMessage(data, "Ruhsat düzeltmeleri kaydedilemedi."));
    error.data = data;
    throw error;
  }
  return data;
}

/** Arayüzdeki parça butonları (Ön takım, Filtre seti…) ve kaynakları. */
export async function getCategories() {
  const res = await fetch("/parts/categories");
  if (!res.ok) throw new Error("Parça kategorileri alınamadı.");
  return res.json();
}

/** Bir kategori için tüm kaynakların (Bosch, Niken, Teknorot…) sonuçları. */
export async function getCategoryParts(key, vin, { hints, brand, model, type_code, candidate } = {}) {
  const params = new URLSearchParams({ vin });
  if (candidate) params.set("candidate", candidate);
  for (const [k, v] of Object.entries({ ...(hints || {}), brand, model, type_code })) {
    if (v !== null && v !== undefined && String(v).trim() !== "") params.set(k, String(v).trim());
  }
  const res = await fetch(`/parts/by-category/${encodeURIComponent(key)}?${params}`);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Parçalar alınamadı."));
  return data;
}

/**
 * Bosch kataloğunda VIN ile arama.
 * Dönüş: { kind: "ok", data } | { kind: "ambiguous", candidates, message }
 */
export async function searchParts(vin, { candidate, q, hints } = {}) {
  const params = new URLSearchParams({ vin });
  if (candidate) params.set("candidate", candidate);
  if (q) params.set("q", q);
  // Ruhsattan gelen motor bilgileri: Bosch sürüm seçimine ipucu
  for (const [key, value] of Object.entries(hints || {})) {
    if (value !== null && value !== undefined && String(value).trim() !== "") {
      params.set(key, String(value).trim());
    }
  }
  const res = await fetch(`/parts/search?${params}`);
  const data = await res.json().catch(() => ({}));
  if (res.status === 409 && data.detail?.code === "needs_hints") {
    return { kind: "needs_hints", message: data.detail.message, applied: data.detail.applied_filters || [] };
  }
  if (res.status === 409 && data.detail?.candidates?.length) {
    return {
      kind: "ambiguous",
      candidates: data.detail.candidates,
      ranked: data.detail.ranked,
      applied: data.detail.applied_filters || [],
      unavailable: data.detail.unavailable_filters || [],
      message: data.detail.message,
    };
  }
  if (!res.ok) throw new Error(errorMessage(data, "Katalog araması başarısız oldu."));
  return { kind: "ok", data };
}

/** Niken: Bosch'ta seçilen araç için konum bazında ampul tipleri. */
export async function getBulbs(vehicle, { year, body } = {}) {
  const params = new URLSearchParams({ vehicle });
  if (year) params.set("year", String(year));
  if (body) params.set("body", body);
  const res = await fetch(`/bulbs?${params}`);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.status) throw new Error(errorMessage(data, "Ampul bilgisi alınamadı."));
  return data;
}

/** Parça numarasıyla çapraz referans (TRW, Brembo, Teknorot). */
export async function crossReference(code) {
  const res = await fetch(`/parts/cross-reference?${new URLSearchParams({ code })}`);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Çapraz referans alınamadı."));
  return data;
}

/** Son okunan ruhsatlar. */
export async function getRecentRegistrations(limit = 5) {
  const res = await fetch(`/registrations?limit=${limit}`);
  if (!res.ok) return [];
  return res.json();
}

/** Bir ruhsat kaydını ve sunucudaki görsel kopyasını siler. */
export async function deleteRegistration(id) {
  const res = await fetch(`/registrations/${id}`, { method: "DELETE" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Ruhsat silinemedi."));
  return data;
}

/** Tüm ruhsat geçmişini ve sunucudaki görsel kopyalarını siler. */
export async function deleteAllRegistrations() {
  const res = await fetch("/registrations", { method: "DELETE" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Ruhsat geçmişi silinemedi."));
  return data;
}

/** Ruhsat OCR başarım raporu. */
export async function getOcrStats() {
  const res = await fetch("/registrations/stats");
  if (!res.ok) throw new Error("İstatistik alınamadı.");
  return res.json();
}

/** Kayıtlı ruhsatları yeniden okuyup başarımı ölçer. */
export async function evaluateOcr() {
  const res = await fetch("/registrations/evaluate", { method: "POST" });
  if (!res.ok) throw new Error("Ölçüm yapılamadı.");
  return res.json();
}

/** Bayi hesabı tanımlı mı. */
export async function getPricingStatus() {
  const res = await fetch("/pricing/status");
  if (!res.ok) throw new Error("Fiyat durumu alınamadı.");
  return res.json();
}

/** Seçilen kategoriler için bayi fiyat teklifi. */
export async function getQuote(body) {
  const clean = Object.fromEntries(Object.entries(body).filter(([, v]) => v !== "" && v !== null && v !== undefined));
  for (const k of ["power_kw", "displacement_cc", "year"]) if (clean[k]) clean[k] = Number(clean[k]);
  const res = await fetch("/pricing/quote", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(clean),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(errorMessage(data, "Fiyatlar alınamadı."));
  return data;
}
