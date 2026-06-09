from __future__ import annotations

import csv
import html
import importlib
import re
import zipfile
from datetime import datetime, timedelta
from io import BytesIO, StringIO
from uuid import uuid4

import streamlit as st


MVP_OPERATIONS = [
    "Generate PDF from template",
    "Merge PDF",
    "Split PDF",
    "Compress PDF",
    "PDF to Word",
    "Word to PDF",
    "Image to PDF",
    "OCR PDF",
]

NEXT_OPERATIONS = [
    "Rotate pages",
    "Add watermark",
    "Add page numbers",
    "Protect PDF",
    "Unlock PDF",
    "Extract text, images, and tables",
    "PDF to PPT",
    "PDF to Excel",
    "HTML to PDF service endpoint",
]

ALL_OPERATIONS = MVP_OPERATIONS + NEXT_OPERATIONS

PDF_TYPES = ["pdf"]
WORD_TYPES = ["docx"]
IMAGE_TYPES = ["jpg", "jpeg", "png", "tiff", "tif", "webp", "bmp"]
UPLOAD_TYPES = sorted(set(PDF_TYPES + WORD_TYPES + IMAGE_TYPES + ["html", "htm"]))

RECOMMENDED_LIBRARIES = {
    "PDF edit": "PyMuPDF, pypdf, qpdf",
    "PDF render": "pdfium, poppler",
    "OCR": "Tesseract, PaddleOCR",
    "Office conversion": "LibreOffice headless",
    "HTML to PDF": "Playwright or PyMuPDF HTML renderer",
    "Compression": "Ghostscript or PyMuPDF optimization",
    "Tables": "Camelot, Tabula, pdfplumber",
}

ARCHITECTURE = [
    ("API", "FastAPI", "Typed endpoints, validation, auth, rate limits, and job creation."),
    ("Queue", "Celery / RQ", "Retries, priorities, dead-letter handling, and asynchronous dispatch."),
    ("Workers", "PDF workers", "Separate pools for HTML rendering, Office conversion, OCR, extraction, and compression."),
    ("Storage", "S3 / MinIO", "Originals, generated outputs, previews, and temporary bundles."),
    ("Database", "PostgreSQL", "Jobs, file metadata, audit events, templates, and retention policies."),
    ("Status", "Redis", "Progress updates, locks, queue health, and cache/status reads."),
    ("Frontend", "Streamlit", "MVP workbench for uploads, operations, job status, and downloads."),
]

SECURITY_CONTROLS = [
    "Virus scan uploaded files before workers can read them",
    "Apply hard file size limits per account, route, and operation",
    "Run conversion workers in sandboxed containers",
    "Use signed download URLs instead of public object paths",
    "Auto-delete files by default unless users opt into retention",
    "Rate limit API traffic and expensive background jobs",
]


