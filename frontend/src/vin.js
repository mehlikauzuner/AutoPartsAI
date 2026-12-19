// İstemci tarafında hızlı VIN ön kontrolü (asıl doğrulama sunucuda yapılır).
export function cleanVin(raw) {
  return (raw || "").replace(/[\s\-_.]/g, "").toUpperCase();
}

export function vinProblem(vin) {
  if (!vin) return "Şaşe numarası girin.";
  if (vin.length !== 17) return `17 karakter olmalı (şu an ${vin.length}).`;
  if (/[IOQ]/.test(vin)) return "I, O ve Q harfleri şaşe numarasında kullanılmaz.";
  if (!/^[A-HJ-NPR-Z0-9]{17}$/.test(vin)) return "Geçersiz karakter var.";
  return null;
}
