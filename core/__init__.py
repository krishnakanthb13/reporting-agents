"""
core package
Provides configuration, environment settings, and database connectivity.
"""

from .config import (
    BASE_DIR,
    DB_PATH,
    HOST,
    PORT,
    LLM_MODEL,
    APP_ENV,
    TEMPLATES_DIR,
    STATIC_DIR,
    get_db,
)

__all__ = [
    "BASE_DIR",
    "DB_PATH",
    "HOST",
    "PORT",
    "LLM_MODEL",
    "APP_ENV",
    "TEMPLATES_DIR",
    "STATIC_DIR",
    "get_db",
]
