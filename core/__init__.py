"""
core package
Provides configuration, environment settings, and database connectivity.
"""

from .config import (
    APP_ENV,
    BASE_DIR,
    DB_PATH,
    GEMINI_API_KEY,
    HOST,
    LLM_MODEL,
    LOG_LEVEL,
    PORT,
    STATIC_DIR,
    TEMPLATES_DIR,
    db_connection,
    ensure_db_schema,
    get_db,
)

__all__ = [
    "APP_ENV",
    "BASE_DIR",
    "DB_PATH",
    "GEMINI_API_KEY",
    "HOST",
    "LLM_MODEL",
    "LOG_LEVEL",
    "PORT",
    "STATIC_DIR",
    "TEMPLATES_DIR",
    "db_connection",
    "ensure_db_schema",
    "get_db",
]
