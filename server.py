"""
server.py
FastAPI application entry point for ReportAgent POC.
Aggregates modular API domain routers, security middleware, and web interface.

Made by • Developed by Krishna Kanth B, along with Gemini AI.
"""

import sys
import webbrowser
import threading
import time
from pathlib import Path
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from core.config import HOST, PORT, TEMPLATES_DIR, STATIC_DIR
from core.security import FAVICON_SVG, apply_security_headers
from api import api_router

app = FastAPI(
    title="ReportAgent POC",
    version="1.0.0",
    description="Autonomous Reporting & Business Intelligence Framework. Developed by Krishna Kanth B, along with Gemini AI."
)

# Apply defensive HTTP security headers middleware
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Enforces strict browser security headers against sniffing, clickjacking, and XSS."""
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

# Mount static assets (CSS, JS, SVG)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Register all modular domain routers under /api
app.include_router(api_router)

# Main Single Page Application interface
@app.get("/", response_class=HTMLResponse)
def index():
    """Serves the 6-viewer Single Page Application interface."""
    html_path = TEMPLATES_DIR / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))

if __name__ == "__main__":
    import uvicorn

    def open_browser():
        time.sleep(1.2)
        target_url = f"http://{HOST}:{PORT}"
        print(f"Opening dashboard at {target_url} ...")
        webbrowser.open(target_url)

    threading.Thread(target=open_browser, daemon=True).start()
    print(f"Starting ReportAgent server on http://{HOST}:{PORT}")
    uvicorn.run("server:app", host=HOST, port=PORT, reload=True)
