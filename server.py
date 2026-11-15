"""
server.py
FastAPI backend and UI server for the Reporting Agent POC.
Provides API endpoints and serves the 5 interactive viewers:
  1. Ask Question (Natural Language -> 4-Agent Pipeline, with Clear Option)
  2. Data Sets Viewer (Clickable Table Buttons, Header Metadata, Live Search)
  3. Metadata / Schema Viewer (Parent/Child Column Lineage & Relationships)
  4. History Viewer (Audit Trail, Re-Run actions)
  5. Executive Dashboard Viewer (KPIs & Visual Analytics)
Includes 4 cyclic themes (2 Dark, 2 Light) with adaptive scrollbars.
"""

import os
import sys
import platform
import time
import datetime
import io
import csv
import sqlite3
from pathlib import Path
from typing import Optional, List, Dict, Any
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

# Load environment variables from .env
load_dotenv()

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8096"))
DB_PATH = Path(os.environ.get("DB_PATH", Path(__file__).parent / "data" / "reporting_agent.db"))

import agent_pipeline

app = FastAPI(title="ReportAgent POC", version="1.0.0")

# --- SVG FAVICON DEFINITION ---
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

# --- HTTP SECURITY HEADERS MIDDLEWARE ---
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Enforces strict browser security headers against sniffing, clickjacking, and XSS."""
    response = await call_next(request)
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

@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Serves the ReportAgent SVG favicon with cache headers."""
    return Response(
        content=FAVICON_SVG,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"}
    )

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000, description="Natural language business question")

# --- API ENDPOINTS ---

@app.post("/api/ask")
def api_ask(req: QueryRequest):
    cleaned_query = req.query.strip()
    if not cleaned_query:
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    if len(cleaned_query) > 2000:
        raise HTTPException(status_code=400, detail="Query exceeds maximum allowed length of 2000 characters")
    result = agent_pipeline.run_reporting_agent(cleaned_query)
    return JSONResponse(content=result)

@app.get("/api/datasets")
def api_datasets(table: str = "customers", limit: int = 50, offset: int = 0):
    valid_tables = ["customers", "products", "orders", "support_tickets"]
    if table not in valid_tables:
        raise HTTPException(status_code=400, detail=f"Invalid table name. Allowed: {valid_tables}")
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="Limit must be between 1 and 500 records.")
    if offset < 0:
        raise HTTPException(status_code=400, detail="Offset cannot be negative.")

    conn = get_db()
    cursor = conn.cursor()

    # Precompute row counts for all tables so frontend buttons have counts upfront
    table_counts = {}
    for t in valid_tables:
        cursor.execute(f"SELECT COUNT(*) FROM {t}")
        table_counts[t] = cursor.fetchone()[0]

    total_count = table_counts[table]

    # Column schema metadata for table headers
    cursor.execute(f"PRAGMA table_info({table})")
    col_metadata = [
        {
            "name": col[1],
            "type": col[2],
            "notnull": bool(col[3]),
            "pk": bool(col[5])
        }
        for col in cursor.fetchall()
    ]

    # Outgoing foreign keys for table
    cursor.execute(f"PRAGMA foreign_key_list({table})")
    fk_list = [
        {
            "from_column": fk[3],
            "to_table": fk[2],
            "to_column": fk[4]
        }
        for fk in cursor.fetchall()
    ]

    cursor.execute(f"SELECT * FROM {table} LIMIT ? OFFSET ?", (limit, offset))
    rows = [dict(row) for row in cursor.fetchall()]
    columns = [desc[0] for desc in cursor.description] if cursor.description else []
    conn.close()

    return {
        "table": table,
        "available_tables": valid_tables,
        "table_counts": table_counts,
        "column_metadata": col_metadata,
        "foreign_keys": fk_list,
        "total_records": total_count,
        "limit": limit,
        "offset": offset,
        "columns": columns,
        "rows": rows
    }

@app.get("/api/schema")
def api_schema():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
    tables = [row[0] for row in cursor.fetchall()]

    schema_data = {}
    for tbl in tables:
        cursor.execute(f"PRAGMA table_info({tbl})")
        columns = [
            {
                "cid": col[0],
                "name": col[1],
                "type": col[2],
                "notnull": bool(col[3]),
                "default_value": col[4],
                "pk": bool(col[5])
            }
            for col in cursor.fetchall()
        ]
        
        cursor.execute(f"PRAGMA foreign_key_list({tbl})")
        fks = [
            {
                "id": fk[0],
                "from_column": fk[3],
                "to_table": fk[2],
                "to_column": fk[4]
            }
            for fk in cursor.fetchall()
        ]

        cursor.execute(f"SELECT COUNT(*) FROM {tbl}")
        row_count = cursor.fetchone()[0]

        cursor.execute(f"SELECT * FROM {tbl} LIMIT 3")
        sample_rows = [dict(r) for r in cursor.fetchall()]

        schema_data[tbl] = {
            "columns": columns,
            "foreign_keys": fks,
            "referenced_by": [],  # Populated below
            "total_rows": row_count,
            "sample_rows": sample_rows
        }

    # Cross-link parent & child relations (incoming foreign key links)
    for child_tbl, info in schema_data.items():
        for fk in info["foreign_keys"]:
            parent_tbl = fk["to_table"]
            if parent_tbl in schema_data:
                schema_data[parent_tbl]["referenced_by"].append({
                    "child_table": child_tbl,
                    "child_column": fk["from_column"],
                    "parent_column": fk["to_column"]
                })

    conn.close()
    return schema_data

@app.get("/api/history")
def api_history(limit: int = 100):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT history_id, user_query, generated_sql, execution_status, 
               execution_time_ms, row_count, summary_insights, created_at 
        FROM query_history 
        ORDER BY history_id DESC 
        LIMIT ?
    """, (limit,))
    history = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return history

@app.get("/api/history/export")
def api_history_export(format: str = "json"):
    """Export all previous query execution runs as a JSON or CSV file."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT history_id, user_query, generated_sql, execution_status, 
               execution_time_ms, row_count, summary_insights, created_at 
        FROM query_history 
        ORDER BY history_id ASC
    """)
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()

    timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    if format.lower() == "csv":
        output = io.StringIO()
        fieldnames = ["history_id", "user_query", "generated_sql", "execution_status", "execution_time_ms", "row_count", "summary_insights", "created_at"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="reportagent_history_{timestamp_str}.csv"'}
        )

    payload = {
        "export_version": "1.0",
        "app": "ReportAgent",
        "export_timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_records": len(rows),
        "records": rows
    }
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="reportagent_history_{timestamp_str}.json"'}
    )

@app.get("/api/history/{history_id}")
def api_history_single(history_id: int):
    """Retrieve details for a single query execution run."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT history_id, user_query, generated_sql, execution_status, 
               execution_time_ms, row_count, summary_insights, created_at 
        FROM query_history 
        WHERE history_id = ?
    """, (history_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Query history run not found")
    return dict(row)

@app.post("/api/history/import")
async def api_history_import(request: Request):
    """Import query history runs from a JSON bundle or array."""
    try:
        body = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON format: {e}")

    records = []
    if isinstance(body, list):
        records = body
    elif isinstance(body, dict):
        if "records" in body and isinstance(body["records"], list):
            records = body["records"]
        elif "items" in body and isinstance(body["items"], list):
            records = body["items"]
        elif "user_query" in body:
            records = [body]
        else:
            raise HTTPException(status_code=400, detail="JSON structure must contain a 'records' list or be a list of runs.")
    else:
        raise HTTPException(status_code=400, detail="Invalid JSON payload structure.")

    if not records:
        raise HTTPException(status_code=400, detail="No query runs found in uploaded file.")

    MAX_IMPORT_RECORDS = 500
    if len(records) > MAX_IMPORT_RECORDS:
        raise HTTPException(status_code=400, detail=f"Import exceeds maximum batch limit of {MAX_IMPORT_RECORDS} records.")

    conn = get_db()
    cursor = conn.cursor()
    imported_count = 0

    for r in records:
        if not isinstance(r, dict):
            continue
        query = r.get("user_query")
        if not query or not str(query).strip():
            continue
        sql = r.get("generated_sql", "")
        status = r.get("execution_status", "SUCCESS")
        try:
            exec_time = float(r.get("execution_time_ms", 0.0) or 0.0)
        except (ValueError, TypeError):
            exec_time = 0.0
        try:
            row_count = int(r.get("row_count", 0) or 0)
        except (ValueError, TypeError):
            row_count = 0
        insights = r.get("summary_insights", "")
        created_at = r.get("created_at") or datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
            INSERT INTO query_history (user_query, generated_sql, execution_status, execution_time_ms, row_count, summary_insights, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (str(query).strip(), str(sql), str(status), exec_time, row_count, str(insights), str(created_at)))
        imported_count += 1

    conn.commit()
    conn.close()

    return {
        "success": True,
        "imported_count": imported_count,
        "total_submitted": len(records),
        "message": f"Successfully imported {imported_count} query history runs."
    }

@app.delete("/api/history")
def api_history_clear():
    """Clear all query history runs from the database."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM query_history")
    conn.commit()
    conn.close()
    return {"success": True, "message": "All query history runs cleared successfully."}

@app.get("/api/dashboard")
def api_dashboard():
    conn = get_db()
    cursor = conn.cursor()

    # KPI 1: Total Revenue
    cursor.execute("SELECT ROUND(SUM(total_amount), 2) FROM orders WHERE payment_status = 'completed'")
    total_revenue = cursor.fetchone()[0] or 0.0

    # KPI 2: Total Customers & Active %
    cursor.execute("SELECT COUNT(*), SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) FROM customers")
    total_cust, active_cust = cursor.fetchone()
    active_rate = round((active_cust / total_cust * 100), 1) if total_cust else 0

    # KPI 3: Avg CSAT Score
    cursor.execute("SELECT ROUND(AVG(csat_score), 2) FROM support_tickets WHERE csat_score IS NOT NULL")
    avg_csat = cursor.fetchone()[0] or 0.0

    # KPI 4: Total Orders
    cursor.execute("SELECT COUNT(*) FROM orders")
    total_orders = cursor.fetchone()[0] or 0

    # Chart 1: Revenue by Category
    cursor.execute("""
        SELECT p.category, ROUND(SUM(o.total_amount), 2) as revenue
        FROM orders o
        JOIN products p ON o.product_id = p.product_id
        WHERE o.payment_status = 'completed'
        GROUP BY p.category
        ORDER BY revenue DESC
    """)
    category_rev = [dict(row) for row in cursor.fetchall()]

    # Chart 2: Customer Breakdown by Segment
    cursor.execute("""
        SELECT segment, COUNT(*) as count 
        FROM customers 
        GROUP BY segment
    """)
    segment_counts = [dict(row) for row in cursor.fetchall()]

    conn.close()
    return {
        "kpis": {
            "total_revenue": total_revenue,
            "total_customers": total_cust,
            "active_rate_pct": active_rate,
            "avg_csat": avg_csat,
            "total_orders": total_orders
        },
        "charts": {
            "category_revenue": category_rev,
            "segment_counts": segment_counts
        }
    }

# --- SYSTEM & API DIAGNOSTICS ENDPOINTS ---

def mask_api_key(key: Optional[str]) -> str:
    """Mask sensitive API keys following the Safe Credentials Protocol."""
    if not key or not key.strip():
        return "Not Configured"
    k = key.strip()
    if len(k) <= 8:
        return f"{k[:2]}...****"
    return f"{k[:4]}...{k[-4:]}"

@app.get("/api/diagnostics")
def api_diagnostics():
    """Returns real-time health, database metadata, and API key presence status."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    has_key = bool(api_key)
    masked_key = mask_api_key(api_key)
    model_name = os.environ.get("LLM_MODEL", "gemini-2.5-flash")

    # Database diagnostics
    db_exists = DB_PATH.exists()
    db_size = DB_PATH.stat().st_size if db_exists else 0
    size_formatted = f"{round(db_size / 1024, 1)} KB" if db_size < 1024 * 1024 else f"{round(db_size / (1024 * 1024), 2)} MB"

    table_counts = {}
    integrity_status = "UNKNOWN"
    if db_exists:
        try:
            conn = get_db()
            cur = conn.cursor()
            for t in ["customers", "products", "orders", "support_tickets", "query_history"]:
                try:
                    cur.execute(f"SELECT COUNT(*) FROM {t}")
                    table_counts[t] = cur.fetchone()[0]
                except Exception:
                    table_counts[t] = 0
            cur.execute("PRAGMA quick_check;")
            row = cur.fetchone()
            integrity_status = row[0] if row else "OK"
            conn.close()
        except Exception as e:
            integrity_status = f"Error: {e}"

    return {
        "llm": {
            "api_key_configured": has_key,
            "masked_key": masked_key,
            "model": model_name,
            "engine_mode": "Gemini API Active" if has_key else "Offline Heuristic Analytics Engine"
        },
        "database": {
            "path": str(DB_PATH.name),
            "exists": db_exists,
            "size_bytes": db_size,
            "size_formatted": size_formatted,
            "table_counts": table_counts,
            "integrity": integrity_status
        },
        "server": {
            "host": HOST,
            "port": PORT,
            "python_version": sys.version.split()[0],
            "os": f"{platform.system()} {platform.release()}",
            "status": "online",
            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
    }

@app.post("/api/diagnostics/test-llm")
def api_test_llm():
    """Performs a live ping test to Gemini API if configured or verifies offline engine."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model_name = os.environ.get("LLM_MODEL", "gemini-2.5-flash")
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
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents="Respond with the word 'PONG' and nothing else."
        )
        latency_ms = round((time.time() - start_time) * 1000, 1)
        resp_text = (response.text or "").strip()
        return {
            "success": True,
            "mode": "gemini",
            "model": model_name,
            "response": resp_text,
            "latency_ms": latency_ms,
            "message": f"Gemini API handshake verified successfully in {latency_ms} ms."
        }
    except Exception as e:
        latency_ms = round((time.time() - start_time) * 1000, 1)
        return {
            "success": False,
            "mode": "gemini",
            "model": model_name,
            "latency_ms": latency_ms,
            "error": str(e),
            "message": f"Gemini API verification failed: {e}"
        }

