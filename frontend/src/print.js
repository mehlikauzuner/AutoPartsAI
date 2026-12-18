// Sayfanın yalnızca bir bölümünü yazdırır (fiyat teklifi ya da teklif listesi).
export function printSection(name) {
  document.body.dataset.print = name;
  const done = () => {
    delete document.body.dataset.print;
    window.removeEventListener("afterprint", done);
  };
  window.addEventListener("afterprint", done);
  window.print();
}
