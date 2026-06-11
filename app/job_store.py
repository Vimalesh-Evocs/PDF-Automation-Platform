from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from app.config import JOB_DB_PATH
from app.utils import now_iso


ACTIVE_DB_PATH: Path | None = None


def connect(db_path: Path = JOB_DB_PATH) -> sqlite3.Connection:
    global ACTIVE_DB_PATH
    fallback_path = Path(tempfile.gettempdir()) / "pdf_automation_platform.sqlite3"
    candidates = []
    if ACTIVE_DB_PATH is not None:
        candidates.append(ACTIVE_DB_PATH)
    candidates.extend([db_path, fallback_path])

    last_error: Exception | None = None
    for candidate in dict.fromkeys(candidates):
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(candidate)
            connection.row_factory = sqlite3.Row
            ACTIVE_DB_PATH = candidate
            return connection
        except sqlite3.OperationalError as exc:
            last_error = exc
    if last_error:
        raise last_error
    raise sqlite3.OperationalError("unable to open database file")


def initialize_database() -> None:
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('Admin', 'User')),
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                user_email TEXT NOT NULL,
                file_name TEXT NOT NULL,
                operation TEXT NOT NULL,
                status TEXT NOT NULL,
                worker TEXT NOT NULL,
                priority TEXT NOT NULL,
                retention_hours INTEGER NOT NULL,
                start_time TEXT,
                end_time TEXT,
                duration_seconds REAL,
                output_name TEXT,
                output_size INTEGER,
                error TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs(user_email)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_operation ON jobs(operation)")


def user_count() -> int:
    with connect() as conn:
        row = conn.execute("SELECT COUNT(*) AS count FROM users").fetchone()
        return int(row["count"])


def _hash_password(password: str, salt: str) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return digest.hex()


def create_user(email: str, password: str, name: str) -> dict[str, Any]:
    normalized_email = email.strip().lower()
    display_name = name.strip() or normalized_email.split("@")[0]
    if not normalized_email or "@" not in normalized_email:
        raise ValueError("Enter a valid email address.")
    if len(password) < 8:
        raise ValueError("Use a password with at least 8 characters.")

    role = "Admin" if user_count() == 0 else "User"
    salt = secrets.token_hex(16)
    password_hash = _hash_password(password, salt)
    created_at = now_iso()

    try:
        with connect() as conn:
            conn.execute(
                """
                INSERT INTO users (email, name, role, password_hash, salt, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (normalized_email, display_name, role, password_hash, salt, created_at),
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError("An account already exists for this email address.") from exc

    return {"email": normalized_email, "name": display_name, "role": role}


def authenticate_user(email: str, password: str) -> dict[str, Any] | None:
    normalized_email = email.strip().lower()
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (normalized_email,)).fetchone()
    if not row:
        return None
    candidate = _hash_password(password, row["salt"])
    if not hmac.compare_digest(candidate, row["password_hash"]):
        return None
    return {"email": row["email"], "name": row["name"], "role": row["role"]}


def list_users() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT email, name, role, created_at FROM users ORDER BY created_at ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def create_job_record(
    *,
    job_id: str,
    user_email: str,
    file_name: str,
    operation: str,
    worker: str,
    priority: str,
    retention_hours: int,
) -> None:
    created_at = now_iso()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                job_id, user_email, file_name, operation, status, worker, priority,
                retention_hours, created_at
            )
            VALUES (?, ?, ?, ?, 'Queued', ?, ?, ?, ?)
            """,
            (job_id, user_email, file_name, operation, worker, priority, retention_hours, created_at),
        )


def mark_processing(job_id: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'Processing', start_time = ? WHERE job_id = ?",
            (now_iso(), job_id),
        )


def mark_completed(job_id: str, output_name: str, output_size: int, duration_seconds: float) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE jobs
            SET status = 'Completed',
                end_time = ?,
                duration_seconds = ?,
                output_name = ?,
                output_size = ?,
                error = NULL
            WHERE job_id = ?
            """,
            (now_iso(), duration_seconds, output_name, output_size, job_id),
        )


def mark_failed(job_id: str, error: str, duration_seconds: float) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE jobs
            SET status = 'Failed',
                end_time = ?,
                duration_seconds = ?,
                error = ?
            WHERE job_id = ?
            """,
            (now_iso(), duration_seconds, error, job_id),
        )


def list_jobs(
    *,
    user_email: str,
    is_admin: bool,
    search: str = "",
    status: str = "All",
    operation: str = "All",
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if not is_admin:
        clauses.append("user_email = ?")
        params.append(user_email)
    if status != "All":
        clauses.append("status = ?")
        params.append(status)
    if operation != "All":
        clauses.append("operation = ?")
        params.append(operation)
    if search.strip():
        clauses.append("(job_id LIKE ? OR file_name LIKE ? OR output_name LIKE ?)")
        token = f"%{search.strip()}%"
        params.extend([token, token, token])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    with connect() as conn:
        rows = conn.execute(
            f"""
            SELECT *
            FROM jobs
            {where}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    return [dict(row) for row in rows]


def clear_jobs(*, user_email: str, is_admin: bool) -> None:
    with connect() as conn:
        if is_admin:
            conn.execute("DELETE FROM jobs")
        else:
            conn.execute("DELETE FROM jobs WHERE user_email = ?", (user_email,))


def analytics(*, user_email: str, is_admin: bool) -> dict[str, Any]:
    clauses = [] if is_admin else ["user_email = ?"]
    params: list[Any] = [] if is_admin else [user_email]
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) AS count FROM jobs {where}", params).fetchone()["count"]
        completed = conn.execute(
            f"SELECT COUNT(*) AS count FROM jobs {where + (' AND' if where else 'WHERE')} status = 'Completed'",
            params,
        ).fetchone()["count"]
        failed = conn.execute(
            f"SELECT COUNT(*) AS count FROM jobs {where + (' AND' if where else 'WHERE')} status = 'Failed'",
            params,
        ).fetchone()["count"]
        conversions = conn.execute(
            f"""
            SELECT COUNT(*) AS count
            FROM jobs
            {where + (' AND' if where else 'WHERE')} operation IN (
                'PDF to Word', 'Word to PDF', 'PDF to PPT', 'PDF to PowerPoint',
                'PowerPoint to PDF', 'PDF to Excel', 'Excel to PDF', 'PDF to JPG',
                'PDF to PNG', 'PDF to HTML', 'PDF to Text', 'Text to PDF',
                'PDF to PDF/A', 'HTML to PDF', 'JPG to PDF', 'Image to PDF', 'Scan to PDF'
            )
            """,
            params,
        ).fetchone()["count"]
        ocr = conn.execute(
            f"SELECT COUNT(*) AS count FROM jobs {where + (' AND' if where else 'WHERE')} operation = 'OCR PDF'",
            params,
        ).fetchone()["count"]
        operations = conn.execute(
            f"""
            SELECT operation, COUNT(*) AS count
            FROM jobs
            {where}
            GROUP BY operation
            ORDER BY count DESC
            """,
            params,
        ).fetchall()
        daily = conn.execute(
            f"""
            SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS count
            FROM jobs
            {where}
            GROUP BY day
            ORDER BY day
            """,
            params,
        ).fetchall()
    success_rate = (completed / total * 100) if total else 0
    failure_rate = (failed / total * 100) if total else 0
    return {
        "total": total,
        "completed": completed,
        "failed": failed,
        "ocr": ocr,
        "conversions": conversions,
        "downloads": completed,
        "success_rate": success_rate,
        "failure_rate": failure_rate,
        "operations": [dict(row) for row in operations],
        "daily": [dict(row) for row in daily],
    }
