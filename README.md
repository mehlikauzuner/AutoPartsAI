# AutoPartsAI

AutoPartsAI is a Python/FastAPI prototype that reads vehicle information from registration document images and provides a starting point for spare parts requests.

## Current features

- Reads real Turkish registration photos (ruhsat) with RapidOCR (PaddleOCR models on ONNX Runtime): finds the document, corrects perspective, reads several preprocessed variants and votes per field.
- Extracts chassis no (VIN), engine no, plate, brand, trade name, type, model year, registration dates, vehicle class, body type, colour, displacement, power and fuel type, each with a confidence score. VIN OCR errors are corrected (O/0, I/1, digit-only last four), the brand falls back to the VIN manufacturer code, and the engine code is derived from the engine number when its structure is clear.
- Saves every read registration to SQLite (`data/autoparts.sqlite3`) with a copy of the image in `data/registrations/`. The user reviews and corrects the extracted fields before starting the vehicle search. The recent registrations list shows the latest record per vehicle.
- Validates the Turkish 17-character VIN structure, rejects I/O/Q, and requires digits in the final four positions. Synthetic fixtures also use a computed 9th-position check digit.
- Searches the live Bosch Türkiye catalog by VIN, applies available vehicle filters when needed, lists identified parts by category, and asks the user to select a vehicle variant if the match remains ambiguous.
- Caches successful Bosch fitment results in a local SQLite database for seven days by default.
- Searches vehicle-specific floor mats and trunk liners in the Rizline catalog by brand, model and year.
- Displays common catalog part names in Turkish and supports equivalent-part searches by part number.
- Matches wholesaler results against the exact product or OEM number so unrelated search rows are excluded.
- Shows indicative market price ranges when no live wholesaler offer is available.
- Keeps the selected-parts quote list in browser storage; it can be printed, downloaded as CSV for Excel or opened as an email draft in the user's mail application.
- Lets the user delete one or all saved registration records from the recent registrations list.
- Chat-style upload interface: `/chat`
- API documentation and interactive page: `/docs`
- Health check: `/health`
- API endpoints that validate vehicle and part-request data

Registration images and local vehicle fixtures are test data. Synthetic VINs are format/check-digit-correct test strings, not manufacturer-issued identities; Bosch may not recognize them as unique vehicles. Live Bosch results are retrieved through the public catalog website UI and may need adaptation if Bosch changes that UI. Bosch's part catalog does not provide stock or prices in this app.

## Requirements

- Python 3
- Node.js 18 or newer (React frontend)
- Playwright Chromium browser
- Python packages in `requirements.txt` (RapidOCR, ONNX Runtime and OpenCV are installed by pip; no separate OCR program is needed)

## Set up the Python environment

Open Terminal or PowerShell in the `AutoPartsAI` project folder, the folder that contains `requirements.txt`.

### macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium
```

### Windows PowerShell

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
```

If PowerShell prevents activation, open Command Prompt and run:

```bat
.venv\Scripts\activate.bat
```

## Run the application

Build the React frontend from the project folder before the first launch:

```bash
cd frontend
npm ci
npm run build:app
cd ..
```

With the virtual environment active, start the API from the project folder:

```bash
uvicorn src.api.main:app --reload
```

Open these addresses in your browser:

- **Main screen: <http://127.0.0.1:8000/app/>** — enter a VIN or upload a registration photo, then pick part categories (front axle, filter set, wiper set, brakes, bulbs, battery, vehicle-specific floor mats and trunk liners). Served from `frontend/dist`; rebuild it with `cd frontend && npm run build:app` after changing the React code.
- Chat interface: <http://127.0.0.1:8000/chat>
- API documentation: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/health>

On the main page (`/app`), upload a registration photo, review and correct the extracted fields, then confirm to start the vehicle lookup. The chat page (`/chat`) remains available as a simpler upload interface.

Stop the server with `Ctrl+C` in the terminal.

## React frontend

A React (Vite) interface lives in `frontend/`. It uses the same FastAPI endpoints: registration upload, Bosch VIN verification with variant selection, and parts grouped by category with search.

After a registration photo is read, the main screen shows the photo beside an editable field review. The user confirms the VIN and other readable details before the app starts the Bosch vehicle lookup; low-confidence and missing fields are marked for review.

