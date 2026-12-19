"""
core/config.py
Centralized configuration loader and database provider for ReportAgent.
Single source of truth for paths, environment values, and SQLite connections.
"""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv

# Base project root directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment configuration from .env file at the project root
load_dotenv(BASE_DIR / ".env")


def _resolve_db_path(raw_value: str) -> Path:
    candidate = Path(raw_value)
    return candidate if candidate.is_absolute() else (BASE_DIR / candidate)


def _parse_port(raw_value: str) -> int:
    try:
        port = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid PORT value {raw_value!r}: must be an integer between 1 and 65535") from exc
    if not 1 <= port <= 65535:
        raise ValueError(f"Invalid PORT value {port}: must be between 1 and 65535")
    return port


HOST = os.environ.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
PORT = _parse_port(os.environ.get("PORT", "8096"))
DB_PATH = _resolve_db_path(os.environ.get("DB_PATH", "data/reporting_agent.db"))
LLM_MODEL = os.environ.get("LLM_MODEL", "gemini-3.1-flash-lite").strip() or "gemini-3.1-flash-lite"
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
APP_ENV = os.environ.get("APP_ENV", "development").strip() or "development"
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").strip() or "INFO"

# Static assets and template directories
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"


def ensure_db_schema() -> None:
    """Guarantees schema integrity and verifies required columns like observability_trace exist."""
    if not DB_PATH.exists():
        return
    try:
        with db_connection() as conn:
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(query_history);")
            cols = [r[1] for r in cur.fetchall()]
            if cols and "observability_trace" not in cols:
                cur.execute("ALTER TABLE query_history ADD COLUMN observability_trace TEXT;")
                conn.commit()
    except Exception as e:
        print(f"[Schema] Migration notice: {e}")


@contextmanager
def db_connection(path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Yields a configured SQLite connection and always closes it on exit.

    Uses the module-level DB_PATH when no explicit path is supplied so tests and
    runtime overrides only need to patch one location.
    """
    target = Path(path) if path is not None else DB_PATH
    conn = sqlite3.connect(target, timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
    finally:
        conn.close()


def get_db() -> sqlite3.Connection:
    """Returns a connection to the SQLite database with Row factories.

    Callers are responsible for closing the returned connection; prefer the
    `db_connection()` context manager in new code.
    """
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn
