from __future__ import annotations

import importlib
import re
from datetime import datetime, timezone


class UserFacingError(RuntimeError):
    """Exception whose message is safe to show directly in the UI."""


def require_package(import_name: str, install_name: str | None = None):
    try:
        return importlib.import_module(import_name)
    except ModuleNotFoundError as exc:
        package = install_name or import_name
        raise UserFacingError(
            f"{package} is not installed. Install dependencies from requirements.txt and try again."
        ) from exc


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def format_local_time(iso_value: str | None) -> str:
    if not iso_value:
        return ""
    try:
        parsed = datetime.fromisoformat(iso_value)
    except ValueError:
        return iso_value
    if parsed.tzinfo is None:
        return parsed.strftime("%Y-%m-%d %H:%M:%S")
    return parsed.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def human_file_size(size_bytes: int) -> str:
    size = float(size_bytes)
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def parse_pages(page_spec: str, page_count: int) -> list[int]:
    if page_count <= 0:
        return []
    if not page_spec.strip():
        return list(range(page_count))

    pages: list[int] = []
    for part in page_spec.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            start_text, end_text = token.split("-", 1)
            if not start_text.strip().isdigit() or not end_text.strip().isdigit():
                raise UserFacingError("Use page ranges like 1-3,5.")
            start = int(start_text)
            end = int(end_text)
        else:
            if not token.isdigit():
                raise UserFacingError("Use page ranges like 1-3,5.")
            start = int(token)
            end = start
        if start < 1 or end < start or end > page_count:
            raise UserFacingError(f"Page range {token} is not valid for a {page_count}-page PDF.")
        for page in range(start - 1, end):
            if page not in pages:
                pages.append(page)
    return pages


def selected_pages(mode: str, custom_range: str, page_count: int) -> list[int]:
    if mode == "Custom pages":
        return parse_pages(custom_range, page_count)
    if mode == "First page only":
        return [0] if page_count else []
    if mode == "Last page only":
        return [page_count - 1] if page_count else []
    return list(range(page_count))


def safe_base_name(file_name: str | None, fallback: str = "output") -> str:
    source = file_name or fallback
    base = source.rsplit(".", 1)[0]
    base = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-")
    return base or fallback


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


def hex_to_rgb01(value: str) -> tuple[float, float, float]:
    cleaned = value.strip().lstrip("#")
    if len(cleaned) != 6:
        raise UserFacingError("Choose a valid watermark color.")
    try:
        red = int(cleaned[0:2], 16) / 255
        green = int(cleaned[2:4], 16) / 255
        blue = int(cleaned[4:6], 16) / 255
    except ValueError as exc:
        raise UserFacingError("Choose a valid watermark color.") from exc
    return red, green, blue


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, UserFacingError):
        return str(exc)
    text = str(exc).strip()
    lowered = text.lower()
    if "password" in lowered or "encrypted" in lowered or "authenticate" in lowered:
        return "This PDF is password-protected. Enter the correct password and try again."
    if "cannot open" in lowered or "broken" in lowered or "damaged" in lowered:
        return "The uploaded file appears damaged and cannot be processed."
    if "tesseract" in lowered:
        return "OCR requires the Tesseract desktop engine to be installed and available on PATH."
    if text:
        return text
    return "The file could not be processed. Please try a different file."

