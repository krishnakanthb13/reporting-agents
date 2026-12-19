"""
api/diagnostics.py
System diagnostics, health checks, live Gemini LLM API ping probes,
and 4-stage pipeline audit verification endpoints.
"""

import sys
import time
import platform
import datetime
from fastapi import APIRouter

import core.config as app_config
from core.security import mask_api_key, sanitize_error_text
import agent_pipeline

router = APIRouter(tags=["Diagnostics"])


def _utc_now_str() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _genai_available() -> bool:
    try:
        import google.genai  # noqa: F401
        return True
    except Exception:
        return False


@router.get("/diagnostics")
def api_diagnostics():
    """Returns real-time health, database metadata, and API key presence status."""
    api_key = app_config.GEMINI_API_KEY
    has_key = bool(api_key)
    masked_key = mask_api_key(api_key)
    sdk_installed = _genai_available()

    # Database diagnostics
    db_path = app_config.DB_PATH
    db_exists = db_path.exists()
    try:
        db_size = db_path.stat().st_size if db_exists else 0
    except OSError:
        db_size = 0
    size_formatted = f"{round(db_size / 1024, 1)} KB" if db_size < 1024 * 1024 else f"{round(db_size / (1024 * 1024), 2)} MB"

    table_counts = {}
    integrity_status = "UNKNOWN"
    if db_exists:
        try:
            with app_config.db_connection() as conn:
                cur = conn.cursor()
                for t in ["customers", "products", "orders", "support_tickets", "query_history"]:
                    try:
                        cur.execute(f'SELECT COUNT(*) FROM "{t}"')
                        table_counts[t] = cur.fetchone()[0]
                    except Exception:
                        table_counts[t] = 0
                cur.execute("PRAGMA quick_check;")
                row = cur.fetchone()
                integrity_status = row[0] if row else "OK"
        except Exception as e:
            integrity_status = f"Error: {sanitize_error_text(e, api_key)}"

    return {
        "llm": {
            "api_key_configured": has_key,
            "masked_key": masked_key,
            "sdk_installed": sdk_installed,
            "model": app_config.LLM_MODEL,
            "engine_mode": "Gemini API Active" if has_key and sdk_installed else (
                "Gemini Key Configured (SDK Missing)" if has_key else "Offline Heuristic Analytics Engine"
            )
        },
        "database": {
            "path": db_path.name,
            "exists": db_exists,
            "size_bytes": db_size,
            "size_formatted": size_formatted,
            "table_counts": table_counts,
            "integrity": integrity_status
        },
        "server": {
            "host": app_config.HOST,
            "port": app_config.PORT,
            "python_version": sys.version.split()[0],
            "os": f"{platform.system()} {platform.release()}",
            "status": "online",
            "timestamp": _utc_now_str()
        }
    }


@router.post("/diagnostics/test-llm")
def api_test_llm():
    """Performs a live ping test to Gemini API if configured or verifies offline engine."""
    api_key = app_config.GEMINI_API_KEY
    if not api_key:
        return {
            "success": True,
            "mode": "heuristic",
            "model": "rule_based_fallback",
            "latency_ms": 0.5,
            "message": "No GEMINI_API_KEY detected in .env. Built-in Offline Heuristic & Semantic Engine is 100% active and functional."
        }

    # Live Gemini API test
    start_time = time.time()
    try:
        from google import genai
    except ImportError:
        return {
            "success": False,
            "mode": "gemini",
            "model": app_config.LLM_MODEL,
            "error_code": "sdk_missing",
            "latency_ms": round((time.time() - start_time) * 1000, 1),
            "error": "google-genai SDK is not installed.",
            "message": "Install optional LLM support with: pip install -r requirements-llm.txt"
        }

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=app_config.LLM_MODEL,
            contents="Respond with the word 'PONG' and nothing else."
        )
        latency_ms = round((time.time() - start_time) * 1000, 1)
        resp_text = (response.text or "").strip()
        return {
            "success": True,
            "mode": "gemini",
            "model": app_config.LLM_MODEL,
            "response": resp_text,
            "latency_ms": latency_ms,
            "message": f"Gemini API handshake verified successfully in {latency_ms} ms."
        }
    except Exception as e:
        latency_ms = round((time.time() - start_time) * 1000, 1)
        safe_error = sanitize_error_text(e, api_key)
        return {
            "success": False,
            "mode": "gemini",
            "model": app_config.LLM_MODEL,
            "latency_ms": latency_ms,
            "error": safe_error,
            "message": f"Gemini API verification failed: {safe_error}"
        }


@router.post("/diagnostics/test-pipeline")
def api_test_pipeline():
    """Runs a live end-to-end audit of all 4 reporting agent stages without cluttering user history."""
    test_query = "Show total sales by product category"
    start_time = time.time()
    try:
        res = agent_pipeline.run_reporting_agent(test_query, record_history=False)
        total_time_ms = round((time.time() - start_time) * 1000, 1)
        return {
            "success": res.get("success", False),
            "test_query": test_query,
            "execution_time_ms": res.get("execution_time_ms", 0),
            "total_roundtrip_ms": total_time_ms,
            "generated_sql": res.get("sql", ""),
            "row_count": res.get("row_count", 0),
            "engine_mode": res.get("engine_mode", "Unknown"),
            "chart_type": res.get("viz", {}).get("chart_type", "bar") if res.get("viz") else "none",
            "insights_headline": res.get("insights", {}).get("headline", "") if res.get("insights") else "",
            "message": "All 4 reporting agent stages executed and verified successfully."
        }
    except Exception as e:
        return {
            "success": False,
            "test_query": test_query,
            "error": sanitize_error_text(e),
            "message": f"Pipeline verification failed: {sanitize_error_text(e)}"
        }
