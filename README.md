# AutoPartsAI

AutoPartsAI is a Python/FastAPI prototype that reads vehicle information from registration document images and provides a starting point for spare parts requests.

## Current features

- Reads the full registration image with Turkish Tesseract OCR, then scans overlapping horizontal strips if required field labels are missing.
- Validates the Turkish 17-character VIN structure, rejects I/O/Q, and requires digits in the final four positions. Synthetic fixtures also use a computed 9th-position check digit.
- Searches the live Bosch Türkiye catalog using the VIN only, lists part names and numbers by category, and asks the customer to choose if the VIN returns multiple vehicle variants.
- Caches successful Bosch fitment results in a local SQLite database for seven days by default.
- Chat-style upload interface: `/chat`
- API documentation and interactive page: `/docs`
- Health check: `/health`
- API endpoints that validate vehicle and part-request data

Registration images and local vehicle fixtures are test data. Synthetic VINs are format/check-digit-correct test strings, not manufacturer-issued identities; Bosch may not recognize them as unique vehicles. Live Bosch results are retrieved through the public catalog website UI and may need adaptation if Bosch changes that UI. Bosch's part catalog does not provide stock or prices in this app.

## Requirements

- Python 3
- Playwright Chromium browser
- Tesseract OCR
- Tesseract Turkish language data (`tur`)

### macOS

Install Tesseract and its additional language data with Homebrew:

```bash
brew install tesseract tesseract-lang
```

Verify that Tesseract and the Turkish language data are available:

```bash
tesseract --version
tesseract --list-langs
```

The output should include `tur`. The base Homebrew Tesseract package includes English and orientation data; additional languages such as Turkish are provided by `tesseract-lang`. See the [Tesseract formula](https://formulae.brew.sh/formula/tesseract) and [additional language data formula](https://formulae.brew.sh/formula/tesseract-lang).

### Windows

1. Install Tesseract by following the [Windows instructions in the Tesseract installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html). The executable is commonly located at `C:\Program Files\Tesseract-OCR\tesseract.exe`.
2. If Turkish language data was not included during installation, download `tur.traineddata` from the [Tesseract language data files](https://tesseract-ocr.github.io/tessdoc/Data-Files.html) and place it in Tesseract's `tessdata` folder. This is commonly `C:\Program Files\Tesseract-OCR\tessdata`.
3. Reopen PowerShell and verify the installation:

```powershell
tesseract --version
tesseract --list-langs
```

The output should include `tur`. If the Tesseract installation folder is not on `PATH`, configure the executable path as described below.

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

## Configure the Tesseract path (if needed)

No `.env` file is needed if `tesseract --version` works in your terminal and Tesseract is available on `PATH`.

If it is not on `PATH`, copy `.env.example` to `.env` and uncomment the `TESSERACT_CMD` line for your operating system. Update the path if Tesseract is installed elsewhere.

To find the Tesseract path on macOS:

```bash
which tesseract
```

Keep `.env` in the project root, next to `requirements.txt`.

## Run the application

With the virtual environment active, run this command from the project folder:

```bash
uvicorn src.api.main:app --reload
```

Open these addresses in your browser:

- Chat interface: <http://127.0.0.1:8000/chat>
- API documentation: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/health>

On the chat page, select a registration image and click **Gönder**. The extracted vehicle details appear in the conversation. If some fields cannot be read, try a clearer, straight-on image and review the results.

Stop the server with `Ctrl+C` in the terminal.

## API endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | API status message |
| `GET` | `/health` | Health check |
| `GET` | `/chat` | Chat interface |
| `POST` | `/vehicles` | Validates and returns vehicle information |
| `GET` | `/vehicles/lookup/{vin}` | Resolves one of the synthetic demo VINs |
| `POST` | `/part-requests` | Validates and returns a part request |
| `GET` | `/parts/search?vin=...` | Searches Bosch using VIN only and returns products grouped by category; optional `q` filters results and `candidate` selects a returned vehicle variant |
| `POST` | `/vehicles/upload-registration` | Processes a registration image with OCR |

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
src/api/                 FastAPI endpoints and chat interface
src/models/              Vehicle and part-request models
src/vehicle_detection/   OCR and registration-field parsing
src/parts_lookup/        Bosch web adapter and SQLite fitment cache
src/pricing/             Pricing module (not implemented yet)
src/cross_reference/     Part cross-reference module (not implemented yet)
src/warehouse/           Warehouse module (not implemented yet)
data/                    Local test images (ignored by Git)
tests/                   API and model tests
```

## VIN-to-Bosch flow

Open `/chat` and upload a registration image or enter a VIN. The API sends only the VIN to Bosch's public vehicle search and returns parts grouped by catalog category. If Bosch returns several vehicle variants for that VIN, the chat asks the user to select one before showing parts. OCR vehicle details are displayed to the user but are not sent as fitment hints.

VIN checks follow Turkey's adopted vehicle rules, not U.S. WMI-prefix logic. The app checks the 17-character Turkish VIN structure (including the final four numeric positions and exclusion of I/O/Q) and can verify the ninth-position check digit using the Turkish AB/2021/535 formula. Since VIN alone does not establish vehicle category or first-registration date, lookup accepts legacy VINs where the check-digit requirement may not apply. Synthetic fixtures calculate that digit, but are not manufacturer-issued VINs and do not establish legal identity.

The submitted VIN is sent to Bosch to perform the fitment search. Temporary browser or network errors are retried once; a VIN with no catalog fitment is not retried. Successful results are cached in `data/autoparts_cache.sqlite3` (ignored by Git), keyed by a SHA-256 digest so the raw VIN is not written into the cache database. `AUTOPARTS_CACHE_TTL_HOURS` controls when fitment is refreshed (default 168 hours). Set `AUTOPARTS_CACHE_DB` to move the database. The catalog URL is configured in `src/parts_lookup/catalog.py`.
