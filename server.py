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
    <title>ReportAgent — Autonomous Reporting Framework POC</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        :root {
            --bg: #0f172a;
            --surface: #1e293b;
            --surface-hover: #334155;
            --border: #334155;
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --accent: #3b82f6;
            --accent-hover: #2563eb;
            --success: #10b981;
            --warning: #f59e0b;
            --danger: #ef4444;
            --font: 'Inter', -apple-system, sans-serif;
            --font-mono: 'JetBrains Mono', monospace;
        }

        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: var(--font);
            background: var(--bg);
            color: var(--text-primary);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
        }

        header {
            background: rgba(30, 41, 59, 0.85);
            backdrop-filter: blur(12px);
            border-bottom: 1px solid var(--border);
            padding: 16px 32px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            position: sticky;
            top: 0;
            z-index: 50;
        }

        .logo-group {
            display: flex;
            align-items: center;
            gap: 12px;
        }
        .logo-icon {
            width: 32px;
            height: 32px;
            background: linear-gradient(135deg, var(--accent), #8b5cf6);
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 700;
            font-size: 16px;
        }
        .logo-title {
            font-size: 18px;
            font-weight: 700;
            letter-spacing: -0.5px;
        }
        .badge {
            background: rgba(59, 130, 246, 0.15);
            color: #60a5fa;
            border: 1px solid rgba(59, 130, 246, 0.3);
            padding: 2px 8px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 600;
        }

        nav.tabs {
            display: flex;
            gap: 8px;
            background: #0f172a;
            padding: 4px;
            border-radius: 10px;
            border: 1px solid var(--border);
        }
        .tab-btn {
            background: transparent;
            color: var(--text-secondary);
            border: none;
            padding: 8px 16px;
            border-radius: 6px;
            font-size: 13px;
            font-weight: 500;
            cursor: pointer;
            transition: all 0.2s ease;
            display: flex;
            align-items: center;
            gap: 6px;
        }
        .tab-btn:hover { color: var(--text-primary); }
        .tab-btn.active {
            background: var(--surface);
            color: var(--text-primary);
            box-shadow: 0 1px 3px rgba(0,0,0,0.3);
        }

        main {
            flex: 1;
            padding: 24px 32px;
            max-width: 1400px;
            margin: 0 auto;
            width: 100%;
        }

        .tab-content { display: none; }
        .tab-content.active { display: block; animation: fadeIn 0.2s ease; }
        @keyframes fadeIn { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: translateY(0); } }

        /* Card components */
        .card {
            background: var(--surface);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 20px;
            margin-bottom: 20px;
        }
        .card-title {
            font-size: 16px;
            font-weight: 600;
            margin-bottom: 12px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        /* Ask Question Area */
        .search-box {
            display: flex;
            gap: 12px;
            margin-bottom: 14px;
        }
        .input-query {
            flex: 1;
            background: #0f172a;
            border: 1px solid var(--border);
            color: var(--text-primary);
            padding: 14px 18px;
            border-radius: 8px;
            font-size: 15px;
            outline: none;
            transition: border 0.2s;
        }
        .input-query:focus { border-color: var(--accent); }
        .btn-submit {
            background: var(--accent);
            color: white;
            border: none;
            padding: 0 24px;
            border-radius: 8px;
            font-weight: 600;
            font-size: 14px;
            cursor: pointer;
            transition: background 0.2s;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .btn-submit:hover { background: var(--accent-hover); }

        .chips {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 24px;
        }
        .chip {
            background: rgba(255,255,255,0.05);
            border: 1px solid var(--border);
            color: var(--text-secondary);
            padding: 6px 12px;
            border-radius: 999px;
            font-size: 12px;
            cursor: pointer;
            transition: all 0.2s;
        }
        .chip:hover {
            background: rgba(59, 130, 246, 0.15);
            color: #93c5fd;
            border-color: rgba(59, 130, 246, 0.4);
        }

        /* Pipeline Steps */
        .pipeline-tracker {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 12px;
            margin-bottom: 24px;
        }
        .step-pill {
            background: #0f172a;
            border: 1px solid var(--border);
            padding: 12px 14px;
            border-radius: 8px;
            font-size: 12px;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .step-pill.completed {
            border-color: rgba(16, 185, 129, 0.4);
            background: rgba(16, 185, 129, 0.08);
            color: #6ee7b7;
        }
        .step-pill.working {
            border-color: var(--accent);
            background: rgba(59, 130, 246, 0.08);
            color: #93c5fd;
        }

        /* Insights Box */
        .insights-card {
            background: linear-gradient(135deg, rgba(30, 41, 59, 0.95), rgba(30, 58, 95, 0.4));
            border: 1px solid rgba(59, 130, 246, 0.3);
            border-radius: 12px;
            padding: 24px;
            margin-bottom: 24px;
        }
        .insights-headline {
            font-size: 18px;
            font-weight: 700;
            color: #60a5fa;
            margin-bottom: 12px;
        }
        .insights-list {
            list-style: none;
            margin-bottom: 16px;
        }
        .insights-list li {
            position: relative;
            padding-left: 20px;
            margin-bottom: 8px;
            font-size: 14px;
            color: #e2e8f0;
        }
        .insights-list li::before {
            content: "•";
            position: absolute;
            left: 6px;
            color: var(--accent);
            font-weight: bold;
        }
        .recommendation-box {
            background: rgba(16, 185, 129, 0.1);
            border-left: 3px solid var(--success);
            padding: 10px 14px;
            border-radius: 0 6px 6px 0;
            font-size: 13px;
            color: #a7f3d0;
        }

        /* Results Grid */
        .results-grid {
            display: grid;
            grid-template-columns: 1.1fr 0.9fr;
            gap: 20px;
            margin-bottom: 24px;
        }
        .chart-container {
            position: relative;
            height: 320px;
            width: 100%;
        }

        pre.code-block {
            background: #0f172a;
            border: 1px solid var(--border);
            padding: 14px;
            border-radius: 8px;
            font-family: var(--font-mono);
            font-size: 12px;
            color: #38bdf8;
            overflow-x: auto;
            max-height: 200px;
        }

        /* Table display */
        .table-responsive {
            overflow-x: auto;
            max-height: 400px;
            border: 1px solid var(--border);
            border-radius: 8px;
        }
        table {
            width: 100%;
            border-collapse: collapse;
            font-size: 13px;
            text-align: left;
        }
        th {
            background: #0f172a;
            padding: 10px 14px;
            border-bottom: 1px solid var(--border);
            color: var(--text-secondary);
            font-weight: 600;
            position: sticky;
            top: 0;
        }
        td {
            padding: 10px 14px;
            border-bottom: 1px solid rgba(51, 65, 85, 0.5);
            color: #cbd5e1;
        }
        tr:hover td { background: rgba(255,255,255,0.02); }

        /* KPI Cards */
        .kpi-row {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 16px;
            margin-bottom: 24px;
        }
        .kpi-card {
            background: var(--surface);
            border: 1px solid var(--border);
            padding: 18px;
            border-radius: 10px;
        }
        .kpi-label {
            font-size: 12px;
            color: var(--text-secondary);
            text-transform: uppercase;
            font-weight: 600;
            letter-spacing: 0.5px;
            margin-bottom: 6px;
        }
        .kpi-value {
            font-size: 24px;
            font-weight: 700;
            color: var(--text-primary);
        }

        /* Select styling */
        select.custom-select {
            background: #0f172a;
            color: var(--text-primary);
            border: 1px solid var(--border);
            padding: 8px 12px;
            border-radius: 6px;
            font-size: 13px;
            outline: none;
            cursor: pointer;
        }
    </style>
</head>
<body>

    <header>
        <div class="logo-group">
            <div class="logo-icon">📊</div>
            <div>
                <span class="logo-title">ReportAgent</span>
                <span class="badge">4-Stage Autonomous BI</span>
            </div>
        </div>
        <nav class="tabs">
            <button class="tab-btn active" onclick="switchTab('ask')">💬 Ask Question</button>
            <button class="tab-btn" onclick="switchTab('datasets')">🗂️ Data Sets</button>
            <button class="tab-btn" onclick="switchTab('schema')">📐 Metadata / Schema</button>
            <button class="tab-btn" onclick="switchTab('dashboard')">📈 Dashboard</button>
            <button class="tab-btn" onclick="switchTab('history')">📜 History</button>
        </nav>
    </header>

    <main>
        <!-- TAB 1: ASK QUESTION -->
        <section id="tab-ask" class="tab-content active">
            <div class="card">
                <div class="card-title">Natural Language Business Query</div>
                <div class="search-box">
                    <input type="text" id="queryInput" class="input-query" placeholder="Ask a question (e.g. 'Show total revenue by product category', 'Which segment has highest churn?')">
                    <button class="btn-submit" onclick="submitQuery()">
                        <span id="submitSpinner" style="display:none;">⏳</span>
                        <span>Ask Agents</span>
                    </button>
                </div>
                <div class="chips">
                    <span class="chip" onclick="setQuery('Show total sales by product category')">Sales by Category</span>
                    <span class="chip" onclick="setQuery('Which customer segment has the highest churn rate?')">Segment Churn Rates</span>
                    <span class="chip" onclick="setQuery('Show support tickets count and average CSAT by priority')">Tickets & CSAT by Priority</span>
                    <span class="chip" onclick="setQuery('Top 10 customers by lifetime spend')">Top 10 VIP Customers</span>
                    <span class="chip" onclick="setQuery('Show active customer count and monthly revenue by region')">Revenue by Region</span>
                    <span class="chip" onclick="setQuery('Show monthly revenue trend for the past year')">Monthly Revenue Trend</span>
                </div>

                <!-- Pipeline Status -->
                <div class="pipeline-tracker" id="pipelineTracker">
                    <div class="step-pill" id="step1">🧠 1. Text-to-SQL</div>
                    <div class="step-pill" id="step2">⚡ 2. SQL Self-Healing</div>
                    <div class="step-pill" id="step3">📊 3. Viz Generator</div>
                    <div class="step-pill" id="step4">💡 4. Executive Insights</div>
                </div>
            </div>

            <!-- Response Container -->
            <div id="queryResultArea" style="display: none;">
                <!-- Executive Insights -->
                <div class="insights-card">
                    <div class="insights-headline" id="insightHeadline">Headline</div>
                    <ul class="insights-list" id="insightList"></ul>
                    <div class="recommendation-box" id="insightRec">Recommendation</div>
                </div>

                <!-- Grid: Chart & SQL/Data -->
                <div class="results-grid">
                    <div class="card">
                        <div class="card-title">
                            <span id="chartCardTitle">Data Visualization</span>
                            <span class="badge" id="chartTypeBadge">Chart</span>
                        </div>
                        <div class="chart-container">
                            <canvas id="agentChart"></canvas>
                        </div>
                    </div>
                    <div class="card">
                        <div class="card-title">
                            <span>Executed SQL Query</span>
                            <span class="badge" id="execTimeBadge">0 ms</span>
                        </div>
                        <pre class="code-block" id="sqlOutput">-- SQL</pre>
                        <div style="margin-top: 14px;" class="card-title">Data Extract Preview (<span id="rowCountPreview">0</span> rows)</div>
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
                <div class="card-title">
                    <span>Select Dataset Table</span>
                    <select id="tableSelector" class="custom-select" onchange="loadDataset(this.value)">
                        <option value="customers">customers</option>
                        <option value="products">products</option>
                        <option value="orders">orders</option>
                        <option value="support_tickets">support_tickets</option>
                    </select>
                </div>
                <div style="font-size: 13px; color: var(--text-secondary); margin-bottom: 12px;">
                    Total Records: <strong id="datasetTotalCount" style="color: var(--text-primary);">-</strong>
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
                <div class="card-title">Database Schema & Semantic Dictionary</div>
                <p style="color: var(--text-secondary); font-size: 13px; margin-bottom: 16px;">
                    Introspected automatically from SQLite. Injected dynamically into Agent 1 for dialect-accurate Text-to-SQL synthesis.
                </p>
                <div id="schemaContainer"></div>
            </div>
        </section>

        <!-- TAB 4: DASHBOARD VIEWER -->
        <section id="tab-dashboard" class="tab-content">
            <div class="kpi-row" id="kpiRow">
                <div class="kpi-card"><div class="kpi-label">Total Revenue</div><div class="kpi-value" id="kpiRev">$0.00</div></div>
                <div class="kpi-card"><div class="kpi-label">Total Customers</div><div class="kpi-value" id="kpiCust">0</div></div>
                <div class="kpi-card"><div class="kpi-label">Active Customer Rate</div><div class="kpi-value" id="kpiActive">0%</div></div>
                <div class="kpi-card"><div class="kpi-label">Avg CSAT Score</div><div class="kpi-value" id="kpiCsat">0.0</div></div>
            </div>

            <div class="results-grid">
                <div class="card">
                    <div class="card-title">Revenue by Product Category</div>
                    <div class="chart-container"><canvas id="dashChartCategory"></canvas></div>
                </div>
                <div class="card">
                    <div class="card-title">Customer Distribution by Segment</div>
                    <div class="chart-container"><canvas id="dashChartSegment"></canvas></div>
                </div>
            </div>
        </section>

        <!-- TAB 5: HISTORY VIEWER -->
        <section id="tab-history" class="tab-content">
            <div class="card">
                <div class="card-title">Audit Trail & Query Execution History</div>
                <div class="table-responsive">
                    <table>
                        <thead>
                            <tr>
                                <th>#</th>
                                <th>User Query</th>
                                <th>Status</th>
                                <th>Latency</th>
                                <th>Rows</th>
                                <th>Summary</th>
                                <th>Timestamp</th>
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
            pills.forEach(p => { p.className = 'step-pill working'; });

            try {
                const res = await fetch('/api/ask', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ query: query })
                });
                const data = await res.json();
                
                pills.forEach(p => { p.className = 'step-pill completed'; });
                renderQueryResult(data);
            } catch (err) {
                alert('Query failed: ' + err.message);
                pills.forEach(p => { p.className = 'step-pill'; });
            }
        }

        function renderQueryResult(data) {
            document.getElementById('queryResultArea').style.display = 'block';

            // Insights
            document.getElementById('insightHeadline').innerText = data.insights.headline || "Insight Summary";
            const ul = document.getElementById('insightList');
            ul.innerHTML = '';
            (data.insights.takeaways || []).forEach(t => {
                const li = document.createElement('li');
                li.innerHTML = t.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
                ul.appendChild(li);
            });
            document.getElementById('insightRec').innerHTML = '<strong>Action Recommendation:</strong> ' + (data.insights.recommendation || 'None');

            // SQL & Stats
            document.getElementById('sqlOutput').innerText = data.sql;
            document.getElementById('execTimeBadge').innerText = data.execution_time_ms + ' ms';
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
            (data.rows || []).slice(0, 10).forEach(r => {
                const tr = document.createElement('tr');
                data.columns.forEach(col => {
                    const td = document.createElement('td');
                    td.innerText = r[col] !== null ? r[col] : '';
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
                document.getElementById('chartTypeBadge').innerText = 'No chart data';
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
                        legend: { labels: { color: '#cbd5e1' } }
                    },
                    scales: viz.chart_type !== 'doughnut' ? {
                        x: { ticks: { color: '#94a3b8' }, grid: { color: '#334155' } },
                        y: { ticks: { color: '#94a3b8' }, grid: { color: '#334155' } }
                    } : {}
                }
            });
        }

        async function loadDataset(tableName) {
            const res = await fetch(`/api/datasets?table=${tableName}&limit=50`);
            const data = await res.json();
            
            document.getElementById('datasetTotalCount').innerText = `${data.total_records} rows`;

            const thead = document.getElementById('datasetTableHead');
            thead.innerHTML = '';
            data.columns.forEach(col => {
                const th = document.createElement('th');
                th.innerText = col;
                thead.appendChild(th);
            });

            const tbody = document.getElementById('datasetTableBody');
            tbody.innerHTML = '';
            data.rows.forEach(r => {
                const tr = document.createElement('tr');
                data.columns.forEach(col => {
                    const td = document.createElement('td');
                    td.innerText = r[col];
                    tr.appendChild(td);
                });
                tbody.appendChild(tr);
            });
        }

        async function loadSchema() {
            const res = await fetch('/api/schema');
            const schema = await res.json();
            const container = document.getElementById('schemaContainer');
            container.innerHTML = '';

            for (const [tbl, info] of Object.entries(schema)) {
                const box = document.createElement('div');
                box.style.marginBottom = '20px';
                box.style.padding = '16px';
                box.style.background = '#0f172a';
                box.style.borderRadius = '8px';
                box.style.border = '1px solid var(--border)';

                let colsHtml = info.columns.map(c => 
                    `<code>${c.name}</code> (${c.type}${c.pk ? ' <strong style="color:var(--accent);">PK</strong>' : ''})`
                ).join(', ');

                let fksHtml = info.foreign_keys.length ? info.foreign_keys.map(f => 
                    `<div style="font-size:12px; color:#a7f3d0;">↳ ${f.from_column} → ${f.to_table}(${f.to_column})</div>`
                ).join('') : '<div style="font-size:12px; color:var(--text-secondary);">No foreign keys</div>';

                box.innerHTML = `
                    <div style="font-weight:600; font-size:15px; margin-bottom:6px; color:#60a5fa;">
                        📋 ${tbl} <span style="font-size:12px; font-weight:normal; color:var(--text-secondary);">(${info.total_rows} rows)</span>
                    </div>
                    <div style="font-size:13px; line-height:1.6; margin-bottom:8px;">Columns: ${colsHtml}</div>
                    ${fksHtml}
                `;
                container.appendChild(box);
            }
        }

        async function loadDashboard() {
            const res = await fetch('/api/dashboard');
            const data = await res.json();

            document.getElementById('kpiRev').innerText = '$' + Number(data.kpis.total_revenue).toLocaleString();
            document.getElementById('kpiCust').innerText = data.kpis.total_customers;
            document.getElementById('kpiActive').innerText = data.kpis.active_rate_pct + '%';
            document.getElementById('kpiCsat').innerText = data.kpis.avg_csat + ' / 5.0';

            // Chart 1
            const ctxCat = document.getElementById('dashChartCategory').getContext('2d');
            if (dashCategoryChart) dashCategoryChart.destroy();
            dashCategoryChart = new Chart(ctxCat, {
                type: 'bar',
                data: {
                    labels: data.charts.category_revenue.map(c => c.category),
                    datasets: [{
                        label: 'Revenue ($)',
                        data: data.charts.category_revenue.map(c => c.revenue),
                        backgroundColor: '#3b82f6',
                        borderRadius: 4
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                        x: { ticks: { color: '#94a3b8' }, grid: { color: '#334155' } },
                        y: { ticks: { color: '#94a3b8' }, grid: { color: '#334155' } }
                    }
                }
            });

            // Chart 2
            const ctxSeg = document.getElementById('dashChartSegment').getContext('2d');
            if (dashSegmentChart) dashSegmentChart.destroy();
            dashSegmentChart = new Chart(ctxSeg, {
                type: 'doughnut',
                data: {
                    labels: data.charts.segment_counts.map(s => s.segment),
                    datasets: [{
                        data: data.charts.segment_counts.map(s => s.count),
                        backgroundColor: ['#10b981', '#3b82f6', '#f59e0b']
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { labels: { color: '#cbd5e1' } } }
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
                tr.innerHTML = `
                    <td>${h.history_id}</td>
                    <td><strong>${h.user_query}</strong></td>
                    <td><span class="badge" style="background:${h.execution_status === 'SUCCESS' ? 'rgba(16,185,129,0.2)' : 'rgba(239,68,68,0.2)'}; color:${h.execution_status === 'SUCCESS' ? '#6ee7b7' : '#fca5a5'};">${h.execution_status}</span></td>
                    <td>${h.execution_time_ms} ms</td>
                    <td>${h.row_count}</td>
                    <td style="max-width:300px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${h.summary_insights || ''}</td>
                    <td style="color:var(--text-secondary); font-size:11px;">${h.created_at}</td>
                `;
                tbody.appendChild(tr);
            });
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
    print(f"Starting ReportAgent server on http://{HOST}:{PORT}")
    uvicorn.run("server:app", host=HOST, port=PORT, reload=True)
