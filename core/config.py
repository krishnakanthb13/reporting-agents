"""
core/config.py
Centralized configuration loader and database provider for ReportAgent.
"""

import os
import sqlite3
from pathlib import Path
from dotenv import load_dotenv

# Base project root directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment configuration from .env file
load_dotenv(BASE_DIR / ".env")

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8096"))
DB_PATH = Path(os.environ.get("DB_PATH", BASE_DIR / "data" / "reporting_agent.db"))
LLM_MODEL = os.environ.get("LLM_MODEL", "gemini-3.1-flash-lite")
APP_ENV = os.environ.get("APP_ENV", "development")

# Static assets and template directories
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

def ensure_db_schema():
    """Guarantees schema integrity and verifies required columns like observability_trace exist."""
    if not DB_PATH.exists():
        return
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(query_history);")
        cols = [r[1] for r in cur.fetchall()]
        if cols and "observability_trace" not in cols:
            cur.execute("ALTER TABLE query_history ADD COLUMN observability_trace TEXT;")
            conn.commit()
        conn.close()
    except Exception as e:
        print(f"[Schema] Migration notice: {e}")

# Run automatic migration check on initialization
ensure_db_schema()

def get_db() -> sqlite3.Connection:
    """Provides a thread-safe connection to the SQLite database with Row factories."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn
