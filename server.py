"""
server.py
FastAPI backend and UI server for the Reporting Agent POC.
Provides API endpoints and serves the 5 interactive viewers:
  1. Ask Question (Natural Language -> 4-Agent Pipeline)
  2. Data Sets Viewer
  3. Metadata / Schema Viewer
  4. History Viewer
  5. Executive Dashboard Viewer
"""

import os
import sqlite3
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

# Load environment variables from .env
load_dotenv()

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8096"))
DB_PATH = Path(os.environ.get("DB_PATH", Path(__file__).parent / "data" / "reporting_agent.db"))

import agent_pipeline

app = FastAPI(title="ReportAgent POC", version="1.0.0")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

class QueryRequest(BaseModel):
    query: str

# --- API ENDPOINTS ---

@app.post("/api/ask")
def api_ask(req: QueryRequest):
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    result = agent_pipeline.run_reporting_agent(req.query.strip())
    return JSONResponse(content=result)

@app.get("/api/datasets")
def api_datasets(table: str = "customers", limit: int = 50, offset: int = 0):
    valid_tables = ["customers", "products", "orders", "support_tickets"]
    if table not in valid_tables:
        raise HTTPException(status_code=400, detail=f"Invalid table name. Allowed: {valid_tables}")

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(f"SELECT COUNT(*) FROM {table}")
    total_count = cursor.fetchone()[0]

    cursor.execute(f"SELECT * FROM {table} LIMIT ? OFFSET ?", (limit, offset))
    rows = [dict(row) for row in cursor.fetchall()]
    columns = [desc[0] for desc in cursor.description] if cursor.description else []
    conn.close()

    return {
        "table": table,
        "available_tables": valid_tables,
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
            "total_rows": row_count,
            "sample_rows": sample_rows
        }

    conn.close()
    return schema_data

