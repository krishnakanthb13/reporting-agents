"""
server.py
FastAPI application entry point for ReportAgent POC.
Aggregates modular API domain routers, security middleware, and web interface.
"""

import threading
import time
import webbrowser
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Deque, Dict, Optional

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import core.config as app_config
from core.security import FAVICON_SVG, apply_security_headers
from api import api_router
import seed_data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensures the database exists (seeding on first run) and migrations are applied."""
    if not app_config.DB_PATH.exists():
        print(f"[Setup] Database not found at {app_config.DB_PATH}; seeding sample dataset...")
        seed_data.init_database(app_config.DB_PATH)
    app_config.ensure_db_schema()
    yield


app = FastAPI(
    title="ReportAgent POC",
    version="1.2.0",
    description="Autonomous Reporting & Business Intelligence Framework. Developed by Krishna Kanth B, along with Gemini AI.",
    lifespan=lifespan
)

# ---------------------------------------------------------------------------
# Request guard (same-origin check, JSON content-type, basic rate limiting)
# ---------------------------------------------------------------------------
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
JSON_BODY_PATHS = {"/api/ask", "/api/history/import"}
RATE_LIMITED_PATHS = {
    "/api/ask",
    "/api/diagnostics/test-llm",
    "/api/diagnostics/test-pipeline",
    "/api/history/import",
    "/api/history",
}
RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_MAX_REQUESTS = 60
_route_limits: Dict[str, int] = {"/api/ask": 30, "/api/diagnostics/test-llm": 20, "/api/diagnostics/test-pipeline": 20}

_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)
_rate_lock = threading.Lock()


def _client_key(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    return f"{host}:{request.url.path}"


def _check_rate_limit(request: Request) -> Optional[Response]:
    path = request.url.path
    if path not in RATE_LIMITED_PATHS:
        return None
    max_requests = _route_limits.get(path, RATE_LIMIT_MAX_REQUESTS)
    key = _client_key(request)
    now = time.monotonic()
    with _rate_lock:
        bucket = _rate_buckets[key]
        while bucket and now - bucket[0] > RATE_LIMIT_WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please wait a moment and try again."},
                headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)},
            )
        bucket.append(now)
    return None


def _is_same_origin(request: Request) -> bool:
    host = (request.headers.get("host") or "").strip().lower()
    allowed_origins = set()
    if host:
        allowed_origins.update({f"http://{host}", f"https://{host}"})
    for hostname in ("127.0.0.1", "localhost"):
        allowed_origins.add(f"http://{hostname}:{app_config.PORT}")
        allowed_origins.add(f"https://{hostname}:{app_config.PORT}")

    fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if fetch_site == "cross-site":
        return False

    origin = (request.headers.get("origin") or "").strip().lower()
    if origin and origin not in allowed_origins:
        return False
    return True


def _guard_request(request: Request) -> Optional[Response]:
    if request.method in MUTATING_METHODS and not _is_same_origin(request):
        return JSONResponse(status_code=403, content={"detail": "Cross-origin request rejected."})

    if request.method == "POST" and request.url.path in JSON_BODY_PATHS:
        content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            return JSONResponse(status_code=415, content={"detail": "Content-Type must be application/json."})

    return _check_rate_limit(request)


# Apply defensive HTTP security headers + request guard middleware
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Enforces browser security headers and request-integrity guards."""
    guard_response = _guard_request(request)
    if guard_response is not None:
        return apply_security_headers(guard_response)
    response = await call_next(request)
    return apply_security_headers(response)


# Favicon route
@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Serves the ReportAgent SVG favicon with cache headers."""
    return Response(
        content=FAVICON_SVG,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"}
    )


# Mount static assets (CSS, JS, SVG, vendored Chart.js)
app.mount("/static", StaticFiles(directory=str(app_config.STATIC_DIR)), name="static")

# Register all modular domain routers under /api
app.include_router(api_router)


# Main Single Page Application interface
@app.get("/", response_class=HTMLResponse)
def index():
    """Serves the 6-viewer Single Page Application interface."""
    html_path = app_config.TEMPLATES_DIR / "index.html"
    return HTMLResponse(
        content=html_path.read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store"}
    )


if __name__ == "__main__":
    import uvicorn

    def open_browser():
        time.sleep(1.2)
        target_url = f"http://{app_config.HOST}:{app_config.PORT}"
        print(f"Opening dashboard at {target_url} ...")
        webbrowser.open(target_url)

    threading.Thread(target=open_browser, daemon=True).start()
    print(f"Starting ReportAgent server on http://{app_config.HOST}:{app_config.PORT}")
    uvicorn.run(
        "server:app",
        host=app_config.HOST,
        port=app_config.PORT,
        reload=(app_config.APP_ENV == "development")
    )
