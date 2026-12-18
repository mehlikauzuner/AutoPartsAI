// Bosch kategorilerini ve parça adlarını kullanıcıya anlamlı "setler" hâlinde düzenler.
// Her set, Bosch kategori adına göre seçilir; set içindeki parçalar ad kalıplarıyla yuvalara dağıtılır.
// Bir parça ilk eşleşen yuvaya girer; hiçbir yuvaya uymayanlar "Diğer" altında kalır.

export const SETS = [
  {
    key: "bakim",
    title: "Bakım seti",
    subtitle: "Filtreler",
    icon: "filter",
    category: /filtre/i,
    slots: [
      { label: "Yağ filtresi", test: /yağ filtre|yag filtre|oil filter/i },
      { label: "Hava filtresi", test: /hava filtre|air filter/i },
      { label: "Yakıt filtresi", test: /yakıt filtre|yakit filtre|fuel/i },
      { label: "Polen filtresi", test: /iç kısım|ic kisim|polen|kabin|aktif karbon|iç hava/i },
    ],
  },
  {
    key: "fren",
    title: "Fren seti",
    subtitle: "Balata, disk, kampana",
    icon: "brake",
    category: /fren/i,
    slots: [
      { label: "Aşınma sensörü", test: /uyarı kontağı|uyari kontagi|aşınma|asinma/i },
      { label: "Balatalar", test: /balata/i },
      { label: "Diskler", test: /disk/i },
      { label: "Kampana / pabuç", test: /kampana|pabuç|pabuc/i },
      { label: "Fren hortumu", test: /hortum/i },
      { label: "Fren hidroliği", test: /hidrolik|hidrolig|sıvı|dot ?\d/i },
    ],
  },
  {
    key: "ontakim",
    title: "Ön takım",
    subtitle: "Rot, rotil, salıncak",
    icon: "steering",
    category: /ön takım|on takim|direksiyon|süspansiyon|suspansiyon/i,
    slots: [
      { label: "Rot başı", test: /rot (kolu )?başı|rot (kolu )?basi|rot ucu/i },
      { label: "Rot mili", test: /rot mili|rot kolu(?! başı)|eksenel/i },
      { label: "Rotil", test: /rotil|mafsal|taşıyıcı|tasiyici/i },
      { label: "Salıncak", test: /salıncak|salincak|kontrol kolu|denge kolu|yön kolu/i },
      { label: "Z rot / viraj demiri", test: /z.?rot|stabiliz|bağlantı çubu|baglanti cubu|viraj/i },
    ],
  },
  {
    key: "silecek",
    title: "Silecek",
    subtitle: "Ön ve arka silecekler",
    icon: "wiper",
    category: /silecek/i,
    slots: [
      { label: "Arka silecek", test: /arka|rear/i },
      { label: "Ön silecek seti", test: /set|ön|on cam|aerotwin/i },
    ],
  },
  {
    key: "ampul",
    title: "Ampuller",
    subtitle: "Far, sis, sinyal",
    icon: "bulb",
    category: /aydınlatma|aydinlatma|ampul/i,
    slots: [],
  },
];

export function buildSets(categories = []) {
  const used = new Set();
  const sets = SETS.map((def) => {
    const cats = categories.filter((c) => def.category.test(c.category));
    cats.forEach((c) => used.add(c.category));
    const parts = cats.flatMap((c) => c.parts);
    const slots = def.slots.map((s) => ({ label: s.label, parts: [] }));
    const other = [];
    for (const part of parts) {
      const i = def.slots.findIndex((s) => s.test.test(part.name));
      if (i >= 0) slots[i].parts.push(part);
      else other.push(part);
    }
    return { ...def, count: parts.length, slots, other };
  });
  const rest = categories.filter((c) => !used.has(c.category));
  return { sets, rest };
}
