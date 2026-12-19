import tempfile
import time
from datetime import date
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import UnidentifiedImageError
from pydantic import BaseModel

from src.models.vehicle import Vehicle, normalize_vin
from src.models.part import PartRequest
from src.storage.registrations import (
    PROJECT_ROOT,
    get_registration,
    list_registrations,
    ocr_accuracy_report,
    records_with_images,
    save_registration,
    set_ocr_measurement,
    update_registration,
)
from src.vehicle_detection.ocr import OcrUnavailable, read_registration
from src.vehicle_detection.registration import FIELD_LABELS_TR, RegistrationData, parse_registration
from src.parts_lookup.catalog import CatalogUnavailable, lookup_vehicle, search_parts
from src.parts_lookup.niken import NikenUnavailable, lookup_bulbs
from src.parts_sources import CategoryNotFound, VehicleNeedsSelection, fetch_category, list_categories


app = FastAPI(
    title="AutoPartsAI API",
    description="Automotive Spare Parts Workflow Automation System",
    version="0.1.0",
)


@app.get("/chat", response_class=FileResponse, include_in_schema=False)
def chat_page():
    return FileResponse(Path(__file__).with_name("chat.html"))


@app.get("/")
def root():
    return {
        "message": "Welcome to AutoPartsAI API",
        "status": "running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "AutoPartsAI"
    }


@app.post("/vehicles", response_model=Vehicle)
def create_vehicle(vehicle: Vehicle):
    # Araç bilgilerini doğrula ve geri döndür
    return vehicle


