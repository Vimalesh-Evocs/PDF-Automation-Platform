from __future__ import annotations

import base64
import csv
import difflib
import html
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

from app.config import BATCH_OPERATIONS, EXCEL_TYPES, IMAGE_TYPES, MAX_UPLOAD_MB, PPT_TYPES, PDF_TYPES, TXT_TYPES, UPLOAD_TYPES, WORD_TYPES
from app.templates import THEMES, get_template
from app.utils import (
    UserFacingError,
    friendly_error,
    hex_to_rgb01,
    human_file_size,
    parse_pages,
    require_package,
    safe_base_name,
    selected_pages,
    wrap_line,
)


MIME_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "zip": "application/zip",
    "txt": "text/plain",
    "html": "text/html",
    "json": "application/json",
    "jpg": "image/jpeg",
    "png": "image/png",
}


def make_download(name: str, data: bytes, mime: str) -> dict[str, Any]:
    return {
        "download_name": name,
        "download_bytes": data,
        "download_mime": mime,
        "result_text": "",
    }


def get_fitz():
    return require_package("fitz", "PyMuPDF")


def read_bytes(file_or_bytes: Any) -> bytes:
    if isinstance(file_or_bytes, bytes):
        return file_or_bytes
    if hasattr(file_or_bytes, "getvalue"):
        return file_or_bytes.getvalue()
    raise UserFacingError("The uploaded file could not be read.")


class _MemoryUpload:
    def __init__(self, name: str, data: bytes):
        self.name = name
        self._data = data

    def getvalue(self) -> bytes:
        return self._data


def file_extension(file_name: str) -> str:
    return file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""


def _add_result_note(result: dict[str, Any], note: str) -> dict[str, Any]:
    if note:
        result["result_text"] = "\n\n".join(part for part in [result.get("result_text", ""), note] if part)
    return result


def _office_conversion_enabled(fields: dict[str, Any]) -> bool:
    return bool(fields.get("use_libreoffice", True))


def _find_libreoffice() -> str | None:
    for executable in ("soffice", "libreoffice", "lowriter"):
        path = shutil.which(executable)
        if path:
            return path
    return None


def _libreoffice_convert(file: Any, output_ext: str, fields: dict[str, Any], filter_name: str = "") -> bytes | None:
    if not _office_conversion_enabled(fields):
        return None

    executable = _find_libreoffice()
    if not executable:
        return None

    input_name = getattr(file, "name", f"input.{file_extension(output_ext)}")
    extension = file_extension(input_name) or "bin"
    input_stem = safe_base_name(input_name, "input")
    convert_to = f"{output_ext}:{filter_name}" if filter_name else output_ext
    timeout = int(fields.get("conversion_timeout_seconds", 120))

    with tempfile.TemporaryDirectory(prefix="pdf-automation-office-") as tmp:
        temp_dir = Path(tmp)
        input_path = temp_dir / f"{input_stem}.{extension}"
        output_dir = temp_dir / "out"
        output_dir.mkdir()
        input_path.write_bytes(read_bytes(file))

        command = [
            executable,
            "--headless",
            "--nologo",
            "--nofirststartwizard",
            "--convert-to",
            convert_to,
            "--outdir",
            str(output_dir),
            str(input_path),
        ]
        completed = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
        candidates = sorted(output_dir.glob(f"*.{output_ext}"))
        if not candidates:
            stderr = completed.stderr.decode("utf-8", errors="ignore").strip()
            stdout = completed.stdout.decode("utf-8", errors="ignore").strip()
            if completed.returncode != 0 and (stderr or stdout):
                raise UserFacingError(f"LibreOffice conversion failed: {(stderr or stdout)[:240]}")
            return None
        return candidates[0].read_bytes()


def _render_page_pixmap(page: Any, scale: float, alpha: bool = False):
    matrix = get_fitz().Matrix(scale, scale)
    return page.get_pixmap(matrix=matrix, alpha=alpha)


def _pdf_color_to_rgb(color: int | None) -> tuple[int, int, int] | None:
    if color is None:
        return None
    return ((color >> 16) & 255, (color >> 8) & 255, color & 255)


def _normalize_reportlab_font(font_name: str) -> str:
    if font_name in {"Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique", "Times-Roman", "Times-Italic", "Courier"}:
        return font_name
    return "Helvetica"


def _clean_signature_image(data: bytes) -> bytes:
    image_module = require_package("PIL.Image", "Pillow")
    with image_module.open(BytesIO(data)) as image:
        image = image.convert("RGBA")
        pixels = []
        for red, green, blue, alpha in image.getdata():
            if alpha and red > 242 and green > 242 and blue > 242:
                pixels.append((255, 255, 255, 0))
            else:
                pixels.append((red, green, blue, alpha))
        image.putdata(pixels)
        output = BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()


def _signature_image_bytes(file: Any, remove_background: bool = True) -> bytes:
    data = read_bytes(file)
    extension = file_extension(getattr(file, "name", "signature.png"))
    if extension == "svg" or data.lstrip().lower().startswith(b"<svg"):
        fitz = get_fitz()
        try:
            with fitz.open(stream=data, filetype="svg") as svg_doc:
                pixmap = svg_doc[0].get_pixmap(alpha=True)
                return pixmap.tobytes("png")
        except Exception as exc:
            raise UserFacingError("The SVG signature could not be rendered.") from exc
    if remove_background:
        return _clean_signature_image(data)
    return data


def _signature_timestamp(fields: dict[str, Any]) -> str:
    timestamp = fields.get("signing_timestamp", "").strip()
    if timestamp:
        return timestamp
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def ensure_files(files: list[Any], count: int = 1, label: str = "file") -> None:
    if len(files) < count:
        raise UserFacingError(f"Upload at least {count} {label}.")


def ensure_pdf_files(files: list[Any], count: int = 1) -> None:
    ensure_files(files, count, "PDF file")
    candidates = files if count != 1 else files[:1]
    for item in candidates:
        if not getattr(item, "name", "").lower().endswith(".pdf"):
            raise UserFacingError("Please upload a valid PDF file.")


def validate_upload(file: Any, allowed_types: list[str] | None = None) -> dict[str, Any]:
    allowed = set(allowed_types or UPLOAD_TYPES)
    name = getattr(file, "name", "uploaded-file")
    data = read_bytes(file)
    extension = file_extension(name)
    if extension not in allowed:
        raise UserFacingError("Please upload a supported file type.")
    if not data:
        raise UserFacingError("The uploaded file is empty.")
    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise UserFacingError(f"Files are limited to {MAX_UPLOAD_MB} MB.")

    warning = ""
    if extension == "pdf":
        fitz = get_fitz()
        try:
            with fitz.open(stream=data, filetype="pdf") as doc:
                if doc.page_count == 0:
                    raise UserFacingError("The uploaded PDF has no pages.")
                if doc.needs_pass:
                    warning = "This PDF is password-protected. Enter the password before processing."
        except UserFacingError:
            raise
        except Exception as exc:
            raise UserFacingError("The uploaded file appears damaged and cannot be processed.") from exc
    elif extension in WORD_TYPES:
        docx = require_package("docx", "python-docx")
        try:
            docx.Document(BytesIO(data))
        except Exception as exc:
            raise UserFacingError("Please upload a valid Word document.") from exc
    elif extension in PPT_TYPES:
        pptx = require_package("pptx", "python-pptx")
        try:
            pptx.Presentation(BytesIO(data))
        except Exception as exc:
            raise UserFacingError("Please upload a valid PowerPoint .pptx file.") from exc
    elif extension in EXCEL_TYPES:
        openpyxl = require_package("openpyxl")
        try:
            openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True).close()
        except Exception as exc:
            raise UserFacingError("Please upload a valid Excel .xlsx file.") from exc
    elif extension in IMAGE_TYPES:
        image_module = require_package("PIL.Image", "Pillow")
        try:
            with image_module.open(BytesIO(data)) as image:
                image.verify()
        except Exception as exc:
            raise UserFacingError("Please upload a valid image file.") from exc
    elif extension in TXT_TYPES:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                data.decode("latin-1")
            except UnicodeDecodeError as exc:
                raise UserFacingError("Please upload a readable text file.") from exc

    return {
        "name": name,
        "extension": extension,
        "size": len(data),
        "size_label": human_file_size(len(data)),
        "warning": warning,
    }


def read_pdf(file_or_bytes: Any, password: str = ""):
    fitz = get_fitz()
    data = read_bytes(file_or_bytes)
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise UserFacingError("The uploaded file appears damaged and cannot be processed.") from exc
    if doc.needs_pass:
        if not password or not doc.authenticate(password):
            doc.close()
            raise UserFacingError("This PDF is password-protected. Enter the correct password and try again.")
    return doc


def pdf_bytes(doc: Any, **save_options: Any) -> bytes:
    output = BytesIO()
    doc.save(output, **save_options)
    return output.getvalue()


def is_scanned_pdf(doc: Any, sample_pages: int = 3) -> bool:
    if doc.page_count == 0:
        return False
    pages_to_check = min(doc.page_count, sample_pages)
    selectable_chars = 0
    image_count = 0
    for index in range(pages_to_check):
        page = doc[index]
        selectable_chars += len(page.get_text("text").strip())
        image_count += len(page.get_images(full=True))
    return selectable_chars < 30 and image_count > 0


def inspect_pdf(file: Any, password: str = "") -> dict[str, Any]:
    fitz = get_fitz()
    data = read_bytes(file)
    name = getattr(file, "name", "uploaded.pdf")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise UserFacingError("The uploaded file appears damaged and cannot be processed.") from exc

    encrypted = bool(doc.needs_pass)
    locked = False
    if doc.needs_pass:
        locked = not bool(password and doc.authenticate(password))
    version = doc.metadata.get("format") or "PDF"
    info = {
        "name": name,
        "file_size": human_file_size(len(data)),
        "page_count": doc.page_count,
        "pdf_version": version,
        "encrypted": "Yes" if encrypted else "No",
        "locked": "Locked" if locked else "Unlocked",
        "scanned": "Unknown" if locked else ("Likely scanned" if is_scanned_pdf(doc) else "Selectable text available"),
    }
    doc.close()
    return info


def render_pdf_page(file_or_bytes: Any, page_index: int = 0, password: str = "", zoom: float = 1.4) -> bytes:
    doc = read_pdf(file_or_bytes, password)
    if doc.page_count == 0:
        doc.close()
        raise UserFacingError("The uploaded PDF has no pages.")
    safe_page = min(max(page_index, 0), doc.page_count - 1)
    matrix = get_fitz().Matrix(zoom, zoom)
    pixmap = doc[safe_page].get_pixmap(matrix=matrix, alpha=False)
    data = pixmap.tobytes("png")
    doc.close()
    return data


