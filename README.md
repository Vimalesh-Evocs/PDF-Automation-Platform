# PDF Automation Platform

Streamlit MVP console for a PDF automation platform. The app presents the product as a workflow platform for PDF generation, PDF operations, conversion, OCR, extraction, secure storage, and worker-backed processing.

## Live Demo
🔗 https://pdf-automation-platform.streamlit.app/

## Overview
An intelligent PDF processing and automation platform designed to simplify document workflows.


## Run In VS Code

Open this folder in VS Code:

```powershell
code "C:\Users\VimaleshYadav\Documents\PDF Automation Platform"
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

Start the Streamlit app:

```powershell
python -m streamlit run streamlit_app.py
```

Open the app at:

```text
http://localhost:8501
```

You can also run it from VS Code with:

```text
Terminal > Run Task > Run Streamlit
```

## Current App

- `streamlit_app.py`: main Streamlit PDF automation console
- `.streamlit/config.toml`: local Streamlit port and theme
- `.vscode/tasks.json`: VS Code task for running Streamlit
- `requirements.txt`: Python dependencies

## Downloading Converted Files

Choose an operation, upload the required file or files, and click `Create job`.
When processing finishes, the app shows an immediate download button and also
lists the file under `Downloads` beside the queue table.

Notes:

- `Merge PDF` and `Image to PDF` accept multiple uploads.
- Page-based tools accept ranges such as `1-3,5`; leave blank for all pages.
- `PDF to Word`, `Word to PDF`, and `PDF to PPT` are practical MVP conversions.
  They preserve readable content, but they are not full LibreOffice layout clones.
- `OCR PDF` requires the Tesseract desktop engine installed on Windows and
  available on `PATH`, in addition to the Python packages in `requirements.txt`.

## MVP Feature Set

- Generate PDF from templates
- Merge PDF
- Split PDF
- Compress PDF
- PDF to Word
- Word to PDF
- Image to PDF
- OCR PDF

## Next Operations

- Rotate pages
- Add watermark
- Add page numbers
- Protect PDF
- Unlock PDF
- Extract text, images, and tables
- PDF to PPT
- PDF to Excel
- HTML to PDF service endpoint

## Target Backend Architecture

- API: FastAPI
- Queue: Celery or RQ
- Workers: separate PDF processing workers
- Storage: S3 or MinIO
- Database: PostgreSQL
- Cache/status: Redis
- Frontend: Streamlit
- PDF libraries: PyMuPDF, pypdf, qpdf, Playwright, LibreOffice headless, Ghostscript, Tesseract or PaddleOCR, Camelot, Tabula, pdfplumber
