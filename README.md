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
- Conversion safeguards: PDF to Word is editable-only and uses `pdf2docx` as the primary high-fidelity layout reconstruction engine. It creates editable Word text, tables, and extracted images where the PDF exposes reconstructable content, refuses screenshot-style full-page image DOCX output, and performs visual QA by rendering the DOCX back to PDF with LibreOffice. Office-to-PDF uses LibreOffice headless automatically when available and falls back to Python rendering.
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
streamlit_app.py                 Streamlit V2 user interface
PIPELINE_ARCHITECTURE.md         Transformation pipeline documentation
PIPELINE_QUICK_REFERENCE.md      Quick start guide for transformation pipeline
app/
  api.py                         FastAPI reference API with auth and rate limiting
  config.py                      Operations, workers, upload types, retention policy
  job_store.py                   SQLite users, jobs, dashboard analytics
  pdf_services.py                PDF validation, preview, conversion, watermark, batch jobs
  ai_services.py                 Offline summary, chat, classification, metadata extraction
  templates.py                   Template gallery and themes
  utils.py                       Shared errors, page parsing, formatting helpers
  transformation_pipeline.py     Enterprise transformation pipeline with 5 stages
  pipeline_examples.py           Sample data generators and usage examples
db/                              Runtime SQLite database location
.streamlit/config.toml           Streamlit local configuration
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

## Transformation Pipeline

The platform includes an **enterprise-grade transformation pipeline** for processing and enriching data:

### 5-Stage Pipeline Architecture

1. **Ingestion**: Load data from multiple sources (PDF, CSV, JSON, Database)
2. **Validation**: Quality checks with configurable thresholds (Excellent/Good/Acceptable/Poor)
3. **Transformation**: Apply business logic, cleaning, and feature engineering
4. **Enrichment**: Add calculated fields, categorization, and AI-driven insights
5. **Output**: Export in multiple formats (JSON, CSV, Parquet)

### Key Features

- **Modular Design**: Pluggable transformations and enrichers
- **Quality Monitoring**: Real-time quality scores and metrics
- **Event Tracking**: Comprehensive logging and observability
- **Error Handling**: Graceful degradation with detailed error reporting
- **Performance**: Optimized for large datasets with caching support

### Quick Start

```python
from app.transformation_pipeline import create_standard_pipeline

# Create pipeline
pipeline = create_standard_pipeline("DataProcessing")

# Prepare data
data = {
    "records": [
        {"id": 1, "name": "John", "amount": 1000},
        {"id": 2, "name": "Jane", "amount": 2500},
    ],
    "source": "crm_system"
}

# Execute
result = pipeline.execute(data, context={"output_dir": "./output"})

# View results
print(f"Quality: {result['stages']['DataValidation']['quality_score']}%")
print(f"Outputs: {result['stages']['DataOutput']['outputs']}")
```

### Documentation

- **Full Architecture**: See [PIPELINE_ARCHITECTURE.md](PIPELINE_ARCHITECTURE.md) for detailed design, patterns, and use cases
- **Quick Reference**: See [PIPELINE_QUICK_REFERENCE.md](PIPELINE_QUICK_REFERENCE.md) for recipes and common patterns
- **Examples**: Run `python app/pipeline_examples.py` to see 5 complete examples with sample data

### Use Cases

- PDF invoice processing and extraction
- Customer data consolidation and deduplication
- Transaction processing and fraud detection
- Report generation and aggregation


## Installation

```powershell
python -m pip install -r requirements.txt
```

OCR also requires the Tesseract desktop engine installed and available on `PATH`.
High-fidelity Word, PowerPoint, and Excel to PDF conversion uses LibreOffice headless when `soffice`, `libreoffice`, or `lowriter` is available on `PATH`.
PDF to Word visual QA requires LibreOffice on `PATH`; without it, the app logs a skipped QA report with installation instructions and marks the output as unverified.

Optional enterprise provider selection:

```powershell
$env:PDF_TO_WORD_ENGINE="pdf2docx"   # local default
$env:PDF_TO_WORD_ENGINE="aspose"     # requires optional aspose-words package/license
```

Adobe PDF Services can be added as a provider adapter, but it is not configured in this local MVP.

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
- PDF to Word never inserts full-page screenshots. It uses `pdf2docx` for high-fidelity editable DOCX reconstruction, renders the DOCX back to PDF with LibreOffice when available, compares rendered pages against the source PDF, generates a QA report, and fails the job when similarity is below the configured threshold. Scanned PDFs must be processed with OCR first; complex PDF-only shapes, charts, and absolute layout may still require a commercial reconstruction engine for guaranteed 95-100% editable parity.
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