@app.get("/vehicles/lookup/{vin}", response_model=Vehicle)
def get_vehicle_by_vin(vin: str):
    # VIN biçimini doğrula ve yalnızca yerel sentetik demo kayıtlarında ara.
    try:
        normalized_vin = normalize_vin(vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    vehicle = lookup_vehicle(normalized_vin)
    if vehicle is None:
        raise HTTPException(
            status_code=404,
            detail="Bu VIN demo veri kümesinde bulunamadı. Şimdilik yalnızca sentetik test VIN'leri destekleniyor.",
        )
    return vehicle


@app.get("/parts/search")
def get_parts_by_vin(
    vin: str = Query(..., min_length=17, max_length=17),
    q: str | None = Query(default=None, min_length=1, max_length=100, description="İsteğe bağlı parça adı, kategorisi veya numarası"),
    candidate: str | None = Query(default=None, max_length=250),
    engine_code: str | None = Query(default=None, max_length=8, description="Ruhsattaki motor no harf öneki, ör. DCX"),
    power_kw: int | None = Query(default=None, ge=1, le=2000, description="Ruhsattaki motor gücü (kW)"),
    displacement_cc: int | None = Query(default=None, ge=50, le=20000, description="Silindir hacmi (cm³)"),
    fuel_type: str | None = Query(default=None, max_length=30),
    year: int | None = Query(default=None, ge=1900, le=2100),
):
    # VIN ile katalogda ara; varsa yerel araç bilgisini aday seçimine ipucu yap.
    try:
        normalized_vin = normalize_vin(vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        # Araç eşleşmesini sadece VIN belirler; q yalnızca bulunan parçaları filtreler.
        # Ruhsattan gelen motor bilgileri yalnızca Bosch sürüm seçimini kolaylaştırır.
        hints = {
            key: value
            for key, value in {
                "engine_code": engine_code.strip().upper() if engine_code else None,
                "power_kw": power_kw,
                "displacement_cc": displacement_cc,
                "fuel_type": fuel_type,
                "year": year,
            }.items()
            if value
        }
        result = search_parts(normalized_vin, q, vehicle_hint=hints or None, selected_candidate=candidate)
    except CatalogUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    if result.get("status") == "needs_hints":
        raise HTTPException(
            status_code=409,
            detail={
                "code": "needs_hints",
                "message": result["notice"],
                "candidates": [],
                "applied_filters": result.get("applied_filters", []),
                "vin": normalized_vin,
            },
        )
    if result.get("status") == "ambiguous":
        raise HTTPException(
            status_code=409,
            detail={
                "message": result["notice"],
                "candidates": result.get("candidates", []),
                "ranked": result.get("ranked"),
                "vin": normalized_vin,
            },
        )
    return result


@app.get("/parts/categories")
def get_part_categories():
    """Arayüzdeki parça butonları ve her birinin kaynakları (Bosch, Niken, Teknorot…)."""
    return list_categories()


@app.get("/parts/by-category/{key}")
def get_parts_by_category(
    key: str,
    vin: str = Query(..., min_length=17, max_length=17),
    engine_code: str | None = Query(default=None, max_length=8),
    power_kw: int | None = Query(default=None, ge=1, le=2000),
    displacement_cc: int | None = Query(default=None, ge=50, le=20000),
    fuel_type: str | None = Query(default=None, max_length=30),
    year: int | None = Query(default=None, ge=1900, le=2100),
    brand: str | None = Query(default=None, max_length=40),
    model: str | None = Query(default=None, max_length=60),
    type_code: str | None = Query(default=None, max_length=25, description="Ruhsattaki tipi (ör. 356)"),
):
    """Seçilen parça kategorisi için tüm kaynakların sonuçlarını döndürür.

    Bosch araması VIN başına bir kez yapılır ve önbelleğe alınır; sonraki butonlar
    önbellekten hızlı gelir. Araç sürümü belirsizse 409 döner (önce /parts/search ile seçilmeli).
    """
    try:
        normalized_vin = normalize_vin(vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    hints = {
        k: v for k, v in {
            "engine_code": engine_code.strip().upper() if engine_code else None,
            "power_kw": power_kw, "displacement_cc": displacement_cc, "fuel_type": fuel_type, "year": year,
        }.items() if v
    }
    try:
        return fetch_category(key, normalized_vin, hints=hints, brand=brand, model=model, year=year,
                              type_code=type_code)
    except CategoryNotFound as error:
        raise HTTPException(status_code=404, detail="Böyle bir parça kategorisi yok.") from error
    except VehicleNeedsSelection as error:
        raise HTTPException(status_code=409, detail={
            "code": error.result.get("status"),
            "message": error.result.get("notice"),
            "candidates": error.result.get("candidates", []),
            "ranked": error.result.get("ranked"),
            "vin": normalized_vin,
        }) from error


@app.get("/parts/cross-reference")
def get_cross_reference(code: str = Query(..., min_length=3, max_length=40, description="Bosch, OEM veya başka marka parça no")):
    """Bir parça numarasının TRW (ZF), Brembo ve Teknorot'taki muadillerini bulur."""
    from src.parts_lookup.crossref import cross_reference

    return cross_reference(code)


@app.get("/parts/repxpert/status")
def repxpert_status():
    """REPXPERT hesabı tanımlı mı, geçerli oturum anahtarı var mı (şifre döndürülmez)."""
    from src.parts_lookup.repxpert import status

    return status()


@app.post("/parts/repxpert/login")
def repxpert_login():
    """.env'deki REPXPERT hesabıyla oturum açar (anahtar data/ altında saklanır)."""
    from src.parts_lookup.repxpert import RepxpertUnavailable, login

    try:
        login()
    except RepxpertUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return {"ok": True}


class QuoteRequest(BaseModel):
    """Fiyat teklifi isteği: şaşe no, kategoriler ve (varsa) ruhsat bilgileri."""

    vin: str
    categories: list[str]
    brand: Optional[str] = None
    model: Optional[str] = None
    year: Optional[int] = None
    type_code: Optional[str] = None
    engine_code: Optional[str] = None
    power_kw: Optional[int] = None
    displacement_cc: Optional[int] = None
    fuel_type: Optional[str] = None


@app.get("/pricing/status")
def pricing_status():
    """Toptancı hesapları .env'de tanımlı mı (şifre döndürülmez)."""
    from src.pricing.suppliers import supplier_status

    suppliers = supplier_status()
    return {"suppliers": suppliers, "credentials_configured": any(s["configured"] for s in suppliers)}


@app.get("/pricing/search")
def pricing_search(code: str, supplier: str | None = None, fresh: bool = False):
    """Tek bir parça numarasının toptancı fiyatları (önbelleksiz denemek için fresh=true)."""
    from src.pricing.suppliers import SUPPLIERS, NoSupplierConfigured

    chosen = [s for s in SUPPLIERS if supplier in (None, s.id)]
    if not chosen:
        raise HTTPException(status_code=404, detail="Toptancı bulunamadı")
    out = {}
    for s in chosen:
        if not s.configured():
            out[s.id] = {"error": "hesap tanımlı değil"}
            continue
        try:
            out[s.id] = s.search([code], use_cache=not fresh)
        except Exception as error:  # noqa: BLE001
            out[s.id] = {"error": str(error)}
    return out


@app.post("/pricing/quote")
def pricing_quote(request: QuoteRequest):
    """Seçilen kategorilerdeki parçaların bayi fiyatlarını getirir (yazdırılabilir teklif için)."""
    from src.pricing.service import build_quote
    from src.pricing.suppliers import NoSupplierConfigured

    try:
        vin = normalize_vin(request.vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    hints = {k: v for k, v in {
        "engine_code": request.engine_code, "power_kw": request.power_kw,
        "displacement_cc": request.displacement_cc, "fuel_type": request.fuel_type, "year": request.year,
    }.items() if v}
    try:
        return build_quote(vin, request.categories, hints=hints, brand=request.brand, model=request.model,
                           year=request.year, type_code=request.type_code)
    except VehicleNeedsSelection as error:
        raise HTTPException(status_code=409, detail={"message": error.result.get("notice")}) from error
    except CategoryNotFound as error:
        raise HTTPException(status_code=404, detail="Böyle bir parça kategorisi yok.") from error
    except NoSupplierConfigured as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@app.get("/bulbs")
def get_bulbs(
    vehicle: str = Query(..., min_length=3, max_length=250, description="Bosch'ta seçilen araç sürümü"),
    year: int | None = Query(default=None, ge=1950, le=2100),
    body: str | None = Query(default=None, max_length=30, description="Niken kasa tipi, ör. Sedan / Station Wagon"),
):
    # Bosch'un araç adını Niken'in marka/model/yıl seçeneklerine çevirip ampul tiplerini getir.
    try:
        return lookup_bulbs(vehicle, year=year, body=body)
    except NikenUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@app.post("/part-requests", response_model=PartRequest)
def create_part_request(request: PartRequest):
    # Parça talebini doğrula ve geri döndür
    return request


# Bu puanın altındaki alanlar arayüzde "kontrol edin" olarak işaretlenir.
LOW_CONFIDENCE = 0.35


def _registration_response(record: dict[str, Any]) -> dict[str, Any]:
    """Kayıt + eski arayüzlerin beklediği araç alanları (brand, model, year, engine)."""
    data = RegistrationData(**{k: v for k, v in record.items() if k in RegistrationData.model_fields})
    engine = record.get("engine_description")
    if not engine and record.get("displacement_cc"):
        engine = f"{record['displacement_cc']} cm³"
    confidence = record.get("field_confidence") or {}
    return {
        "registration_id": record["id"],
        **{key: record.get(key) for key in (
            "vin", "engine_number", "engine_code", "plate", "brand", "trade_name", "type_code",
            "model_year", "first_registration_date", "registration_date", "vehicle_class",
            "body_type", "color", "displacement_cc", "power_kw", "fuel_type",
        )},
        "model": data.model,
        "year": record.get("model_year"),
        "engine": engine,
        "field_confidence": confidence,
        "field_source": record.get("field_source") or {},
        "missing_fields": record.get("missing_fields", []),
        # Kullanıcının onayladığı kayıtta "kontrol et" uyarısı gösterilmez.
        "low_confidence_fields": [] if record.get("confirmed") else sorted(
            key for key, value in confidence.items() if value < LOW_CONFIDENCE and record.get(key) not in (None, "")
        ),
        "field_labels": FIELD_LABELS_TR,
        "confirmed": record.get("confirmed", False),
        "image_path": record.get("image_path"),
        "created_at": record.get("created_at"),
    }


@app.post("/vehicles/upload-registration")
async def upload_registration(file: UploadFile = File(...)):
    """Ruhsat fotoğrafını okur, alanları ayrıştırır ve veritabanına kaydeder.

    Şaşe no okunamazsa yine kaydedilir ama 422 döner; kullanıcı eksik alanları
    PATCH /registrations/{id} ile düzeltebilir.
    """
    if file.content_type and not file.content_type.startswith("image/") and file.content_type != "application/octet-stream":
        raise HTTPException(status_code=400, detail="Lütfen bir görsel dosyası yükleyin (JPG, PNG, HEIC).")

    suffix = Path(file.filename or "").suffix.lower() or ".jpg"
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
            temp_file.write(await file.read())
            temp_path = Path(temp_file.name)

        # OCR yoğun işlemdir; olay döngüsünü kilitlememek için iş parçacığında çalıştır.
        started = time.perf_counter()
        ocr = await run_in_threadpool(read_registration, temp_path)
        data = parse_registration(ocr)
        record_id = save_registration(data, image_path=temp_path, original_filename=file.filename,
                                      ocr_text=ocr.text, ocr_seconds=round(time.perf_counter() - started, 2))
    except (UnidentifiedImageError, OSError) as error:
        raise HTTPException(status_code=422, detail=f"Görsel açılamadı: {error}") from error
    except OcrUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()
        await file.close()

    response = _registration_response(get_registration(record_id))
    if not data.vin:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Şaşe numarası okunamadı. Daha net, düz ve parlamasız bir fotoğraf deneyin "
                           "ya da şaşe numarasını elle girin.",
                "registration": response,
            },
        )
    return response


DATA_DIR = Path(__file__).resolve().parents[2] / "data"


@app.post("/registrations/from-data-folder")
async def read_registration_from_data_folder(request: Request, name: str = Query(..., max_length=120)):
    """Geliştirme kolaylığı: data/ klasöründeki bir ruhsat görselini okuyup kaydeder.

    Yalnızca bu bilgisayardan (127.0.0.1) gelen isteklere ve data/ içindeki dosya
    adlarına izin verir; toplu deneme ve yeniden okuma için kullanılır.
    """
    if not request.client or request.client.host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(status_code=403, detail="Bu uç nokta yalnızca yerel kullanım içindir.")
    path = (DATA_DIR / name).resolve()
    if path.parent != DATA_DIR.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="data/ klasöründe böyle bir görsel yok.")
    try:
        ocr = await run_in_threadpool(read_registration, path)
    except OcrUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    data = parse_registration(ocr)
    record_id = save_registration(data, image_path=path, original_filename=name, ocr_text=ocr.text)
    return _registration_response(get_registration(record_id))


class RegistrationUpdate(BaseModel):
    """Kullanıcının düzelttiği ruhsat alanları (yalnızca gönderilenler değişir)."""

    vin: Optional[str] = None
    engine_number: Optional[str] = None
    engine_code: Optional[str] = None
    plate: Optional[str] = None
    brand: Optional[str] = None
    trade_name: Optional[str] = None
    type_code: Optional[str] = None
    model_year: Optional[int] = None
    first_registration_date: Optional[date] = None
    registration_date: Optional[date] = None
    vehicle_class: Optional[str] = None
    body_type: Optional[str] = None
    color: Optional[str] = None
    displacement_cc: Optional[int] = None
    power_kw: Optional[int] = None
    fuel_type: Optional[str] = None


@app.get("/registrations/stats")
def get_registration_stats():
    """OCR başarım raporu: alan bazında okuma oranı ve (onaylı kayıtlara göre) doğruluk."""
    return ocr_accuracy_report()


@app.post("/registrations/evaluate")
def evaluate_ocr():
    """Kayıtlı tüm ruhsat görsellerini güncel OCR ile yeniden okur ve başarım raporunu döndürür.

    Kullanıcının onayladığı değerler doğru cevap kabul edilir; OCR geliştirildikçe bu uç nokta
    çalıştırılarak iyileşme ölçülebilir (regresyon testi gibi). Kayıtların alanları değişmez.
    """
    evaluated = 0
    for record in records_with_images():
        path = Path(record["image_path"])
        path = path if path.is_absolute() else PROJECT_ROOT / path
        if not path.exists():
            continue
        started = time.perf_counter()
        try:
            data = parse_registration(read_registration(path))
        except (OSError, UnidentifiedImageError, OcrUnavailable):
            continue
        set_ocr_measurement(record["id"], data, round(time.perf_counter() - started, 2))
        evaluated += 1
    return {"evaluated": evaluated, **ocr_accuracy_report()}


@app.get("/registrations")
def get_registrations(limit: int = Query(default=50, ge=1, le=500), vin: str | None = None):
    """Kaydedilen ruhsatları en yeniden eskiye listeler."""
    return [_registration_response(record) for record in list_registrations(limit=limit, vin=vin)]


@app.get("/registrations/{record_id}")
def get_registration_by_id(record_id: int, include_text: bool = False):
    record = get_registration(record_id, include_text=include_text)
    if record is None:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
    response = _registration_response(record)
    if include_text:
        response["ocr_text"] = record.get("ocr_text")
    return response


@app.patch("/registrations/{record_id}")
def patch_registration(record_id: int, changes: RegistrationUpdate):
    """Yanlış/eksik okunan alanları düzeltir ve kaydı onaylı işaretler."""
    payload = changes.model_dump(exclude_unset=True)
    if "vin" in payload and payload["vin"]:
        try:
            payload["vin"] = normalize_vin(payload["vin"].replace(" ", ""))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    record = update_registration(record_id, payload)
    if record is None:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
    return _registration_response(record)


# React arayüzünün derlenmiş hâli (frontend/dist) varsa aynı sunucudan /app adresinde yayınla;
# böylece ayrıca `npm run dev` çalıştırmak gerekmez.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/app", StaticFiles(directory=FRONTEND_DIST, html=True), name="app")
