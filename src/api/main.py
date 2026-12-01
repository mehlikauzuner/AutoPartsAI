import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from PIL import UnidentifiedImageError

from src.models.vehicle import Vehicle, normalize_vin
from src.models.part import PartRequest
from src.vehicle_detection.ocr import extract_text
from src.vehicle_detection.parser import extract_vehicle_info
from src.parts_lookup.catalog import CatalogUnavailable, lookup_vehicle, search_parts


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
):
    # VIN ile katalogda ara; varsa yerel araç bilgisini aday seçimine ipucu yap.
    try:
        normalized_vin = normalize_vin(vin)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        # Araç eşleşmesini sadece VIN belirler; q yalnızca bulunan parçaları filtreler.
        result = search_parts(normalized_vin, q, selected_candidate=candidate)
    except CatalogUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    if result.get("status") == "ambiguous":
        raise HTTPException(
            status_code=409,
            detail={
                "message": result["notice"],
                "candidates": result.get("candidates", []),
                "vin": normalized_vin,
            },
        )
    return result


@app.post("/part-requests", response_model=PartRequest)
def create_part_request(request: PartRequest):
    # Parça talebini doğrula ve geri döndür
    return request


@app.post("/vehicles/upload-registration", response_model=Vehicle)
async def upload_registration(file: UploadFile = File(...)):
    # Yüklenen dosyanın görsel olup olmadığını kontrol et
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Please upload an image file")

    temp_path = None

    try:
        # Görseli geçici bir dosyaya kaydet
        with tempfile.NamedTemporaryFile(suffix=".img", delete=False) as temp_file:
            temp_file.write(await file.read())
            temp_path = Path(temp_file.name)

        # Ruhsat görselindeki alanları OCR ile oku ve araç kaydına dönüştür.
        text = extract_text(str(temp_path))

        # Metinden araç bilgilerini çıkar ve doğrula
        vehicle = extract_vehicle_info(text)

        return vehicle

    except (ValueError, UnidentifiedImageError) as error:
        # Görsel okunamazsa veya araç bilgileri eksikse hata döndür
        raise HTTPException(status_code=422, detail=str(error))

    finally:
        # İşlem bitince geçici görsel dosyasını sil
        if temp_path and temp_path.exists():
            temp_path.unlink()

        await file.close()