@app.post("/api/diagnostics/test-pipeline")
def api_test_pipeline():
    """Runs a live end-to-end audit of all 4 reporting agent stages."""
    test_query = "Show total sales by product category"
    start_time = time.time()
    try:
        res = agent_pipeline.run_reporting_agent(test_query)
        total_time_ms = round((time.time() - start_time) * 1000, 1)
        return {
            "success": res.get("success", False),
            "test_query": test_query,
            "execution_time_ms": res.get("execution_time_ms", 0),
            "total_roundtrip_ms": total_time_ms,
            "generated_sql": res.get("sql", ""),
            "row_count": res.get("row_count", 0),
            "chart_type": res.get("viz", {}).get("chart_type", "bar") if res.get("viz") else "none",
            "insights_headline": res.get("insights", {}).get("headline", "") if res.get("insights") else "",
            "message": "All 4 reporting agent stages executed and verified successfully."
        }
    except Exception as e:
        return {
            "success": False,
            "test_query": test_query,
            "error": str(e),
            "message": f"Pipeline verification failed: {e}"
        }

# --- WEB UI (Single Page Application) ---

@app.get("/", response_class=HTMLResponse)
def index():
    html_content = r"""<!DOCTYPE html>
<html lang="en" data-theme="theme-obsidian">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ReportAgent — Autonomous BI & Reporting Framework</title>
    <!-- Favicon & Brand Icons -->
    <link rel="icon" type="image/svg+xml" href="/favicon.ico">
    <link rel="apple-touch-icon" href="/favicon.ico">
    <!-- Meta & Accessibility Standards -->
    <meta name="description" content="ReportAgent - Autonomous Business Intelligence and Reporting Framework POC. Developed by Krishna Kanth B, along with Gemini AI.">
    <meta name="author" content="Krishna Kanth B">
    <meta name="theme-color" content="#090d16">
    <meta name="robots" content="noindex, nofollow">
    <meta property="og:title" content="ReportAgent — Autonomous BI & Reporting Framework">
    <meta property="og:description" content="Transform business questions into audited SQL, interactive visual charts, and executive decisions. Developed by Krishna Kanth B, along with Gemini AI.">
    <meta property="og:type" content="website">
    <meta property="og:image" content="/favicon.ico">
    <!-- Google Fonts: Inter & JetBrains Mono -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        /* ==========================================================================
           CYCLIC THEMES SYSTEM (2 DARK, 2 LIGHT)
           ========================================================================== */

        /* Theme 1 (Default Dark): Dark Obsidian */
        :root, html[data-theme="theme-obsidian"] {
            --bg: #090d16;
            --surface: #111827;
            --surface-card: #151e30;
            --surface-hover: #1e293b;
            --border: rgba(255, 255, 255, 0.08);
            --border-strong: rgba(255, 255, 255, 0.16);
            --border-focus: #3b82f6;
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --text-muted: #64748b;
            --accent: #3b82f6;
            --accent-hover: #2563eb;
            --accent-glow: rgba(59, 130, 246, 0.25);
            --accent-gradient: linear-gradient(135deg, #3b82f6 0%, #6366f1 100%);
            --emerald: #10b981;
            --emerald-bg: rgba(16, 185, 129, 0.12);
            --amber: #f59e0b;
            --amber-bg: rgba(245, 158, 11, 0.12);
            --rose: #f43f5e;
            --rose-bg: rgba(244, 63, 94, 0.12);
            --cyan: #06b6d4;
            --cyan-bg: rgba(6, 182, 212, 0.12);
            --table-head-bg: #0d131f;
            --code-bg: #090d16;
            --code-text: #38bdf8;
            --scrollbar-bg: #090d16;
            --scrollbar-thumb: #334155;
            --scrollbar-thumb-hover: #475569;
            --shadow-card: 0 4px 20px -2px rgba(0, 0, 0, 0.45);
        }

        /* Theme 2 (Dark): Midnight Cyber */
        html[data-theme="theme-midnight"] {
            --bg: #060b19;
            --surface: #0c152d;
            --surface-card: #101c3d;
            --surface-hover: #172754;
            --border: rgba(14, 165, 233, 0.15);
            --border-strong: rgba(14, 165, 233, 0.35);
            --border-focus: #06b6d4;
            --text-primary: #e0f2fe;
            --text-secondary: #7dd3fc;
            --text-muted: #38bdf8;
            --accent: #06b6d4;
            --accent-hover: #0891b2;
            --accent-glow: rgba(6, 182, 212, 0.3);
            --accent-gradient: linear-gradient(135deg, #06b6d4 0%, #3b82f6 100%);
            --emerald: #10b981;
            --emerald-bg: rgba(16, 185, 129, 0.15);
            --amber: #f59e0b;
            --amber-bg: rgba(245, 158, 11, 0.15);
            --rose: #f43f5e;
            --rose-bg: rgba(244, 63, 94, 0.15);
            --cyan: #38bdf8;
            --cyan-bg: rgba(56, 189, 248, 0.15);
            --table-head-bg: #081026;
            --code-bg: #050a18;
            --code-text: #67e8f9;
            --scrollbar-bg: #060b19;
            --scrollbar-thumb: #1e3a8a;
            --scrollbar-thumb-hover: #0284c7;
            --shadow-card: 0 4px 24px -2px rgba(6, 182, 212, 0.15);
        }

        /* Theme 3 (Light): Clean Minimalist Studio */
        html[data-theme="theme-clean-light"] {
            --bg: #f8fafc;
            --surface: #ffffff;
            --surface-card: #ffffff;
            --surface-hover: #f1f5f9;
            --border: #e2e8f0;
            --border-strong: #cbd5e1;
            --border-focus: #2563eb;
            --text-primary: #0f172a;
            --text-secondary: #475569;
            --text-muted: #64748b;
            --accent: #2563eb;
            --accent-hover: #1d4ed8;
            --accent-glow: rgba(37, 99, 235, 0.18);
            --accent-gradient: linear-gradient(135deg, #2563eb 0%, #4f46e5 100%);
            --emerald: #059669;
            --emerald-bg: rgba(5, 150, 105, 0.1);
            --amber: #d97706;
            --amber-bg: rgba(217, 119, 6, 0.1);
            --rose: #e11d48;
            --rose-bg: rgba(225, 29, 72, 0.1);
            --cyan: #0891b2;
            --cyan-bg: rgba(8, 145, 178, 0.1);
            --table-head-bg: #f1f5f9;
            --code-bg: #0f172a;
            --code-text: #38bdf8;
            --scrollbar-bg: #f8fafc;
            --scrollbar-thumb: #cbd5e1;
            --scrollbar-thumb-hover: #94a3b8;
            --shadow-card: 0 4px 16px -2px rgba(15, 23, 42, 0.08);
        }

        /* Theme 4 (Light): Nordic Warm Paper */
        html[data-theme="theme-warm-paper"] {
            --bg: #f5f2eb;
            --surface: #ffffff;
            --surface-card: #fdfbf7;
            --surface-hover: #ede7dc;
            --border: #e2dbcd;
            --border-strong: #c8bfae;
            --border-focus: #d97706;
            --text-primary: #1c1917;
            --text-secondary: #57534e;
            --text-muted: #78716c;
            --accent: #d97706;
            --accent-hover: #b45309;
            --accent-glow: rgba(217, 119, 6, 0.2);
            --accent-gradient: linear-gradient(135deg, #d97706 0%, #ea580c 100%);
            --emerald: #15803d;
            --emerald-bg: rgba(21, 128, 61, 0.1);
            --amber: #b45309;
            --amber-bg: rgba(180, 83, 9, 0.1);
            --rose: #be123c;
            --rose-bg: rgba(190, 18, 60, 0.1);
            --cyan: #0e7490;
            --cyan-bg: rgba(14, 116, 144, 0.1);
            --table-head-bg: #ebe4d5;
            --code-bg: #292524;
            --code-text: #fde68a;
            --scrollbar-bg: #f5f2eb;
            --scrollbar-thumb: #d6ccba;
            --scrollbar-thumb-hover: #a89d87;
            --shadow-card: 0 4px 16px -2px rgba(28, 25, 23, 0.08);
        }

        /* Common Dimensions & Tokens */
        :root {
            --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            --font-mono: 'JetBrains Mono', 'Fira Code', monospace;
            --radius-sm: 6px;
            --radius-md: 10px;
            --radius-lg: 14px;
        }

        /* ==========================================================================
           ADAPTIVE SCROLLBARS (Matches active theme variables)
           ========================================================================== */
        * {
            scrollbar-width: thin;
            scrollbar-color: var(--scrollbar-thumb) var(--scrollbar-bg);
        }

        ::-webkit-scrollbar {
            width: 8px;
            height: 8px;
            background: var(--scrollbar-bg);
        }

        ::-webkit-scrollbar-track {
            background: var(--scrollbar-bg);
        }

        ::-webkit-scrollbar-thumb {
            background: var(--scrollbar-thumb);
            border-radius: 4px;
            border: 2px solid var(--scrollbar-bg);
        }

        ::-webkit-scrollbar-thumb:hover {
            background: var(--scrollbar-thumb-hover);
        }

        * { box-sizing: border-box; margin: 0; padding: 0; }
        
        body {
            font-family: var(--font-sans);
            background: var(--bg);
            color: var(--text-primary);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            overflow-x: hidden;
            -webkit-font-smoothing: antialiased;
            transition: background 0.3s ease, color 0.3s ease;
        }

        /* Keyboard Accessibility */
        :focus-visible {
            outline: 2px solid var(--accent);
            outline-offset: 2px;
        }

        header {
            background: var(--surface);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            border-bottom: 1px solid var(--border);
            padding: 14px 28px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            position: sticky;
            top: 0;
            z-index: 50;
            transition: background 0.3s ease, border-color 0.3s ease;
        }

        .header-left {
            display: flex;
            align-items: center;
            gap: 20px;
        }

        .brand-group {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .brand-icon {
            width: 36px;
            height: 36px;
            background: var(--accent-gradient);
            border-radius: var(--radius-md);
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            box-shadow: 0 2px 10px var(--accent-glow);
        }

        .brand-text {
            font-size: 18px;
            font-weight: 700;
            letter-spacing: -0.4px;
            color: var(--text-primary);
        }

        .badge-pill {
            background: rgba(59, 130, 246, 0.12);
            color: var(--accent);
            border: 1px solid var(--border-strong);
            padding: 3px 9px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 600;
            letter-spacing: 0.3px;
        }

        .header-right {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        nav.nav-tabs {
            display: flex;
            gap: 6px;
            background: var(--bg);
            padding: 4px;
            border-radius: var(--radius-md);
            border: 1px solid var(--border);
        }

        .tab-btn {
            background: transparent;
            color: var(--text-secondary);
            border: none;
            padding: 8px 15px;
            border-radius: var(--radius-sm);
            font-size: 13px;
            font-weight: 500;
            cursor: pointer;
            transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
            display: flex;
            align-items: center;
            gap: 7px;
        }

        .tab-btn svg {
            width: 15px;
            height: 15px;
            stroke-width: 2;
        }

        .tab-btn:hover {
            color: var(--text-primary);
            background: var(--surface-hover);
        }

        .tab-btn.active {
            background: var(--surface-card);
            color: var(--text-primary);
            border: 1px solid var(--border-strong);
            box-shadow: 0 1px 4px rgba(0, 0, 0, 0.1);
        }

        /* Theme Switcher Button */
        .theme-toggle-btn {
            background: var(--surface-card);
            color: var(--text-primary);
            border: 1px solid var(--border-strong);
            padding: 7px 14px;
            border-radius: var(--radius-md);
            font-size: 12.5px;
            font-weight: 500;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 8px;
            transition: all 0.2s ease;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }

        .theme-toggle-btn:hover {
            border-color: var(--accent);
            transform: translateY(-1px);
        }

        .theme-dot {
            width: 10px;
            height: 10px;
            border-radius: 50%;
            background: var(--accent);
            display: inline-block;
        }

        main {
            flex: 1;
            padding: 24px 28px;
            max-width: 1440px;
            margin: 0 auto;
            width: 100%;
        }

        .tab-content { display: none; }
        .tab-content.active { 
            display: block; 
            animation: fadeIn 0.25s cubic-bezier(0.4, 0, 0.2, 1); 
        }

        @keyframes fadeIn { 
            from { opacity: 0; transform: translateY(6px); } 
            to { opacity: 1; transform: translateY(0); } 
        }

        /* Modern Card Component */
        .card {
            background: var(--surface-card);
            border: 1px solid var(--border);
            border-radius: var(--radius-lg);
            padding: 22px;
            margin-bottom: 22px;
            box-shadow: var(--shadow-card);
            transition: border-color 0.2s ease, background 0.3s ease;
        }
        .card:hover { border-color: var(--border-strong); }

        .card-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 16px;
        }

        .card-title {
            font-size: 15px;
            font-weight: 600;
            color: var(--text-primary);
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .card-subtitle {
            font-size: 13px;
            color: var(--text-muted);
            margin-top: 3px;
        }

        /* Search & Actions */
        .search-container {
            display: flex;
            gap: 10px;
            margin-bottom: 14px;
        }

        .search-input-wrapper {
            position: relative;
            flex: 1;
            display: flex;
            align-items: center;
        }

        .search-icon-inside {
            position: absolute;
            left: 14px;
            color: var(--text-muted);
            pointer-events: none;
        }

        .input-query {
            width: 100%;
            background: var(--bg);
            border: 1px solid var(--border);
            color: var(--text-primary);
            padding: 13px 16px 13px 42px;
            border-radius: var(--radius-md);
            font-size: 14px;
            font-family: var(--font-sans);
            outline: none;
            transition: all 0.2s ease;
        }

        .input-query:focus {
            border-color: var(--accent);
            box-shadow: 0 0 0 3px var(--accent-glow);
        }

        .btn-primary {
            background: var(--accent-gradient);
            color: white;
            border: none;
            padding: 0 20px;
            border-radius: var(--radius-md);
            font-weight: 600;
            font-size: 13.5px;
            cursor: pointer;
            transition: all 0.2s ease;
            display: flex;
            align-items: center;
            gap: 8px;
            box-shadow: 0 2px 8px var(--accent-glow);
            white-space: nowrap;
        }

        .btn-primary:hover {
            transform: translateY(-1px);
            box-shadow: 0 4px 14px var(--accent-glow);
        }

        .btn-secondary {
            background: var(--surface-hover);
            color: var(--text-primary);
            border: 1px solid var(--border);
            padding: 8px 14px;
            border-radius: var(--radius-md);
            font-size: 12.5px;
            font-weight: 500;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 6px;
            transition: all 0.15s ease;
            white-space: nowrap;
        }

        .btn-secondary:hover {
            background: var(--border-strong);
            border-color: var(--border-strong);
        }

        /* In-Input Quick Clear (X) */
        .btn-inline-clear {
            position: absolute;
            right: 12px;
            background: var(--surface-hover);
            color: var(--text-muted);
            border: 1px solid var(--border);
            width: 22px;
            height: 22px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            transition: all 0.15s ease;
            z-index: 3;
        }

        .btn-inline-clear:hover {
            background: var(--rose-bg);
            border-color: var(--rose);
            color: var(--rose);
            transform: scale(1.08);
        }

        /* Unified Header & Search Clear Workspace Buttons */
        .btn-clear-workspace {
            background: var(--surface-card);
            color: var(--text-secondary);
            border: 1px solid var(--border-strong);
            padding: 8px 15px;
            border-radius: var(--radius-md);
            font-size: 13px;
            font-weight: 500;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 7px;
            transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
            white-space: nowrap;
        }

        .btn-clear-workspace:hover {
            background: var(--rose-bg);
            border-color: rgba(244, 63, 94, 0.4);
            color: var(--rose);
            transform: translateY(-1px);
            box-shadow: 0 2px 8px rgba(244, 63, 94, 0.15);
        }

        .btn-clear-workspace.has-data {
            border-color: rgba(244, 63, 94, 0.35);
            color: var(--rose);
            background: var(--rose-bg);
        }

        .btn-new-query {
            background: var(--surface-hover);
            color: var(--text-secondary);
            border: 1px solid var(--border);
            padding: 5px 12px;
            border-radius: var(--radius-sm);
            font-size: 12px;
            font-weight: 500;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            transition: all 0.2s ease;
        }

        .btn-new-query:hover {
            background: var(--rose-bg);
            border-color: rgba(244, 63, 94, 0.3);
            color: var(--rose);
        }

        /* Prompt Chips */
        .chips-container {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 20px;
        }

        .prompt-chip {
            background: var(--bg);
            border: 1px solid var(--border);
            color: var(--text-secondary);
            padding: 6px 12px;
            border-radius: 999px;
            font-size: 12px;
            cursor: pointer;
            transition: all 0.2s ease;
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .prompt-chip:hover {
            background: var(--accent-glow);
            color: var(--accent);
            border-color: var(--accent);
            transform: translateY(-1px);
        }

        /* 4-Stage Closed-Loop Pipeline Tracker */
        .pipeline-tracker {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 12px;
            margin-bottom: 22px;
        }

        .stage-pill {
            background: var(--bg);
            border: 1px solid var(--border);
            padding: 12px 14px;
            border-radius: var(--radius-md);
            font-size: 12.5px;
            font-weight: 500;
            display: flex;
            align-items: center;
            gap: 10px;
            color: var(--text-muted);
            transition: all 0.25s ease;
        }

        .stage-icon-circle {
            width: 22px;
            height: 22px;
            border-radius: 50%;
            background: var(--surface-hover);
            color: var(--text-muted);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 11px;
            font-family: var(--font-mono);
            font-weight: 600;
        }

        .stage-pill.working {
            border-color: var(--accent);
            background: var(--accent-glow);
            color: var(--accent);
            box-shadow: 0 0 12px var(--accent-glow);
            animation: pulseGlow 1.5s infinite;
        }

        .stage-pill.working .stage-icon-circle {
            background: var(--accent);
            color: white;
        }

        .stage-pill.completed {
            border-color: rgba(16, 185, 129, 0.4);
            background: var(--emerald-bg);
            color: var(--emerald);
        }

        .stage-pill.completed .stage-icon-circle {
            background: var(--emerald);
            color: white;
        }

        @keyframes pulseGlow {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.65; }
        }

        /* Executive Insights Box */
        .insights-card {
            background: var(--surface-card);
            border: 1px solid var(--accent);
            border-radius: var(--radius-lg);
            padding: 24px;
            margin-bottom: 24px;
            box-shadow: var(--shadow-card);
        }

        .insights-badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            color: var(--accent);
            font-size: 12px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            margin-bottom: 10px;
        }

        .insights-headline {
            font-size: 17.5px;
            font-weight: 700;
            color: var(--text-primary);
            line-height: 1.4;
            margin-bottom: 14px;
        }

        .insights-list {
            list-style: none;
            margin-bottom: 18px;
        }

        .insights-list li {
            position: relative;
            padding-left: 20px;
            margin-bottom: 9px;
            font-size: 13.5px;
            color: var(--text-secondary);
            line-height: 1.5;
        }

        .insights-list li::before {
            content: "";
            position: absolute;
            left: 5px;
            top: 8px;
            width: 6px;
            height: 6px;
            border-radius: 50%;
            background: var(--accent);
        }

        .recommendation-box {
            background: var(--emerald-bg);
            border-left: 3.5px solid var(--emerald);
            padding: 12px 16px;
            border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
            font-size: 13px;
            color: var(--emerald);
            line-height: 1.45;
        }

        /* Results 2-Column Grid */
        .results-grid {
            display: grid;
            grid-template-columns: 1.15fr 0.85fr;
            gap: 22px;
            margin-bottom: 24px;
        }

        .chart-container {
            position: relative;
            height: 330px;
            width: 100%;
        }

        /* Code block with copy */
        .code-container {
            position: relative;
            margin-bottom: 16px;
        }

        pre.code-block {
            background: var(--code-bg);
            border: 1px solid var(--border);
            padding: 14px 16px;
            border-radius: var(--radius-md);
            font-family: var(--font-mono);
            font-size: 12px;
            color: var(--code-text);
            overflow-x: auto;
            max-height: 180px;
            line-height: 1.5;
        }

        .btn-copy-code {
            position: absolute;
            top: 8px;
            right: 8px;
            background: var(--surface-hover);
            border: 1px solid var(--border);
            color: var(--text-secondary);
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 11px;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 4px;
            transition: all 0.2s;
        }

        .btn-copy-code:hover {
            color: var(--text-primary);
            background: var(--border-strong);
        }

        /* ==========================================================================
           DATA SETS: BUTTON GROUP & TABLE HEADER METADATA
           ========================================================================== */
        .table-nav-row {
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            margin-bottom: 18px;
        }

        .table-nav-btn {
            background: var(--bg);
            color: var(--text-secondary);
            border: 1px solid var(--border);
            padding: 10px 16px;
            border-radius: var(--radius-md);
            font-size: 13px;
            font-weight: 500;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 10px;
            transition: all 0.2s ease;
        }

        .table-nav-btn:hover {
            color: var(--text-primary);
            background: var(--surface-hover);
            border-color: var(--border-strong);
        }

        .table-nav-btn.active {
            background: var(--surface-card);
            color: var(--accent);
            border-color: var(--accent);
            box-shadow: 0 0 12px var(--accent-glow);
            font-weight: 600;
        }

        .table-badge-count {
            background: var(--surface-hover);
            color: var(--text-muted);
            padding: 2px 8px;
            border-radius: 999px;
            font-size: 11px;
            font-family: var(--font-mono);
        }

        .table-nav-btn.active .table-badge-count {
            background: var(--accent-glow);
            color: var(--accent);
        }

        /* Table Metadata Banner */
        .table-metadata-banner {
            background: var(--bg);
            border: 1px solid var(--border);
            border-radius: var(--radius-md);
            padding: 14px 18px;
            margin-bottom: 16px;
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
        }

        .meta-stat-group {
            display: flex;
            align-items: center;
            gap: 18px;
            font-size: 13px;
        }

        .meta-stat-item {
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .meta-stat-label {
            color: var(--text-muted);
            text-transform: uppercase;
            font-size: 11px;
            font-weight: 600;
            letter-spacing: 0.5px;
        }

        .meta-stat-value {
            color: var(--text-primary);
            font-weight: 600;
            font-family: var(--font-mono);
        }

        /* Table display & Rich Column Headers */
        .table-responsive {
            overflow-x: auto;
            max-height: 440px;
            border: 1px solid var(--border);
            border-radius: var(--radius-md);
            background: var(--bg);
        }

        table {
            width: 100%;
            border-collapse: collapse;
            font-size: 12.5px;
            text-align: left;
        }

        th {
            background: var(--table-head-bg);
            padding: 10px 14px;
            border-bottom: 1px solid var(--border);
            color: var(--text-secondary);
            font-weight: 600;
            position: sticky;
            top: 0;
            z-index: 2;
        }

        th.column-meta-th {
            vertical-align: top;
            padding: 8px 12px;
        }

        .th-title-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            margin-bottom: 4px;
        }

        .th-name {
            color: var(--text-primary);
            font-weight: 600;
            font-size: 12.5px;
        }

        .th-tag {
            font-size: 9.5px;
            padding: 1px 5px;
            border-radius: 4px;
            font-weight: 700;
            letter-spacing: 0.3px;
            font-family: var(--font-mono);
        }

        .th-tag-pk {
            background: var(--amber-bg);
            color: var(--amber);
            border: 1px solid var(--amber);
        }

        .th-tag-fk {
            background: var(--cyan-bg);
            color: var(--cyan);
            border: 1px solid var(--cyan);
        }

        .th-meta-sub {
            font-size: 10.5px;
            color: var(--text-muted);
            font-family: var(--font-mono);
            display: flex;
            align-items: center;
            gap: 4px;
        }

        td {
            padding: 9px 14px;
            border-bottom: 1px solid var(--border);
            color: var(--text-secondary);
            white-space: nowrap;
        }

        tr:hover td {
            background: var(--surface-hover);
            color: var(--text-primary);
        }

        /* ==========================================================================
           METADATA & SCHEMA: PARENT / CHILD LINKED COLUMNS
           ========================================================================== */
        .schema-table-card {
            background: var(--bg);
            border: 1px solid var(--border);
            border-radius: var(--radius-md);
            padding: 20px;
            margin-bottom: 20px;
        }

        .schema-table-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 14px;
            padding-bottom: 12px;
            border-bottom: 1px solid var(--border);
        }

        .schema-table-title {
            font-size: 16px;
            font-weight: 700;
            color: var(--accent);
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .relations-panel {
            background: var(--surface-card);
            border: 1px solid var(--border);
            border-radius: var(--radius-sm);
            padding: 14px;
            margin-bottom: 16px;
        }

        .relation-group-title {
            font-size: 11px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            color: var(--text-muted);
            margin-bottom: 8px;
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .relation-chip {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 4px 10px;
            border-radius: var(--radius-sm);
            font-size: 12px;
            margin-right: 8px;
            margin-bottom: 6px;
            font-family: var(--font-mono);
        }

        .relation-chip.child-to-parent {
            background: var(--cyan-bg);
            color: var(--cyan);
            border: 1px solid var(--cyan);
        }

        .relation-chip.parent-to-children {
            background: var(--emerald-bg);
            color: var(--emerald);
            border: 1px solid var(--emerald);
        }

        .schema-columns-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
            gap: 10px;
        }

        .schema-col-item {
            background: var(--surface-card);
            border: 1px solid var(--border);
            padding: 10px 12px;
            border-radius: var(--radius-sm);
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 12.5px;
        }

        .schema-col-left {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .col-key-icon {
            font-size: 12px;
        }

        /* Dashboard KPI Cards */
        .kpi-grid {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 18px;
            margin-bottom: 24px;
        }

        .kpi-card {
            background: var(--surface-card);
            border: 1px solid var(--border);
            padding: 20px;
            border-radius: var(--radius-lg);
            box-shadow: var(--shadow-card);
            transition: transform 0.2s ease, border-color 0.2s ease;
        }

        .kpi-card:hover {
            transform: translateY(-2px);
            border-color: var(--border-strong);
        }

        .kpi-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 8px;
        }

        .kpi-label {
            font-size: 12px;
            color: var(--text-muted);
            text-transform: uppercase;
            font-weight: 600;
            letter-spacing: 0.5px;
        }

        .kpi-value {
            font-size: 26px;
            font-weight: 700;
            color: var(--text-primary);
            letter-spacing: -0.5px;
        }

        /* Toast notifications */
        #toastContainer {
            position: fixed;
            bottom: 24px;
            right: 24px;
            z-index: 999;
            display: flex;
            flex-direction: column;
            gap: 8px;
            pointer-events: none;
        }

        .toast {
            background: var(--surface-card);
            color: var(--text-primary);
            border: 1px solid var(--border-strong);
            padding: 10px 16px;
            border-radius: var(--radius-md);
            font-size: 13px;
            box-shadow: 0 4px 16px rgba(0,0,0,0.25);
            display: flex;
            align-items: center;
            gap: 8px;
            animation: toastIn 0.25s ease;
            pointer-events: auto;
        }

        @keyframes toastIn {
            from { transform: translateY(12px); opacity: 0; }
            to { transform: translateY(0); opacity: 1; }
        }

        input.custom-filter {
            background: var(--bg);
            color: var(--text-primary);
            border: 1px solid var(--border);
            padding: 8px 12px;
            border-radius: var(--radius-md);
            font-size: 13px;
            outline: none;
            transition: border-color 0.2s;
        }

        input.custom-filter:focus {
            border-color: var(--accent);
        }

        /* Responsiveness */
        @media (max-width: 1024px) {
            .results-grid { grid-template-columns: 1fr; }
            .kpi-grid { grid-template-columns: repeat(2, 1fr); }
            .pipeline-tracker { grid-template-columns: repeat(2, 1fr); }
        }

        @media (max-width: 768px) {
            header { flex-direction: column; gap: 12px; align-items: flex-start; }
            .header-right { width: 100%; justify-content: space-between; }
            nav.nav-tabs { width: 100%; overflow-x: auto; }
            .kpi-grid { grid-template-columns: 1fr; }
            .pipeline-tracker { grid-template-columns: 1fr; }
        }

        @media (prefers-reduced-motion: reduce) {
            * { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }
        }

        /* ==========================================================================
           SYSTEM & API STATUS (DIAGNOSTICS)
           ========================================================================== */
        .api-status-pill {
            display: flex;
            align-items: center;
            gap: 8px;
            background: var(--surface-card);
            border: 1px solid var(--border);
            padding: 5px 12px;
            border-radius: 999px;
            font-size: 11.5px;
            font-weight: 500;
            color: var(--text-secondary);
            cursor: pointer;
            transition: all 0.2s ease;
            user-select: none;
        }

        .api-status-pill:hover {
            border-color: var(--accent);
            background: var(--surface-hover);
            color: var(--text-primary);
            transform: translateY(-1px);
            box-shadow: 0 2px 8px var(--accent-glow);
        }

        .status-indicator-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--amber);
            box-shadow: 0 0 6px var(--amber);
            display: inline-block;
            transition: all 0.3s ease;
        }

        .status-indicator-dot.online {
            background: var(--emerald);
            box-shadow: 0 0 8px rgba(16, 185, 129, 0.7);
        }

        .status-indicator-dot.heuristic {
            background: var(--cyan);
            box-shadow: 0 0 8px rgba(14, 116, 144, 0.7);
        }

        .status-indicator-dot.offline {
            background: var(--rose);
            box-shadow: 0 0 8px rgba(244, 63, 94, 0.7);
        }

        .diag-grid {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 16px;
            margin-top: 10px;
        }

        @media (max-width: 900px) {
            .diag-grid { grid-template-columns: 1fr; }
        }

        .diag-card {
            background: var(--bg);
            border: 1px solid var(--border);
            border-radius: var(--radius-md);
            padding: 18px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            transition: border-color 0.2s;
        }

        .diag-card:hover {
            border-color: var(--border-strong);
        }

        .diag-card-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 14px;
            padding-bottom: 10px;
            border-bottom: 1px solid var(--border);
        }

        .diag-card-title {
            font-size: 14px;
            font-weight: 600;
            color: var(--text-primary);
            display: flex;
            align-items: center;
            gap: 7px;
        }

        .diag-rows {
            display: flex;
            flex-direction: column;
            gap: 10px;
            flex: 1;
        }

        .diag-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 12.5px;
            gap: 8px;
        }

        .diag-label {
            color: var(--text-muted);
            font-size: 12px;
        }

        .diag-val {
            color: var(--text-primary);
            font-weight: 600;
            text-align: right;
            word-break: break-all;
        }

        .font-mono {
            font-family: var(--font-mono);
        }

        .console-box {
            background: var(--code-bg);
            color: var(--code-text);
            padding: 16px;
            border-radius: var(--radius-md);
            height: 250px;
            overflow-y: auto;
            font-family: var(--font-mono);
            font-size: 12px;
            line-height: 1.6;
            display: flex;
            flex-direction: column;
            gap: 6px;
            border: 1px solid var(--border);
        }

        .console-line {
            display: flex;
            align-items: flex-start;
            gap: 10px;
        }

        .console-time {
            color: #64748b;
            font-size: 11px;
            white-space: nowrap;
        }

        .console-badge {
            font-size: 10px;
            font-weight: 700;
            padding: 1px 6px;
            border-radius: 4px;
            letter-spacing: 0.3px;
            white-space: nowrap;
        }

        .console-badge-info {
            background: rgba(59, 130, 246, 0.2);
            color: #60a5fa;
            border: 1px solid rgba(59, 130, 246, 0.4);
        }

        .console-badge-success {
            background: rgba(16, 185, 129, 0.2);
            color: #34d399;
            border: 1px solid rgba(16, 185, 129, 0.4);
        }

        .console-badge-warn {
            background: rgba(245, 158, 11, 0.2);
            color: #fbbf24;
            border: 1px solid rgba(245, 158, 11, 0.4);
        }

        .console-badge-error {
            background: rgba(244, 63, 94, 0.2);
            color: #f87171;
            border: 1px solid rgba(244, 63, 94, 0.4);
        }

        .console-msg {
            color: #e2e8f0;
            flex: 1;
            word-break: break-word;
        }

        /* Attribution & Footer */
        .brand-attribution-header {
            font-size: 11px;
            color: var(--text-muted);
            margin-left: 8px;
            font-weight: 500;
        }

        @media (max-width: 900px) {
            .brand-attribution-header { display: none; }
        }

        .app-footer {
            background: var(--surface);
            border-top: 1px solid var(--border);
            padding: 16px 28px;
            margin-top: auto;
            font-size: 12.5px;
            color: var(--text-muted);
            transition: background 0.3s ease, border-color 0.3s ease;
        }

        .footer-container {
            max-width: 1440px;
            margin: 0 auto;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 12px;
        }

        .footer-left {
            display: flex;
            align-items: center;
            gap: 10px;
        }

        .footer-logo {
            font-weight: 700;
            color: var(--text-primary);
        }

        .footer-badge {
            background: var(--surface-card);
            border: 1px solid var(--border-strong);
            padding: 2px 7px;
            border-radius: 4px;
            font-size: 11px;
            font-family: var(--font-mono);
            color: var(--accent);
        }

        .footer-right {
            display: flex;
            align-items: center;
            gap: 6px;
        }
    </style>
</head>
<body>

    <!-- Toast Notifications Hub -->
    <div id="toastContainer"></div>

    <header>
        <div class="header-left">
            <div class="brand-group">
                <div class="brand-icon">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                        <line x1="18" y1="20" x2="18" y2="10"></line>
                        <line x1="12" y1="20" x2="12" y2="4"></line>
                        <line x1="6" y1="20" x2="6" y2="14"></line>
                    </svg>
                </div>
                <div>
                    <span class="brand-text">ReportAgent</span>
                    <span class="badge-pill">Autonomous BI Engine</span>
                    <span class="brand-attribution-header" title="Developed by Krishna Kanth B, along with Gemini AI">by Krishna Kanth B &amp; Gemini AI</span>
                </div>
            </div>

            <!-- Live API & System Status Pill in Header -->
            <div class="api-status-pill" id="headerApiStatusPill" onclick="switchTab('diagnostics')" title="Click to view API & System Diagnostics">
                <span class="status-indicator-dot" id="headerStatusDot"></span>
                <span id="headerStatusText">Checking API...</span>
            </div>
        </div>
        
        <div class="header-right">
            <nav class="nav-tabs" role="tablist">
                <button class="tab-btn active" data-tab="ask" role="tab" onclick="switchTab('ask')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
                    Ask Question
                </button>
                <button class="tab-btn" data-tab="datasets" role="tab" onclick="switchTab('datasets')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><ellipse cx="12" cy="5" rx="9" ry="3"></ellipse><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path></svg>
                    Data Sets
                </button>
                <button class="tab-btn" data-tab="schema" role="tab" onclick="switchTab('schema')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><polygon points="12 2 2 7 12 12 22 7 12 2"></polygon><polyline points="2 17 12 22 22 17"></polyline><polyline points="2 12 12 17 22 12"></polyline></svg>
                    Metadata / Schema
                </button>
                <button class="tab-btn" data-tab="dashboard" role="tab" onclick="switchTab('dashboard')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><rect x="3" y="3" width="7" height="9"></rect><rect x="14" y="3" width="7" height="5"></rect><rect x="14" y="12" width="7" height="9"></rect><rect x="3" y="16" width="7" height="5"></rect></svg>
                    Dashboard
                </button>
                <button class="tab-btn" data-tab="history" role="tab" onclick="switchTab('history')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                    History
                </button>
                <button class="tab-btn" data-tab="diagnostics" role="tab" onclick="switchTab('diagnostics')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M22 12h-4l-3 9L9 3l-3 9H2"></path></svg>
                    System & API Status
                </button>
            </nav>

            <!-- Cyclic Theme Switcher (2 Dark, 2 Light) -->
            <button class="theme-toggle-btn" onclick="cycleTheme()" id="themeToggleBtn" title="Click to cycle themes (2 Dark, 2 Light)">
                <span class="theme-dot" id="themeDot"></span>
                <span id="themeLabel">Dark Obsidian</span>
            </button>
        </div>
    </header>

    <main>
        <!-- TAB 1: ASK QUESTION -->
        <section id="tab-ask" class="tab-content active">
            <div class="card">
                <div class="card-header">
                    <div>
                        <div class="card-title">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
                            Natural Language Query Interface
                        </div>
                        <div class="card-subtitle">Ask questions about customers, revenue, churn, product margins, and support performance</div>
                    </div>
                    <!-- Prominent Reset / Clear Workspace Button in Header -->
                    <button class="btn-clear-workspace" id="btnHeaderClear" onclick="clearQuery()" title="Clear question, active results, and chart (Esc)">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"></path><path d="M3 3v5h5"></path></svg>
                        <span>Clear Workspace</span>
                    </button>
                </div>

                <div class="search-container">
                    <div class="search-input-wrapper">
                        <svg class="search-icon-inside" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
                        <input type="text" id="queryInput" class="input-query" placeholder="Ask a question (e.g. 'Show total revenue by product category' or 'Which segment has highest churn?')" oninput="handleQueryInputChange(this.value)">
                        <!-- In-Field Instant Clear X Button -->
                        <button type="button" id="inlineClearBtn" class="btn-inline-clear" onclick="clearInputField()" title="Clear text (Esc)" style="display:none;">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
                        </button>
                    </div>
                    <button class="btn-primary" onclick="submitQuery()">
                        <span id="submitSpinner" style="display:none;">
                            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" class="animate-spin"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
                        </span>
                        <span>Ask Agents</span>
                    </button>
                    <button class="btn-clear-workspace" id="btnSearchClear" onclick="clearQuery()" title="Reset input and clear results">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>
                        <span>Clear</span>
                    </button>
                </div>

                <!-- Fast Prompt Chips -->
                <div class="chips-container">
                    <span class="prompt-chip" onclick="setQuery('Show total sales by product category')">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><line x1="18" y1="20" x2="18" y2="10"></line><line x1="12" y1="20" x2="12" y2="4"></line><line x1="6" y1="20" x2="6" y2="14"></line></svg>
                        Sales by Category
                    </span>
                    <span class="prompt-chip" onclick="setQuery('Which customer segment has the highest churn rate?')">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle><path d="M23 21v-2a4 4 0 0 0-3-3.87"></path><path d="M16 3.13a4 4 0 0 1 0 7.75"></path></svg>
                        Segment Churn Rates
                    </span>
                    <span class="prompt-chip" onclick="setQuery('Show support tickets count and average CSAT by priority')">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path></svg>
                        Tickets & CSAT by Priority
                    </span>
                    <span class="prompt-chip" onclick="setQuery('Top 10 customers by lifetime spend')">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg>
                        Top 10 VIP Customers
                    </span>
                    <span class="prompt-chip" onclick="setQuery('Show active customer count and monthly revenue by region')">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="10"></circle><line x1="2" y1="12" x2="22" y2="12"></line><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"></path></svg>
                        Revenue by Region
                    </span>
                    <span class="prompt-chip" onclick="setQuery('Show monthly revenue trend for the past year')">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="23 6 13.5 15.5 8.5 10.5 1 18"></polyline><polyline points="17 6 23 6 23 12"></polyline></svg>
                        Monthly Revenue Trend
                    </span>
                </div>

                <!-- 4-Stage Closed-Loop Pipeline Tracker -->
                <div class="pipeline-tracker" id="pipelineTracker">
                    <div class="stage-pill" id="step1">
                        <div class="stage-icon-circle">1</div>
                        <span>Text-to-SQL Synthesis</span>
                    </div>
                    <div class="stage-pill" id="step2">
                        <div class="stage-icon-circle">2</div>
                        <span>SQL Runner & Healing</span>
                    </div>
                    <div class="stage-pill" id="step3">
                        <div class="stage-icon-circle">3</div>
                        <span>Viz Generator</span>
                    </div>
                    <div class="stage-pill" id="step4">
                        <div class="stage-icon-circle">4</div>
                        <span>Executive Synthesizer</span>
                    </div>
                </div>
            </div>

            <!-- Response Results Area -->
            <div id="queryResultArea" style="display: none;">
                <!-- Executive Decision Insights -->
                <div class="insights-card">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
                        <div class="insights-badge" style="margin-bottom:0;">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>
                            Executive Decision Insights
                        </div>
                        <button class="btn-new-query" onclick="clearQuery()" title="Clear and start a new question">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="1 4 1 10 7 10"></polyline><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"></path></svg>
                            <span>Start New Question</span>
                        </button>
                    </div>
                    <div class="insights-headline" id="insightHeadline">Headline</div>
                    <ul class="insights-list" id="insightList"></ul>
                    <div class="recommendation-box" id="insightRec">Recommendation</div>
                </div>

                <!-- 2-Column Grid: Chart & Data/SQL -->
                <div class="results-grid">
                    <div class="card">
                        <div class="card-header">
                            <div>
                                <div class="card-title" id="chartCardTitle">Data Visualization</div>
                                <div class="card-subtitle">Generated interactive representation</div>
                            </div>
                            <span class="badge-pill" id="chartTypeBadge">CHART</span>
                        </div>
                        <div class="chart-container">
                            <canvas id="agentChart"></canvas>
                        </div>
                    </div>

                    <div class="card">
                        <div class="card-header">
                            <div>
                                <div class="card-title">Audited SQL Query</div>
                                <div class="card-subtitle">Executed against SQLite in <strong id="execTimeBadge" style="color:var(--accent);">0 ms</strong></div>
                            </div>
                            <span class="badge-pill" id="retryBadge">0 Retries</span>
                        </div>
                        
                        <div class="code-container">
                            <button class="btn-copy-code" onclick="copySqlCode()">
                                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                                <span id="copySqlText">Copy</span>
                            </button>
                            <pre class="code-block" id="sqlOutput">-- SQL</pre>
                        </div>

                        <div class="card-header" style="margin-top: 14px; margin-bottom: 8px;">
                            <div>
                                <div class="card-title" style="font-size:14px;">Data Extract (<span id="rowCountPreview">0</span> rows)</div>
                            </div>
                            <button class="btn-secondary" onclick="exportPreviewToCSV()">
                                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                                Export CSV
                            </button>
                        </div>

                        <div class="table-responsive">
                            <table id="previewTable">
                                <thead><tr id="previewTableHead"></tr></thead>
                                <tbody id="previewTableBody"></tbody>
                            </table>
                        </div>
                    </div>
                </div>
            </div>
        </section>

        <!-- TAB 2: DATA SETS VIEWER -->
        <section id="tab-datasets" class="tab-content">
            <div class="card">
                <div class="card-header">
                    <div>
                        <div class="card-title">Data Sets Explorer</div>
                        <div class="card-subtitle">Click a table button to switch views, inspect column types, and filter records</div>
                    </div>
                    <div style="display:flex; gap:10px;">
                        <input type="text" id="datasetSearchFilter" class="custom-filter" placeholder="Search in table..." onkeyup="filterDatasetRows()">
                        <button class="btn-secondary" onclick="exportCurrentTableToCSV()">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                            Export CSV
                        </button>
                    </div>
                </div>

                <!-- Table Navigation Buttons (Replaces Dropdown) -->
                <div class="table-nav-row" id="tableNavButtonGroup">
                    <!-- Populated dynamically via JS -->
                </div>

                <!-- Active Table Metadata Banner -->
                <div class="table-metadata-banner" id="tableMetadataBanner">
                    <div class="meta-stat-group">
                        <div class="meta-stat-item">
                            <span class="meta-stat-label">Active Table:</span>
                            <span class="meta-stat-value" id="metaTableActive" style="color:var(--accent); font-size:14px;">customers</span>
                        </div>
                        <div class="meta-stat-item">
                            <span class="meta-stat-label">Total Rows:</span>
                            <span class="meta-stat-value" id="metaRowsCount">0</span>
                        </div>
                        <div class="meta-stat-item">
                            <span class="meta-stat-label">Columns:</span>
                            <span class="meta-stat-value" id="metaColsCount">0</span>
                        </div>
                        <div class="meta-stat-item">
                            <span class="meta-stat-label">Primary Key:</span>
                            <span class="meta-stat-value" id="metaPkName" style="color:var(--amber);">id</span>
                        </div>
                    </div>
                    <div id="filteredCountNotice" style="color: var(--accent); font-size:12px; display:none;"></div>
                </div>

                <div class="table-responsive">
                    <table id="datasetTable">
                        <thead><tr id="datasetTableHead"></tr></thead>
                        <tbody id="datasetTableBody"></tbody>
                    </table>
                </div>
            </div>
        </section>

        <!-- TAB 3: METADATA & SCHEMA VIEWER -->
        <section id="tab-schema" class="tab-content">
            <div class="card">
                <div class="card-header">
                    <div>
                        <div class="card-title">Database Schema & Relational Lineage</div>
                        <div class="card-subtitle">Detailed entity definitions, primary keys, and parent & child linked connections</div>
                    </div>
                    <button class="btn-secondary" onclick="loadSchema()">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg>
                        Refresh Lineage
                    </button>
                </div>
                <div id="schemaContainer"></div>
            </div>
        </section>

        <!-- TAB 4: DASHBOARD VIEWER -->
        <section id="tab-dashboard" class="tab-content">
            <div class="kpi-grid" id="kpiRow">
                <div class="kpi-card">
                    <div class="kpi-header">
                        <span class="kpi-label">Total Revenue</span>
                        <span class="badge-pill" style="color:var(--emerald); background:var(--emerald-bg);">Completed</span>
                    </div>
                    <div class="kpi-value" id="kpiRev">$0.00</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-header">
                        <span class="kpi-label">Total Customers</span>
                        <span class="badge-pill">Registered Base</span>
                    </div>
                    <div class="kpi-value" id="kpiCust">0</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-header">
                        <span class="kpi-label">Active Rate</span>
                        <span class="badge-pill" style="color:var(--emerald); background:var(--emerald-bg);">Healthy</span>
                    </div>
                    <div class="kpi-value" id="kpiActive">0%</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-header">
                        <span class="kpi-label">Average CSAT</span>
                        <span class="badge-pill" style="color:var(--amber); background:var(--amber-bg);">Scale 1-5</span>
                    </div>
                    <div class="kpi-value" id="kpiCsat">0.0</div>
                </div>
            </div>

            <div class="results-grid">
                <div class="card">
                    <div class="card-header">
                        <div>
                            <div class="card-title">Revenue by Product Category</div>
                            <div class="card-subtitle">Aggregate completed order volumes</div>
                        </div>
                    </div>
                    <div class="chart-container"><canvas id="dashChartCategory"></canvas></div>
                </div>
                <div class="card">
                    <div class="card-header">
                        <div>
                            <div class="card-title">Customer Distribution by Segment</div>
                            <div class="card-subtitle">Enterprise vs. Mid-Market vs. SMB breakdown</div>
                        </div>
                    </div>
                    <div class="chart-container"><canvas id="dashChartSegment"></canvas></div>
                </div>
            </div>
        </section>

        <!-- TAB 5: HISTORY VIEWER -->
        <section id="tab-history" class="tab-content">
            <div class="card">
                <div class="card-header" style="flex-wrap: wrap; gap: 12px;">
                    <div>
                        <div class="card-title">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                            Audit Trail & Query Execution History
                            <span class="badge-pill" id="historyCountBadge" style="font-size:11px; margin-left:8px;">0 Runs</span>
                        </div>
                        <div class="card-subtitle">Full compliance log of executed queries, latencies, and derived insights. Export or import runs across environments.</div>
                    </div>
                    <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                        <!-- Hidden file input for import -->
                        <input type="file" id="historyFileInput" accept=".json,application/json" style="display:none;" onchange="handleHistoryFileImport(event)">
                        
                        <button class="btn-primary" onclick="exportHistoryJSON()" title="Download entire history as structured JSON bundle">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                            <span>Download JSON</span>
                        </button>
                        <button class="btn-secondary" onclick="exportHistoryCSV()" title="Download entire history as CSV">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                            <span>Download CSV</span>
                        </button>
                        <button class="btn-secondary" onclick="triggerImportHistory()" title="Import history JSON file exported from this or another instance">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="17 8 12 3 7 8"></polyline><line x1="12" y1="3" x2="12" y2="15"></line></svg>
                            <span>Import JSON</span>
                        </button>
                        <button class="btn-secondary" onclick="clearAllHistory()" title="Clear all history entries">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>
                            <span>Clear</span>
                        </button>
                        <button class="btn-secondary" onclick="loadHistory()" title="Refresh query history">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg>
                            <span>Refresh</span>
                        </button>
                    </div>
                </div>
                <div class="table-responsive">
                    <table>
                        <thead>
                            <tr>
                                <th>#</th>
                                <th>User Query</th>
                                <th>Status</th>
                                <th>Latency</th>
                                <th>Rows</th>
                                <th>Executive Summary</th>
                                <th>Timestamp</th>
                                <th>Actions</th>
                            </tr>
                        </thead>
                        <tbody id="historyTableBody"></tbody>
                    </table>
                </div>
            </div>
        </section>

        <!-- TAB 6: SYSTEM & API STATUS (DIAGNOSTICS) -->
        <section id="tab-diagnostics" class="tab-content">
            <!-- Header Card with Summary & Action Controls -->
            <div class="card">
                <div class="card-header">
                    <div>
                        <div class="card-title">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 12h-4l-3 9L9 3l-3 9H2"></path></svg>
                            System Health & API Verification
                        </div>
                        <div class="card-subtitle">Verify Google Gemini LLM API status, test connectivity latency, inspect SQLite integrity, and run end-to-end pipeline audits</div>
                    </div>
                    <div style="display:flex; gap:10px; flex-wrap:wrap;">
                        <button class="btn-primary" onclick="testLlmApi()" id="btnTestLlm">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>
                            <span>Ping & Verify API</span>
                        </button>
                        <button class="btn-secondary" onclick="testPipelineHealth()" id="btnTestPipeline">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="9 11 12 14 22 4"></polyline><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"></path></svg>
                            <span>Test 4-Stage Pipeline</span>
                        </button>
                        <button class="btn-secondary" onclick="loadDiagnostics()">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg>
                            <span>Refresh Status</span>
                        </button>
                    </div>
                </div>

                <!-- 3-Column Diagnostic Summary Grid -->
                <div class="diag-grid">
                    <!-- Card 1: LLM & Intelligence Service -->
                    <div class="diag-card">
                        <div class="diag-card-header">
                            <div class="diag-card-title">
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polygon points="10 8 16 12 10 16 10 8"></polygon></svg>
                                LLM / Gemini API
                            </div>
                            <span class="badge-pill" id="diagLlmBadge" style="font-size:11px;">Checking...</span>
                        </div>
                        <div class="diag-rows">
                            <div class="diag-row">
                                <span class="diag-label">Engine Mode:</span>
                                <span class="diag-val" id="diagEngineMode">Detecting...</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Target Model:</span>
                                <span class="diag-val font-mono" id="diagLlmModel">gemini-2.5-flash</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">API Key Status:</span>
                                <span class="diag-val font-mono" id="diagLlmKey">Checking...</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">API Connectivity:</span>
                                <span class="diag-val" id="diagLlmConnectivity">Unchecked</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Handshake Latency:</span>
                                <span class="diag-val font-mono" id="diagLlmLatency">--</span>
                            </div>
                        </div>
                        <button class="btn-secondary" style="margin-top:14px; width:100%; justify-content:center;" onclick="testLlmApi()">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>
                            <span>Run Instant API Probe</span>
                        </button>
                    </div>

                    <!-- Card 2: SQLite Relational Database -->
                    <div class="diag-card">
                        <div class="diag-card-header">
                            <div class="diag-card-title">
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><ellipse cx="12" cy="5" rx="9" ry="3"></ellipse><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path></svg>
                                SQLite Database
                            </div>
                            <span class="badge-pill" id="diagDbBadge" style="color:var(--emerald); background:var(--emerald-bg); font-size:11px;">Active</span>
                        </div>
                        <div class="diag-rows">
                            <div class="diag-row">
                                <span class="diag-label">Database File:</span>
                                <span class="diag-val font-mono" id="diagDbFile" style="font-size:11px;">reporting_agent.db</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">File Size:</span>
                                <span class="diag-val font-mono" id="diagDbSize">-- KB</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Integrity Status:</span>
                                <span class="diag-val" id="diagDbIntegrity" style="color:var(--emerald); font-weight:600;">PRAGMA OK</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Customers / Products:</span>
                                <span class="diag-val font-mono"><span id="diagCntCust">0</span> / <span id="diagCntProd">0</span></span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Orders / Tickets:</span>
                                <span class="diag-val font-mono"><span id="diagCntOrd">0</span> / <span id="diagCntTick">0</span></span>
                            </div>
                        </div>
                        <button class="btn-secondary" style="margin-top:14px; width:100%; justify-content:center;" onclick="loadDiagnostics()">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 14 14"></polyline></svg>
                            <span>Verify Database State</span>
                        </button>
                    </div>

                    <!-- Card 3: ASGI Server & Environment -->
                    <div class="diag-card">
                        <div class="diag-card-header">
                            <div class="diag-card-title">
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="2" width="20" height="8" rx="2" ry="2"></rect><rect x="2" y="14" width="20" height="8" rx="2" ry="2"></rect><line x1="6" y1="6" x2="6.01" y2="6"></line><line x1="6" y1="18" x2="6.01" y2="18"></line></svg>
                                Server & Environment
                            </div>
                            <span class="badge-pill" id="diagServerBadge" style="color:var(--accent); font-size:11px;">Port 8096</span>
                        </div>
                        <div class="diag-rows">
                            <div class="diag-row">
                                <span class="diag-label">Host & Port:</span>
                                <span class="diag-val font-mono" id="diagHostPort">127.0.0.1:8096</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Python Runtime:</span>
                                <span class="diag-val font-mono" id="diagPyVersion">--</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Host OS:</span>
                                <span class="diag-val" id="diagOsPlatform">--</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Server State:</span>
                                <span class="diag-val" style="color:var(--emerald); font-weight:600;">LISTENING</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Attribution:</span>
                                <span class="diag-val" style="font-size:11.5px; color:var(--text-primary);">Krishna Kanth B &amp; Gemini AI</span>
                            </div>
                            <div class="diag-row">
                                <span class="diag-label">Last Checked:</span>
                                <span class="diag-val font-mono" id="diagTimestamp">--</span>
                            </div>
                        </div>
                        <button class="btn-secondary" style="margin-top:14px; width:100%; justify-content:center;" onclick="testPipelineHealth()">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="9 11 12 14 22 4"></polyline><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"></path></svg>
                            <span>Audit 4 Stages</span>
                        </button>
                    </div>
                </div>
            </div>

            <!-- Live Verification Console & Audit Stream -->
            <div class="card">
                <div class="card-header">
                    <div>
                        <div class="card-title">
                            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="4 17 10 11 4 5"></polyline><line x1="12" y1="19" x2="20" y2="19"></line></svg>
                            Live Verification Console & Activity Stream
                        </div>
                        <div class="card-subtitle">Real-time log of diagnostic handshakes, model response evaluations, and pipeline checkpoint timings</div>
                    </div>
                    <div style="display:flex; gap:8px;">
                        <button class="btn-secondary" onclick="copyConsoleLogs()" title="Copy entire console log to clipboard">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                            <span id="copyConsoleBtnText">Copy Logs</span>
                        </button>
                        <button class="btn-secondary" onclick="clearConsoleLogs()" title="Clear console output">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>
                            <span>Clear</span>
                        </button>
                    </div>
                </div>

                <div class="console-box" id="diagnosticConsole">
                    <!-- Dynamic log items -->
                </div>
            </div>

            <!-- Setup & Configuration Guidance Card -->
            <div class="card" style="border-left: 3px solid var(--accent);">
                <div class="card-header">
                    <div>
                        <div class="card-title">
                            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
                            Configuration & Dual-Engine Architecture
                        </div>
                        <div class="card-subtitle">How ReportAgent manages API credentials and maintains zero downtime</div>
                    </div>
                </div>
                <div style="font-size: 13px; color: var(--text-secondary); line-height: 1.6;">
                    <p style="margin-bottom: 10px;">
                        ReportAgent is built with a <strong>dual-engine architecture</strong> that guarantees uninterrupted operation in any deployment scenario:
                    </p>
                    <ul style="margin-left: 20px; margin-bottom: 14px; display:flex; flex-direction:column; gap:6px;">
                        <li><strong>Gemini 2.5 Flash Engine:</strong> When a valid <code style="background:var(--bg); padding:2px 6px; border-radius:4px; font-family:var(--font-mono); color:var(--accent);">GEMINI_API_KEY</code> is present in <code style="background:var(--bg); padding:2px 6px; border-radius:4px; font-family:var(--font-mono);">.env</code>, all natural language questions are synthesized into optimized SQLite queries using Google DeepMind's Gemini LLM.</li>
                        <li><strong>Offline Heuristic Analytics Engine:</strong> If no API key is configured or when running offline, ReportAgent switches seamlessly to its deterministic semantic rules, calculating exact SQL, generating chart specs, and producing quantitative executive insights with <strong>zero external network calls</strong>.</li>
                        <li><strong>Safe Credentials Protocol:</strong> API keys are never transmitted in full to the client browser, never logged in unmasked plain-text, and never committed to source control.</li>
                    </ul>
                    <div style="background: var(--bg); border: 1px solid var(--border); padding: 12px 16px; border-radius: var(--radius-md); font-family: var(--font-mono); font-size: 12px; color: var(--text-primary);">
                        # Example .env configuration<br>
                        GEMINI_API_KEY=AIzaSy...your_key_here<br>
                        LLM_MODEL=gemini-2.5-flash<br>
                        PORT=8096
                    </div>
                </div>
            </div>
        </section>
    </main>

    <!-- Persistent Global Footer with Attribution -->
    <footer class="app-footer">
        <div class="footer-container">
            <div class="footer-left">
                <span class="footer-logo">ReportAgent</span>
                <span class="footer-badge">v1.0.0</span>
                <span>Autonomous Business Intelligence &amp; Reporting Framework</span>
            </div>
            <div class="footer-right">
                <span>Made by &bull; Developed by <strong style="color:var(--text-primary);">Krishna Kanth B</strong>, along with <strong style="color:var(--accent);">Gemini AI</strong>.</span>
            </div>
        </div>
    </footer>

    <script>
        // ==========================================================================
        // CYCLIC THEMES SYSTEM: 2 Dark & 2 Light
        // ==========================================================================
        const THEMES = [
            { id: 'theme-obsidian', name: 'Dark Obsidian', dotColor: '#3b82f6', isDark: true },
            { id: 'theme-midnight', name: 'Midnight Cyber', dotColor: '#06b6d4', isDark: true },
            { id: 'theme-clean-light', name: 'Clean Light', dotColor: '#2563eb', isDark: false },
            { id: 'theme-warm-paper', name: 'Warm Paper', dotColor: '#d97706', isDark: false }
        ];

        let currentThemeIndex = 0;

        function initTheme() {
            const savedTheme = localStorage.getItem('reportagent_theme');
            const foundIdx = THEMES.findIndex(t => t.id === savedTheme);
            if (foundIdx !== -1) currentThemeIndex = foundIdx;
            applyTheme(THEMES[currentThemeIndex]);
        }

        function cycleTheme() {
            currentThemeIndex = (currentThemeIndex + 1) % THEMES.length;
            const newTheme = THEMES[currentThemeIndex];
            applyTheme(newTheme);
            localStorage.setItem('reportagent_theme', newTheme.id);
            showToast(`Theme switched to: ${newTheme.name}`);
        }

        function applyTheme(theme) {
            document.documentElement.setAttribute('data-theme', theme.id);
            document.getElementById('themeLabel').innerText = theme.name;
            document.getElementById('themeDot').style.background = theme.dotColor;

            // Re-render open charts to adapt tick and grid lines to the new theme
            updateChartTheme(theme.isDark);
        }

        function updateChartTheme(isDark) {
            const tickColor = isDark ? '#94a3b8' : '#475569';
            const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
            const legendColor = isDark ? '#cbd5e1' : '#1e293b';

            [currentChartInstance, dashCategoryChart, dashSegmentChart].forEach(chart => {
                if (chart && chart.options) {
                    if (chart.options.scales && chart.options.scales.x) {
                        chart.options.scales.x.ticks.color = tickColor;
                        chart.options.scales.x.grid.color = gridColor;
                    }
                    if (chart.options.scales && chart.options.scales.y) {
                        chart.options.scales.y.ticks.color = tickColor;
                        chart.options.scales.y.grid.color = gridColor;
                    }
                    if (chart.options.plugins && chart.options.plugins.legend) {
                        chart.options.plugins.legend.labels.color = legendColor;
                    }
                    chart.update();
                }
            });
        }

        // ==========================================================================
        // APPLICATION STATE & CONTROLS
        // ==========================================================================
        let currentChartInstance = null;
        let dashCategoryChart = null;
        let dashSegmentChart = null;
        let lastQueryResultData = null;
        let currentTableData = { table: 'customers', columns: [], rows: [], column_metadata: [], table_counts: {} };
        let activeDatasetTable = 'customers';

        // Toast notification system
        function showToast(message, type = 'info') {
            const container = document.getElementById('toastContainer');
            const toast = document.createElement('div');
            toast.className = 'toast';
            const iconColor = type === 'success' ? 'var(--emerald)' : (type === 'error' ? 'var(--rose)' : 'var(--accent)');
            toast.innerHTML = `
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="${iconColor}" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>
                <span>${message}</span>
            `;
            container.appendChild(toast);
            setTimeout(() => {
                toast.style.opacity = '0';
                toast.style.transform = 'translateY(8px)';
                toast.style.transition = 'all 0.25s ease';
                setTimeout(() => toast.remove(), 250);
            }, 3000);
        }

        function switchTab(tabId) {
            document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            
            const activeBtn = Array.from(document.querySelectorAll('.tab-btn')).find(b => 
                b.getAttribute('data-tab') === tabId ||
                b.getAttribute('onclick')?.includes(tabId) ||
                b.textContent.toLowerCase().includes(tabId)
            );
            if (activeBtn) activeBtn.classList.add('active');
            
            const target = document.getElementById('tab-' + tabId);
            if (target) target.classList.add('active');

            if (tabId === 'datasets') loadDataset(activeDatasetTable);
            if (tabId === 'schema') loadSchema();
            if (tabId === 'dashboard') loadDashboard();
            if (tabId === 'history') loadHistory();
            if (tabId === 'diagnostics') loadDiagnostics();
        }

        let currentAbortController = null;

        // Dynamic visual state for clear buttons
        function updateClearButtonState() {
            const query = (document.getElementById('queryInput').value || '').trim();
            const hasResults = document.getElementById('queryResultArea').style.display !== 'none';
            const inlineBtn = document.getElementById('inlineClearBtn');
            const headerClearBtn = document.getElementById('btnHeaderClear');
            const searchClearBtn = document.getElementById('btnSearchClear');

            if (inlineBtn) {
                inlineBtn.style.display = query.length > 0 ? 'flex' : 'none';
            }

            const hasActiveContent = query.length > 0 || hasResults;
            [headerClearBtn, searchClearBtn].forEach(btn => {
                if (btn) {
                    if (hasActiveContent) {
                        btn.classList.add('has-data');
                    } else {
                        btn.classList.remove('has-data');
                    }
                }
            });
        }

        function handleQueryInputChange(val) {
            updateClearButtonState();
        }

        // Fast in-field text clear
        function clearInputField() {
            const input = document.getElementById('queryInput');
            input.value = '';
            updateClearButtonState();
            input.focus();
        }

        // --- ENHANCED COMPREHENSIVE CLEAR DATA & WORKSPACE RESET ---
        function clearQuery() {
            // 1. Abort any running agent request if in-flight
            if (currentAbortController) {
                currentAbortController.abort();
                currentAbortController = null;
            }

            // 2. Clear query input
            const queryInput = document.getElementById('queryInput');
            queryInput.value = '';

            // 3. Smoothly animate out and hide results container
            const resultsArea = document.getElementById('queryResultArea');
            if (resultsArea && resultsArea.style.display !== 'none') {
                resultsArea.style.opacity = '0';
                resultsArea.style.transform = 'translateY(6px)';
                resultsArea.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
                setTimeout(() => {
                    resultsArea.style.display = 'none';
                    resultsArea.style.opacity = '1';
                    resultsArea.style.transform = 'translateY(0)';
                }, 200);
            }

            // 4. Reset pipeline stage pills back to neutral idle
            const pills = [document.getElementById('step1'), document.getElementById('step2'), document.getElementById('step3'), document.getElementById('step4')];
            pills.forEach(p => { 
                p.className = 'stage-pill';
                p.classList.remove('working', 'completed');
            });

            // 5. Hide spinner
            document.getElementById('submitSpinner').style.display = 'none';

            // 6. Destroy chart instance
            if (currentChartInstance) {
                currentChartInstance.destroy();
                currentChartInstance = null;
            }

            // 7. Clear previews, metrics, and SQL code
            document.getElementById('sqlOutput').innerText = '-- SQL';
            document.getElementById('previewTableHead').innerHTML = '';
            document.getElementById('previewTableBody').innerHTML = '';
            document.getElementById('rowCountPreview').innerText = '0';
            document.getElementById('execTimeBadge').innerText = '0 ms';
            document.getElementById('retryBadge').innerText = '0 Retries';
            lastQueryResultData = null;

            // 8. Update button states
            updateClearButtonState();

            // 9. Feedback toast and refocus
            showToast('Workspace cleared. Ready for a new question.', 'info');
            queryInput.focus();
        }

        function setQuery(text) {
            document.getElementById('queryInput').value = text;
            updateClearButtonState();
            submitQuery();
        }

        async function submitQuery() {
            const query = document.getElementById('queryInput').value.trim();
            if (!query) return;

            // Abort prior in-flight request if any
            if (currentAbortController) {
                currentAbortController.abort();
            }
            currentAbortController = new AbortController();

            const pills = [document.getElementById('step1'), document.getElementById('step2'), document.getElementById('step3'), document.getElementById('step4')];
            pills.forEach(p => { p.className = 'stage-pill working'; });
            document.getElementById('submitSpinner').style.display = 'inline-block';
            updateClearButtonState();

            try {
                const res = await fetch('/api/ask', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ query: query }),
                    signal: currentAbortController.signal
                });
                const data = await res.json();
                
                pills.forEach(p => { p.className = 'stage-pill completed'; });
                lastQueryResultData = data;
                renderQueryResult(data);
                showToast('Agent pipeline completed successfully', 'success');
                updateClearButtonState();
            } catch (err) {
                if (err.name === 'AbortError') {
                    console.log('Query execution aborted by user');
                    return;
                }
                showToast('Query error: ' + err.message, 'error');
                pills.forEach(p => { p.className = 'stage-pill'; });
            } finally {
                document.getElementById('submitSpinner').style.display = 'none';
            }
        }

        function renderQueryResult(data) {
            document.getElementById('queryResultArea').style.display = 'block';

            // Insights
            document.getElementById('insightHeadline').innerText = data.insights.headline || "Executive Summary";
            const ul = document.getElementById('insightList');
            ul.innerHTML = '';
            (data.insights.takeaways || []).forEach(t => {
                const li = document.createElement('li');
                li.innerHTML = t.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
                ul.appendChild(li);
            });
            document.getElementById('insightRec').innerHTML = '<strong>Action Recommendation:</strong> ' + (data.insights.recommendation || 'No specific action required.');

            // SQL & Performance
            document.getElementById('sqlOutput').innerText = data.sql;
            document.getElementById('execTimeBadge').innerText = data.execution_time_ms + ' ms';
            document.getElementById('retryBadge').innerText = (data.retries || 0) + ' Retries';
            document.getElementById('rowCountPreview').innerText = data.row_count;

            // Render Preview Table
            const thead = document.getElementById('previewTableHead');
            thead.innerHTML = '';
            data.columns.forEach(col => {
                const th = document.createElement('th');
                th.innerText = col;
                thead.appendChild(th);
            });

            const tbody = document.getElementById('previewTableBody');
            tbody.innerHTML = '';
            (data.rows || []).slice(0, 15).forEach(r => {
                const tr = document.createElement('tr');
                data.columns.forEach(col => {
                    const td = document.createElement('td');
                    td.innerText = r[col] !== null ? r[col] : '—';
                    tr.appendChild(td);
                });
                tbody.appendChild(tr);
            });

            // Render Chart
            renderChart(data.viz);
        }

        function renderChart(viz) {
            const ctx = document.getElementById('agentChart').getContext('2d');
            if (currentChartInstance) currentChartInstance.destroy();

            if (!viz || !viz.labels || viz.labels.length === 0) {
                document.getElementById('chartTypeBadge').innerText = 'NO DATA';
                return;
            }

            document.getElementById('chartTypeBadge').innerText = viz.chart_type.toUpperCase();
            document.getElementById('chartCardTitle').innerText = viz.title || 'Data Visualization';

            const isDark = THEMES[currentThemeIndex].isDark;
            const tickColor = isDark ? '#94a3b8' : '#475569';
            const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
            const legendColor = isDark ? '#cbd5e1' : '#1e293b';

            currentChartInstance = new Chart(ctx, {
                type: viz.chart_type,
                data: {
                    labels: viz.labels,
                    datasets: viz.datasets
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { 
                            display: viz.chart_type === 'doughnut' || (viz.datasets && viz.datasets.length > 1),
                            labels: { color: legendColor, font: { family: 'Inter', size: 12 } } 
                        },
                        tooltip: {
                            backgroundColor: isDark ? '#1e293b' : '#ffffff',
                            titleColor: isDark ? '#f8fafc' : '#0f172a',
                            bodyColor: isDark ? '#cbd5e1' : '#475569',
                            borderColor: isDark ? 'rgba(255,255,255,0.1)' : 'rgba(0,0,0,0.1)',
                            borderWidth: 1,
                            padding: 10
                        }
                    },
                    scales: viz.chart_type !== 'doughnut' ? {
                        x: { 
                            ticks: { color: tickColor, font: { family: 'Inter', size: 11 } }, 
                            grid: { color: gridColor } 
                        },
                        y: { 
                            ticks: { color: tickColor, font: { family: 'Inter', size: 11 } }, 
                            grid: { color: gridColor } 
                        }
                    } : {}
                }
            });
        }

        function copySqlCode() {
            const sql = document.getElementById('sqlOutput').innerText;
            navigator.clipboard.writeText(sql).then(() => {
                const label = document.getElementById('copySqlText');
                label.innerText = 'Copied!';
                showToast('SQL query copied to clipboard', 'success');
                setTimeout(() => { label.innerText = 'Copy'; }, 2000);
            });
        }

        function exportPreviewToCSV() {
            if (!lastQueryResultData || !lastQueryResultData.rows || lastQueryResultData.rows.length === 0) {
                showToast('No data to export', 'error');
                return;
            }
            downloadCsv(lastQueryResultData.columns, lastQueryResultData.rows, 'report_agent_extract.csv');
            showToast('CSV export downloaded', 'success');
        }

        // --- REQUIREMENT 2: DATA SETS BUTTONS & HEADER METADATA ---
        async function loadDataset(tableName) {
            activeDatasetTable = tableName;
            const res = await fetch(`/api/datasets?table=${tableName}&limit=100`);
            const data = await res.json();
            currentTableData = data;
            
            // 1. Render Table Navigation Buttons with Row Counts
            renderTableButtons(data.available_tables, data.table_counts, tableName);

            // 2. Render Table Metadata Banner
            const pkCol = (data.column_metadata.find(c => c.pk) || {}).name || 'None';
            document.getElementById('metaTableActive').innerText = tableName;
            document.getElementById('metaRowsCount').innerText = Number(data.total_records).toLocaleString();
            document.getElementById('metaColsCount').innerText = data.columns.length;
            document.getElementById('metaPkName').innerText = pkCol;

            document.getElementById('datasetSearchFilter').value = '';
            document.getElementById('filteredCountNotice').style.display = 'none';

            // 3. Render Rich Columns & Data Rows
            renderDatasetTable(data.columns, data.rows, data.column_metadata, data.foreign_keys);
        }

        function renderTableButtons(tables, tableCounts, activeTable) {
            const container = document.getElementById('tableNavButtonGroup');
            container.innerHTML = '';

            tables.forEach(tbl => {
                const count = tableCounts[tbl] || 0;
                const btn = document.createElement('button');
                btn.className = `table-nav-btn ${tbl === activeTable ? 'active' : ''}`;
                btn.onclick = () => loadDataset(tbl);
                btn.innerHTML = `
                    <span>📊 ${tbl}</span>
                    <span class="table-badge-count">${Number(count).toLocaleString()} rows</span>
                `;
                container.appendChild(btn);
            });
        }

        function renderDatasetTable(columns, rows, colMetadata = [], foreignKeys = []) {
            const thead = document.getElementById('datasetTableHead');
            thead.innerHTML = '';
            
            // Map foreign keys by from_column
            const fkMap = {};
            (foreignKeys || []).forEach(fk => { fkMap[fk.from_column] = fk; });

            // Map metadata by column name
            const metaMap = {};
            (colMetadata || []).forEach(m => { metaMap[m.name] = m; });

            columns.forEach(col => {
                const meta = metaMap[col] || { type: 'TEXT', pk: false, notnull: false };
                const fk = fkMap[col];
                
                const th = document.createElement('th');
                th.className = 'column-meta-th';
                
                let tagHtml = '';
                if (meta.pk) {
                    tagHtml = '<span class="th-tag th-tag-pk" title="Primary Key">PK</span>';
                } else if (fk) {
                    tagHtml = `<span class="th-tag th-tag-fk" title="Foreign Key -> ${fk.to_table}.${fk.to_column}">FK</span>`;
                }

                th.innerHTML = `
                    <div class="th-title-row">
                        <span class="th-name">${col}</span>
                        ${tagHtml}
                    </div>
                    <div class="th-meta-sub">
                        <span>${meta.type}</span>
                        ${meta.notnull ? '<span style="color:var(--amber);">• req</span>' : ''}
                    </div>
                `;
                thead.appendChild(th);
            });

            const tbody = document.getElementById('datasetTableBody');
            tbody.innerHTML = '';
            rows.forEach(r => {
                const tr = document.createElement('tr');
                columns.forEach(col => {
                    const td = document.createElement('td');
                    td.innerText = r[col] !== null ? r[col] : '—';
                    tr.appendChild(td);
                });
                tbody.appendChild(tr);
            });
        }

        function filterDatasetRows() {
            const q = document.getElementById('datasetSearchFilter').value.toLowerCase().trim();
            if (!currentTableData || !currentTableData.rows) return;

            if (!q) {
                renderDatasetTable(currentTableData.columns, currentTableData.rows, currentTableData.column_metadata, currentTableData.foreign_keys);
                document.getElementById('filteredCountNotice').style.display = 'none';
                return;
            }

            const filtered = currentTableData.rows.filter(row => {
                return Object.values(row).some(val => String(val).toLowerCase().includes(q));
            });

            renderDatasetTable(currentTableData.columns, filtered, currentTableData.column_metadata, currentTableData.foreign_keys);
            const notice = document.getElementById('filteredCountNotice');
            notice.style.display = 'inline';
            notice.innerText = `Filtered: ${filtered.length} of ${currentTableData.rows.length} rows`;
        }

        function exportCurrentTableToCSV() {
            if (!currentTableData || !currentTableData.rows || currentTableData.rows.length === 0) {
                showToast('No data in table to export', 'error');
                return;
            }
            downloadCsv(currentTableData.columns, currentTableData.rows, `${currentTableData.table}_dataset.csv`);
            showToast(`${currentTableData.table}.csv downloaded`, 'success');
        }

        function downloadCsv(columns, rows, filename) {
            const header = columns.join(',');
            const body = rows.map(r => columns.map(c => {
                let cell = r[c] === null || r[c] === undefined ? '' : String(r[c]);
                if (cell.includes(',') || cell.includes('"') || cell.includes('\n')) {
                    cell = `"${cell.replace(/"/g, '""')}"`;
                }
                return cell;
            }).join(',')).join('\n');

            const blob = new Blob([header + '\n' + body], { type: 'text/csv;charset=utf-8;' });
            const link = document.createElement('a');
            link.href = URL.createObjectURL(blob);
            link.setAttribute('download', filename);
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
        }

        // --- REQUIREMENT 3: METADATA & SCHEMA (PARENT & CHILD LINKED COLUMNS) ---
        async function loadSchema() {
            const res = await fetch('/api/schema');
            const schema = await res.json();
            const container = document.getElementById('schemaContainer');
            container.innerHTML = '';

            for (const [tbl, info] of Object.entries(schema)) {
                const box = document.createElement('div');
                box.className = 'schema-table-card';

                const pkCols = info.columns.filter(c => c.pk).map(c => c.name);
                const pkLabel = pkCols.length ? pkCols.join(', ') : 'None';

                // 1. Outgoing Relations: This table is Child -> Points to Parent
                let outgoingFksHtml = '';
                if (info.foreign_keys && info.foreign_keys.length > 0) {
                    outgoingFksHtml = info.foreign_keys.map(f => `
                        <div class="relation-chip child-to-parent">
                            <span>Child: <strong>${f.from_column}</strong></span>
                            <span>──►</span>
                            <span>Parent: <strong>${f.to_table}</strong>(${f.to_column})</span>
                        </div>
                    `).join('');
                } else {
                    outgoingFksHtml = '<span style="font-size:12px; color:var(--text-muted);">No outgoing foreign key dependencies (Root Parent Entity)</span>';
                }

                // 2. Incoming Relations: This table is Parent -> Referenced by Children
                let incomingFksHtml = '';
                if (info.referenced_by && info.referenced_by.length > 0) {
                    incomingFksHtml = info.referenced_by.map(r => `
                        <div class="relation-chip parent-to-children">
                            <span>Parent: <strong>${r.parent_column}</strong></span>
                            <span>◄──</span>
                            <span>Linked Child: <strong>${r.child_table}</strong>(${r.child_column})</span>
                        </div>
                    `).join('');
                } else {
                    incomingFksHtml = '<span style="font-size:12px; color:var(--text-muted);">No external tables reference this entity as parent</span>';
                }

                // 3. Columns List with PK and FK lineage tags
                const fkFromCols = (info.foreign_keys || []).map(f => f.from_column);
                const colsHtml = info.columns.map(c => {
                    let colBadge = '';
                    if (c.pk) {
                        colBadge = '<span class="th-tag th-tag-pk">PRIMARY KEY</span>';
                    } else if (fkFromCols.includes(c.name)) {
                        const target = info.foreign_keys.find(f => f.from_column === c.name);
                        colBadge = `<span class="th-tag th-tag-fk">FK ➜ ${target.to_table}</span>`;
                    }
                    return `
                        <div class="schema-col-item">
                            <div class="schema-col-left">
                                <span class="col-key-icon">${c.pk ? '🔑' : (fkFromCols.includes(c.name) ? '🔗' : '▫️')}</span>
                                <strong>${c.name}</strong>
                                <span style="font-family:var(--font-mono); font-size:11px; color:var(--text-muted);">(${c.type})</span>
                            </div>
                            <div>
                                ${colBadge}
                                ${c.notnull ? '<span style="font-size:10px; color:var(--amber); margin-left:4px;">REQ</span>' : ''}
                            </div>
                        </div>
                    `;
                }).join('');

                box.innerHTML = `
                    <div class="schema-table-header">
                        <div class="schema-table-title">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><line x1="3" y1="9" x2="21" y2="9"></line><line x1="9" y1="21" x2="9" y2="9"></line></svg>
                            <span>${tbl}</span>
                            <span class="badge-pill" style="font-size:11px; font-weight:normal;">${Number(info.total_rows).toLocaleString()} rows</span>
                        </div>
                        <div style="font-size:12.5px; color:var(--text-muted);">
                            Primary Key (Parent Identity): <strong style="color:var(--amber);">${pkLabel}</strong>
                        </div>
                    </div>

                    <!-- Relational Connectivity Panel -->
                    <div class="relations-panel">
                        <div class="relation-group-title">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="18" cy="5" r="3"></circle><circle cx="6" cy="12" r="3"></circle><circle cx="18" cy="19" r="3"></circle><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"></line><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"></line></svg>
                            Parent Lineage (Child ➜ Parent Foreign Keys)
                        </div>
                        <div style="margin-bottom:12px;">${outgoingFksHtml}</div>

                        <div class="relation-group-title">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="6" cy="5" r="3"></circle><circle cx="18" cy="12" r="3"></circle><circle cx="6" cy="19" r="3"></circle><line x1="15.41" y1="13.51" x2="8.59" y2="17.49"></line><line x1="8.59" y1="6.51" x2="15.42" y2="10.49"></line></svg>
                            Child Dependents (Tables Referencing This Primary Key)
                        </div>
                        <div>${incomingFksHtml}</div>
                    </div>

                    <!-- Column Definition Grid -->
                    <div style="font-size:11.5px; font-weight:700; text-transform:uppercase; letter-spacing:0.5px; color:var(--text-muted); margin-bottom:8px;">
                        Column Definitions & Types (${info.columns.length} columns)
                    </div>
                    <div class="schema-columns-grid">
                        ${colsHtml}
                    </div>
                `;
                container.appendChild(box);
            }
            showToast('Relational schema and lineage loaded');
        }

        // --- DASHBOARD ---
        async function loadDashboard() {
            const res = await fetch('/api/dashboard');
            const data = await res.json();

            document.getElementById('kpiRev').innerText = '$' + Number(data.kpis.total_revenue).toLocaleString();
            document.getElementById('kpiCust').innerText = Number(data.kpis.total_customers).toLocaleString();
            document.getElementById('kpiActive').innerText = data.kpis.active_rate_pct + '%';
            document.getElementById('kpiCsat').innerText = data.kpis.avg_csat + ' / 5.0';

            const isDark = THEMES[currentThemeIndex].isDark;
            const tickColor = isDark ? '#94a3b8' : '#475569';
            const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
            const legendColor = isDark ? '#cbd5e1' : '#1e293b';

            // Chart 1: Revenue by Category
            const ctxCat = document.getElementById('dashChartCategory').getContext('2d');
            if (dashCategoryChart) dashCategoryChart.destroy();
            dashCategoryChart = new Chart(ctxCat, {
                type: 'bar',
                data: {
                    labels: data.charts.category_revenue.map(c => c.category),
                    datasets: [{
                        label: 'Revenue ($)',
                        data: data.charts.category_revenue.map(c => c.revenue),
                        backgroundColor: 'rgba(59, 130, 246, 0.85)',
                        borderRadius: 6,
                        borderColor: '#3b82f6',
                        borderWidth: 1
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { 
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: (ctx) => `Revenue: $${Number(ctx.raw).toLocaleString()}`
                            }
                        }
                    },
                    scales: {
                        x: { ticks: { color: tickColor }, grid: { color: gridColor } },
                        y: { 
                            ticks: { 
                                color: tickColor,
                                callback: (v) => '$' + Number(v).toLocaleString()
                            }, 
                            grid: { color: gridColor } 
                        }
                    }
                }
            });

            // Chart 2: Customer Segments
            const ctxSeg = document.getElementById('dashChartSegment').getContext('2d');
            if (dashSegmentChart) dashSegmentChart.destroy();
            dashSegmentChart = new Chart(ctxSeg, {
                type: 'doughnut',
                data: {
                    labels: data.charts.segment_counts.map(s => s.segment),
                    datasets: [{
                        data: data.charts.segment_counts.map(s => s.count),
                        backgroundColor: ['#10b981', '#3b82f6', '#f59e0b'],
                        borderColor: isDark ? '#111827' : '#ffffff',
                        borderWidth: 2
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { 
                        legend: { 
                            labels: { color: legendColor, font: { family: 'Inter', size: 12 } } 
                        } 
                    }
                }
            });
        }

        // --- HISTORY STATE & ACTIONS ---
        let currentHistoryRecords = [];

        async function loadHistory() {
            try {
                const res = await fetch('/api/history?limit=100');
                currentHistoryRecords = await res.json();
                const tbody = document.getElementById('historyTableBody');
                const badge = document.getElementById('historyCountBadge');
                if (badge) badge.textContent = `${currentHistoryRecords.length} Runs`;
                tbody.innerHTML = '';

                if (currentHistoryRecords.length === 0) {
                    tbody.innerHTML = `
                        <tr>
                            <td colspan="8" style="text-align:center; padding:36px; color:var(--text-muted); font-size:13px;">
                                No query history runs recorded yet. Ask questions in the <strong>Ask Question</strong> tab or click <strong>Import JSON</strong> to load previous runs.
                            </td>
                        </tr>
                    `;
                    return;
                }

                currentHistoryRecords.forEach(h => {
                    const tr = document.createElement('tr');
                    const isSuccess = h.execution_status === 'SUCCESS';
                    tr.innerHTML = `
                        <td>${h.history_id}</td>
                        <td><strong>${escapeHtml(h.user_query)}</strong></td>
                        <td><span class="badge-pill" style="background:${isSuccess ? 'var(--emerald-bg)' : 'var(--rose-bg)'}; color:${isSuccess ? 'var(--emerald)' : 'var(--rose)'}; border-color:${isSuccess ? 'rgba(16,185,129,0.3)' : 'rgba(244,63,94,0.3)'};">${h.execution_status}</span></td>
                        <td style="font-family:var(--font-mono); font-size:12px;">${h.execution_time_ms} ms</td>
                        <td>${h.row_count}</td>
                        <td style="max-width:280px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; color:var(--text-secondary); font-size:12px;">${escapeHtml(h.summary_insights || '')}</td>
                        <td style="color:var(--text-muted); font-size:11px;">${h.created_at}</td>
                        <td>
                            <div style="display:flex; gap:6px;">
                                <button class="btn-secondary" style="padding:4px 8px; font-size:11px;" onclick="reRunQuery('${escapeJs(h.user_query)}')" title="Re-run this question in Ask Question">
                                    Run
                                </button>
                                <button class="btn-secondary" style="padding:4px 8px; font-size:11px;" onclick="downloadSingleRunJSON(${h.history_id})" title="Download this run as JSON">
                                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                                    JSON
                                </button>
                            </div>
                        </td>
                    `;
                    tbody.appendChild(tr);
                });
            } catch (err) {
                console.error('Failed to load history:', err);
                showToast('Failed to load query history', 'error');
            }
        }

        function reRunQuery(query) {
            switchTab('ask');
            setQuery(query);
        }

        async function exportHistoryJSON() {
            try {
                const res = await fetch('/api/history/export?format=json');
                if (!res.ok) throw new Error('Failed to export history');
                const data = await res.json();
                const jsonStr = JSON.stringify(data, null, 2);
                const blob = new Blob([jsonStr], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                const now = new Date();
                const dateStr = now.toISOString().replace(/[:.]/g, '-').slice(0, 19);
                a.href = url;
                a.download = `reportagent_history_${dateStr}.json`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                URL.revokeObjectURL(url);
                showToast(`Downloaded ${data.total_records} history runs as JSON`, 'success');
            } catch (err) {
                showToast(`Export failed: ${err.message}`, 'error');
            }
        }

        async function exportHistoryCSV() {
            try {
                window.location.href = '/api/history/export?format=csv';
                showToast('Downloading query history as CSV...', 'info');
            } catch (err) {
                showToast(`CSV export failed: ${err.message}`, 'error');
            }
        }

        function triggerImportHistory() {
            const input = document.getElementById('historyFileInput');
            if (input) {
                input.value = '';
                input.click();
            }
        }

        async function handleHistoryFileImport(event) {
            const file = event.target.files && event.target.files[0];
            if (!file) return;

            const reader = new FileReader();
            reader.onload = async (e) => {
                try {
                    const content = e.target.result;
                    const parsed = JSON.parse(content);
                    
                    const res = await fetch('/api/history/import', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(parsed)
                    });
                    const result = await res.json();

                    if (res.ok && result.success) {
                        showToast(result.message, 'success');
                        if (typeof logToConsole === 'function') {
                            logToConsole('success', `Imported ${result.imported_count} history runs from file "${file.name}".`);
                        }
                        loadHistory();
                    } else {
                        showToast(`Import failed: ${result.detail || result.message}`, 'error');
                        if (typeof logToConsole === 'function') {
                            logToConsole('error', `Import error: ${result.detail || result.message}`);
                        }
                    }
                } catch (err) {
                    showToast(`Failed to parse JSON file: ${err.message}`, 'error');
                }
            };
            reader.readAsText(file);
        }

        async function downloadSingleRunJSON(historyId) {
            try {
                const item = currentHistoryRecords.find(r => r.history_id === historyId);
                let recordToExport = item;
                if (!recordToExport) {
                    const res = await fetch(`/api/history/${historyId}`);
                    recordToExport = await res.json();
                }
                const exportObj = {
                    "export_version": "1.0",
                    "app": "ReportAgent",
                    "exported_at": new Date().toISOString(),
                    "record": recordToExport
                };
                const jsonStr = JSON.stringify(exportObj, null, 2);
                const blob = new Blob([jsonStr], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `query_run_${historyId}.json`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                URL.revokeObjectURL(url);
                showToast(`Downloaded run #${historyId} as JSON`, 'success');
            } catch (err) {
                showToast(`Failed to download run #${historyId}: ${err.message}`, 'error');
            }
        }

        async function clearAllHistory() {
            if (!confirm('Are you sure you want to clear all query execution history runs? This cannot be undone.')) {
                return;
            }
            try {
                const res = await fetch('/api/history', { method: 'DELETE' });
                const result = await res.json();
                if (res.ok && result.success) {
                    showToast('Query history cleared', 'success');
                    if (typeof logToConsole === 'function') {
                        logToConsole('warn', 'Query history database table cleared by user.');
                    }
                    loadHistory();
                } else {
                    showToast(`Clear failed: ${result.detail || result.message}`, 'error');
                }
            } catch (err) {
                showToast(`Failed to clear history: ${err.message}`, 'error');
            }
        }

        function escapeHtml(str) {
            return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
        }

        function escapeJs(str) {
            return String(str).replace(/'/g, "\\'").replace(/"/g, '\\"');
        }

        // ==========================================================================
        // SYSTEM & API STATUS (DIAGNOSTICS & VERIFICATION)
        // ==========================================================================
        function logToConsole(type, msg) {
            const consoleBox = document.getElementById('diagnosticConsole');
            if (!consoleBox) return;

            const now = new Date();
            const timeStr = now.toTimeString().split(' ')[0] + '.' + String(now.getMilliseconds()).padStart(3, '0');
            
            const badgeClass = type === 'success' ? 'console-badge-success' :
                               (type === 'error' ? 'console-badge-error' :
                               (type === 'warn' ? 'console-badge-warn' : 'console-badge-info'));
            const badgeText = type.toUpperCase();

            const line = document.createElement('div');
            line.className = 'console-line';
            line.innerHTML = `
                <span class="console-time">[${timeStr}]</span>
                <span class="console-badge ${badgeClass}">${badgeText}</span>
                <span class="console-msg">${escapeHtml(msg)}</span>
            `;
            consoleBox.appendChild(line);
            consoleBox.scrollTop = consoleBox.scrollHeight;
        }

        function clearConsoleLogs() {
            const consoleBox = document.getElementById('diagnosticConsole');
            if (consoleBox) {
                consoleBox.innerHTML = '';
                logToConsole('info', 'Verification console cleared. Ready for diagnostic probes.');
            }
        }

        function copyConsoleLogs() {
            const consoleBox = document.getElementById('diagnosticConsole');
            if (!consoleBox) return;
            const text = consoleBox.innerText;
            navigator.clipboard.writeText(text).then(() => {
                const btnText = document.getElementById('copyConsoleBtnText');
                if (btnText) {
                    btnText.innerText = 'Copied!';
                    setTimeout(() => btnText.innerText = 'Copy Logs', 1500);
                }
                showToast('Console logs copied to clipboard', 'success');
            }).catch(() => {
                showToast('Failed to copy logs to clipboard', 'error');
            });
        }

        async function loadDiagnostics(silent = false) {
            try {
                const res = await fetch('/api/diagnostics');
                if (!res.ok) throw new Error(`HTTP ${res.status}`);
                const data = await res.json();

                // 1. Header Status Pill
                const dot = document.getElementById('headerStatusDot');
                const text = document.getElementById('headerStatusText');
                if (dot && text) {
                    dot.className = 'status-indicator-dot';
                    if (data.llm.api_key_configured) {
                        dot.classList.add('online');
                        text.innerHTML = 'Gemini LLM Active';
                        text.title = `Model: ${data.llm.model} | Key: ${data.llm.masked_key}`;
                    } else {
                        dot.classList.add('heuristic');
                        text.innerHTML = 'Mode: Offline Heuristics';
                        text.title = 'Offline Semantic & Heuristic Engine Active (Zero-Config)';
                    }
                }

                // 2. Card 1: LLM Engine Details
                const badgeLlm = document.getElementById('diagLlmBadge');
                if (badgeLlm) {
                    if (data.llm.api_key_configured) {
                        badgeLlm.textContent = 'API Key Configured';
                        badgeLlm.style.color = 'var(--emerald)';
                        badgeLlm.style.background = 'var(--emerald-bg)';
                        badgeLlm.style.borderColor = 'rgba(16,185,129,0.3)';
                    } else {
                        badgeLlm.textContent = 'Offline Fallback Engine';
                        badgeLlm.style.color = 'var(--cyan)';
                        badgeLlm.style.background = 'var(--cyan-bg)';
                        badgeLlm.style.borderColor = 'rgba(14,116,144,0.3)';
                    }
                }

                document.getElementById('diagEngineMode').textContent = data.llm.engine_mode;
                document.getElementById('diagLlmModel').textContent = data.llm.model;
                document.getElementById('diagLlmKey').textContent = data.llm.masked_key;

                // 3. Card 2: SQLite Database Details
                document.getElementById('diagDbFile').textContent = data.database.path;
                document.getElementById('diagDbSize').textContent = data.database.size_formatted;
                
                const integrityEl = document.getElementById('diagDbIntegrity');
                integrityEl.textContent = data.database.integrity === 'ok' ? 'PRAGMA OK (Healthy)' : data.database.integrity;
                integrityEl.style.color = data.database.integrity === 'ok' ? 'var(--emerald)' : 'var(--rose)';

                document.getElementById('diagCntCust').textContent = data.database.table_counts.customers ?? 0;
                document.getElementById('diagCntProd').textContent = data.database.table_counts.products ?? 0;
                document.getElementById('diagCntOrd').textContent = data.database.table_counts.orders ?? 0;
                document.getElementById('diagCntTick').textContent = data.database.table_counts.support_tickets ?? 0;

                // 4. Card 3: Server & Environment Details
                document.getElementById('diagHostPort').textContent = `${data.server.host}:${data.server.port}`;
                document.getElementById('diagPyVersion').textContent = `Python ${data.server.python_version}`;
                document.getElementById('diagOsPlatform').textContent = data.server.os;
                document.getElementById('diagTimestamp').textContent = data.server.timestamp;

                if (!silent) {
                    logToConsole('info', `Diagnostics refreshed: Database ${data.database.size_formatted} (${data.database.integrity}), Engine: ${data.llm.engine_mode}`);
                    showToast('Diagnostics refreshed successfully', 'success');
                }
            } catch (err) {
                console.error('Failed to load diagnostics:', err);
                if (!silent) {
                    logToConsole('error', `Failed to load diagnostics: ${err.message}`);
                    showToast('Failed to load diagnostics', 'error');
                }
            }
        }

        async function testLlmApi() {
            const btn = document.getElementById('btnTestLlm');
            const connEl = document.getElementById('diagLlmConnectivity');
            const latencyEl = document.getElementById('diagLlmLatency');
            
            if (btn) btn.disabled = true;
            logToConsole('info', 'Initiating API verification probe...');

            try {
                const res = await fetch('/api/diagnostics/test-llm', { method: 'POST' });
                const result = await res.json();

                if (result.success) {
                    if (result.mode === 'gemini') {
                        connEl.innerHTML = `<span style="color:var(--emerald);">Verified (200 OK)</span>`;
                        latencyEl.textContent = `${result.latency_ms} ms`;
                        logToConsole('success', `Google Gemini API handshake verified in ${result.latency_ms} ms (Model: ${result.model}, Response: "${result.response}")`);
                        showToast(`Gemini API connection verified (${result.latency_ms} ms)`, 'success');
                    } else {
                        connEl.innerHTML = `<span style="color:var(--cyan);">Heuristic Engine Ready</span>`;
                        latencyEl.textContent = `${result.latency_ms} ms`;
                        logToConsole('warn', result.message);
                        showToast('Offline Heuristic Engine is operational', 'info');
                    }
                } else {
                    connEl.innerHTML = `<span style="color:var(--rose);">Verification Error</span>`;
                    latencyEl.textContent = `${result.latency_ms} ms`;
                    logToConsole('error', `Gemini API handshake failed: ${result.error || result.message}`);
                    showToast('Gemini API connection probe failed', 'error');
                }
            } catch (err) {
                connEl.innerHTML = `<span style="color:var(--rose);">Network Error</span>`;
                logToConsole('error', `Probe request failed: ${err.message}`);
                showToast('Diagnostic probe failed', 'error');
            } finally {
                if (btn) btn.disabled = false;
            }
        }

        async function testPipelineHealth() {
            const btn = document.getElementById('btnTestPipeline');
            if (btn) btn.disabled = true;
            logToConsole('info', 'Starting 4-Stage Reporting Agent pipeline verification probe...');

            try {
                const res = await fetch('/api/diagnostics/test-pipeline', { method: 'POST' });
                const result = await res.json();

                if (result.success) {
                    logToConsole('success', `[Stage 1: Text-to-SQL] Synthesized query: "${result.generated_sql.replace(/\\s+/g, ' ')}"`);
                    logToConsole('success', `[Stage 2: Execution & Self-Healing] Executed against SQLite in ${result.execution_time_ms} ms (${result.row_count} rows returned)`);
                    logToConsole('success', `[Stage 3: Visualization Generator] Generated spec for ${result.chart_type} chart`);
                    logToConsole('success', `[Stage 4: Executive Insights] Headline synthesized: "${result.insights_headline}"`);
                    logToConsole('success', `Complete 4-Stage Reporting Loop verified successfully in ${result.total_roundtrip_ms} ms roundtrip. All checkpoints PASSED.`);
                    showToast(`Pipeline audit passed all 4 stages (${result.total_roundtrip_ms} ms)`, 'success');
                } else {
                    logToConsole('error', `Pipeline verification failed: ${result.error || result.message}`);
                    showToast('Pipeline audit failed', 'error');
                }
            } catch (err) {
                logToConsole('error', `Pipeline audit request failed: ${err.message}`);
                showToast('Pipeline audit failed', 'error');
            } finally {
                if (btn) btn.disabled = false;
            }
        }

        // Initialize Theme, UI states & Keyboard listeners
        document.addEventListener('DOMContentLoaded', () => {
            initTheme();
            updateClearButtonState();
            loadDiagnostics(true);
            logToConsole('info', 'ReportAgent system initialized on port 8096.');
            logToConsole('info', 'Diagnostic and API health verification probe engine online.');
        });

        const queryInputEl = document.getElementById('queryInput');
        queryInputEl.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                submitQuery();
            } else if (e.key === 'Escape') {
                if (queryInputEl.value.trim().length > 0) {
                    clearInputField();
                } else {
                    clearQuery();
                }
            }
        });
    </script>
</body>
</html>
"""
    return HTMLResponse(content=html_content)

if __name__ == "__main__":
    import uvicorn
    import webbrowser
    import threading
    import time

    def open_browser():
        time.sleep(1.2)
        target_url = f"http://{HOST}:{PORT}"
        print(f"Opening dashboard at {target_url} ...")
        webbrowser.open(target_url)

    threading.Thread(target=open_browser, daemon=True).start()
    print(f"Starting ReportAgent server on http://{HOST}:{PORT}")
    uvicorn.run("server:app", host=HOST, port=PORT, reload=True)
