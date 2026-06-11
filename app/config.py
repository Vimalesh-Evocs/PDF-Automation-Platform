from __future__ import annotations

from pathlib import Path


APP_NAME = "PDF Automation Platform"
APP_VERSION = "2.0"

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_DIR = ROOT_DIR / "db"
JOB_DB_PATH = DB_DIR / "pdf_automation.sqlite3"

PDF_TYPES = ["pdf"]
WORD_TYPES = ["docx"]
PPT_TYPES = ["pptx"]
EXCEL_TYPES = ["xlsx"]
IMAGE_TYPES = ["jpg", "jpeg", "png", "tiff", "tif", "webp", "bmp", "gif"]
HTML_TYPES = ["html", "htm"]
TXT_TYPES = ["txt"]
UPLOAD_TYPES = sorted(set(PDF_TYPES + WORD_TYPES + PPT_TYPES + EXCEL_TYPES + IMAGE_TYPES + HTML_TYPES + TXT_TYPES))

MAX_UPLOAD_MB = 100

CORE_OPERATIONS = [
    "Generate PDF from Template",
    "Merge PDF",
    "Split PDF",
    "Remove Pages",
    "Extract Pages",
    "Organize PDF",
    "Compress PDF",
    "Repair PDF",
    "PDF to Word",
    "Word to PDF",
    "Image to PDF",
    "JPG to PDF",
    "Text to PDF",
    "Scan to PDF",
    "OCR PDF",
]

PDF_OPERATIONS = [
    "Rotate Pages",
    "Add Watermark",
    "Add Page Numbers",
    "Crop PDF",
    "Edit PDF",
    "PDF Forms",
    "Protect PDF",
    "Unlock PDF",
    "Sign PDF",
    "Redact PDF",
    "Compare PDF",
    "Extract Text, Images, and Tables",
    "PDF to PPT",
    "PDF to PowerPoint",
    "PowerPoint to PDF",
    "PDF to Excel",
    "Excel to PDF",
    "PDF to JPG",
    "PDF to PNG",
    "PDF to HTML",
    "PDF to Text",
    "PDF to PDF/A",
    "HTML to PDF",
]

AI_OPERATIONS = [
    "AI PDF Summary",
    "AI Summarizer",
    "Chat with PDF",
    "Document Classification",
    "Smart Metadata Extraction",
    "Translate PDF",
]

OPERATION_GROUPS = {
    "Organize PDF": [
        "Merge PDF",
        "Split PDF",
        "Remove Pages",
        "Extract Pages",
        "Organize PDF",
        "Scan to PDF",
    ],
    "Optimize PDF": [
        "Compress PDF",
        "Repair PDF",
        "OCR PDF",
    ],
    "Convert to PDF": [
        "Generate PDF from Template",
        "JPG to PDF",
        "Image to PDF",
        "Word to PDF",
        "PowerPoint to PDF",
        "Excel to PDF",
        "HTML to PDF",
        "Text to PDF",
    ],
    "Convert from PDF": [
        "PDF to JPG",
        "PDF to PNG",
        "PDF to Word",
        "PDF to PowerPoint",
        "PDF to PPT",
        "PDF to Excel",
        "PDF to HTML",
        "PDF to Text",
        "PDF to PDF/A",
    ],
    "Edit PDF": [
        "Rotate Pages",
        "Add Page Numbers",
        "Add Watermark",
        "Crop PDF",
        "Edit PDF",
        "PDF Forms",
    ],
    "PDF Security": [
        "Unlock PDF",
        "Protect PDF",
        "Sign PDF",
        "Redact PDF",
        "Compare PDF",
    ],
    "PDF Intelligence": [
        "AI PDF Summary",
        "AI Summarizer",
        "Chat with PDF",
        "Document Classification",
        "Smart Metadata Extraction",
        "Translate PDF",
    ],
}

ALL_OPERATIONS = []
for operations in OPERATION_GROUPS.values():
    for operation in operations:
        if operation not in ALL_OPERATIONS:
            ALL_OPERATIONS.append(operation)

BATCH_OPERATIONS = {
    "OCR PDF",
    "Compress PDF",
    "Repair PDF",
    "PDF to Excel",
    "PDF to JPG",
    "PDF to PNG",
    "Extract Text, Images, and Tables",
}

PDF_ONLY_OPERATIONS = {
    "Merge PDF",
    "Split PDF",
    "Remove Pages",
    "Extract Pages",
    "Organize PDF",
    "Compress PDF",
    "Repair PDF",
    "PDF to Word",
    "OCR PDF",
    "Rotate Pages",
    "Add Watermark",
    "Add Page Numbers",
    "Crop PDF",
    "Edit PDF",
    "PDF Forms",
    "Protect PDF",
    "Unlock PDF",
    "Sign PDF",
    "Redact PDF",
    "Compare PDF",
    "Extract Text, Images, and Tables",
    "PDF to PPT",
    "PDF to PowerPoint",
    "PDF to Excel",
    "PDF to JPG",
    "PDF to PNG",
    "PDF to HTML",
    "PDF to Text",
    "PDF to PDF/A",
    "AI PDF Summary",
    "AI Summarizer",
    "Chat with PDF",
    "Document Classification",
    "Smart Metadata Extraction",
    "Translate PDF",
}

JOB_STATUSES = ["Queued", "Processing", "Completed", "Failed"]

RETENTION_OPTIONS = {
    "24 hours": 24,
    "7 days": 24 * 7,
    "30 days": 24 * 30,
}

WORKER_BY_OPERATION = {
    "Generate PDF from Template": "template-worker",
    "HTML to PDF": "html-render-worker",
    "PDF to Word": "office-convert-worker",
    "Word to PDF": "office-convert-worker",
    "PDF to PPT": "office-convert-worker",
    "PDF to PowerPoint": "office-convert-worker",
    "PowerPoint to PDF": "office-convert-worker",
    "PDF to Excel": "table-extract-worker",
    "Excel to PDF": "office-convert-worker",
    "PDF to JPG": "image-render-worker",
    "PDF to PNG": "image-render-worker",
    "PDF to HTML": "html-render-worker",
    "PDF to Text": "extract-worker",
    "Text to PDF": "text-render-worker",
    "PDF to PDF/A": "archive-worker",
    "OCR PDF": "ocr-worker",
    "Extract Text, Images, and Tables": "extract-worker",
    "AI PDF Summary": "ai-document-worker",
    "AI Summarizer": "ai-document-worker",
    "Chat with PDF": "ai-document-worker",
    "Document Classification": "ai-document-worker",
    "Smart Metadata Extraction": "ai-document-worker",
    "Translate PDF": "ai-document-worker",
    "Sign PDF": "security-worker",
    "Redact PDF": "security-worker",
    "Compare PDF": "security-worker",
}


def worker_for_operation(operation: str) -> str:
    return WORKER_BY_OPERATION.get(operation, "pdf-ops-worker")