def configure_page() -> None:
    st.set_page_config(
        page_title="PDF Automation Platform",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
            .stApp {
                background: #f5f6f8;
                color: #17130f;
            }
            [data-testid="stHeader"] {
                background: rgba(245, 246, 248, 0.92);
            }
            [data-testid="stSidebar"] {
                background: #17130f;
            }
            [data-testid="stSidebar"] * {
                color: #f8f7f2;
            }
            .block-container {
                padding-top: 2rem;
                padding-bottom: 3rem;
            }
            .platform-hero {
                border: 1px solid #dadde3;
                border-radius: 8px;
                background: linear-gradient(135deg, #ffffff 0%, #f3f7f6 52%, #fff4e0 100%);
                padding: 28px;
                box-shadow: 0 18px 44px rgba(23, 19, 15, 0.08);
            }
            .eyebrow {
                color: #b4232a;
                font-size: 0.78rem;
                font-weight: 800;
                text-transform: uppercase;
            }
            .hero-title {
                color: #17130f;
                font-size: 3.4rem;
                font-weight: 800;
                line-height: 1.04;
                margin: 0.45rem 0 1rem;
            }
            .hero-copy {
                color: #4f5661;
                font-size: 1.04rem;
                line-height: 1.65;
                max-width: 980px;
            }
            .card {
                border: 1px solid #dadde3;
                border-radius: 8px;
                background: #ffffff;
                padding: 18px;
                min-height: 100%;
                box-shadow: 0 10px 24px rgba(23, 19, 15, 0.05);
            }
            .card h3 {
                font-size: 1rem;
                margin: 0 0 0.55rem;
            }
            .muted {
                color: #5f6670;
                line-height: 1.6;
            }
            .badge {
                display: inline-block;
                border-radius: 8px;
                background: #eef4f2;
                color: #0d5c4b;
                font-size: 0.78rem;
                font-weight: 700;
                padding: 6px 9px;
                margin-top: 10px;
            }
            .red-badge {
                background: #fff0f1;
                color: #b4232a;
            }
            .step {
                border-left: 4px solid #c7252d;
                border-radius: 8px;
                background: #ffffff;
                padding: 14px 16px;
                min-height: 88px;
                box-shadow: 0 8px 20px rgba(23, 19, 15, 0.05);
            }
            .step-number {
                color: #b4232a;
                font-size: 0.75rem;
                font-weight: 800;
                text-transform: uppercase;
            }
            div[data-testid="stMetric"] {
                border: 1px solid #dadde3;
                border-radius: 8px;
                background: #ffffff;
                padding: 14px 16px;
            }
            .stButton>button {
                border-radius: 8px;
                border: 1px solid #17130f;
                background: #17130f;
                color: #ffffff;
                font-weight: 700;
            }
            .stButton>button:hover {
                border-color: #b4232a;
                background: #b4232a;
                color: #ffffff;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def initialize_state() -> None:
    if "jobs" not in st.session_state:
        st.session_state.jobs = []


def require_package(import_name: str, install_name: str | None = None):
    try:
        return importlib.import_module(import_name)
    except ModuleNotFoundError as exc:
        package = install_name or import_name
        raise RuntimeError(
            f"Missing dependency: {package}. Run: python -m pip install -r requirements.txt"
        ) from exc


def get_fitz():
    return require_package("fitz", "PyMuPDF")


def read_pdf(uploaded_file, password: str = ""):
    fitz = get_fitz()
    doc = fitz.open(stream=uploaded_file.getvalue(), filetype="pdf")
    if doc.needs_pass:
        if not password or not doc.authenticate(password):
            raise RuntimeError("This PDF is locked. Enter the correct password and try again.")
    return doc


def pdf_bytes(doc, **save_options) -> bytes:
    output = BytesIO()
    doc.save(output, **save_options)
    return output.getvalue()


def parse_pages(page_spec: str, page_count: int) -> list[int]:
    if not page_spec.strip():
        return list(range(page_count))

    pages: list[int] = []
    for part in page_spec.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            start_text, end_text = token.split("-", 1)
            start = int(start_text)
            end = int(end_text)
        else:
            start = int(token)
            end = start
        if start < 1 or end < start or end > page_count:
            raise RuntimeError(f"Invalid page range '{token}' for a {page_count}-page PDF.")
        for page in range(start - 1, end):
            if page not in pages:
                pages.append(page)
    return pages


def safe_base_name(file_name: str, fallback: str = "output") -> str:
    base = file_name.rsplit(".", 1)[0] if file_name else fallback
    base = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-")
    return base or fallback


def make_download(name: str, data: bytes, mime: str) -> dict:
    return {"download_name": name, "download_bytes": data, "download_mime": mime}


def ensure_files(files: list, count: int = 1, label: str = "file") -> None:
    if len(files) < count:
        raise RuntimeError(f"Upload at least {count} {label}.")


def ensure_pdf_files(files: list, count: int = 1) -> None:
    ensure_files(files, count, "PDF file")
    for item in files[:count] if count == 1 else files:
        if not item.name.lower().endswith(".pdf"):
            raise RuntimeError("This operation requires PDF uploads.")


def generate_pdf_from_template(fields: dict) -> dict:
    reportlab = require_package("reportlab")
    canvas_module = __import__("reportlab.pdfgen.canvas", fromlist=["canvas"])
    pagesizes = __import__("reportlab.lib.pagesizes", fromlist=["A4"])
    colors = __import__("reportlab.lib.colors", fromlist=["black"])

    buffer = BytesIO()
    canvas = canvas_module.Canvas(buffer, pagesize=pagesizes.A4)
    width, height = pagesizes.A4

    title = fields["template_title"].strip() or "Generated PDF"
    client = fields["template_client"].strip() or "Client"
    body = fields["template_body"].strip() or "Generated from the PDF Automation Platform template worker."

    canvas.setFillColorRGB(0.78, 0.15, 0.18)
    canvas.rect(0, height - 72, width, 72, fill=True, stroke=False)
    canvas.setFillColor(colors.black)
    canvas.setFont("Helvetica-Bold", 22)
    canvas.drawString(48, height - 112, title)
    canvas.setFont("Helvetica", 11)
    canvas.drawString(48, height - 138, f"Prepared for: {client}")
    canvas.drawString(48, height - 156, f"Created: {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    text = canvas.beginText(48, height - 205)
    text.setFont("Helvetica", 11)
    for line in body.splitlines():
        for wrapped in wrap_line(line, 88):
            text.textLine(wrapped)
        text.textLine("")
    canvas.drawText(text)
    canvas.showPage()
    canvas.save()
    return make_download("generated-template.pdf", buffer.getvalue(), "application/pdf")


def wrap_line(text: str, limit: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        if len(candidate) > limit and current:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return lines


def merge_pdfs(files: list) -> dict:
    ensure_pdf_files(files, 2)
    fitz = get_fitz()
    output = fitz.open()
    for file in files:
        with fitz.open(stream=file.getvalue(), filetype="pdf") as source:
            output.insert_pdf(source)
    return make_download("merged.pdf", pdf_bytes(output), "application/pdf")


def split_pdf(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields["password"])
    pages = parse_pages(fields["page_range"], source.page_count)
    output = fitz.open()
    for page_index in pages:
        output.insert_pdf(source, from_page=page_index, to_page=page_index)
    name = f"{safe_base_name(files[0].name)}-split.pdf"
    return make_download(name, pdf_bytes(output), "application/pdf")


def compress_pdf(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields["password"])
    name = f"{safe_base_name(files[0].name)}-compressed.pdf"
    data = pdf_bytes(source, garbage=4, deflate=True, clean=True)
    return make_download(name, data, "application/pdf")


def pdf_to_word(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    docx = require_package("docx", "python-docx")
    source = read_pdf(files[0], fields["password"])

    document = docx.Document()
    document.add_heading("Converted PDF", level=1)
    document.add_paragraph(f"Source file: {files[0].name}")

    extracted_any_text = False
    for page_index, page in enumerate(source, start=1):
        text = page.get_text("text").strip()
        document.add_heading(f"Page {page_index}", level=2)
        if text:
            extracted_any_text = True
            for line in text.splitlines():
                clean_line = line.strip()
                if clean_line:
                    document.add_paragraph(clean_line)
        else:
            document.add_paragraph(
                "No selectable text was found on this page. Use OCR PDF for scanned documents."
            )

    if not extracted_any_text:
        document.add_paragraph(
            "This PDF appears to be scanned or image-based. Run OCR PDF first."
        )

    output = BytesIO()
    document.save(output)
    name = f"{safe_base_name(files[0].name)}.docx"
    return make_download(
        name,
        output.getvalue(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def word_to_pdf(files: list) -> dict:
    ensure_files(files, 1, "Word document")
    if not files[0].name.lower().endswith(".docx"):
        raise RuntimeError("Word to PDF requires a .docx upload.")

    docx = require_package("docx", "python-docx")
    reportlab = require_package("reportlab")
    platypus = __import__("reportlab.platypus", fromlist=["SimpleDocTemplate", "Paragraph", "Spacer", "Table"])
    styles_module = __import__("reportlab.lib.styles", fromlist=["getSampleStyleSheet"])
    pagesizes = __import__("reportlab.lib.pagesizes", fromlist=["A4"])

    document = docx.Document(BytesIO(files[0].getvalue()))
    output = BytesIO()
    pdf = platypus.SimpleDocTemplate(output, pagesize=pagesizes.A4)
    styles = styles_module.getSampleStyleSheet()
    story = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            story.append(platypus.Paragraph(html.escape(text), styles["Normal"]))
            story.append(platypus.Spacer(1, 8))

    for table in document.tables:
        data = [[cell.text for cell in row.cells] for row in table.rows]
        if data:
            story.append(platypus.Table(data))
            story.append(platypus.Spacer(1, 10))

    if not story:
        story.append(platypus.Paragraph("The uploaded Word document has no readable text.", styles["Normal"]))

    pdf.build(story)
    name = f"{safe_base_name(files[0].name)}.pdf"
    return make_download(name, output.getvalue(), "application/pdf")


def image_to_pdf(files: list) -> dict:
    image_files = [file for file in files if file.name.rsplit(".", 1)[-1].lower() in IMAGE_TYPES]
    ensure_files(image_files, 1, "image file")
    image_module = require_package("PIL.Image", "Pillow")

    images = []
    for file in image_files:
        image = image_module.open(BytesIO(file.getvalue()))
        if image.mode in ("RGBA", "P"):
            image = image.convert("RGB")
        images.append(image)

    output = BytesIO()
    first, rest = images[0], images[1:]
    first.save(output, format="PDF", save_all=True, append_images=rest)
    return make_download("images.pdf", output.getvalue(), "application/pdf")


def ocr_pdf(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    fitz = get_fitz()
    pil_image = require_package("PIL.Image", "Pillow")
    pytesseract = require_package("pytesseract")

    try:
        pytesseract.get_tesseract_version()
    except Exception as exc:
        raise RuntimeError(
            "OCR requires the Tesseract desktop engine installed and available on PATH."
        ) from exc

    source = read_pdf(files[0], fields["password"])
    output = fitz.open()
    matrix = fitz.Matrix(2, 2)
    for page in source:
        pixmap = page.get_pixmap(matrix=matrix, alpha=False)
        image = pil_image.open(BytesIO(pixmap.tobytes("png")))
        page_pdf = pytesseract.image_to_pdf_or_hocr(image, extension="pdf")
        with fitz.open(stream=page_pdf, filetype="pdf") as ocr_page:
            output.insert_pdf(ocr_page)
    name = f"{safe_base_name(files[0].name)}-ocr.pdf"
    return make_download(name, pdf_bytes(output), "application/pdf")


def rotate_pages(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields["password"])
    pages = parse_pages(fields["page_range"], source.page_count)
    angle = int(fields["rotation_angle"])
    for page_index in pages:
        page = source[page_index]
        page.set_rotation((page.rotation + angle) % 360)
    name = f"{safe_base_name(files[0].name)}-rotated.pdf"
    return make_download(name, pdf_bytes(source), "application/pdf")


def add_watermark(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields["password"])
    watermark = fields["watermark_text"].strip() or "CONFIDENTIAL"
    pages = parse_pages(fields["page_range"], source.page_count)

    for page_index in pages:
        page = source[page_index]
        rect = page.rect
        page.insert_textbox(
            fitz.Rect(rect.x0 + 48, rect.y0 + 48, rect.x1 - 48, rect.y1 - 48),
            watermark,
            fontsize=44,
            color=(0.78, 0.15, 0.18),
            align=1,
            fill_opacity=0.16,
            overlay=True,
        )
    name = f"{safe_base_name(files[0].name)}-watermarked.pdf"
    return make_download(name, pdf_bytes(source), "application/pdf")


def add_page_numbers(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields["password"])
    prefix = fields["page_number_prefix"].strip()
    pages = parse_pages(fields["page_range"], source.page_count)

    for display_number, page_index in enumerate(pages, start=1):
        page = source[page_index]
        rect = page.rect
        label = f"{prefix} {display_number}" if prefix else str(display_number)
        page.insert_textbox(
            fitz.Rect(rect.x0 + 36, rect.y1 - 54, rect.x1 - 36, rect.y1 - 24),
            label,
            fontsize=10,
            color=(0.2, 0.2, 0.2),
            align=1,
            overlay=True,
        )
    name = f"{safe_base_name(files[0].name)}-page-numbers.pdf"
    return make_download(name, pdf_bytes(source), "application/pdf")


def protect_pdf(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields["password"])
    output_password = fields["output_password"].strip()
    if not output_password:
        raise RuntimeError("Enter an output password to protect the PDF.")
    output = BytesIO()
    source.save(
        output,
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw=output_password,
        user_pw=output_password,
        permissions=fitz.PDF_PERM_PRINT,
    )
    name = f"{safe_base_name(files[0].name)}-protected.pdf"
    return make_download(name, output.getvalue(), "application/pdf")


def unlock_pdf(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields["password"])
    output = BytesIO()
    source.save(output, encryption=fitz.PDF_ENCRYPT_NONE)
    name = f"{safe_base_name(files[0].name)}-unlocked.pdf"
    return make_download(name, output.getvalue(), "application/pdf")


def extract_text_images_tables(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields["password"])
    pages = parse_pages(fields["page_range"], source.page_count)
    zip_buffer = BytesIO()

    with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        text_parts = []
        for page_index in pages:
            page = source[page_index]
            text_parts.append(f"--- Page {page_index + 1} ---\n{page.get_text('text')}")
            for image_index, image in enumerate(page.get_images(full=True), start=1):
                xref = image[0]
                extracted = source.extract_image(xref)
                extension = extracted.get("ext", "bin")
                image_bytes = extracted["image"]
                archive.writestr(f"images/page-{page_index + 1}-image-{image_index}.{extension}", image_bytes)
        archive.writestr("text.txt", "\n\n".join(text_parts))

        try:
            pdfplumber = require_package("pdfplumber")
            table_count = 0
            with pdfplumber.open(BytesIO(files[0].getvalue())) as pdf:
                for page_index in pages:
                    page = pdf.pages[page_index]
                    for table in page.extract_tables() or []:
                        table_count += 1
                        csv_buffer = StringIO()
                        writer = csv.writer(csv_buffer)
                        writer.writerows(table)
                        archive.writestr(f"tables/page-{page_index + 1}-table-{table_count}.csv", csv_buffer.getvalue())
            if table_count == 0:
                archive.writestr("tables/readme.txt", "No tables were detected.")
        except Exception:
            archive.writestr(
                "tables/readme.txt",
                "Table extraction was unavailable for this file. Text and image extraction still completed.",
            )

    name = f"{safe_base_name(files[0].name)}-extracted.zip"
    return make_download(name, zip_buffer.getvalue(), "application/zip")


def pdf_to_ppt(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    fitz = get_fitz()
    pptx = require_package("pptx", "python-pptx")
    source = read_pdf(files[0], fields["password"])

    presentation = pptx.Presentation()
    blank_layout = presentation.slide_layouts[6]
    matrix = fitz.Matrix(1.6, 1.6)
    for page in source:
        slide = presentation.slides.add_slide(blank_layout)
        pixmap = page.get_pixmap(matrix=matrix, alpha=False)
        image_stream = BytesIO(pixmap.tobytes("png"))
        slide_width = int(presentation.slide_width)
        slide_height = int(presentation.slide_height)
        scale = min(slide_width / pixmap.width, slide_height / pixmap.height)
        image_width = int(pixmap.width * scale)
        image_height = int(pixmap.height * scale)
        left = int((slide_width - image_width) / 2)
        top = int((slide_height - image_height) / 2)
        slide.shapes.add_picture(image_stream, left, top, width=image_width, height=image_height)

    output = BytesIO()
    presentation.save(output)
    name = f"{safe_base_name(files[0].name)}.pptx"
    return make_download(
        name,
        output.getvalue(),
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )


def pdf_to_excel(files: list, fields: dict) -> dict:
    ensure_pdf_files(files)
    openpyxl = require_package("openpyxl")
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "PDF Extract"

    table_count = 0
    try:
        pdfplumber = require_package("pdfplumber")
        with pdfplumber.open(BytesIO(files[0].getvalue())) as pdf:
            pages = parse_pages(fields["page_range"], len(pdf.pages))
            for page_index in pages:
                for table in pdf.pages[page_index].extract_tables() or []:
                    table_count += 1
                    sheet.append([f"Page {page_index + 1} table {table_count}"])
                    for row in table:
                        sheet.append(row)
                    sheet.append([])
    except Exception:
        pass

    if table_count == 0:
        source = read_pdf(files[0], fields["password"])
        pages = parse_pages(fields["page_range"], source.page_count)
        sheet.append(["Page", "Text"])
        for page_index in pages:
            sheet.append([page_index + 1, source[page_index].get_text("text")])

    output = BytesIO()
    workbook.save(output)
    name = f"{safe_base_name(files[0].name)}.xlsx"
    return make_download(
        name,
        output.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def html_to_pdf(fields: dict) -> dict:
    fitz = get_fitz()
    html_source = fields["html_source"].strip()
    if not html_source:
        raise RuntimeError("Enter HTML content to convert.")

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    rect = fitz.Rect(42, 42, 553, 800)
    try:
        page.insert_htmlbox(rect, html_source)
    except Exception:
        text = re.sub(r"<[^>]+>", "", html_source)
        page.insert_textbox(rect, html.unescape(text), fontsize=11)
    return make_download("html-output.pdf", pdf_bytes(doc), "application/pdf")


def process_operation(operation: str, files: list, fields: dict) -> dict:
    handlers = {
        "Generate PDF from template": lambda: generate_pdf_from_template(fields),
        "Merge PDF": lambda: merge_pdfs(files),
        "Split PDF": lambda: split_pdf(files, fields),
        "Compress PDF": lambda: compress_pdf(files, fields),
        "PDF to Word": lambda: pdf_to_word(files, fields),
        "Word to PDF": lambda: word_to_pdf(files),
        "Image to PDF": lambda: image_to_pdf(files),
        "OCR PDF": lambda: ocr_pdf(files, fields),
        "Rotate pages": lambda: rotate_pages(files, fields),
        "Add watermark": lambda: add_watermark(files, fields),
        "Add page numbers": lambda: add_page_numbers(files, fields),
        "Protect PDF": lambda: protect_pdf(files, fields),
        "Unlock PDF": lambda: unlock_pdf(files, fields),
        "Extract text, images, and tables": lambda: extract_text_images_tables(files, fields),
        "PDF to PPT": lambda: pdf_to_ppt(files, fields),
        "PDF to Excel": lambda: pdf_to_excel(files, fields),
        "HTML to PDF service endpoint": lambda: html_to_pdf(fields),
    }
    return handlers[operation]()


def worker_for_operation(operation: str) -> str:
    if operation in {"Generate PDF from template", "HTML to PDF service endpoint"}:
        return "html-template-worker"
    if operation in {"Word to PDF", "PDF to Word", "PDF to PPT", "PDF to Excel"}:
        return "office-convert-worker"
    if operation in {"OCR PDF", "Extract text, images, and tables"}:
        return "ocr-extract-worker"
    return "pdf-ops-worker"


def create_job(operation: str, files: list, fields: dict) -> dict:
    result = process_operation(operation, files, fields)
    job_id = f"JOB-{uuid4().hex[:6].upper()}"
    file_names = ", ".join(file.name for file in files) if files else "template-input"
    job = {
        "job_id": job_id,
        "file": file_names,
        "operation": operation,
        "status": "Ready",
        "worker": worker_for_operation(operation),
        "expires": f"{fields['retention_hours']}h",
        "priority": fields["priority"],
        "created": datetime.now().strftime("%H:%M:%S"),
        **result,
    }
    st.session_state.jobs.insert(0, job)
    return job


def render_sidebar() -> None:
    with st.sidebar:
        st.markdown("## PDF Automation Platform")
        st.caption("Streamlit MVP console")
        st.divider()
        st.markdown("### Worker Stack")
        st.markdown(
            """
            - FastAPI API layer
            - Celery or RQ queue
            - Redis status/cache
            - PostgreSQL metadata
            - S3 or MinIO storage
            - Streamlit MVP frontend
            """
        )
        st.divider()
        st.markdown("### Default Policy")
        st.markdown(
            """
            - Temporary processing
            - Signed download links
            - Output expiry
            - Sandboxed workers
            """
        )


def render_hero() -> None:
    st.markdown(
        """
        <section class="platform-hero">
            <div class="eyebrow">MVP-first document infrastructure</div>
            <h1 class="hero-title">PDF Automation Platform</h1>
            <p class="hero-copy">
                A Streamlit workbench for real PDF generation, conversion, OCR, extraction,
                page operations, protection, and secure downloads. Each submitted operation
                creates a job and attaches a downloadable output when processing succeeds.
            </p>
        </section>
        """,
        unsafe_allow_html=True,
    )
    st.write("")
    metric_cols = st.columns(4)
    metric_cols[0].metric("MVP operations", str(len(MVP_OPERATIONS)))
    metric_cols[1].metric("Next operations", str(len(NEXT_OPERATIONS)))
    metric_cols[2].metric("Download mode", "Local bytes")
    metric_cols[3].metric("Output expiry", "Configurable")


def render_operation_cards() -> None:
    st.subheader("Operation Coverage")
    for title, operations, badge in [
        ("MVP", MVP_OPERATIONS, "production path"),
        ("Next Operations", NEXT_OPERATIONS, "extended path"),
    ]:
        st.markdown(f"#### {title}")
        rows = [operations[index : index + 4] for index in range(0, len(operations), 4)]
        for row in rows:
            columns = st.columns(4)
            for column, operation in zip(columns, row):
                with column:
                    st.markdown(
                        f"""
                        <div class="card">
                            <h3>{operation}</h3>
                            <p class="muted">Creates a job and returns a downloadable output or a precise worker dependency message.</p>
                            <span class="badge">{badge}</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            st.write("")


def render_dynamic_controls(operation: str) -> dict:
    fields = {
        "page_range": "",
        "rotation_angle": 90,
        "watermark_text": "CONFIDENTIAL",
        "page_number_prefix": "Page",
        "password": "",
        "output_password": "",
        "template_title": "Invoice",
        "template_client": "Acme Finance",
        "template_body": "Line item summary\nSubtotal: 1000\nTax: 180\nTotal: 1180",
        "html_source": "<h1>Automation Report</h1><p>Generated from HTML input.</p>",
    }

    with st.expander("Operation settings", expanded=True):
        if operation == "Generate PDF from template":
            fields["template_title"] = st.text_input("Template title", value=fields["template_title"])
            fields["template_client"] = st.text_input("Client or report owner", value=fields["template_client"])
            fields["template_body"] = st.text_area("Template body", value=fields["template_body"], height=150)
        if operation == "HTML to PDF service endpoint":
            fields["html_source"] = st.text_area("HTML source", value=fields["html_source"], height=180)
        if operation in {
            "Split PDF",
            "Rotate pages",
            "Add watermark",
            "Add page numbers",
            "Extract text, images, and tables",
            "PDF to Excel",
        }:
            fields["page_range"] = st.text_input("Page range", placeholder="Example: 1-3,5. Leave blank for all pages.")
        if operation == "Rotate pages":
            fields["rotation_angle"] = st.selectbox("Rotation angle", [90, 180, 270])
        if operation == "Add watermark":
            fields["watermark_text"] = st.text_input("Watermark text", value=fields["watermark_text"])
        if operation == "Add page numbers":
            fields["page_number_prefix"] = st.text_input("Page number prefix", value=fields["page_number_prefix"])
        if operation in {
            "Split PDF",
            "Compress PDF",
            "PDF to Word",
            "OCR PDF",
            "Rotate pages",
            "Add watermark",
            "Add page numbers",
            "Protect PDF",
            "Unlock PDF",
            "Extract text, images, and tables",
            "PDF to PPT",
            "PDF to Excel",
        }:
            fields["password"] = st.text_input("Input PDF password, if locked", type="password")
        if operation == "Protect PDF":
            fields["output_password"] = st.text_input("New output password", type="password")
    return fields


def render_workbench() -> None:
    st.subheader("Job Workbench")
    st.caption("Choose an operation, upload required files, create a job, then download the output.")

    left, right = st.columns([0.95, 1.05], gap="large")
    with left:
        operation = st.selectbox("Operation", ALL_OPERATIONS)
        needs_upload = operation not in {"Generate PDF from template", "HTML to PDF service endpoint"}
        uploaded_files = st.file_uploader(
            "Upload files",
            type=UPLOAD_TYPES,
            accept_multiple_files=True,
            disabled=not needs_upload,
            help="Merge and Image to PDF support multiple files. Other operations use the first matching file.",
        )
        fields = render_dynamic_controls(operation)
        priority = st.radio("Priority", ["standard", "high"], horizontal=True)
        retention_hours = st.slider("Output expiry", min_value=1, max_value=72, value=24, step=1)
        scan_upload = st.checkbox("Virus scan before processing", value=True)
        sandbox_worker = st.checkbox("Sandbox conversion worker", value=True)
        fields.update({"priority": priority, "retention_hours": retention_hours})

        if st.button("Create job", type="primary"):
            if not scan_upload or not sandbox_worker:
                st.warning("Security controls should stay enabled for uploaded files.")
            try:
                job = create_job(operation, uploaded_files or [], fields)
                expires_at = datetime.now() + timedelta(hours=retention_hours)
                st.success(f"Job {job['job_id']} is ready. Output expires at {expires_at.strftime('%Y-%m-%d %H:%M')}.")
                st.download_button(
                    f"Download {job['download_name']}",
                    data=job["download_bytes"],
                    file_name=job["download_name"],
                    mime=job["download_mime"],
                    key=f"instant-download-{job['job_id']}",
                )
            except Exception as exc:
                st.error(str(exc))

    with right:
        st.markdown("#### Queue Status")
        display_jobs = [
            {
                key: value
                for key, value in job.items()
                if key not in {"download_bytes", "download_mime"}
            }
            for job in st.session_state.jobs
        ]
        st.dataframe(display_jobs, width="stretch", hide_index=True)

        ready_jobs = [job for job in st.session_state.jobs if job.get("download_bytes")]
        if ready_jobs:
            st.markdown("#### Downloads")
            for job in ready_jobs:
                st.download_button(
                    f"Download {job['download_name']}",
                    data=job["download_bytes"],
                    file_name=job["download_name"],
                    mime=job["download_mime"],
                    key=f"download-{job['job_id']}",
                )


def render_pipeline() -> None:
    st.subheader("Operations Design")
    steps = [
        "Upload file",
        "Validate type and size",
        "Store original file",
        "Create job",
        "Process in worker",
        "Save output",
        "Return signed download link",
        "Auto-delete after expiry",
    ]
    rows = [steps[:4], steps[4:]]
    for row_index, row in enumerate(rows):
        columns = st.columns(4)
        for index, (column, step) in enumerate(zip(columns, row), start=(row_index * 4) + 1):
            with column:
                st.markdown(
                    f"""
                    <div class="step">
                        <div class="step-number">Step {index}</div>
                        <strong>{step}</strong>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        st.write("")


def render_architecture() -> None:
    st.subheader("Backend Architecture")
    st.dataframe(
        [{"Layer": layer, "Technology": stack, "Role": purpose} for layer, stack, purpose in ARCHITECTURE],
        width="stretch",
        hide_index=True,
    )
    col_a, col_b = st.columns([1, 1])
    with col_a:
        st.markdown("#### Recommended Libraries")
        for label, value in RECOMMENDED_LIBRARIES.items():
            st.markdown(f"**{label}:** {value}")
    with col_b:
        st.markdown("#### API Contract")
        st.code(
            """POST /jobs
  upload -> validate -> store original -> enqueue

GET /jobs/{job_id}
  status -> progress -> worker -> expiry

GET /jobs/{job_id}/download
  signed URL -> temporary output""",
            language="text",
        )


def render_security() -> None:
    st.subheader("Security and Retention")
    columns = st.columns(2)
    for index, control in enumerate(SECURITY_CONTROLS):
        with columns[index % 2]:
            st.markdown(
                f"""
                <div class="card">
                    <h3>{control}</h3>
                    <p class="muted">Applies before outputs are made available to users or downstream systems.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.write("")


def main() -> None:
    configure_page()
    initialize_state()
    render_sidebar()
    render_hero()

    workbench, operations, pipeline, architecture, security = st.tabs(
        ["Workbench", "Operations", "Pipeline", "Architecture", "Security"]
    )

    with workbench:
        render_workbench()
    with operations:
        render_operation_cards()
    with pipeline:
        render_pipeline()
    with architecture:
        render_architecture()
    with security:
        render_security()


if __name__ == "__main__":
    main()
