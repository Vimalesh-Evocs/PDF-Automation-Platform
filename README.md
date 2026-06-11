# PDF Automation Platform V2

![Deployment](https://img.shields.io/badge/deployment-Streamlit%20Cloud-c7252d)
![Python](https://img.shields.io/badge/python-3.10%2B-0d5c4b)
![License](https://img.shields.io/badge/license-internal-17130f)
![Build](https://img.shields.io/badge/build-local%20verified-3057a6)

An AI-powered PDF automation workbench built with Streamlit. V2 upgrades the original utility console into a document intelligence platform with authentication, upload preview, friendly validation, SQLite job history, batch processing, richer PDF operations, offline AI extraction, analytics, and a FastAPI reference layer.

## Features

- Template-based PDF generation with a visual gallery, dynamic fields, themes, headers, footers, styling, logos, and live preview.
- MS Office-style template editor controls for page size, orientation, margins, typography, alignment, colors, accent bars, page numbers, and generated-PDF optimization.
- PDF preview after upload with first-page rendering, thumbnails, page count, file size, PDF version, encryption state, and locked/unlocked status.
- Smart validation for unsupported, oversized, corrupt, empty, image, Word, and password-protected files.
- Full suite-style operation catalog:
  - Organize PDF: merge, split, remove pages, extract pages, organize/reorder pages, scan/image to PDF.
  - Optimize PDF: compress, repair, OCR.
  - Convert to PDF: JPG/image, Word, PowerPoint, Excel, HTML, text, and template generation.
  - Convert from PDF: PDF to JPG/PNG, Word, PowerPoint/PPT, Excel, HTML, text, and archival PDF.
  - Edit PDF: rotate, add page numbers, add text/image watermark, crop, edit text overlays, and form layouts.
  - PDF security: unlock, protect, sign, redact, and compare PDFs.
  - PDF intelligence: AI summary, chat, classification, metadata extraction, and glossary-based translation drafts.
- Conversion safeguards: PDF to Word supports visual-fidelity image-backed output or editable best-effort extraction; Office-to-PDF uses LibreOffice headless automatically when available and falls back to Python rendering.
- Redesigned watermark system with text or image watermarks, color, font, size, opacity, rotation, style, position, page selection, and live preview.
- Digital signature approval stamp with typed signer details, font/size controls, uploaded signature images, background cleanup, rotation, timestamp metadata, and automatic placement near detected signature labels. Production cryptographic certificate signing is called out separately.
- Batch ZIP outputs for OCR, compression, PDF to Excel, and extraction.
- AI document intelligence: summary, chat with PDF, classification, and smart metadata extraction from selectable text.
- SQLite job management with queued, processing, completed, and failed states.
- Dashboard analytics for total files, OCR jobs, downloads, conversions, success rate, failure rate, daily usage, and operation distribution.
- Login, registration, logout, Admin/User roles, user list, and admin-wide job monitoring.
- FastAPI reference endpoints for `/ocr`, `/merge`, `/extract`, `/summarize`, and `/convert`.

## Project Structure

```text
streamlit_app.py        Streamlit V2 user interface
app/
  api.py                FastAPI reference API with auth and rate limiting
  config.py             Operations, workers, upload types, retention policy
  job_store.py          SQLite users, jobs, dashboard analytics
  pdf_services.py       PDF validation, preview, conversion, watermark, batch jobs
  ai_services.py        Offline summary, chat, classification, metadata extraction
  templates.py          Template gallery and themes
  utils.py              Shared errors, page parsing, formatting helpers
db/                     Runtime SQLite database location
.streamlit/config.toml  Streamlit local configuration
```

## Architecture

```mermaid
flowchart LR
  UI["Streamlit Workbench"] --> API["FastAPI API Layer"]
  UI --> DB["SQLite MVP Job Store"]
  API --> DB
  API --> Queue["Celery/RQ Queue"]
  Queue --> Workers["PDF/OCR/Office/AI Workers"]
  Workers --> Storage["S3/MinIO Signed URLs"]
  Workers --> Postgres["PostgreSQL Production Metadata"]
  Workers --> Redis["Redis Status and Rate Limits"]
```

The checked-in app uses Streamlit plus SQLite for an MVP deployment. Production should move long-running conversion, OCR, and AI jobs into isolated workers behind FastAPI, Redis, PostgreSQL, and object storage.

## Installation

```powershell
python -m pip install -r requirements.txt
```

OCR also requires the Tesseract desktop engine installed and available on `PATH`.
High-fidelity Word, PowerPoint, and Excel to PDF conversion uses LibreOffice headless when `soffice`, `libreoffice`, or `lowriter` is available on `PATH`.

## Run Streamlit

```powershell
python -m streamlit run streamlit_app.py
```

Open:

```text
http://localhost:8501
```

The first registered account becomes Admin. Later registrations become User accounts. The app prefers `db/pdf_automation.sqlite3` for job and user storage; if the local environment blocks SQLite writes there, it automatically falls back to the OS temp directory.

## Run the API

Set an API token:

```powershell
$env:PDF_AUTOMATION_API_TOKEN="replace-with-a-long-token"
```

Start FastAPI:

```powershell
python -m uvicorn app.api:api --reload
```

Swagger is available at:

```text
http://localhost:8000/docs
```

## API Endpoints

- `POST /ocr`
- `POST /merge`
- `POST /extract`
- `POST /summarize`
- `POST /convert`

All API routes require bearer authentication and apply a simple per-token rate limit. The API is synchronous for MVP use; production should enqueue work and return job status URLs.

## Known Limitations

- Streamlit session downloads are available only during the active session; production should store outputs in S3 or MinIO and return signed URLs.
- PDF to Word visual-fidelity mode preserves appearance by placing each PDF page as a full-page image; editable mode preserves selectable text and detected tables on a best-effort basis.
- Office-to-PDF conversions are highest fidelity when LibreOffice is installed; Python fallbacks preserve readable content but are not full Office layout clones.
- OCR requires an external Tesseract installation.
- Offline AI features are heuristic and work only on selectable text. For advanced extraction, connect a managed LLM service behind the API layer.
- Virus scanning is enforced as a workflow gate in the UI, but production should connect ClamAV or a managed scanning service.

## Roadmap

- Replace SQLite with PostgreSQL for multi-user production deployments.
- Add object storage, signed URLs, and automatic cleanup workers for 24-hour, 7-day, and 30-day retention policies.
- Move long-running jobs to Celery or RQ with Redis-backed progress.
- Add LibreOffice headless workers for higher-fidelity Office conversions.
- Add model-backed AI summarization, classification, and extraction with audit logging.
- Add CI, unit tests, visual regression checks, and deployment screenshots.
