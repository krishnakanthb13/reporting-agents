"""
api package
Registers and aggregates all domain routers under /api.
"""

from fastapi import APIRouter
from .query import router as query_router
from .datasets import router as datasets_router
from .schema import router as schema_router
from .dashboard import router as dashboard_router
from .history import router as history_router
from .diagnostics import router as diagnostics_router

api_router = APIRouter(prefix="/api")
api_router.include_router(query_router)
api_router.include_router(datasets_router)
api_router.include_router(schema_router)
api_router.include_router(dashboard_router)
api_router.include_router(history_router)
api_router.include_router(diagnostics_router)

__all__ = ["api_router"]
