from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from io import BytesIO
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import APP_NAME, APP_VERSION, worker_for_operation
from app.job_store import create_job_record, initialize_database, mark_completed, mark_failed, mark_processing
from app.pdf_services import BytesFile, friendly_error, process_operation, validate_upload


api = FastAPI(
    title=f"{APP_NAME} API",
    version=APP_VERSION,
    description="Synchronous MVP API facade for PDF automation jobs. Production deployments should dispatch workers asynchronously.",
)

security = HTTPBearer()
RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
RATE_LIMIT = 30
RATE_WINDOW_SECONDS = 60


def require_token(credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)]) -> str:
    expected = os.getenv("PDF_AUTOMATION_API_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="PDF_AUTOMATION_API_TOKEN is not configured.")
    if credentials.credentials != expected:
        raise HTTPException(status_code=401, detail="Invalid API token.")
    return "api-user"


def rate_limit(user: str) -> None:
    now = time.time()
    bucket = RATE_BUCKETS[user]
    while bucket and now - bucket[0] > RATE_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT:
        raise HTTPException(status_code=429, detail="Rate limit exceeded.")
    bucket.append(now)


async def to_bytes_file(upload: UploadFile) -> BytesFile:
    data = await upload.read()
    return BytesFile(upload.filename or "upload.pdf", data)


def stream_result(result: dict) -> StreamingResponse:
    return StreamingResponse(
        BytesIO(result["download_bytes"]),
        media_type=result["download_mime"],
        headers={"Content-Disposition": f"attachment; filename={result['download_name']}"},
    )


async def run_api_job(operation: str, files: list[UploadFile], fields: dict, user: str) -> StreamingResponse:
    initialize_database()
    rate_limit(user)
    byte_files = [await to_bytes_file(file) for file in files]
    for file in byte_files:
        validate_upload(file)

    job_id = f"API-{uuid4().hex[:8].upper()}"
    create_job_record(
        job_id=job_id,
        user_email=user,
        file_name=", ".join(file.name for file in byte_files) or "direct-input",
        operation=operation,
        worker=worker_for_operation(operation),
        priority="standard",
        retention_hours=24,
    )
    mark_processing(job_id)
    started = time.perf_counter()
    try:
        result = process_operation(operation, byte_files, fields)
        mark_completed(job_id, result["download_name"], len(result["download_bytes"]), time.perf_counter() - started)
        return stream_result(result)
    except Exception as exc:
        message = friendly_error(exc)
        mark_failed(job_id, message, time.perf_counter() - started)
        raise HTTPException(status_code=400, detail=message) from exc


@api.post("/ocr", tags=["PDF"])
async def ocr(
    user: Annotated[str, Depends(require_token)],
    file: Annotated[UploadFile, File()],
    password: Annotated[str, Form()] = "",
) -> StreamingResponse:
    return await run_api_job("OCR PDF", [file], {"password": password, "ocr_scale": 2}, user)


@api.post("/merge", tags=["PDF"])
async def merge(
    user: Annotated[str, Depends(require_token)],
    files: Annotated[list[UploadFile], File()],
    password: Annotated[str, Form()] = "",
) -> StreamingResponse:
    return await run_api_job("Merge PDF", files, {"password": password}, user)


@api.post("/extract", tags=["PDF"])
async def extract(
    user: Annotated[str, Depends(require_token)],
    file: Annotated[UploadFile, File()],
    password: Annotated[str, Form()] = "",
    page_range: Annotated[str, Form()] = "",
) -> StreamingResponse:
    return await run_api_job("Extract Text, Images, and Tables", [file], {"password": password, "page_range": page_range}, user)


@api.post("/summarize", tags=["AI"])
async def summarize(
    user: Annotated[str, Depends(require_token)],
    file: Annotated[UploadFile, File()],
    password: Annotated[str, Form()] = "",
    summary_mode: Annotated[str, Form()] = "Short Summary",
) -> StreamingResponse:
    return await run_api_job("AI PDF Summary", [file], {"password": password, "summary_mode": summary_mode}, user)


@api.post("/convert", tags=["Conversion"])
async def convert(
    user: Annotated[str, Depends(require_token)],
    operation: Annotated[str, Form()],
    file: Annotated[UploadFile | None, File()] = None,
    password: Annotated[str, Form()] = "",
    page_range: Annotated[str, Form()] = "",
    html_source: Annotated[str, Form()] = "",
    text_source: Annotated[str, Form()] = "",
    pdf_to_word_mode: Annotated[str, Form()] = "Editable text and tables",
    pdf_to_word_engine: Annotated[str, Form()] = "auto",
    pdf_to_word_min_similarity: Annotated[float, Form()] = 0.95,
    image_export_scale: Annotated[float, Form()] = 2.0,
    use_libreoffice: Annotated[bool, Form()] = True,
) -> StreamingResponse:
    allowed = {
        "PDF to Word",
        "PDF to PPT",
        "PDF to PowerPoint",
        "PDF to Excel",
        "PDF to JPG",
        "PDF to PNG",
        "PDF to HTML",
        "PDF to Text",
        "PDF to PDF/A",
        "Word to PDF",
        "PowerPoint to PDF",
        "Excel to PDF",
        "HTML to PDF",
        "Text to PDF",
    }
    if operation not in allowed:
        raise HTTPException(status_code=400, detail=f"operation must be one of: {', '.join(sorted(allowed))}")
    direct_input_operations = {"HTML to PDF", "Text to PDF"}
    if operation not in direct_input_operations and file is None:
        raise HTTPException(status_code=400, detail="file is required for this conversion.")
    fields = {
        "password": password,
        "page_range": page_range,
        "html_source": html_source,
        "text_source": text_source,
        "pdf_to_word_mode": pdf_to_word_mode,
        "pdf_to_word_engine": pdf_to_word_engine,
        "pdf_to_word_min_similarity": pdf_to_word_min_similarity,
        "image_export_scale": image_export_scale,
        "use_libreoffice": use_libreoffice,
    }
    files = [] if file is None else [file]
    return await run_api_job(operation, files, fields, user)
