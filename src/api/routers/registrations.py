"""Ruhsat fotoğrafı yükleme, OCR değerlendirme ve kayıt düzeltme uç noktaları."""

from __future__ import annotations

import tempfile
import time
from datetime import date
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import UnidentifiedImageError
from pydantic import BaseModel

from src.models.vehicle import normalize_vin
from src.storage.registrations import (
    PROJECT_ROOT,
    clear_registrations,
    delete_registration,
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

router = APIRouter()

# Bu puanın altındaki alanlar arayüzde "kontrol edin" olarak işaretlenir.
LOW_CONFIDENCE = 0.35

DATA_DIR = PROJECT_ROOT / "data"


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


def _registration_response(record: dict[str, Any]) -> dict[str, Any]:
    """Kayıt + eski arayüzlerin beklediği araç alanları (brand, model, year, engine)."""
    data = RegistrationData(**{k: v for k, v in record.items() if k in RegistrationData.model_fields})
    engine = record.get("engine_description")
    if not engine and record.get("displacement_cc"):
        engine = f"{record['displacement_cc']} cm³"
    confidence = record.get("field_confidence") or {}
    return {
        "registration_id": record["id"],
        **{
            key: record.get(key)
            for key in (
                "vin",
                "engine_number",
                "engine_code",
                "plate",
                "brand",
                "trade_name",
                "type_code",
                "model_year",
                "first_registration_date",
                "registration_date",
                "vehicle_class",
                "body_type",
                "color",
                "displacement_cc",
                "power_kw",
                "fuel_type",
            )
        },
        "model": data.model,
        "year": record.get("model_year"),
        "engine": engine,
        "field_confidence": confidence,
        "field_source": record.get("field_source") or {},
        "missing_fields": record.get("missing_fields", []),
        # Kullanıcının onayladığı kayıtta "kontrol et" uyarısı gösterilmez.
        "low_confidence_fields": (
            []
            if record.get("confirmed")
            else sorted(
                key
                for key, value in confidence.items()
                if value < LOW_CONFIDENCE and record.get(key) not in (None, "")
            )
        ),
        "field_labels": FIELD_LABELS_TR,
        "confirmed": record.get("confirmed", False),
        "image_path": record.get("image_path"),
        "created_at": record.get("created_at"),
    }


@router.post("/vehicles/upload-registration")
async def upload_registration(file: UploadFile = File(...)):
    """Ruhsat fotoğrafını okur, alanları ayrıştırır ve veritabanına kaydeder.

    Şaşe no okunamazsa yine kaydedilir ama 422 döner; kullanıcı eksik alanları
    PATCH /registrations/{id} ile düzeltebilir.
    """
    if (
        file.content_type
        and not file.content_type.startswith("image/")
        and file.content_type != "application/octet-stream"
    ):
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
        record_id = save_registration(
            data,
            image_path=temp_path,
            original_filename=file.filename,
            ocr_text=ocr.text,
            ocr_seconds=round(time.perf_counter() - started, 2),
        )
    except (UnidentifiedImageError, OSError) as error:
        raise HTTPException(status_code=422, detail=f"Görsel açılamadı: {error}") from error
    except OcrUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()
        await file.close()

    record = get_registration(record_id)
    if record is None:
        raise HTTPException(status_code=500, detail="Kayıt oluşturulamadı.")
    response = _registration_response(record)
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


@router.post("/registrations/from-data-folder")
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
    record = get_registration(record_id)
    if record is None:
        raise HTTPException(status_code=500, detail="Kayıt oluşturulamadı.")
    return _registration_response(record)


@router.get("/registrations/stats")
def get_registration_stats():
    """OCR başarım raporu: alan bazında okuma oranı ve (onaylı kayıtlara göre) doğruluk."""
    return ocr_accuracy_report()


@router.post("/registrations/evaluate")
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


@router.get("/registrations")
def get_registrations(limit: int = Query(default=50, ge=1, le=500), vin: str | None = None):
    """Kaydedilen ruhsatları en yeniden eskiye listeler."""
    return [_registration_response(record) for record in list_registrations(limit=limit, vin=vin)]


@router.delete("/registrations")
def delete_all_registrations():
    """Tüm ruhsat kayıtlarını ve saklanan görsel kopyalarını siler."""
    return {"deleted": clear_registrations()}


@router.delete("/registrations/{record_id}")
def delete_registration_by_id(record_id: int):
    """Bir ruhsat kaydını ve saklanan görsel kopyasını siler."""
    if not delete_registration(record_id):
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
    return {"deleted": record_id}


@router.get("/registrations/{record_id}")
def get_registration_by_id(record_id: int, include_text: bool = False):
    record = get_registration(record_id, include_text=include_text)
    if record is None:
        raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
    response = _registration_response(record)
    if include_text:
        response["ocr_text"] = record.get("ocr_text")
    return response


@router.patch("/registrations/{record_id}")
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