@app.get("/api/history")
def api_history():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT history_id, user_query, generated_sql, execution_status, 
               execution_time_ms, row_count, summary_insights, created_at 
        FROM query_history 
        ORDER BY history_id DESC 
        LIMIT 50
    """)
    history = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return history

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

# --- WEB UI (Single Page Application) ---

@app.get("/", response_class=HTMLResponse)
def index():
    html_content = r"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ReportAgent — Autonomous BI & Reporting Framework</title>
    <!-- Google Fonts: Inter & JetBrains Mono -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        :root {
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
            --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            --font-mono: 'JetBrains Mono', 'Fira Code', monospace;
            --radius-sm: 6px;
            --radius-md: 10px;
            --radius-lg: 14px;
            --shadow-card: 0 4px 20px -2px rgba(0, 0, 0, 0.45);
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
        }

        /* Keyboard Accessibility */
        :focus-visible {
            outline: 2px solid var(--accent);
            outline-offset: 2px;
        }

        header {
            background: rgba(17, 24, 39, 0.85);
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
            color: #93c5fd;
            border: 1px solid rgba(59, 130, 246, 0.3);
            padding: 3px 9px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 600;
            letter-spacing: 0.3px;
        }

        nav.nav-tabs {
            display: flex;
            gap: 6px;
            background: rgba(9, 13, 22, 0.7);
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
            background: rgba(255, 255, 255, 0.04);
        }

        .tab-btn.active {
            background: var(--surface-card);
            color: var(--text-primary);
            border: 1px solid var(--border);
            box-shadow: 0 1px 4px rgba(0, 0, 0, 0.4);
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
            transition: border-color 0.2s ease;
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

        /* Search Input */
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
            padding: 0 22px;
            border-radius: var(--radius-md);
            font-weight: 600;
            font-size: 13.5px;
            cursor: pointer;
            transition: all 0.2s ease;
            display: flex;
            align-items: center;
            gap: 8px;
            box-shadow: 0 2px 8px var(--accent-glow);
        }

        .btn-primary:hover {
            transform: translateY(-1px);
            box-shadow: 0 4px 14px var(--accent-glow);
        }

        .btn-primary:active { transform: translateY(0); }

        .btn-secondary {
            background: var(--surface-hover);
            color: var(--text-primary);
            border: 1px solid var(--border);
            padding: 6px 12px;
            border-radius: var(--radius-sm);
            font-size: 12px;
            font-weight: 500;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 6px;
            transition: all 0.15s ease;
        }

        .btn-secondary:hover {
            background: rgba(255, 255, 255, 0.08);
            border-color: var(--border-strong);
        }

        /* Prompt Chips */
        .chips-container {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 20px;
        }

        .prompt-chip {
            background: rgba(255, 255, 255, 0.03);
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
            background: rgba(59, 130, 246, 0.12);
            color: #93c5fd;
            border-color: rgba(59, 130, 246, 0.4);
            transform: translateY(-1px);
        }

        /* 4-Stage Pipeline Tracker */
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
            background: rgba(255, 255, 255, 0.05);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 11px;
            font-family: var(--font-mono);
            font-weight: 600;
        }

        .stage-pill.working {
            border-color: var(--accent);
            background: rgba(59, 130, 246, 0.08);
            color: #93c5fd;
            box-shadow: 0 0 12px rgba(59, 130, 246, 0.15);
            animation: pulseGlow 1.5s infinite;
        }

        .stage-pill.working .stage-icon-circle {
            background: var(--accent);
            color: white;
        }

        .stage-pill.completed {
            border-color: rgba(16, 185, 129, 0.4);
            background: var(--emerald-bg);
            color: #6ee7b7;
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
            background: linear-gradient(135deg, rgba(21, 30, 48, 0.95), rgba(30, 58, 95, 0.4));
            border: 1px solid rgba(59, 130, 246, 0.3);
            border-radius: var(--radius-lg);
            padding: 24px;
            margin-bottom: 24px;
            box-shadow: var(--shadow-card);
        }

        .insights-badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            color: #60a5fa;
            font-size: 12px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            margin-bottom: 10px;
        }

        .insights-headline {
            font-size: 17.5px;
            font-weight: 700;
            color: #f8fafc;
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
            color: #cbd5e1;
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
            background: rgba(16, 185, 129, 0.08);
            border-left: 3.5px solid var(--emerald);
            padding: 12px 16px;
            border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
            font-size: 13px;
            color: #a7f3d0;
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
            background: var(--bg);
            border: 1px solid var(--border);
            padding: 14px 16px;
            border-radius: var(--radius-md);
            font-family: var(--font-mono);
            font-size: 12px;
            color: #38bdf8;
            overflow-x: auto;
            max-height: 180px;
            line-height: 1.5;
        }

        .btn-copy-code {
            position: absolute;
            top: 8px;
            right: 8px;
            background: rgba(30, 41, 59, 0.8);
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
            background: var(--surface-hover);
        }

        /* Data Tables */
        .table-responsive {
            overflow-x: auto;
            max-height: 420px;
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
            background: #0d131f;
            padding: 10px 14px;
            border-bottom: 1px solid var(--border);
            color: var(--text-secondary);
            font-weight: 600;
            letter-spacing: 0.3px;
            position: sticky;
            top: 0;
            z-index: 2;
        }

        td {
            padding: 9px 14px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.04);
            color: #cbd5e1;
            white-space: nowrap;
        }

        tr:hover td {
            background: rgba(255, 255, 255, 0.025);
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
            background: #1e293b;
            color: var(--text-primary);
            border: 1px solid var(--border-strong);
            padding: 10px 16px;
            border-radius: var(--radius-md);
            font-size: 13px;
            box-shadow: 0 4px 16px rgba(0,0,0,0.5);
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

        /* Form Controls */
        select.custom-select, input.custom-filter {
            background: var(--bg);
            color: var(--text-primary);
            border: 1px solid var(--border);
            padding: 8px 12px;
            border-radius: var(--radius-sm);
            font-size: 13px;
            outline: none;
            transition: border-color 0.2s;
        }

        select.custom-select:focus, input.custom-filter:focus {
            border-color: var(--accent);
        }

        /* Responsiveness */
        @media (max-width: 1024px) {
            .results-grid { grid-template-columns: 1fr; }
            .kpi-grid { grid-template-columns: repeat(2, 1fr); }
            .pipeline-tracker { grid-template-columns: repeat(2, 1fr); }
        }

        @media (max-width: 640px) {
            header { flex-direction: column; gap: 12px; align-items: flex-start; }
            nav.nav-tabs { width: 100%; overflow-x: auto; }
            .kpi-grid { grid-template-columns: 1fr; }
            .pipeline-tracker { grid-template-columns: 1fr; }
        }

        @media (prefers-reduced-motion: reduce) {
            * { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }
        }
    </style>
</head>
<body>

    <!-- Toast Notifications Hub -->
    <div id="toastContainer"></div>

    <header>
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
            </div>
        </div>
        
        <nav class="nav-tabs" role="tablist">
            <button class="tab-btn active" role="tab" onclick="switchTab('ask')">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
                Ask Question
            </button>
            <button class="tab-btn" role="tab" onclick="switchTab('datasets')">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><ellipse cx="12" cy="5" rx="9" ry="3"></ellipse><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path></svg>
                Data Sets
            </button>
            <button class="tab-btn" role="tab" onclick="switchTab('schema')">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><polygon points="12 2 2 7 12 12 22 7 12 2"></polygon><polyline points="2 17 12 22 22 17"></polyline><polyline points="2 12 12 17 22 12"></polyline></svg>
                Metadata / Schema
            </button>
            <button class="tab-btn" role="tab" onclick="switchTab('dashboard')">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><rect x="3" y="3" width="7" height="9"></rect><rect x="14" y="3" width="7" height="5"></rect><rect x="14" y="12" width="7" height="9"></rect><rect x="3" y="16" width="7" height="5"></rect></svg>
                Dashboard
            </button>
            <button class="tab-btn" role="tab" onclick="switchTab('history')">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                History
            </button>
        </nav>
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
                </div>

                <div class="search-container">
                    <div class="search-input-wrapper">
                        <svg class="search-icon-inside" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
                        <input type="text" id="queryInput" class="input-query" placeholder="e.g. 'Show total revenue by product category' or 'Which segment has highest churn?'">
                    </div>
                    <button class="btn-primary" onclick="submitQuery()">
                        <span id="submitSpinner" style="display:none;">
                            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" class="animate-spin"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
                        </span>
                        <span>Ask Agents</span>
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
                    <div class="insights-badge">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>
                        Executive Decision Insights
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
                                <div class="card-subtitle">Executed against SQLite in <strong id="execTimeBadge" style="color:#60a5fa;">0 ms</strong></div>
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
                        <div class="card-subtitle">Inspect relational tables, filter records, and export snapshots</div>
                    </div>
                    <div style="display:flex; gap:10px;">
                        <input type="text" id="datasetSearchFilter" class="custom-filter" placeholder="Search in table..." onkeyup="filterDatasetRows()">
                        <select id="tableSelector" class="custom-select" onchange="loadDataset(this.value)">
                            <option value="customers">customers</option>
                            <option value="products">products</option>
                            <option value="orders">orders</option>
                            <option value="support_tickets">support_tickets</option>
                        </select>
                        <button class="btn-secondary" onclick="exportCurrentTableToCSV()">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                            Export CSV
                        </button>
                    </div>
                </div>

                <div style="font-size: 13px; color: var(--text-secondary); margin-bottom: 12px; display:flex; justify-content:space-between;">
                    <span>Total Records: <strong id="datasetTotalCount" style="color: var(--text-primary);">-</strong></span>
                    <span id="filteredCountNotice" style="color: var(--accent); font-size:12px; display:none;"></span>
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
                        <div class="card-title">Database Schema & Semantic Catalog</div>
                        <div class="card-subtitle">Introspected directly from SQLite to ground Agent 1 for dialect-accurate SQL synthesis</div>
                    </div>
                    <button class="btn-secondary" onclick="loadSchema()">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg>
                        Refresh Schema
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
                        <span class="badge-pill" style="color:#6ee7b7; border-color:rgba(16,185,129,0.3); background:var(--emerald-bg);">+18.4%</span>
                    </div>
                    <div class="kpi-value" id="kpiRev">$0.00</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-header">
                        <span class="kpi-label">Total Customers</span>
                        <span class="badge-pill" style="color:#93c5fd;">Active Base</span>
                    </div>
                    <div class="kpi-value" id="kpiCust">0</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-header">
                        <span class="kpi-label">Retention Rate</span>
                        <span class="badge-pill" style="color:#6ee7b7; border-color:rgba(16,185,129,0.3); background:var(--emerald-bg);">Healthy</span>
                    </div>
                    <div class="kpi-value" id="kpiActive">0%</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-header">
                        <span class="kpi-label">Average CSAT</span>
                        <span class="badge-pill" style="color:#fbbf24; border-color:rgba(245,158,11,0.3); background:var(--amber-bg);">Scale 1-5</span>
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
                <div class="card-header">
                    <div>
                        <div class="card-title">Audit Trail & Query Execution History</div>
                        <div class="card-subtitle">Full compliance log of executed queries, latencies, and derived insights</div>
                    </div>
                    <button class="btn-secondary" onclick="loadHistory()">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg>
                        Refresh History
                    </button>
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
                                <th>Action</th>
                            </tr>
                        </thead>
                        <tbody id="historyTableBody"></tbody>
                    </table>
                </div>
            </div>
        </section>
    </main>

    <script>
        let currentChartInstance = null;
        let dashCategoryChart = null;
        let dashSegmentChart = null;
        let lastQueryResultData = null;
        let currentTableData = { columns: [], rows: [] };

        // Toast notification system
        function showToast(message, type = 'info') {
            const container = document.getElementById('toastContainer');
            const toast = document.createElement('div');
            toast.className = 'toast';
            toast.innerHTML = `
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="${type === 'success' ? '#10b981' : '#3b82f6'}" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>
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
            
            const activeBtn = Array.from(document.querySelectorAll('.tab-btn')).find(b => b.textContent.toLowerCase().includes(tabId));
            if (activeBtn) activeBtn.classList.add('active');
            
            const target = document.getElementById('tab-' + tabId);
            if (target) target.classList.add('active');

            if (tabId === 'datasets') loadDataset(document.getElementById('tableSelector').value);
            if (tabId === 'schema') loadSchema();
            if (tabId === 'dashboard') loadDashboard();
            if (tabId === 'history') loadHistory();
        }

        function setQuery(text) {
            document.getElementById('queryInput').value = text;
            submitQuery();
        }

        async function submitQuery() {
            const query = document.getElementById('queryInput').value.trim();
            if (!query) return;

            const pills = [document.getElementById('step1'), document.getElementById('step2'), document.getElementById('step3'), document.getElementById('step4')];
            pills.forEach(p => { p.className = 'stage-pill working'; });
            document.getElementById('submitSpinner').style.display = 'inline-block';

            try {
                const res = await fetch('/api/ask', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ query: query })
                });
                const data = await res.json();
                
                pills.forEach(p => { p.className = 'stage-pill completed'; });
                lastQueryResultData = data;
                renderQueryResult(data);
                showToast('Agent pipeline executed successfully', 'success');
            } catch (err) {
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
                            labels: { color: '#cbd5e1', font: { family: 'Inter', size: 12 } } 
                        },
                        tooltip: {
                            backgroundColor: '#1e293b',
                            titleColor: '#f8fafc',
                            bodyColor: '#cbd5e1',
                            borderColor: 'rgba(255,255,255,0.1)',
                            borderWidth: 1,
                            padding: 10
                        }
                    },
                    scales: viz.chart_type !== 'doughnut' ? {
                        x: { 
                            ticks: { color: '#94a3b8', font: { family: 'Inter', size: 11 } }, 
                            grid: { color: 'rgba(255,255,255,0.05)' } 
                        },
                        y: { 
                            ticks: { color: '#94a3b8', font: { family: 'Inter', size: 11 } }, 
                            grid: { color: 'rgba(255,255,255,0.05)' } 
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
                showToast('SQL copied to clipboard', 'success');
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

        async function loadDataset(tableName) {
            const res = await fetch(`/api/datasets?table=${tableName}&limit=100`);
            const data = await res.json();
            currentTableData = data;
            
            document.getElementById('datasetTotalCount').innerText = `${data.total_records} rows`;
            document.getElementById('datasetSearchFilter').value = '';
            document.getElementById('filteredCountNotice').style.display = 'none';

            renderDatasetTable(data.columns, data.rows);
        }

        function renderDatasetTable(columns, rows) {
            const thead = document.getElementById('datasetTableHead');
            thead.innerHTML = '';
            columns.forEach(col => {
                const th = document.createElement('th');
                th.innerText = col;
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
                renderDatasetTable(currentTableData.columns, currentTableData.rows);
                document.getElementById('filteredCountNotice').style.display = 'none';
                return;
            }

            const filtered = currentTableData.rows.filter(row => {
                return Object.values(row).some(val => String(val).toLowerCase().includes(q));
            });

            renderDatasetTable(currentTableData.columns, filtered);
            const notice = document.getElementById('filteredCountNotice');
            notice.style.display = 'inline';
            notice.innerText = `Filtered: ${filtered.length} of ${currentTableData.rows.length} rows`;
        }

        function exportCurrentTableToCSV() {
            if (!currentTableData || !currentTableData.rows || currentTableData.rows.length === 0) {
                showToast('No data in table to export', 'error');
                return;
            }
            downloadCsv(currentTableData.columns, currentTableData.rows, `${currentTableData.table}_data.csv`);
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

        async function loadSchema() {
            const res = await fetch('/api/schema');
            const schema = await res.json();
            const container = document.getElementById('schemaContainer');
            container.innerHTML = '';

            for (const [tbl, info] of Object.entries(schema)) {
                const box = document.createElement('div');
                box.style.marginBottom = '18px';
                box.style.padding = '18px';
                box.style.background = 'var(--bg)';
                box.style.borderRadius = 'var(--radius-md)';
                box.style.border = '1px solid var(--border)';

                let colsHtml = info.columns.map(c => 
                    `<code>${c.name}</code> <span style="color:var(--text-muted); font-size:12px;">(${c.type}${c.pk ? ' <strong style="color:var(--accent);">PK</strong>' : ''})</span>`
                ).join(', ');

                let fksHtml = info.foreign_keys.length ? info.foreign_keys.map(f => 
                    `<div style="font-size:12px; color:#a7f3d0; margin-top:4px;">↳ ${f.from_column} → <strong>${f.to_table}</strong>(${f.to_column})</div>`
                ).join('') : '<div style="font-size:12px; color:var(--text-muted); margin-top:4px;">No foreign keys</div>';

                box.innerHTML = `
                    <div style="font-weight:600; font-size:15px; margin-bottom:8px; color:#60a5fa; display:flex; justify-content:space-between; align-items:center;">
                        <span>📋 ${tbl}</span>
                        <span class="badge-pill" style="font-weight:normal;">${info.total_rows} records</span>
                    </div>
                    <div style="font-size:13px; line-height:1.7; margin-bottom:8px;">Columns: ${colsHtml}</div>
                    ${fksHtml}
                `;
                container.appendChild(box);
            }
            showToast('Schema refreshed from SQLite');
        }

        async function loadDashboard() {
            const res = await fetch('/api/dashboard');
            const data = await res.json();

            document.getElementById('kpiRev').innerText = '$' + Number(data.kpis.total_revenue).toLocaleString();
            document.getElementById('kpiCust').innerText = Number(data.kpis.total_customers).toLocaleString();
            document.getElementById('kpiActive').innerText = data.kpis.active_rate_pct + '%';
            document.getElementById('kpiCsat').innerText = data.kpis.avg_csat + ' / 5.0';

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
                        x: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(255,255,255,0.05)' } },
                        y: { 
                            ticks: { 
                                color: '#94a3b8',
                                callback: (v) => '$' + v.toLocaleString()
                            }, 
                            grid: { color: 'rgba(255,255,255,0.05)' } 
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
                        borderColor: '#111827',
                        borderWidth: 2
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { 
                        legend: { 
                            labels: { color: '#cbd5e1', font: { family: 'Inter', size: 12 } } 
                        } 
                    }
                }
            });
        }

        async function loadHistory() {
            const res = await fetch('/api/history');
            const history = await res.json();
            const tbody = document.getElementById('historyTableBody');
            tbody.innerHTML = '';

            history.forEach(h => {
                const tr = document.createElement('tr');
                const isSuccess = h.execution_status === 'SUCCESS';
                tr.innerHTML = `
                    <td>${h.history_id}</td>
                    <td><strong>${escapeHtml(h.user_query)}</strong></td>
                    <td><span class="badge-pill" style="background:${isSuccess ? 'var(--emerald-bg)' : 'var(--rose-bg)'}; color:${isSuccess ? '#6ee7b7' : '#fca5a5'}; border-color:${isSuccess ? 'rgba(16,185,129,0.3)' : 'rgba(244,63,94,0.3)'};">${h.execution_status}</span></td>
                    <td style="font-family:var(--font-mono); font-size:12px;">${h.execution_time_ms} ms</td>
                    <td>${h.row_count}</td>
                    <td style="max-width:280px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; color:var(--text-secondary);">${escapeHtml(h.summary_insights || '')}</td>
                    <td style="color:var(--text-muted); font-size:11px;">${h.created_at}</td>
                    <td>
                        <button class="btn-secondary" style="padding:3px 8px; font-size:11px;" onclick="reRunQuery('${escapeJs(h.user_query)}')">
                            Run
                        </button>
                    </td>
                `;
                tbody.appendChild(tr);
            });
        }

        function reRunQuery(query) {
            switchTab('ask');
            setQuery(query);
        }

        function escapeHtml(str) {
            return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
        }

        function escapeJs(str) {
            return String(str).replace(/'/g, "\\'").replace(/"/g, '\\"');
        }

        document.getElementById('queryInput').addEventListener('keypress', (e) => {
            if (e.key === 'Enter') submitQuery();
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
