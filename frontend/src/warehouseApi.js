// Depo (raf ve stok) uç noktaları.

async function call(url, options = {}) {
  const res = await fetch(url, {
    ...options,
    headers: options.body ? { "Content-Type": "application/json" } : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join(" · ") : "Depo isteği başarısız.");
  }
  return data;
}

export const getLayout = () => call("/warehouse/layout");
export const setLayout = (rack_count, levels, slots) =>
  call("/warehouse/layout", { method: "PUT", body: JSON.stringify({ rack_count, levels, slots }) });
export const renameRack = (id, name) => call(`/warehouse/racks/${id}`, { method: "PATCH", body: JSON.stringify({ name }) });
export const listStock = (q = "", { low = false } = {}) => {
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (low) params.set("low", "true");
  const qs = params.toString();
  return call(`/warehouse/items${qs ? `?${qs}` : ""}`);
};
export const moveStock = (id, loc) =>
  call(`/warehouse/items/${id}/move`, { method: "POST", body: JSON.stringify({ rack_id: loc.rack_id, level: loc.level, slot: loc.slot }) });
export const getMovements = (limit = 30) => call(`/warehouse/movements?limit=${limit}`);
export const emptySlot = () => call("/warehouse/empty-slot");
export const findBarcode = (code) => call(`/warehouse/barcode/${encodeURIComponent(code)}`);
export const addStock = (item) => call("/warehouse/items", { method: "POST", body: JSON.stringify(item) });
export const updateStock = (id, changes) => call(`/warehouse/items/${id}`, { method: "PATCH", body: JSON.stringify(changes) });
export const deleteStock = (id) => call(`/warehouse/items/${id}`, { method: "DELETE" });
export const matchStock = (codes) => call("/warehouse/match", { method: "POST", body: JSON.stringify({ codes }) });

/** Kodları karşılaştırmak için: büyük harf, yalnız harf ve rakam (sunucudaki normalize_code ile aynı). */
export const normCode = (code) => (code || "").toUpperCase().replace(/İ/g, "I").replace(/[^0-9A-Z]/g, "");

/** Bir parçanın depoda eşleşen ürünleri (OEM, çapraz veya parça numarasıyla). */
export function stockFor(part, matches) {
  if (!matches) return [];
  const codes = [part.part_number, ...(part.oem || []), ...(part.cross || [])].map(normCode).filter(Boolean);
  const seen = new Map();
  for (const c of codes) for (const it of matches[c] || []) seen.set(it.id, it);
  return [...seen.values()];
}

export const shortLocation = (it) => `${it.rack_name} · K${it.level} · G${it.slot}`;

/** Stok listesini Excel'in açabileceği CSV dosyası olarak indirir (Türkçe karakterler için BOM, ayraç ";"). */
export function downloadStockCsv(items) {
  const head = ["Ürün", "Marka", "OEM / parça no", "Barkod", "Adet", "Kritik stok", "Raf", "Kat", "Göz", "Not"];
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const rows = items.map((it) => [it.name, it.brand, it.oem, it.barcode, it.qty, it.min_qty || "", it.rack_name, it.level, it.slot, it.note]);
  const csv = "\ufeff" + [head, ...rows].map((r) => r.map(esc).join(";")).join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `depo-stok-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}