def render_template_preview_html(fields: dict[str, Any]) -> str:
    theme = THEMES.get(fields.get("theme", "Corporate"), THEMES["Corporate"])
    accent = fields.get("custom_accent") if fields.get("theme") == "Custom" else theme["accent"]
    title = html.escape(fields.get("title", "Untitled Document"))
    header = html.escape(fields.get("header", ""))
    footer = html.escape(fields.get("footer", ""))
    body = html.escape(fields.get("body", "")).replace("\n", "<br>")
    extra_fields = fields.get("dynamic_fields", {})
    extra_html = "".join(
        f"<tr><th>{html.escape(key)}</th><td>{html.escape(value)}</td></tr>"
        for key, value in extra_fields.items()
        if str(value).strip()
    )
    return f"""
    <div class="doc-preview" style="border:1px solid #dadde3;border-radius:8px;background:#fff;min-height:520px;padding:34px;box-shadow:0 10px 24px rgba(23,19,15,.06)">
        <div style="height:10px;background:{accent};border-radius:8px;margin:-34px -34px 28px"></div>
        <div style="color:#68707a;font-size:12px;text-transform:uppercase;font-weight:700">{header}</div>
        <h2 style="margin:12px 0 18px;color:#17130f;font-size:28px">{title}</h2>
        <table style="border-collapse:collapse;width:100%;margin-bottom:24px">{extra_html}</table>
        <div style="font-size:14px;line-height:1.7;color:#23272f">{body or '&nbsp;'}</div>
        <div style="border-top:1px solid #e5e7eb;margin-top:34px;padding-top:12px;color:#68707a;font-size:12px">{footer}</div>
    </div>
    """


def generate_pdf_from_template(fields: dict[str, Any]) -> dict[str, Any]:
    reportlab = require_package("reportlab")
    platypus = __import__(
        "reportlab.platypus",
        fromlist=["SimpleDocTemplate", "Paragraph", "Spacer", "Table", "TableStyle", "Image"],
    )
    styles_module = __import__("reportlab.lib.styles", fromlist=["getSampleStyleSheet", "ParagraphStyle"])
    pagesizes = __import__("reportlab.lib.pagesizes", fromlist=["A4", "letter", "landscape"])
    colors = __import__("reportlab.lib.colors", fromlist=["HexColor", "black", "white"])
    units = __import__("reportlab.lib.units", fromlist=["inch"])
    image_reader_module = __import__("reportlab.lib.utils", fromlist=["ImageReader"])

    selected = get_template(fields.get("template", "Invoice"))
    theme = THEMES.get(fields.get("theme", "Corporate"), THEMES["Corporate"])
    accent_hex = fields.get("custom_accent") if fields.get("theme") == "Custom" else theme["accent"]
    accent = colors.HexColor(accent_hex)
    muted = colors.HexColor(theme["muted"])

    page_size = pagesizes.A4 if fields.get("page_size", "A4") == "A4" else pagesizes.letter
    if fields.get("page_orientation") == "Landscape":
        page_size = pagesizes.landscape(page_size)
    margin_map = {"Narrow": 30, "Normal": 48, "Wide": 72}
    margin = margin_map.get(fields.get("margin_size", "Normal"), 48)
    alignment_map = {"Left": 0, "Center": 1, "Right": 2, "Justify": 4}
    line_spacing_map = {"Compact": 3, "Normal": 5, "Comfortable": 8}
    body_font_size = int(fields.get("font_size", 11))
    body_leading = body_font_size + line_spacing_map.get(fields.get("line_spacing", "Normal"), 5)

    output = BytesIO()
    pdf = platypus.SimpleDocTemplate(
        output,
        pagesize=page_size,
        rightMargin=margin,
        leftMargin=margin,
        topMargin=max(84, margin + 36),
        bottomMargin=max(54, margin),
        title=fields.get("title") or selected.title,
    )
    styles = styles_module.getSampleStyleSheet()
    styles.add(
        styles_module.ParagraphStyle(
            name="DocTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=int(fields.get("title_size", 24)),
            leading=int(fields.get("title_size", 24)) + 6,
            textColor=colors.HexColor("#17130f"),
            spaceAfter=18,
            alignment=alignment_map.get(fields.get("text_alignment", "Left"), 0),
        )
    )
    styles.add(
        styles_module.ParagraphStyle(
            name="DocBody",
            parent=styles["BodyText"],
            fontName=fields.get("font", "Helvetica"),
            fontSize=body_font_size,
            leading=body_leading,
            textColor=colors.HexColor(fields.get("body_color", "#23272f")),
            spaceAfter=9,
            alignment=alignment_map.get(fields.get("text_alignment", "Left"), 0),
        )
    )

    title = fields.get("title") or selected.title
    header = fields.get("header", "")
    footer = fields.get("footer", "")
    dynamic_fields = fields.get("dynamic_fields", {})
    body = fields.get("body", selected.body)
    logo_file = fields.get("logo_file")
    logo_bytes = read_bytes(logo_file) if logo_file else None

    def draw_header_footer(canvas, doc) -> None:
        width, height = page_size
        canvas.saveState()
        accent_bar = fields.get("accent_bar", "Top bar")
        if accent_bar != "None":
            canvas.setFillColor(muted)
            canvas.rect(0, height - 72, width, 72, fill=True, stroke=False)
            canvas.setFillColor(accent)
            if accent_bar == "Left rail":
                canvas.rect(0, 0, 10, height, fill=True, stroke=False)
            else:
                canvas.rect(0, height - 72, width, 8, fill=True, stroke=False)
        canvas.setFillColor(colors.HexColor("#4f5661"))
        canvas.setFont("Helvetica", 9)
        if header:
            canvas.drawString(48, height - 44, header[:95])
        if logo_bytes:
            try:
                logo = image_reader_module.ImageReader(BytesIO(logo_bytes))
                canvas.drawImage(logo, width - 112, height - 62, width=64, height=38, preserveAspectRatio=True, mask="auto")
            except Exception:
                pass
        canvas.setFillColor(colors.HexColor("#68707a"))
        canvas.setFont("Helvetica", 8)
        if footer:
            canvas.drawString(48, 32, footer[:105])
        if fields.get("include_page_numbers", True):
            canvas.drawRightString(width - 48, 32, str(doc.page))
        canvas.restoreState()

    story: list[Any] = [platypus.Paragraph(html.escape(title), styles["DocTitle"])]

    table_rows = [[html.escape(key), html.escape(value)] for key, value in dynamic_fields.items() if str(value).strip()]
    if table_rows:
        table = platypus.Table(table_rows, colWidths=[1.7 * units.inch, 4.7 * units.inch])
        table.setStyle(
            platypus.TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), muted),
                    ("TEXTCOLOR", (0, 0), (0, -1), accent),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#dadde3")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.extend([table, platypus.Spacer(1, 18)])

    for raw_line in body.splitlines() or [""]:
        line = raw_line.rstrip()
        if not line:
            story.append(platypus.Spacer(1, 8))
            continue
        style = styles["Heading2"] if len(line) <= 54 and not line.endswith(".") else styles["DocBody"]
        for wrapped in wrap_line(line, 105):
            story.append(platypus.Paragraph(html.escape(wrapped), style))

    pdf.build(story, onFirstPage=draw_header_footer, onLaterPages=draw_header_footer)
    data = output.getvalue()
    if fields.get("optimize_generated_pdf", True):
        try:
            fitz = get_fitz()
            optimized = fitz.open(stream=data, filetype="pdf")
            data = pdf_bytes(optimized, garbage=4, deflate=True, clean=True)
            optimized.close()
        except Exception:
            pass
    return make_download(f"{safe_base_name(title)}.pdf", data, MIME_TYPES["pdf"])


def merge_pdfs(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files, 2)
    fitz = get_fitz()
    output = fitz.open()
    for file in files:
        source = read_pdf(file, fields.get("password", ""))
        output.insert_pdf(source)
        source.close()
    data = pdf_bytes(output)
    output.close()
    return make_download("merged.pdf", data, MIME_TYPES["pdf"])


def split_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    pages = parse_pages(fields.get("page_range", ""), source.page_count)
    output = fitz.open()
    for page_index in pages:
        output.insert_pdf(source, from_page=page_index, to_page=page_index)
    name = f"{safe_base_name(files[0].name)}-split.pdf"
    data = pdf_bytes(output)
    source.close()
    output.close()
    return make_download(name, data, MIME_TYPES["pdf"])


