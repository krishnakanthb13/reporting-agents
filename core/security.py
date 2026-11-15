"""
core/security.py
Security utilities, credentials masking, and SVG brand assets.
"""

from typing import Optional
from fastapi import Response

# SVG Favicon Brand Asset
FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#1e1b4b"/>
    </linearGradient>
    <linearGradient id="bar" x1="0%" y1="100%" x2="0%" y2="0%">
      <stop offset="0%" stop-color="#3b82f6"/>
      <stop offset="100%" stop-color="#60a5fa"/>
    </linearGradient>
    <linearGradient id="spark" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#10b981"/>
      <stop offset="100%" stop-color="#34d399"/>
    </linearGradient>
  </defs>
  <rect width="32" height="32" rx="7" fill="url(#bg)" stroke="#334155" stroke-width="1.2"/>
  <rect x="6" y="17" width="4.5" height="9" rx="1.5" fill="url(#bar)"/>
  <rect x="13.7" y="11" width="4.5" height="15" rx="1.5" fill="url(#bar)"/>
  <rect x="21.5" y="6" width="4.5" height="20" rx="1.5" fill="url(#spark)"/>
  <path d="M7 16 L14 10 L22 5" fill="none" stroke="#38bdf8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="22" cy="5" r="2.2" fill="#38bdf8"/>
</svg>"""

def mask_api_key(key: Optional[str]) -> str:
    """Mask sensitive API keys following the Safe Credentials Protocol."""
    if not key or not key.strip():
        return "Not Configured"
    k = key.strip()
    if len(k) <= 8:
        return f"{k[:2]}...****"
    return f"{k[:4]}...{k[-4:]}"

def apply_security_headers(response: Response) -> Response:
    """Attaches standard defensive HTTP security headers to outgoing responses."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: https:; "
        "connect-src 'self';"
    )
    return response
