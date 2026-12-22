from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.api.routers import parts, pricing, registrations, vehicles, warehouse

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
        "status": "running",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "AutoPartsAI",
    }


app.include_router(vehicles.router)
app.include_router(parts.router)
app.include_router(pricing.router)
app.include_router(registrations.router)
app.include_router(warehouse.router)

# React arayüzünün derlenmiş hâli (frontend/dist) varsa aynı sunucudan /app adresinde yayınla;
# böylece ayrıca `npm run dev` çalıştırmak gerekmez.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/app", StaticFiles(directory=FRONTEND_DIST, html=True), name="app")