def remove_pages(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    if not fields.get("page_range", "").strip():
        source.close()
        raise UserFacingError("Enter the pages to remove, such as 2,4-5.")
    remove = set(parse_pages(fields.get("page_range", ""), source.page_count))
    keep = [index for index in range(source.page_count) if index not in remove]
    if not keep:
        source.close()
        raise UserFacingError("At least one page must remain after removing pages.")
    output = fitz.open()
    for page_index in keep:
        output.insert_pdf(source, from_page=page_index, to_page=page_index)
    data = pdf_bytes(output)
    output.close()
    source.close()
    return make_download(f"{safe_base_name(files[0].name)}-pages-removed.pdf", data, MIME_TYPES["pdf"])


def extract_pages(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    return split_pdf(files, fields)


def organize_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    order_text = fields.get("page_order", "").strip() or fields.get("page_range", "").strip()
    if not order_text:
        source.close()
        raise UserFacingError("Enter a page order such as 3,1,2 or 1-2,5.")
    pages = parse_pages(order_text, source.page_count)
    output = fitz.open()
    for page_index in pages:
        output.insert_pdf(source, from_page=page_index, to_page=page_index)
    data = pdf_bytes(output)
    output.close()
    source.close()
    return make_download(f"{safe_base_name(files[0].name)}-organized.pdf", data, MIME_TYPES["pdf"])


def compress_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    name = f"{safe_base_name(files[0].name)}-compressed.pdf"
    data = pdf_bytes(source, garbage=4, deflate=True, clean=True)
    source.close()
    return make_download(name, data, MIME_TYPES["pdf"])


def repair_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    data = pdf_bytes(source, garbage=4, deflate=True, clean=True, pretty=False)
    source.close()
    return make_download(f"{safe_base_name(files[0].name)}-repaired.pdf", data, MIME_TYPES["pdf"])


def extract_text_from_pdf(file: Any, password: str = "") -> str:
    source = read_pdf(file, password)
    parts = [page.get_text("text").strip() for page in source]
    source.close()
    return "\n\n".join(part for part in parts if part)


def _configure_docx_page(section: Any, width: float, height: float, margin: float = 0) -> None:
    shared = __import__("docx.shared", fromlist=["Pt"])
    section.page_width = shared.Pt(width)
    section.page_height = shared.Pt(height)
    section.top_margin = shared.Pt(margin)
    section.bottom_margin = shared.Pt(margin)
    section.left_margin = shared.Pt(margin)
    section.right_margin = shared.Pt(margin)


def _bbox_intersects(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])


def _add_hyperlink_run(paragraph: Any, text: str, url: str, span: dict[str, Any], shared: Any) -> None:
    relationship = __import__("docx.opc.constants", fromlist=["RELATIONSHIP_TYPE"])
    oxml = __import__("docx.oxml", fromlist=["OxmlElement"])
    ns = __import__("docx.oxml.ns", fromlist=["qn"])

    part = paragraph.part
    relationship_id = part.relate_to(url, relationship.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    hyperlink = oxml.OxmlElement("w:hyperlink")
    hyperlink.set(ns.qn("r:id"), relationship_id)

    run_element = oxml.OxmlElement("w:r")
    properties = oxml.OxmlElement("w:rPr")
    color = oxml.OxmlElement("w:color")
    color.set(ns.qn("w:val"), "0563C1")
    underline = oxml.OxmlElement("w:u")
    underline.set(ns.qn("w:val"), "single")
    properties.append(color)
    properties.append(underline)
    run_element.append(properties)

    text_element = oxml.OxmlElement("w:t")
    text_element.text = text
    run_element.append(text_element)
    hyperlink.append(run_element)
    paragraph._p.append(hyperlink)


def _add_styled_run(paragraph: Any, span: dict[str, Any], shared: Any, hyperlink: str | None = None) -> bool:
    text = span.get("text", "")
    if not text:
        return False
    if hyperlink:
        _add_hyperlink_run(paragraph, text, hyperlink, span, shared)
        return True

    run = paragraph.add_run(text)
    font_name = str(span.get("font", ""))
    flags = int(span.get("flags", 0))
    run.bold = bool(flags & 16 or "bold" in font_name.lower())
    run.italic = bool(flags & 2 or "italic" in font_name.lower() or "oblique" in font_name.lower())
    run.font.superscript = bool(flags & 1)
    run.font.underline = "underline" in font_name.lower()
    run.font.strike = "strike" in font_name.lower()
    run.font.size = shared.Pt(max(1, float(span.get("size", 11))))
    color = _pdf_color_to_rgb(span.get("color"))
    if color:
        run.font.color.rgb = shared.RGBColor(*color)
    if font_name:
        run.font.name = font_name.split("+")[-1]
    return True


def _line_alignment(line_bbox: tuple[float, float, float, float], page_width: float) -> int:
    enum_text = __import__("docx.enum.text", fromlist=["WD_ALIGN_PARAGRAPH"])
    x0, _, x1, _ = line_bbox
    line_width = x1 - x0
    center_delta = abs(((x0 + x1) / 2) - (page_width / 2))
    if center_delta < page_width * 0.04 and line_width < page_width * 0.82:
        return enum_text.WD_ALIGN_PARAGRAPH.CENTER
    if x0 > page_width * 0.55:
        return enum_text.WD_ALIGN_PARAGRAPH.RIGHT
    return enum_text.WD_ALIGN_PARAGRAPH.LEFT


def _table_data_by_page(file: Any) -> dict[int, list[dict[str, Any]]]:
    try:
        pdfplumber = require_package("pdfplumber")
    except UserFacingError:
        return {}

    pages: dict[int, list[dict[str, Any]]] = {}
    try:
        with pdfplumber.open(BytesIO(read_bytes(file))) as pdf:
            for index, page in enumerate(pdf.pages):
                page_tables = []
                for table in page.find_tables() or []:
                    data = table.extract() or []
                    if data:
                        page_tables.append({"bbox": tuple(table.bbox), "data": data})
                pages[index] = page_tables
    except Exception:
        return {}
    return pages


def _add_native_table(document: Any, table_info: dict[str, Any], shared: Any) -> None:
    table_data = table_info["data"]
    rows = len(table_data)
    cols = max(len(row or []) for row in table_data)
    if not rows or not cols:
        return

    table = document.add_table(rows=rows, cols=cols)
    table.style = "Table Grid"
    x0, _, x1, _ = table_info["bbox"]
    col_width = max(24, (x1 - x0) / cols)
    for row_index, row in enumerate(table_data):
        for col_index in range(cols):
            cell = table.cell(row_index, col_index)
            cell.width = shared.Pt(col_width)
            value = row[col_index] if row and col_index < len(row) and row[col_index] is not None else ""
            cell.text = str(value)


def _image_bytes_for_docx(image_bytes: bytes) -> bytes:
    try:
        image_module = require_package("PIL.Image", "Pillow")
        image = image_module.open(BytesIO(image_bytes))
        output = BytesIO()
        if image.mode in ("RGBA", "P"):
            image = image.convert("RGB")
        image.save(output, format="PNG")
        return output.getvalue()
    except Exception:
        return image_bytes


def _render_pdf_similarity_pages(pdf_data: bytes, scale: float = 0.75, max_pages: int = 6) -> list[Any]:
    fitz = get_fitz()
    image_module = require_package("PIL.Image", "Pillow")
    doc = fitz.open(stream=pdf_data, filetype="pdf")
    pages = []
    try:
        matrix = fitz.Matrix(scale, scale)
        for page in list(doc)[:max_pages]:
            pixmap = page.get_pixmap(matrix=matrix, alpha=False)
            pages.append(image_module.open(BytesIO(pixmap.tobytes("png"))).convert("RGB"))
    finally:
        doc.close()
    return pages


def _image_similarity(left: Any, right: Any) -> float:
    image_chops = require_package("PIL.ImageChops", "Pillow")
    image_stat = require_package("PIL.ImageStat", "Pillow")
    if left.size != right.size:
        right = right.resize(left.size)
    diff = image_chops.difference(left, right)
    stat = image_stat.Stat(diff)
    rms = (sum(value * value for value in stat.rms) / max(1, len(stat.rms))) ** 0.5
    return max(0.0, min(1.0, 1.0 - (rms / 255.0)))


def _pdf_page_metrics(pdf_data: bytes, max_pages: int = 6) -> list[dict[str, Any]]:
    fitz = get_fitz()
    doc = fitz.open(stream=pdf_data, filetype="pdf")
    metrics: list[dict[str, Any]] = []
    try:
        for page in list(doc)[:max_pages]:
            fonts: set[str] = set()
            line_boxes: list[tuple[float, float, float, float]] = []
            for block in page.get_text("dict").get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    line_boxes.append(tuple(line.get("bbox", (0, 0, 0, 0))))
                    for span in line.get("spans", []):
                        font_name = str(span.get("font", "")).split("+")[-1]
                        if font_name:
                            fonts.add(font_name)
            metrics.append(
                {
                    "width": page.rect.width,
                    "height": page.rect.height,
                    "images": len(page.get_images(full=True)),
                    "fonts": fonts,
                    "line_boxes": line_boxes,
                    "line_count": len(line_boxes),
                }
            )
    finally:
        doc.close()

    try:
        pdfplumber = require_package("pdfplumber")
        with pdfplumber.open(BytesIO(pdf_data)) as pdf:
            for index, page in enumerate(pdf.pages[:max_pages]):
                if index < len(metrics):
                    metrics[index]["tables"] = len(page.find_tables() or [])
    except Exception:
        for page_metrics in metrics:
            page_metrics["tables"] = None
    return metrics


def _position_accuracy(source: dict[str, Any], converted: dict[str, Any]) -> float:
    source_lines = source.get("line_boxes", [])
    converted_lines = converted.get("line_boxes", [])
    if not source_lines and not converted_lines:
        return 1.0
    if not source_lines or not converted_lines:
        return 0.0
    comparable = min(len(source_lines), len(converted_lines), 80)
    width = max(1.0, float(source.get("width", 1)))
    height = max(1.0, float(source.get("height", 1)))
    errors = []
    for index in range(comparable):
        sx0, sy0, sx1, sy1 = source_lines[index]
        cx0, cy0, cx1, cy1 = converted_lines[index]
        source_center = ((sx0 + sx1) / 2 / width, (sy0 + sy1) / 2 / height)
        converted_center = ((cx0 + cx1) / 2 / width, (cy0 + cy1) / 2 / height)
        errors.append(abs(source_center[0] - converted_center[0]) + abs(source_center[1] - converted_center[1]))
    count_penalty = abs(len(source_lines) - len(converted_lines)) / max(len(source_lines), len(converted_lines), 1)
    mean_error = (sum(errors) / max(1, len(errors))) + (count_penalty * 0.25)
    return max(0.0, min(1.0, 1.0 - mean_error))


def _format_pdf_to_word_qa_report(report: dict[str, Any]) -> str:
    lines = [
        "PDF to Word Visual QA Report",
        f"Status: {report['status']}",
        f"Threshold: {report['threshold']:.0%}",
    ]
    if report.get("overall_similarity") is not None:
        lines.append(f"Overall visual similarity: {report['overall_similarity']:.1%}")
    if report.get("layout_similarity") is not None:
        lines.append(f"Layout similarity: {report['layout_similarity']:.1%}")
    if report.get("text_positioning_accuracy") is not None:
        lines.append(f"Text positioning accuracy: {report['text_positioning_accuracy']:.1%}")
    lines.append(f"Source pages checked: {report.get('source_page_count', 0)}")
    lines.append(f"Converted pages checked: {report.get('converted_page_count', 0)}")
    if report.get("page_scores"):
        lines.append("Per-page visual similarity:")
        for page in report["page_scores"]:
            lines.append(f"  Page {page['page']}: {page['similarity']:.1%}")
    for title, key in [
        ("Missing elements", "missing_elements"),
        ("Layout mismatches", "layout_mismatches"),
        ("Font substitutions", "font_substitutions"),
        ("Table differences", "table_differences"),
        ("Image differences", "image_differences"),
        ("Alignment issues", "alignment_issues"),
    ]:
        values = report.get(key) or []
        lines.append(f"{title}:")
        lines.extend(f"  - {value}" for value in values)
        if not values:
            lines.append("  - None detected by automated checks")
    if report.get("messages"):
        lines.append("Messages:")
        lines.extend(f"  - {value}" for value in report["messages"])
    return "\n".join(lines)


def _verify_pdf_to_word_visual_similarity(source_pdf: bytes, docx_data: bytes, fields: dict[str, Any]) -> dict[str, Any]:
    threshold = float(fields.get("pdf_to_word_min_similarity", 0.95))
    source_page_count = 0
    try:
        fitz = get_fitz()
        source_doc = fitz.open(stream=source_pdf, filetype="pdf")
        source_page_count = source_doc.page_count
        source_doc.close()
    except Exception:
        source_page_count = 0
    report: dict[str, Any] = {
        "status": "skipped",
        "threshold": threshold,
        "overall_similarity": None,
        "layout_similarity": None,
        "text_positioning_accuracy": None,
        "page_scores": [],
        "missing_elements": [],
        "layout_mismatches": [],
        "font_substitutions": [],
        "table_differences": [],
        "image_differences": [],
        "alignment_issues": [],
        "messages": [],
        "source_page_count": source_page_count,
        "converted_page_count": 0,
    }

    if not _find_libreoffice():
        report["messages"].append("LibreOffice was not found on PATH, so visual comparison was skipped gracefully.")
        report["messages"].append('Install LibreOffice and ensure soffice is available, for example: "C:\\Program Files\\LibreOffice\\program\\soffice.exe".')
        return report

    verification_pdf = _libreoffice_convert(
        _MemoryUpload("converted.docx", docx_data),
        "pdf",
        {**fields, "use_libreoffice": True, "conversion_timeout_seconds": fields.get("conversion_timeout_seconds", 120)},
    )
    if not verification_pdf:
        report["messages"].append("LibreOffice was found, but it did not render the generated DOCX back to PDF.")
        return report

    source_pages = _render_pdf_similarity_pages(source_pdf)
    converted_pages = _render_pdf_similarity_pages(verification_pdf)
    if not source_pages or not converted_pages:
        report["messages"].append("Visual QA could not render one or more documents for image comparison.")
        return report

    page_scores = []
    for index, (source_page, converted_page) in enumerate(zip(source_pages, converted_pages), start=1):
        page_scores.append({"page": index, "similarity": _image_similarity(source_page, converted_page)})
    page_count_penalty = abs(len(source_pages) - len(converted_pages)) * 0.05
    visual_similarity = max(0.0, (sum(page["similarity"] for page in page_scores) / len(page_scores)) - page_count_penalty)

    source_metrics = _pdf_page_metrics(source_pdf)
    converted_metrics = _pdf_page_metrics(verification_pdf)
    compared_metrics = list(zip(source_metrics, converted_metrics))
    position_scores = [_position_accuracy(source, converted) for source, converted in compared_metrics]
    text_positioning = sum(position_scores) / len(position_scores) if position_scores else None

    for index, (source, converted) in enumerate(compared_metrics, start=1):
        if source.get("images", 0) > converted.get("images", 0):
            report["image_differences"].append(
                f"Page {index}: source has {source.get('images', 0)} images, converted render has {converted.get('images', 0)}."
            )
        if source.get("tables") is not None and converted.get("tables") is not None and source.get("tables") != converted.get("tables"):
            report["table_differences"].append(
                f"Page {index}: source has {source.get('tables')} detected tables, converted render has {converted.get('tables')}."
            )
        missing_fonts = sorted(source.get("fonts", set()) - converted.get("fonts", set()))
        if missing_fonts:
            report["font_substitutions"].append(f"Page {index}: missing or substituted fonts: {', '.join(missing_fonts[:8])}.")
        if position_scores and position_scores[index - 1] < threshold:
            report["alignment_issues"].append(f"Page {index}: text positioning score {position_scores[index - 1]:.1%}.")

    if len(source_pages) != len(converted_pages):
        report["layout_mismatches"].append(f"Page count changed from {len(source_pages)} to {len(converted_pages)}.")
    clipped_pages = [page["page"] for page in page_scores if page["similarity"] < threshold]
    if clipped_pages:
        report["layout_mismatches"].append(f"Pages below threshold: {', '.join(map(str, clipped_pages))}.")

    report.update(
        {
            "status": "passed" if visual_similarity >= threshold and not report["layout_mismatches"] else "failed",
            "overall_similarity": visual_similarity,
            "layout_similarity": visual_similarity,
            "text_positioning_accuracy": text_positioning,
            "page_scores": page_scores,
            "source_page_count": len(source_pages),
            "converted_page_count": len(converted_pages),
        }
    )
    return report


def _convert_pdf_to_docx_with_pdf2docx(input_path: Path, output_path: Path, password: str | None) -> str:
    pdf2docx = require_package("pdf2docx", "pdf2docx")
    converter = None
    try:
        try:
            converter = pdf2docx.Converter(str(input_path), password=password)
        except TypeError:
            converter = pdf2docx.Converter(str(input_path))
        converter.convert(str(output_path), start=0, end=None, multi_processing=False)
    finally:
        if converter is not None:
            converter.close()
    return "pdf2docx"


def _convert_pdf_to_docx_with_aspose(input_path: Path, output_path: Path) -> str:
    words = require_package("aspose.words", "aspose-words")
    document = words.Document(str(input_path))
    document.save(str(output_path), words.SaveFormat.DOCX)
    return "aspose-words"


def _convert_pdf_to_docx_enterprise(input_path: Path, output_path: Path, password: str | None, fields: dict[str, Any]) -> str:
    engine = str(fields.get("pdf_to_word_engine") or os.getenv("PDF_TO_WORD_ENGINE", "auto")).strip().lower()
    if engine in {"aspose", "aspose-words", "aspose.words"}:
        return _convert_pdf_to_docx_with_aspose(input_path, output_path)
    if engine in {"adobe", "adobe-pdf-services"}:
        raise UserFacingError(
            "Adobe PDF Services is not configured in this local app. Configure an Adobe provider adapter or set PDF_TO_WORD_ENGINE=pdf2docx."
        )
    if engine not in {"auto", "pdf2docx", "local"}:
        raise UserFacingError("PDF_TO_WORD_ENGINE must be one of: auto, pdf2docx, aspose, adobe.")
    return _convert_pdf_to_docx_with_pdf2docx(input_path, output_path, password)


def _pdf_to_word_high_fidelity(file: Any, fields: dict[str, Any]) -> dict[str, Any]:
    password = fields.get("password", "") or None
    base_name = safe_base_name(file.name)
    source_pdf = read_bytes(file)

    with tempfile.TemporaryDirectory(prefix="pdf-automation-pdf2docx-") as tmp:
        temp_dir = Path(tmp)
        input_path = temp_dir / f"{base_name}.pdf"
        output_path = temp_dir / f"{base_name}.docx"
        input_path.write_bytes(source_pdf)

        engine_used = _convert_pdf_to_docx_enterprise(input_path, output_path, password, fields)

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise UserFacingError("The high-fidelity PDF to Word converter did not produce a DOCX output.")

        docx_data = output_path.read_bytes()
        qa_report = _verify_pdf_to_word_visual_similarity(source_pdf, docx_data, fields)
        qa_report_text = _format_pdf_to_word_qa_report(qa_report)
        similarity = qa_report.get("overall_similarity")
        if qa_report["status"] == "failed":
            raise UserFacingError(
                "Visual QA failed and the DOCX was not returned because it did not meet the formatting requirement.\n\n"
                f"{qa_report_text}"
            )

        result = make_download(f"{base_name}.docx", docx_data, MIME_TYPES["docx"])
        return _add_result_note(
            result,
            f"Used {engine_used} high-fidelity editable conversion. Full-page screenshot conversion remains disabled.\n\n"
            f"{qa_report_text}",
        )


def _pdf_to_word_editable(file: Any, source: Any, fields: dict[str, Any]) -> dict[str, Any]:
    docx = require_package("docx", "python-docx")
    shared = __import__("docx.shared", fromlist=["Pt", "RGBColor"])
    enum_section = __import__("docx.enum.section", fromlist=["WD_SECTION"])

    if is_scanned_pdf(source):
        raise UserFacingError(
            "This document appears scanned. Run OCR PDF first, then convert the OCR output to Word. "
            "Image-backed DOCX conversion is disabled because PDF to Word must remain editable."
        )

    document = docx.Document()
    if fields.get("include_conversion_metadata"):
        document.core_properties.subject = "Editable PDF conversion"
        document.core_properties.keywords = "pdf, conversion, editable"

    extracted_any_text = False
    table_pages = _table_data_by_page(file)

    for page_index, page in enumerate(source):
        section = document.sections[-1] if page_index == 0 else document.add_section(enum_section.WD_SECTION.NEW_PAGE)
        _configure_docx_page(section, page.rect.width, page.rect.height, margin=0)

        page_tables = table_pages.get(page_index, [])
        links = [
            {
                "bbox": tuple(link.get("from")) if link.get("from") else None,
                "uri": link.get("uri"),
            }
            for link in page.get_links()
            if link.get("uri")
        ]
        items: list[dict[str, Any]] = []
        blocks = page.get_text("dict").get("blocks", [])
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                line_bbox = tuple(line.get("bbox", (0, 0, 0, 0)))
                if any(_bbox_intersects(line_bbox, table_info["bbox"]) for table_info in page_tables):
                    continue
                items.append({"type": "line", "bbox": line_bbox, "line": line})

        for table_info in page_tables:
            items.append({"type": "table", "bbox": table_info["bbox"], "table": table_info})

        seen_images: set[tuple[int, int, int, int, int]] = set()
        for image in page.get_images(full=True):
            xref = image[0]
            for rect in page.get_image_rects(xref):
                image_key = (xref, int(rect.x0), int(rect.y0), int(rect.x1), int(rect.y1))
                if image_key in seen_images:
                    continue
                seen_images.add(image_key)
                extracted = source.extract_image(xref)
                items.append(
                    {
                        "type": "image",
                        "bbox": (rect.x0, rect.y0, rect.x1, rect.y1),
                        "image": extracted["image"],
                    }
                )

        previous_bottom = 0.0
        for item in sorted(items, key=lambda value: (value["bbox"][1], value["bbox"][0])):
            bbox = item["bbox"]
            top_gap = max(0, bbox[1] - previous_bottom)
            if item["type"] == "line":
                paragraph = document.add_paragraph()
                paragraph.paragraph_format.left_indent = shared.Pt(max(0, bbox[0]))
                paragraph.paragraph_format.right_indent = shared.Pt(max(0, page.rect.width - bbox[2]))
                paragraph.paragraph_format.space_before = shared.Pt(min(top_gap, 36))
                paragraph.paragraph_format.space_after = shared.Pt(0)
                paragraph.paragraph_format.line_spacing = 1
                paragraph.alignment = _line_alignment(bbox, page.rect.width)

                for span in item["line"].get("spans", []):
                    span_bbox = tuple(span.get("bbox", bbox))
                    hyperlink = next(
                        (link["uri"] for link in links if link["bbox"] and _bbox_intersects(span_bbox, link["bbox"])),
                        None,
                    )
                    if _add_styled_run(paragraph, span, shared, hyperlink):
                        extracted_any_text = True
            elif item["type"] == "table":
                if top_gap > 2:
                    spacer = document.add_paragraph()
                    spacer.paragraph_format.space_before = shared.Pt(min(top_gap, 36))
                _add_native_table(document, item["table"], shared)
            elif item["type"] == "image":
                paragraph = document.add_paragraph()
                paragraph.paragraph_format.left_indent = shared.Pt(max(0, bbox[0]))
                paragraph.paragraph_format.space_before = shared.Pt(min(top_gap, 36))
                run = paragraph.add_run()
                run.add_picture(BytesIO(_image_bytes_for_docx(item["image"])), width=shared.Pt(max(1, bbox[2] - bbox[0])))
            previous_bottom = max(previous_bottom, bbox[3])

    if not extracted_any_text:
        raise UserFacingError(
            "No selectable PDF text was found. Run OCR PDF first, then convert the OCR output to Word. "
            "Image-backed DOCX conversion is disabled because PDF to Word must remain editable."
        )

    output = BytesIO()
    document.save(output)
    result = make_download(f"{safe_base_name(file.name)}.docx", output.getvalue(), MIME_TYPES["docx"])
    return _add_result_note(
        result,
        "Used high-fidelity editable PDF to Word extraction. Text is real Word text, detected tables are native Word tables, hyperlinks are preserved where link regions are detectable, and extracted images are inserted as editable Word image objects. Full-page screenshot conversion is disabled.",
    )


def pdf_to_word(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    try:
        if is_scanned_pdf(source):
            raise UserFacingError(
                "This document appears scanned. Run OCR PDF first, then convert the OCR output to Word. "
                "Image-backed DOCX conversion is disabled because PDF to Word must remain editable."
            )
        return _pdf_to_word_high_fidelity(files[0], fields)
    finally:
        source.close()


def word_to_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_files(files, 1, "Word document")
    if not files[0].name.lower().endswith(".docx"):
        raise UserFacingError("Word to PDF requires a .docx upload.")

    libreoffice_pdf = _libreoffice_convert(files[0], "pdf", fields)
    if libreoffice_pdf:
        result = make_download(f"{safe_base_name(files[0].name)}.pdf", libreoffice_pdf, MIME_TYPES["pdf"])
        return _add_result_note(result, "Used LibreOffice headless conversion for high-fidelity Word to PDF output.")

    docx = require_package("docx", "python-docx")
    platypus = __import__(
        "reportlab.platypus",
        fromlist=["SimpleDocTemplate", "Paragraph", "Spacer", "Table", "TableStyle", "PageBreak"],
    )
    styles_module = __import__("reportlab.lib.styles", fromlist=["getSampleStyleSheet"])
    pagesizes = __import__("reportlab.lib.pagesizes", fromlist=["A4"])
    colors = __import__("reportlab.lib.colors", fromlist=["HexColor"])

    document = docx.Document(BytesIO(read_bytes(files[0])))
    output = BytesIO()
    pdf = platypus.SimpleDocTemplate(
        output,
        pagesize=pagesizes.A4,
        rightMargin=48,
        leftMargin=48,
        topMargin=48,
        bottomMargin=48,
        title=safe_base_name(files[0].name) if fields.get("include_conversion_metadata") else None,
    )
    styles = styles_module.getSampleStyleSheet()
    story: list[Any] = []

    for paragraph in document.paragraphs:
        text = paragraph.text
        if not text.strip():
            story.append(platypus.Spacer(1, 8))
            continue
        style_name = paragraph.style.name.lower() if paragraph.style and paragraph.style.name else ""
        if "heading 1" in style_name or "title" in style_name:
            style = styles["Heading1"]
        elif "heading" in style_name:
            style = styles["Heading2"]
        else:
            style = styles["Normal"]
        story.append(platypus.Paragraph(html.escape(text), style))
        story.append(platypus.Spacer(1, 6))

    for table in document.tables:
        data = [[html.escape(cell.text) for cell in row.cells] for row in table.rows]
        if data:
            report_table = platypus.Table(data)
            report_table.setStyle(
                platypus.TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#9ca3af")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ]
                )
            )
            story.append(report_table)
            story.append(platypus.Spacer(1, 12))

    if not story:
        raise UserFacingError("No readable content was found in the uploaded Word document.")

    pdf.build(story)
    return make_download(f"{safe_base_name(files[0].name)}.pdf", output.getvalue(), MIME_TYPES["pdf"])


def image_to_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    image_files = [file for file in files if file_extension(file.name) in IMAGE_TYPES]
    ensure_files(image_files, 1, "image file")
    image_module = require_package("PIL.Image", "Pillow")
    fitz = get_fitz()
    output = fitz.open()
    for file in image_files:
        original = read_bytes(file)
        with image_module.open(BytesIO(original)) as image:
            image.load()
            dpi_x, dpi_y = image.info.get("dpi", (144, 144))
            dpi_x = max(float(dpi_x or 144), 1)
            dpi_y = max(float(dpi_y or 144), 1)
            width_pt = max(36, image.width / dpi_x * 72)
            height_pt = max(36, image.height / dpi_y * 72)
            image_stream = original
            if file_extension(file.name) not in {"jpg", "jpeg", "png"} or image.mode not in {"RGB", "RGBA", "L"}:
                converted = BytesIO()
                target = image.convert("RGBA") if image.mode in {"RGBA", "LA", "P"} else image.convert("RGB")
                target.save(converted, format="PNG")
                image_stream = converted.getvalue()

        page = output.new_page(width=width_pt, height=height_pt)
        page.insert_image(page.rect, stream=image_stream, keep_proportion=True)

    data = pdf_bytes(output, garbage=4, deflate=True)
    output.close()
    result = make_download("images.pdf", data, MIME_TYPES["pdf"])
    return _add_result_note(result, "Created DPI-aware image pages while preserving aspect ratio and transparent PNG masks when supported.")


def ocr_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    pil_image = require_package("PIL.Image", "Pillow")
    pytesseract = require_package("pytesseract")

    try:
        pytesseract.get_tesseract_version()
    except Exception as exc:
        raise UserFacingError("OCR requires the Tesseract desktop engine to be installed and available on PATH.") from exc

    source = read_pdf(files[0], fields.get("password", ""))
    output = fitz.open()
    matrix = fitz.Matrix(float(fields.get("ocr_scale", 2)), float(fields.get("ocr_scale", 2)))
    for page in source:
        pixmap = page.get_pixmap(matrix=matrix, alpha=False)
        image = pil_image.open(BytesIO(pixmap.tobytes("png")))
        page_pdf = pytesseract.image_to_pdf_or_hocr(image, extension="pdf")
        with fitz.open(stream=page_pdf, filetype="pdf") as ocr_page:
            output.insert_pdf(ocr_page)
    name = f"{safe_base_name(files[0].name)}-ocr.pdf"
    data = pdf_bytes(output)
    source.close()
    output.close()
    return make_download(name, data, MIME_TYPES["pdf"])


def rotate_pages(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    pages = parse_pages(fields.get("page_range", ""), source.page_count)
    angle = int(fields.get("rotation_angle", 90))
    for page_index in pages:
        page = source[page_index]
        page.set_rotation((page.rotation + angle) % 360)
    name = f"{safe_base_name(files[0].name)}-rotated.pdf"
    data = pdf_bytes(source)
    source.close()
    return make_download(name, data, MIME_TYPES["pdf"])


def _watermark_position(style: str, position: str, width: float, height: float) -> tuple[float, float, float]:
    if style == "Diagonal":
        return width / 2, height / 2, 45
    if style == "Vertical":
        return width / 2, height / 2, 90
    if style == "Horizontal":
        return width / 2, height / 2, 0
    if style == "Header":
        return width / 2, height - 42, 0
    if style == "Footer":
        return width / 2, 34, 0
    positions = {
        "Center": (width / 2, height / 2),
        "Top left": (width * 0.22, height - 54),
        "Top right": (width * 0.78, height - 54),
        "Bottom left": (width * 0.22, 54),
        "Bottom right": (width * 0.78, 54),
        "Header": (width / 2, height - 42),
        "Footer": (width / 2, 34),
    }
    x, y = positions.get(position, positions["Center"])
    return x, y, 0


def _create_watermark_overlay(width: float, height: float, fields: dict[str, Any]) -> bytes:
    canvas_module = __import__("reportlab.pdfgen.canvas", fromlist=["Canvas"])
    colors = __import__("reportlab.lib.colors", fromlist=["Color"])
    image_reader_module = __import__("reportlab.lib.utils", fromlist=["ImageReader"])

    output = BytesIO()
    canvas = canvas_module.Canvas(output, pagesize=(width, height))
    red, green, blue = hex_to_rgb01(fields.get("watermark_color", "#b4232a"))
    canvas.setFillColor(colors.Color(red, green, blue))
    try:
        canvas.setFillAlpha(float(fields.get("watermark_opacity", 0.18)))
    except Exception:
        pass

    text = fields.get("watermark_text", "").strip() or "CONFIDENTIAL"
    font = fields.get("watermark_font", "Helvetica")
    size = int(fields.get("watermark_size", 44))
    style = fields.get("watermark_style", "Diagonal")
    position = fields.get("watermark_position", "Center")
    rotation = float(fields.get("watermark_rotation", 45))
    watermark_type = fields.get("watermark_type", "Text")
    image_file = fields.get("watermark_image_file")
    image_bytes = read_bytes(image_file) if image_file else None
    image_width = float(fields.get("watermark_image_width", min(width * 0.42, 240)))

    canvas.setFont(font, size)

    def draw_at(x: float, y: float, angle: float) -> None:
        canvas.saveState()
        canvas.translate(x, y)
        canvas.rotate(angle)
        if watermark_type == "Image" and image_bytes:
            try:
                image = image_reader_module.ImageReader(BytesIO(image_bytes))
                original_width, original_height = image.getSize()
                aspect = original_height / original_width if original_width else 1
                canvas.drawImage(
                    image,
                    -image_width / 2,
                    -(image_width * aspect) / 2,
                    width=image_width,
                    height=image_width * aspect,
                    preserveAspectRatio=True,
                    mask="auto",
                )
            except Exception as exc:
                raise UserFacingError("The watermark image could not be read.") from exc
        else:
            canvas.drawCentredString(0, 0, text)
        canvas.restoreState()

    if style == "Repeated Pattern":
        step_x = max(size * 5, 220)
        step_y = max(size * 3, 150)
        y = -step_y
        while y < height + step_y:
            x = -step_x
            while x < width + step_x:
                draw_at(x, y, rotation)
                x += step_x
            y += step_y
    else:
        x, y, default_angle = _watermark_position(style, position, width, height)
        angle = rotation if fields.get("use_custom_watermark_rotation") else default_angle
        draw_at(x, y, angle)

    canvas.save()
    return output.getvalue()


def add_watermark(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    pages = selected_pages(fields.get("page_mode", "All pages"), fields.get("page_range", ""), source.page_count)

    for page_index in pages:
        page = source[page_index]
        rect = page.rect
        overlay_bytes = _create_watermark_overlay(rect.width, rect.height, fields)
        with fitz.open(stream=overlay_bytes, filetype="pdf") as overlay:
            page.show_pdf_page(rect, overlay, 0, overlay=True)

    name = f"{safe_base_name(files[0].name)}-watermarked.pdf"
    data = pdf_bytes(source)
    source.close()
    return make_download(name, data, MIME_TYPES["pdf"])


def render_watermark_preview(files: list[Any], fields: dict[str, Any], page_index: int = 0) -> bytes:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    if source.page_count == 0:
        source.close()
        raise UserFacingError("The uploaded PDF has no pages.")
    selected_page = min(max(page_index, 0), source.page_count - 1)
    output = fitz.open()
    output.insert_pdf(source, from_page=selected_page, to_page=selected_page)
    temp_fields = dict(fields)
    temp_fields["page_mode"] = "All pages"
    overlay_result = add_watermark([BytesFile(f"{safe_base_name(files[0].name)}.pdf", pdf_bytes(output))], temp_fields)
    source.close()
    output.close()
    return render_pdf_page(overlay_result["download_bytes"], 0, zoom=1.4)


class BytesFile:
    def __init__(self, name: str, data: bytes):
        self.name = name
        self._data = data

    def getvalue(self) -> bytes:
        return self._data


def add_page_numbers(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    pages = selected_pages(fields.get("page_mode", "All pages"), fields.get("page_range", ""), source.page_count)
    prefix = fields.get("page_number_prefix", "").strip()
    position = fields.get("page_number_position", "Footer")

    for display_number, page_index in enumerate(pages, start=1):
        page = source[page_index]
        rect = page.rect
        label = f"{prefix} {display_number}" if prefix else str(display_number)
        if position == "Header":
            target = fitz.Rect(rect.x0 + 36, rect.y0 + 24, rect.x1 - 36, rect.y0 + 54)
        else:
            target = fitz.Rect(rect.x0 + 36, rect.y1 - 54, rect.x1 - 36, rect.y1 - 24)
        page.insert_textbox(
            target,
            label,
            fontsize=10,
            color=(0.2, 0.2, 0.2),
            align=1,
            overlay=True,
        )

    name = f"{safe_base_name(files[0].name)}-page-numbers.pdf"
    data = pdf_bytes(source)
    source.close()
    return make_download(name, data, MIME_TYPES["pdf"])


def crop_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    pages = selected_pages(fields.get("page_mode", "All pages"), fields.get("page_range", ""), source.page_count)
    left = float(fields.get("crop_left", 24))
    right = float(fields.get("crop_right", 24))
    top = float(fields.get("crop_top", 24))
    bottom = float(fields.get("crop_bottom", 24))

    for page_index in pages:
        page = source[page_index]
        rect = page.cropbox
        crop = fitz.Rect(rect.x0 + left, rect.y0 + top, rect.x1 - right, rect.y1 - bottom)
        if crop.width < 72 or crop.height < 72:
            source.close()
            raise UserFacingError("Crop margins are too large for the selected page size.")
        page.set_cropbox(crop)

    data = pdf_bytes(source, garbage=4, deflate=True)
    source.close()
    return make_download(f"{safe_base_name(files[0].name)}-cropped.pdf", data, MIME_TYPES["pdf"])


def edit_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    edit_text = fields.get("edit_text", "").strip()
    if not edit_text:
        source.close()
        raise UserFacingError("Enter text to place on the PDF.")
    pages = selected_pages(fields.get("page_mode", "First page only"), fields.get("page_range", ""), source.page_count)
    x = float(fields.get("edit_x", 72))
    y = float(fields.get("edit_y", 72))
    box_width = float(fields.get("edit_width", 360))
    box_height = float(fields.get("edit_height", 90))
    color = hex_to_rgb01(fields.get("edit_color", "#17130f"))
    font_size = int(fields.get("edit_font_size", 12))
    align_map = {"Left": 0, "Center": 1, "Right": 2}
    alignment = align_map.get(fields.get("edit_alignment", "Left"), 0)

    for page_index in pages:
        page = source[page_index]
        target = fitz.Rect(x, y, x + box_width, y + box_height)
        if fields.get("edit_cover_background"):
            page.draw_rect(target, color=(1, 1, 1), fill=(1, 1, 1), overlay=True)
        page.insert_textbox(target, edit_text, fontsize=font_size, color=color, align=alignment, overlay=True)

    data = pdf_bytes(source, garbage=4, deflate=True)
    source.close()
    return make_download(f"{safe_base_name(files[0].name)}-edited.pdf", data, MIME_TYPES["pdf"])


def pdf_forms(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    page_number = min(max(int(fields.get("form_page", 1)), 1), source.page_count) - 1
    page = source[page_number]
    form_fields = fields.get("form_fields", "Name: text\nDate: text\nApproved: checkbox").strip()
    if not form_fields:
        source.close()
        raise UserFacingError("Add at least one form field.")

    x = float(fields.get("form_x", 72))
    y = float(fields.get("form_y", 96))
    row_height = float(fields.get("form_row_height", 34))
    label_width = float(fields.get("form_label_width", 130))
    field_width = float(fields.get("form_field_width", 280))

    for index, raw_line in enumerate(form_fields.splitlines()):
        if not raw_line.strip():
            continue
        if ":" in raw_line:
            label, field_type = [part.strip() for part in raw_line.split(":", 1)]
        else:
            label, field_type = raw_line.strip(), "text"
        top = y + (index * row_height)
        page.insert_text((x, top + 16), label, fontsize=10, color=(0.1, 0.1, 0.1), overlay=True)
        field_rect = fitz.Rect(x + label_width, top, x + label_width + field_width, top + row_height - 8)
        if field_type.lower().startswith("check"):
            field_rect = fitz.Rect(x + label_width, top, x + label_width + 18, top + 18)
        page.draw_rect(field_rect, color=(0.23, 0.35, 0.55), width=1, overlay=True)

    data = pdf_bytes(source, garbage=4, deflate=True)
    source.close()
    result = make_download(f"{safe_base_name(files[0].name)}-form.pdf", data, MIME_TYPES["pdf"])
    result["result_text"] = "Created a fillable-form layout. Interactive AcroForm widgets can be added in the production worker layer."
    return result


def _detect_signature_position(page: Any, box_width: float, box_height: float) -> tuple[float, float] | None:
    terms = [
        "authorized signatory",
        "signature",
        "signed by",
        "sign here",
        "signatory",
        "approval",
    ]
    for term in terms:
        matches = page.search_for(term)
        if matches:
            rect = sorted(matches, key=lambda item: (item.y0, item.x0))[-1]
            x = min(max(rect.x0, 24), max(24, page.rect.width - box_width - 24))
            y = page.rect.height - rect.y0 - box_height - 10
            y = min(max(y, 24), max(24, page.rect.height - box_height - 24))
            return x, y
    return None


def _signature_field_sets(fields: dict[str, Any]) -> list[dict[str, Any]]:
    signatures = fields.get("signatures")
    if isinstance(signatures, list) and signatures:
        return [{**fields, **signature} for signature in signatures if isinstance(signature, dict)]
    return [fields]


def _create_signature_overlay(width: float, height: float, fields: dict[str, Any]) -> bytes:
    canvas_module = __import__("reportlab.pdfgen.canvas", fromlist=["Canvas"])
    colors = __import__("reportlab.lib.colors", fromlist=["HexColor"])
    image_reader_module = __import__("reportlab.lib.utils", fromlist=["ImageReader"])

    output = BytesIO()
    canvas = canvas_module.Canvas(output, pagesize=(width, height))
    x = float(fields.get("signature_x", width - 230))
    y = float(fields.get("signature_y", 64))
    box_width = float(fields.get("signature_width", 170))
    box_height = float(fields.get("signature_height", 72))
    signer = fields.get("signer_name", "").strip() or "Approved"
    reason = fields.get("signature_reason", "").strip()
    timestamp = _signature_timestamp(fields)
    verification = fields.get("signature_verification_status", "Approval stamp")
    font_name = _normalize_reportlab_font(fields.get("signature_font", "Times-Italic"))
    font_size = float(fields.get("signature_font_size", min(24, max(14, box_height * 0.34))))
    rotation = float(fields.get("signature_rotation", 0))
    show_border = bool(fields.get("signature_show_border", True))
    signature_image_file = fields.get("signature_image_file")
    signature_image = (
        _signature_image_bytes(signature_image_file, bool(fields.get("signature_remove_background", True)))
        if signature_image_file
        else None
    )

    canvas.saveState()
    canvas.translate(x + box_width / 2, y + box_height / 2)
    if rotation:
        canvas.rotate(rotation)
    local_x = -box_width / 2
    local_y = -box_height / 2
    if show_border:
        canvas.setStrokeColor(colors.HexColor("#3057a6"))
        canvas.setLineWidth(1)
        canvas.roundRect(local_x, local_y, box_width, box_height, 4, stroke=True, fill=False)
    if signature_image:
        try:
            image = image_reader_module.ImageReader(BytesIO(signature_image))
            canvas.drawImage(
                image,
                local_x + 8,
                local_y + 28,
                width=box_width - 16,
                height=max(16, box_height - 38),
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception as exc:
            raise UserFacingError("The signature image could not be read.") from exc
    else:
        canvas.setFont(font_name, font_size)
        canvas.setFillColor(colors.HexColor("#17130f"))
        canvas.drawCentredString(0, local_y + box_height * 0.58, signer)
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#4f5661"))
    canvas.drawString(local_x + 8, local_y + 16, f"Signed by: {signer}"[:46])
    canvas.drawString(local_x + 8, local_y + 7, timestamp[:54])
    if reason:
        canvas.drawRightString(local_x + box_width - 8, local_y + 7, reason[:32])
    canvas.drawRightString(local_x + box_width - 8, local_y + 16, str(verification)[:28])
    canvas.restoreState()
    canvas.save()
    return output.getvalue()


def sign_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    signature_sets = _signature_field_sets(fields)
    applied = 0
    auto_placed = 0
    signer_names: list[str] = []
    timestamps: list[str] = []
    for signature_fields in signature_sets:
        page_number = min(max(int(signature_fields.get("signature_page", 1)), 1), source.page_count) - 1
        page = source[page_number]
        box_width = float(signature_fields.get("signature_width", 170))
        box_height = float(signature_fields.get("signature_height", 72))
        if signature_fields.get("auto_place_signature"):
            detected = _detect_signature_position(page, box_width, box_height)
            if detected:
                signature_fields = {**signature_fields, "signature_x": detected[0], "signature_y": detected[1]}
                auto_placed += 1
        rect = page.rect
        overlay_bytes = _create_signature_overlay(rect.width, rect.height, signature_fields)
        with fitz.open(stream=overlay_bytes, filetype="pdf") as overlay:
            page.show_pdf_page(rect, overlay, 0, overlay=True)
        signer_names.append(signature_fields.get("signer_name", "").strip() or "Approved")
        timestamps.append(_signature_timestamp(signature_fields))
        applied += 1

    source.set_metadata(
        {
            **source.metadata,
            "subject": "Digitally signed approval copy",
            "keywords": ", ".join(["signed", *signer_names]),
            "producer": "PDF Automation Platform signature workflow",
        }
    )
    data = pdf_bytes(source, garbage=4, deflate=True)
    source.close()
    result = make_download(f"{safe_base_name(files[0].name)}-signed.pdf", data, MIME_TYPES["pdf"])
    result["result_text"] = (
        f"Applied {applied} signature stamp(s). Auto-placed {auto_placed} stamp(s). "
        f"Signer(s): {', '.join(signer_names)}. Time(s): {', '.join(timestamps)}. "
        "Certificate-backed cryptographic signing should be connected in production for legally verifiable digital signatures."
    )
    return result


def redact_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    search_text = fields.get("redact_text", "").strip()
    if not search_text:
        source.close()
        raise UserFacingError("Enter text to redact.")
    pages = selected_pages(fields.get("page_mode", "All pages"), fields.get("page_range", ""), source.page_count)
    matches = 0
    for page_index in pages:
        page = source[page_index]
        for rect in page.search_for(search_text):
            page.add_redact_annot(rect, fill=(0, 0, 0))
            matches += 1
        if matches:
            page.apply_redactions()
    source.set_metadata({**source.metadata, "subject": "Redacted PDF"})
    data = pdf_bytes(source, garbage=4, deflate=True, clean=True)
    source.close()
    if matches == 0:
        raise UserFacingError("No matching text was found to redact.")
    return make_download(f"{safe_base_name(files[0].name)}-redacted.pdf", data, MIME_TYPES["pdf"])


def compare_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files, 2)
    left_text = extract_text_from_pdf(files[0], fields.get("password", ""))
    right_text = extract_text_from_pdf(files[1], fields.get("password", ""))
    left_lines = left_text.splitlines()
    right_lines = right_text.splitlines()
    diff = "\n".join(
        difflib.unified_diff(
            left_lines,
            right_lines,
            fromfile=getattr(files[0], "name", "left.pdf"),
            tofile=getattr(files[1], "name", "right.pdf"),
            lineterm="",
        )
    )
    if not diff:
        diff = "No text differences were detected between the two PDFs."
    return make_download("pdf-compare-report.txt", diff.encode("utf-8"), MIME_TYPES["txt"])


def protect_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    output_password = fields.get("output_password", "").strip()
    if not output_password:
        source.close()
        raise UserFacingError("Enter an output password to protect the PDF.")
    output = BytesIO()
    source.save(
        output,
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw=output_password,
        user_pw=output_password,
        permissions=fitz.PDF_PERM_PRINT,
    )
    source.close()
    return make_download(f"{safe_base_name(files[0].name)}-protected.pdf", output.getvalue(), MIME_TYPES["pdf"])


def unlock_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    source = read_pdf(files[0], fields.get("password", ""))
    output = BytesIO()
    source.save(output, encryption=fitz.PDF_ENCRYPT_NONE)
    source.close()
    return make_download(f"{safe_base_name(files[0].name)}-unlocked.pdf", output.getvalue(), MIME_TYPES["pdf"])


def extract_text_images_tables(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    pages = parse_pages(fields.get("page_range", ""), source.page_count)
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
                archive.writestr(
                    f"images/page-{page_index + 1}-image-{image_index}.{extension}",
                    extracted["image"],
                )
        archive.writestr("text.txt", "\n\n".join(text_parts))

        try:
            pdfplumber = require_package("pdfplumber")
            table_count = 0
            with pdfplumber.open(BytesIO(read_bytes(files[0]))) as pdf:
                for page_index in pages:
                    for table in pdf.pages[page_index].extract_tables() or []:
                        table_count += 1
                        csv_buffer = StringIO()
                        writer = csv.writer(csv_buffer)
                        writer.writerows(table)
                        archive.writestr(f"tables/page-{page_index + 1}-table-{table_count}.csv", csv_buffer.getvalue())
            if table_count == 0:
                archive.writestr("tables/readme.txt", "No tables were detected.")
        except Exception:
            archive.writestr("tables/readme.txt", "Table extraction was unavailable for this file.")

    source.close()
    return make_download(f"{safe_base_name(files[0].name)}-extracted.zip", zip_buffer.getvalue(), MIME_TYPES["zip"])


def pdf_to_ppt(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    fitz = get_fitz()
    pptx = require_package("pptx", "python-pptx")
    pptx_util = __import__("pptx.util", fromlist=["Pt"])
    source = read_pdf(files[0], fields.get("password", ""))
    pages = parse_pages(fields.get("page_range", ""), source.page_count)
    if not pages:
        source.close()
        raise UserFacingError("No PDF pages were selected.")

    presentation = pptx.Presentation()
    first_rect = source[pages[0]].rect
    presentation.slide_width = pptx_util.Pt(first_rect.width)
    presentation.slide_height = pptx_util.Pt(first_rect.height)
    blank_layout = presentation.slide_layouts[6]
    scale_factor = float(fields.get("pdf_render_scale", fields.get("image_export_scale", 2.2)))
    matrix = fitz.Matrix(scale_factor, scale_factor)
    for page_index in pages:
        page = source[page_index]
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
    source.close()
    result = make_download(f"{safe_base_name(files[0].name)}.pptx", output.getvalue(), MIME_TYPES["pptx"])
    return _add_result_note(result, "Created image-backed slides at the source PDF page aspect ratio for high visual fidelity.")


def _pdf_to_images(files: list[Any], fields: dict[str, Any], image_format: str) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    pages = parse_pages(fields.get("page_range", ""), source.page_count)
    zoom = float(fields.get("image_export_scale", 2))

    images: list[tuple[str, bytes]] = []
    matrix = get_fitz().Matrix(zoom, zoom)
    for page_index in pages:
        pixmap = source[page_index].get_pixmap(matrix=matrix, alpha=False)
        images.append((f"page-{page_index + 1}.{image_format}", pixmap.tobytes(image_format)))
    source.close()

    if len(images) == 1:
        return make_download(f"{safe_base_name(files[0].name)}-{images[0][0]}", images[0][1], MIME_TYPES[image_format])

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in images:
            archive.writestr(name, data)
    return make_download(f"{safe_base_name(files[0].name)}-{image_format}-pages.zip", zip_buffer.getvalue(), MIME_TYPES["zip"])


def pdf_to_jpg(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    return _pdf_to_images(files, fields, "jpg")


def pdf_to_png(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    return _pdf_to_images(files, fields, "png")


def pdf_to_text(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    pages = parse_pages(fields.get("page_range", ""), source.page_count)
    parts = []
    for page_index in pages:
        text = source[page_index].get_text("text").strip()
        parts.append(f"--- Page {page_index + 1} ---\n{text}")
    source.close()
    extracted = "\n\n".join(parts).strip()
    if not extracted:
        raise UserFacingError("No selectable text was found. Run OCR first for scanned documents.")
    return make_download(f"{safe_base_name(files[0].name)}.txt", extracted.encode("utf-8"), MIME_TYPES["txt"])


def pdf_to_html(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    pages = parse_pages(fields.get("page_range", ""), source.page_count)
    scale = float(fields.get("html_render_scale", fields.get("image_export_scale", 2)))
    page_html = []
    for page_index in pages:
        page = source[page_index]
        pixmap = _render_page_pixmap(page, scale, alpha=False)
        image_b64 = base64.b64encode(pixmap.tobytes("png")).decode("ascii")
        text = html.escape(page.get_text("text").strip())
        page_html.append(
            f"""
            <section class="pdf-page" style="width:{page.rect.width:.2f}pt;height:{page.rect.height:.2f}pt">
              <img src="data:image/png;base64,{image_b64}" alt="Page {page_index + 1}">
              <pre aria-label="Extracted text for page {page_index + 1}">{text}</pre>
            </section>
            """
        )
    source.close()
    document_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(safe_base_name(files[0].name))}</title>
  <style>
    body {{ margin: 0; background: #f2f4f7; color: #111827; font-family: Arial, sans-serif; }}
    .pdf-page {{ position: relative; margin: 24px auto; background: white; box-shadow: 0 8px 28px rgba(17, 24, 39, .16); overflow: hidden; }}
    .pdf-page img {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: fill; }}
    .pdf-page pre {{ position: absolute; left: -10000px; top: auto; width: 1px; height: 1px; overflow: hidden; }}
    @media print {{ body {{ background: white; }} .pdf-page {{ margin: 0 auto; box-shadow: none; page-break-after: always; }} }}
  </style>
</head>
<body>
{''.join(page_html)}
</body>
</html>"""
    result = make_download(f"{safe_base_name(files[0].name)}.html", document_html.encode("utf-8"), MIME_TYPES["html"])
    return _add_result_note(result, "Created image-backed HTML for visual fidelity with hidden extracted text for search and accessibility.")


def pdf_to_excel(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    openpyxl = require_package("openpyxl")
    styles = __import__("openpyxl.styles", fromlist=["Alignment", "Border", "Font", "PatternFill", "Side"])
    utils = __import__("openpyxl.utils", fromlist=["get_column_letter"])
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)

    table_count = 0
    try:
        pdfplumber = require_package("pdfplumber")
        with pdfplumber.open(BytesIO(read_bytes(files[0]))) as pdf:
            pages = parse_pages(fields.get("page_range", ""), len(pdf.pages))
            for page_index in pages:
                for table in pdf.pages[page_index].extract_tables() or []:
                    table_count += 1
                    sheet = workbook.create_sheet(f"P{page_index + 1} Table {table_count}"[:31])
                    for row in table:
                        sheet.append(["" if value is None else value for value in row])
                    thin = styles.Side(style="thin", color="CDD5DF")
                    border = styles.Border(left=thin, right=thin, top=thin, bottom=thin)
                    header_fill = styles.PatternFill("solid", fgColor="EEF2FB")
                    for row in sheet.iter_rows():
                        for cell in row:
                            cell.alignment = styles.Alignment(wrap_text=True, vertical="top")
                            cell.border = border
                            if cell.row == 1:
                                cell.font = styles.Font(bold=True)
                                cell.fill = header_fill
                    for col_index, column in enumerate(sheet.columns, start=1):
                        width = min(48, max(10, max(len(str(cell.value or "")) for cell in column) + 2))
                        sheet.column_dimensions[utils.get_column_letter(col_index)].width = width
    except Exception:
        table_count = 0

    if table_count == 0:
        source = read_pdf(files[0], fields.get("password", ""))
        pages = parse_pages(fields.get("page_range", ""), source.page_count)
        sheet = workbook.create_sheet("PDF Text")
        sheet.append(["Page", "Text"])
        for page_index in pages:
            sheet.append([page_index + 1, source[page_index].get_text("text")])
        sheet.column_dimensions["A"].width = 10
        sheet.column_dimensions["B"].width = 120
        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = styles.Alignment(wrap_text=True, vertical="top")
        source.close()

    output = BytesIO()
    workbook.save(output)
    return make_download(f"{safe_base_name(files[0].name)}.xlsx", output.getvalue(), MIME_TYPES["xlsx"])


def powerpoint_to_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_files(files, 1, "PowerPoint file")
    if file_extension(files[0].name) not in PPT_TYPES:
        raise UserFacingError("PowerPoint to PDF requires a .pptx upload.")

    libreoffice_pdf = _libreoffice_convert(files[0], "pdf", fields)
    if libreoffice_pdf:
        result = make_download(f"{safe_base_name(files[0].name)}.pdf", libreoffice_pdf, MIME_TYPES["pdf"])
        return _add_result_note(result, "Used LibreOffice headless conversion for high-fidelity PowerPoint to PDF output.")

    pptx = require_package("pptx", "python-pptx")
    platypus = __import__("reportlab.platypus", fromlist=["SimpleDocTemplate", "Paragraph", "Spacer", "PageBreak"])
    styles_module = __import__("reportlab.lib.styles", fromlist=["getSampleStyleSheet"])
    pagesizes = __import__("reportlab.lib.pagesizes", fromlist=["A4"])

    presentation = pptx.Presentation(BytesIO(read_bytes(files[0])))
    output = BytesIO()
    pdf = platypus.SimpleDocTemplate(output, pagesize=pagesizes.A4, rightMargin=42, leftMargin=42, topMargin=42, bottomMargin=42)
    styles = styles_module.getSampleStyleSheet()
    story: list[Any] = []

    for slide_index, slide in enumerate(presentation.slides):
        slide_texts = []
        for shape in slide.shapes:
            text = getattr(shape, "text", "")
            if text and text.strip():
                slide_texts.append(text.strip())
        if not slide_texts:
            slide_texts.append(f"Slide {slide_index + 1}")
        for text_block in slide_texts:
            for line in text_block.splitlines():
                if line.strip():
                    style = styles["Heading2"] if len(line) < 70 else styles["Normal"]
                    story.append(platypus.Paragraph(html.escape(line.strip()), style))
                    story.append(platypus.Spacer(1, 6))
        if slide_index < len(presentation.slides) - 1:
            story.append(platypus.PageBreak())

    if not story:
        raise UserFacingError("No readable slide content was found.")
    pdf.build(story)
    return make_download(f"{safe_base_name(files[0].name)}.pdf", output.getvalue(), MIME_TYPES["pdf"])


def excel_to_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_files(files, 1, "Excel file")
    if file_extension(files[0].name) not in EXCEL_TYPES:
        raise UserFacingError("Excel to PDF requires a .xlsx upload.")

    libreoffice_pdf = _libreoffice_convert(files[0], "pdf", fields)
    if libreoffice_pdf:
        result = make_download(f"{safe_base_name(files[0].name)}.pdf", libreoffice_pdf, MIME_TYPES["pdf"])
        return _add_result_note(result, "Used LibreOffice headless conversion for high-fidelity Excel to PDF output.")

    openpyxl = require_package("openpyxl")
    platypus = __import__("reportlab.platypus", fromlist=["SimpleDocTemplate", "Paragraph", "Spacer", "Table", "TableStyle", "PageBreak"])
    styles_module = __import__("reportlab.lib.styles", fromlist=["getSampleStyleSheet"])
    pagesizes = __import__("reportlab.lib.pagesizes", fromlist=["landscape", "A4"])
    colors = __import__("reportlab.lib.colors", fromlist=["HexColor"])

    workbook = openpyxl.load_workbook(BytesIO(read_bytes(files[0])), data_only=True, read_only=True)
    output = BytesIO()
    pdf = platypus.SimpleDocTemplate(output, pagesize=pagesizes.landscape(pagesizes.A4), rightMargin=24, leftMargin=24, topMargin=28, bottomMargin=28)
    styles = styles_module.getSampleStyleSheet()
    story: list[Any] = []

    for sheet_index, sheet in enumerate(workbook.worksheets):
        if sheet_index:
            story.append(platypus.PageBreak())
        story.append(platypus.Paragraph(html.escape(sheet.title), styles["Heading2"]))
        story.append(platypus.Spacer(1, 8))
        rows = []
        max_rows = int(fields.get("excel_max_rows", 80))
        max_cols = int(fields.get("excel_max_columns", 12))
        for row in sheet.iter_rows(max_row=max_rows, max_col=max_cols, values_only=True):
            if any(value is not None for value in row):
                rows.append(["" if value is None else str(value) for value in row])
        if rows:
            table = platypus.Table(rows, repeatRows=1)
            table.setStyle(
                platypus.TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c8ced8")),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2fb")),
                        ("FONTSIZE", (0, 0), (-1, -1), 7),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story.append(table)
        else:
            story.append(platypus.Paragraph("No visible data in this sheet.", styles["Normal"]))
    workbook.close()
    pdf.build(story)
    return make_download(f"{safe_base_name(files[0].name)}.pdf", output.getvalue(), MIME_TYPES["pdf"])


def pdf_to_pdfa(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    source = read_pdf(files[0], fields.get("password", ""))
    source.set_metadata(
        {
            **source.metadata,
            "format": "PDF/A-ready",
            "producer": "PDF Automation Platform",
            "subject": "Archival PDF output",
        }
    )
    data = pdf_bytes(source, garbage=4, deflate=True, clean=True)
    source.close()
    result = make_download(f"{safe_base_name(files[0].name)}-archive.pdf", data, MIME_TYPES["pdf"])
    result["result_text"] = "Created an archival-style optimized PDF. Full PDF/A conformance requires a dedicated validator in production."
    return result


def text_to_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    text_source = fields.get("text_source", "")
    if not text_source and files:
        data = read_bytes(files[0])
        try:
            text_source = data.decode("utf-8")
        except UnicodeDecodeError:
            text_source = data.decode("latin-1")
    if not text_source.strip():
        raise UserFacingError("Enter text content to convert.")

    platypus = __import__("reportlab.platypus", fromlist=["SimpleDocTemplate", "Spacer", "Preformatted"])
    styles_module = __import__("reportlab.lib.styles", fromlist=["getSampleStyleSheet", "ParagraphStyle"])
    pagesizes = __import__("reportlab.lib.pagesizes", fromlist=["A4", "letter", "landscape"])
    colors = __import__("reportlab.lib.colors", fromlist=["HexColor"])

    page_size = pagesizes.A4 if fields.get("page_size", "A4") == "A4" else pagesizes.letter
    if fields.get("page_orientation") == "Landscape":
        page_size = pagesizes.landscape(page_size)

    output = BytesIO()
    pdf = platypus.SimpleDocTemplate(output, pagesize=page_size, rightMargin=54, leftMargin=54, topMargin=54, bottomMargin=54)
    styles = styles_module.getSampleStyleSheet()
    style = styles_module.ParagraphStyle(
        "SourceText",
        parent=styles["Code"],
        fontName=_normalize_reportlab_font(fields.get("text_pdf_font", "Courier")),
        fontSize=float(fields.get("text_pdf_font_size", 10)),
        leading=float(fields.get("text_pdf_font_size", 10)) + 3,
        textColor=colors.HexColor(fields.get("text_pdf_color", "#17130f")),
    )
    story: list[Any] = []
    for chunk in re.split(r"\n{3,}", text_source.strip()):
        story.append(platypus.Preformatted(chunk, style, maxLineLength=100))
        story.append(platypus.Spacer(1, 10))
    pdf.build(story)
    return make_download("text-output.pdf", output.getvalue(), MIME_TYPES["pdf"])


def html_to_pdf(files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    fitz = get_fitz()
    html_source = fields.get("html_source", "").strip()
    if not html_source:
        raise UserFacingError("Enter HTML content to convert.")

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    rect = fitz.Rect(42, 42, 553, 800)
    try:
        page.insert_htmlbox(rect, html_source)
    except Exception:
        text = re.sub(r"<[^>]+>", "", html_source)
        page.insert_textbox(rect, html.unescape(text), fontsize=11)
    data = pdf_bytes(doc)
    doc.close()
    return make_download("html-output.pdf", data, MIME_TYPES["pdf"])


def _operation_handlers():
    return {
        "Generate PDF from Template": generate_pdf_from_template,
        "Merge PDF": merge_pdfs,
        "Split PDF": split_pdf,
        "Remove Pages": remove_pages,
        "Extract Pages": extract_pages,
        "Organize PDF": organize_pdf,
        "Compress PDF": compress_pdf,
        "Repair PDF": repair_pdf,
        "PDF to Word": pdf_to_word,
        "Word to PDF": word_to_pdf,
        "Text to PDF": text_to_pdf,
        "Image to PDF": image_to_pdf,
        "JPG to PDF": image_to_pdf,
        "Scan to PDF": image_to_pdf,
        "OCR PDF": ocr_pdf,
        "Rotate Pages": rotate_pages,
        "Add Watermark": add_watermark,
        "Add Page Numbers": add_page_numbers,
        "Crop PDF": crop_pdf,
        "Edit PDF": edit_pdf,
        "PDF Forms": pdf_forms,
        "Protect PDF": protect_pdf,
        "Unlock PDF": unlock_pdf,
        "Sign PDF": sign_pdf,
        "Redact PDF": redact_pdf,
        "Compare PDF": compare_pdf,
        "Extract Text, Images, and Tables": extract_text_images_tables,
        "PDF to PPT": pdf_to_ppt,
        "PDF to PowerPoint": pdf_to_ppt,
        "PowerPoint to PDF": powerpoint_to_pdf,
        "PDF to Excel": pdf_to_excel,
        "Excel to PDF": excel_to_pdf,
        "PDF to JPG": pdf_to_jpg,
        "PDF to PNG": pdf_to_png,
        "PDF to HTML": pdf_to_html,
        "PDF to Text": pdf_to_text,
        "PDF to PDF/A": pdf_to_pdfa,
        "HTML to PDF": html_to_pdf,
    }


def process_batch(operation: str, files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    handler = _operation_handlers()[operation]
    zip_buffer = BytesIO()
    successes = 0
    errors: list[str] = []
    with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            try:
                result = handler([file], fields)
                archive.writestr(result["download_name"], result["download_bytes"])
                successes += 1
            except Exception as exc:
                errors.append(f"{getattr(file, 'name', 'file')}: {friendly_error(exc)}")
        if errors:
            archive.writestr("errors.txt", "\n".join(errors))
    if successes == 0:
        raise UserFacingError(errors[0] if errors else "No files could be processed.")
    name = f"batch-{safe_base_name(operation.lower())}.zip"
    return make_download(name, zip_buffer.getvalue(), MIME_TYPES["zip"])


def process_operation(operation: str, files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    handlers = _operation_handlers()
    if operation in handlers:
        if operation in BATCH_OPERATIONS and len(files) > 1:
            return process_batch(operation, files, fields)
        return handlers[operation](files, fields)

    from app.ai_services import process_ai_operation

    return process_ai_operation(operation, files, fields)
