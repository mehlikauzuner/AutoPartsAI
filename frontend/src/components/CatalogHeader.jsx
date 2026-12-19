import rotor from "../rotor.svg";

export default function CatalogHeader({ cross }) {
  return (
    <section className="intro">
      <h1>{cross ? "Muadil parça bul" : "Araç parçaları ara"}</h1>
      <p>{cross
        ? "OEM veya üretici koduyla TRW, Brembo ve Teknorot kataloglarında arayın."
        : "Şasi numarasıyla veya ruhsat fotoğrafıyla aracınızı tanımlayın."}</p>
      <img src={rotor} alt="" />
    </section>
  );
}