Requirements: [Node.js](https://nodejs.org) 18 or newer (`brew install node` on macOS).

Run the API first (see above), then in a second terminal:

```bash
cd frontend
npm install        # first time only
npm run dev
```

Open <http://localhost:5173>. During development Vite forwards `/parts`, `/vehicles`, `/health`, `/bulbs`, `/registrations` and `/pricing` requests to `http://127.0.0.1:8000`, so no CORS setup is needed.

## System flow

```text
Registration photo ──► OCR (RapidOCR, multiple image variants) ──► field parser (VIN, engine no, brand, type…)
        │                                                             │
        └──────────────► saved to SQLite (data/autoparts.sqlite3) ◄───┘  ── user corrections = ground truth
                                                                         └► OCR accuracy report
VIN + registration hints ──► Bosch catalog (vehicle fitment, part numbers)
        ├─ Front axle ─► Teknorot API (brand/model/chassis code → products, OEM and cross codes)
        ├─ Brakes ─────► Bosch numbers ─► ZF/TRW and Brembo cross reference
        ├─ Bulbs ──────► Niken (bulb type per position)
        ├─ Filters, wipers, battery ─► Bosch
        └─ Floor mats, trunk liners ─► Rizline (brand/model/year)
Found parts ──► wholesaler prices (YKS, Güngör B2B; by OEM / Bosch number) ──► cheapest in-stock offer ──► printable price quote
Selected parts ──► quote list (CSV/Excel export, print/PDF, email draft)
```

## Data sources

| Source | What it provides | How |
| --- | --- | --- |
| Teknorot catalog | Front axle parts (tie rod ends, ball joints, control arms…) with OEM and cross codes; matched by brand, trade name and the registration's type code (chassis code) | Plain HTTP JSON API, cached 7 days |
| ZF Aftermarket (TRW, Lemförder, Sachs) | Equivalent of a Bosch / OEM number | Plain HTTP JSON, cached 30 days |
| Brembo | Equivalent brake pads / discs for a Bosch / OEM number | Plain HTTP (server-rendered page), cached 30 days |
| Bosch Türkiye catalog | Vehicle identification from VIN; filters, brakes, wipers, bulbs and front-axle parts (part numbers) | Playwright, one lookup per user request, cached 7 days |
| Niken "Ampulümü Bul" | Bulb type per position (low/high beam, fog, signal…) | Plain HTTP (`get_models.php`, `get_years.php`, `get_bulbs.php`), cached 30 days |
| Rizline | Vehicle-specific floor mats and trunk liners with product codes, links and available price and year information | HTTP search and product pages, cached 7 days for successful results |

When the VIN alone returns too many Bosch vehicles, the app fills Bosch's own **Güç (kW)**, **Yakıt tipi** and **Yıl** filters from the registration details. If it still cannot narrow the list, `/parts/search` answers 409 with `code: "needs_hints"` and the UI asks for engine details.

`GET /bulbs?vehicle=<Bosch vehicle name>&year=2015` maps the Bosch name (brand, model, body such as *Variant* → *Station Wagon*) to Niken's brand/model/year range. If the body type is unknown and bulbs differ by body, it returns `status: "ambiguous"` with each body's bulbs.

Sources not used: sileceksepeti.com uses Cloudflare bot protection, so wipers come from the Bosch catalog instead. Content from these sites is for this non-commercial prototype; check each provider's terms before any commercial use.

## Wholesaler (toptancı) module

After the parts are found, the app looks up each part's OEM number (Teknorot) or Bosch number in the B2B sites of the configured wholesalers. Results are matched against the product or OEM number, then merged; the cheapest in-stock offer is suggested with its wholesaler and depot or branch. If no live offer is found, an indicative sector price range may be shown. The quote can be edited (brand, quantity, include/exclude) and printed or saved as PDF.

| Wholesaler | Site | Status |
| --- | --- | --- |
| YKS Otomotiv | b2b.yksoto.com (Eryaz) | Active: special price, discount, depot stock |
| Güngör Otomotiv | b4b.gungorotomotiv.net (Eryaz) | Active: special price from the product window, discount, depot stock |
| Dinamik Otomotiv | bayi.adaoto.com.tr | Disabled: the site's firewall rejects automated logins |
| Oto İsmail | b2b.otoismail.com.tr | Disabled: the login requires a human security check |

Accounts live only in `.env` (see `.env.example`, e.g. `YKS_MUSTERI_KODU`, `YKS_KULLANICI`, `YKS_SIFRE`); `.env` is ignored by Git and re-read on every request. Special prices are treated as excluding VAT and 20% VAT is added for comparison. The adapters only search; they never touch the cart or orders. When a site's layout changes, a screenshot of the failing step is saved to `data/debug/`.

**Adding a wholesaler:** write `src/pricing/<name>.py` with `credentials_configured()` and `search_prices(codes)` returning, per code, offers with `supplier`, `stock_code`, `brand`, `name`, `price_with_vat` and `in_stock_at`, then add one `Supplier(...)` line to `SUPPLIERS` in `src/pricing/suppliers.py`. For another Eryaz-based site, adding an `EryazSite(...)` definition in `eryaz.py` is enough. Do not bypass a site's bot protection; ask the wholesaler for API access instead.

## API endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | API status message |
| `GET` | `/health` | Health check |
| `GET` | `/chat` | Chat interface |
| `POST` | `/vehicles` | Validates and returns vehicle information |
| `GET` | `/vehicles/lookup/{vin}` | Resolves one of the synthetic demo VINs |
| `POST` | `/part-requests` | Validates and returns a part request |
| `GET` | `/parts/search?vin=...` | Searches Bosch by VIN and optional vehicle hints; optional `q` filters results and `candidate` selects a returned vehicle variant |
| `GET` | `/parts/cross-reference?code=...` | Equivalent parts for any Bosch / OEM / competitor number from ZF (TRW, Lemförder), Brembo and Teknorot |
| `GET` | `/registrations/stats` | OCR performance: per-field read rate and accuracy against user-confirmed values |
| `POST` | `/registrations/evaluate` | Re-reads every saved registration image with the current OCR and recomputes the performance report |
| `GET` | `/pricing/status` | Which wholesaler accounts are configured in `.env` (passwords are never returned) |
| `POST` | `/pricing/quote` | Prices from every configured wholesaler for the parts of the selected categories; per part, the cheapest in-stock offer is suggested with wholesaler and depot |
| `GET` | `/pricing/search?code=...` | Prices of one part number from every wholesaler (`supplier=yks` for one, `fresh=true` skips the 12 h cache) |
| `GET` | `/parts/categories` | Part category buttons and the sources behind each (Bosch, Niken, Teknorot, Rizline) |
| `GET` | `/parts/by-category/{key}?vin=...` | Results of one category from all of its sources; Bosch is searched once per VIN and cached |
| `GET` | `/bulbs?vehicle=...&year=...` | Bulb types per position from Niken for a Bosch vehicle name |
| `POST` | `/vehicles/upload-registration` | Reads a registration photo, saves it and returns all fields with confidence scores (422 with the partial record if the VIN cannot be read) |
| `GET` | `/registrations` | Lists the latest saved registration per vehicle (newest first, optional `vin` filter) |
| `GET` | `/registrations/{id}` | One saved registration (`include_text=true` adds the masked OCR text) |
| `PATCH` | `/registrations/{id}` | Corrects fields of a saved registration and marks it confirmed |
| `DELETE` | `/registrations/{id}` | Deletes one saved registration and its stored image |
| `DELETE` | `/registrations` | Deletes all saved registrations and their stored images |

See `/docs` for request and response examples.

## Run the tests

Activate the virtual environment first.

**macOS:**

```bash
python3 -m pytest
```

**Windows PowerShell:**

```powershell
python -m pytest
```

## Project structure

```text
config/                  Application configuration
frontend/                React catalog, registration review and quote interface
src/api/                 FastAPI endpoints and chat interface
src/models/              Vehicle and part-request models
src/vehicle_detection/   OCR (ocr.py), registration-field parsing (registration.py), VIN rules, WMI brands
src/storage/             SQLite storage for read registrations
src/parts_sources/       Part categories (categories.py) and their data sources (sources.py); add new sites here
src/pricing/             Wholesaler module: suppliers.py (registry), eryaz.py (YKS, Güngör), service.py (quote builder)
src/parts_lookup/        Bosch, Niken, Teknorot adapters, cross reference and SQLite fitment cache
src/warehouse/           Warehouse module (not implemented yet)
data/                    Local test images (ignored by Git)
tests/                   API and model tests
```

## VIN-to-Bosch flow

Open `/app/` and upload a registration image or enter a VIN. After an uploaded registration is reviewed, the API searches Bosch's public vehicle catalog by VIN and returns parts grouped by catalog category. When Bosch returns several variants, available power, fuel type and year filters can narrow the results. Registration engine details (engine code from the engine number prefix, power in kW, displacement, fuel type and model year) are also used to rank the variants (`src/parts_lookup/matching.py`). A variant is selected automatically only when a strong signal (engine code or kW) matches and it clearly outranks the others; otherwise the user picks from the ranked list, and an automatic choice can always be changed. These details are supplied through optional `/parts/search` query parameters (`engine_code`, `power_kw`, `displacement_cc`, `fuel_type`, `year`).

VIN checks follow Turkey's adopted vehicle rules, not U.S. WMI-prefix logic. The app checks the 17-character Turkish VIN structure (including the final four numeric positions and exclusion of I/O/Q) and can verify the ninth-position check digit using the Turkish AB/2021/535 formula. Since VIN alone does not establish vehicle category or first-registration date, lookup accepts legacy VINs where the check-digit requirement may not apply. Synthetic fixtures calculate that digit, but are not manufacturer-issued VINs and do not establish legal identity.

The submitted VIN is sent to Bosch to perform the fitment search. Temporary browser or network errors are retried once; a VIN with no catalog fitment is not retried. Successful results are cached in `data/autoparts_cache.sqlite3` (ignored by Git), keyed by a SHA-256 digest so the raw VIN is not written into the cache database. `AUTOPARTS_CACHE_TTL_HOURS` controls when fitment is refreshed (default 168 hours). Set `AUTOPARTS_CACHE_DB` to move the database. The catalog URL is configured in `src/parts_lookup/catalog.py`.
