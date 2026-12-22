# ReportAgent

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![SQLite](https://img.shields.io/badge/Database-SQLite3-003B57.svg)](https://www.sqlite.org/)

> **[Explore the ReportAgent Landing Page →](https://krishnakanthb13.github.io/D/2/reporting-agents/)**  
> Interactive 4-stage pipeline demo, feature tour with real screenshots, quick start guide, security guardrails and FAQ.

> **Autonomous Reporting & Business Intelligence Framework (POC)**  
> Transform plain-English business questions into audited SQL queries, automated data extracts, interactive visualizations, and executive decision summaries.  
>  
> *Made by &bull; Developed by **Krishna Kanth B**, along with **Gemini AI**.*

---

## 🌟 Key Highlights

* **💬 Natural Language to Audited Decisions**: Ask business questions (e.g., *"Show total sales by product category"*, *"Which segment has highest churn?"*) and get SQL queries, execution runtimes, interactive charts, and executive insights in seconds.
* **⚡ 4-Stage Closed-Loop Agent Pipeline**:
  1. **Agent 1 (SQL Architect)**: Schema-aware text-to-SQL synthesis with CTEs and aggregations.
  2. **Agent 2 (SQL Runner & Healer)**: Enforces strict read-only execution guardrails (`SELECT` only) with automated error trapping and retry self-healing.
  3. **Agent 3 (Visualizer)**: Automatically inspects data shapes to generate optimal interactive Chart.js visualizations (Bar, Line, Doughnut).
  4. **Agent 4 (Executive Insights)**: Formulates quantifiable headlines, bulleted takeaways, and actionable strategic recommendations.
* **🖥️ 6 Integrated Viewers**:
  * **Ask Question**: Conversational query bar with instant in-field clear (`✕`), header `Clear Workspace`, card `Start New Question`, keyboard shortcuts (`Esc`, `Enter`), request abort capability, prompt chips, and 4-stage pipeline indicators.
  * **Data Sets Viewer**: Clickable table button pills with live row counts, rich column headers with PK/FK tags and data types, active table metadata banner, live client-side filtering, and CSV export.
  * **Metadata / Schema Viewer**: Structured relational schema tables displaying column data types, primary keys, foreign key constraints, nullability, defaults, and bidirectional parent/child relational lineage chips.
  * **Dashboard Viewer**: Executive summary cards (Revenue, Customer Retention, CSAT) and category distributions.
  * **History Viewer**: Chronological audit trail logging past queries, latencies, and output summaries, with **Download JSON bundle**, **Download CSV**, **Cross-instance Import JSON**, **Clear History**, and per-row JSON export.
  * **System & API Status (Diagnostics)**: Real-time verification panel to probe Google Gemini LLM API connectivity, measure handshake latency, check SQLite database integrity, run 4-stage pipeline audits, and review live activity stream logs.
* **🟢 Live API & System Status Indicator**: Pulsing status indicator pill in the top header (`🟢 Gemini LLM Active` vs `🟡 Mode: Offline Heuristics`), which can be clicked anytime to jump directly to the Diagnostics tab.
* **🎨 4 Cyclic Themes**: Switch smoothly between 2 Dark themes (*Dark Obsidian*, *Midnight Cyber*) and 2 Light themes (*Clean Light*, *Warm Paper*) with adaptive scrollbars and dynamic Chart.js theme recoloring.
* **🛡️ Safe Credentials Protocol**: Masked display in UI and API payloads (`AQ.A...Pecg`) ensuring zero sensitive token leakage.
* **🔐 Hardened Execution Guardrails**: String-aware read-only SQL validation, SQLite authorizer (denying writes, PRAGMA, and internal tables), engine-level `PRAGMA query_only = ON`, 500-row cap, and 5-second query timeout. Request guard enforces same-origin mutations, JSON content-type, and rate limits; CSP allows no inline scripts and Chart.js is self-hosted (pinned 4.4.7).
* **🧪 Automated Verification**: 70+ pytest tests cover security guardrails, seeding integrity, pipeline stages, API contracts, history import/export, and frontend asset invariants; CI runs `ruff` and `pytest`.
* **🪶 Zero Heavy Setup**: Runs entirely on embedded **SQLite** with pre-seeded synthetic SaaS business data.
* **🚀 Zero-Click Windows Launcher**: Run `run.bat` to verify Python 3.10+, install dependencies if needed, auto-seed the database, start the server, and open `http://127.0.0.1:8096` in your default browser.

---

## 🏗️ Architecture

```mermaid
flowchart TD
    subgraph UI ["Frontend Portal (http://127.0.0.1:8096)"]
        UI_ASK["Natural Language 'Ask Question'<br/>(In-Field Clear, Abort, Esc)"]
        UI_DS["Data Sets Explorer<br/>(Button Pills, PK/FK Tags, Search)"]
        UI_META["Metadata & Relational Lineage<br/>(Parent/Child Connections)"]
        UI_DASH["Interactive Dashboard<br/>(KPIs & Category Charts)"]
        UI_HIST["Query History & Audit Trail<br/>(Export/Import JSON & CSV)"]
        UI_DIAG["System & API Diagnostics<br/>(Gemini Probe, Latency, Live Console)"]
    end

    subgraph AgentPipeline ["4-Stage Autonomous Pipeline"]
        direction TB
        A1["Agent 1: SQL Architect<br/>(User Prompt + Schema RAG)"]
        A2["Agent 2: SQL Runner & Healer<br/>(Execution, Syntax & Zero-Row Check)"]
        A3["Agent 3: Visualization Generator<br/>(Chart.js Engine)"]
        A4["Agent 4: Executive Decision Synthesizer<br/>(Insights, Anomalies, Recommendations)"]
        
        A1 -->|Generated SQL| A2
        A2 -- Syntax/Schema Error -->|Self-Correction Feedback Loop| A1
        A2 -->|Validated Data Dump| A3
        A3 -->|Chart Spec & Metrics| A4
    end

    subgraph Storage ["Lightweight Data & Metadata Layer"]
        DB[(Embedded SQLite DB: reporting_agent.db)]
        METASTORE[(PRAGMA Schema Introspection)]
        HISTSTORE[(query_history Table)]
    end

    UI_ASK --> A1
    UI_META <--> METASTORE
    UI_DS <--> DB
    A2 <--> DB
    A4 --> UI_DASH
    A4 --> HISTSTORE
    UI_HIST <--> HISTSTORE
    UI_DIAG <--> DB
    UI_DIAG -->|Live Probe| AgentPipeline
```

---

## 🚀 Quick Start

### Option A: One-Click Launch (Windows)
Double-click `run.bat` or run in PowerShell / Command Prompt:
```cmd
.\run.bat
```
*Auto-detects Python, seeds the database if missing, opens your browser to `http://127.0.0.1:8096`, and starts the server.*

---

### Option B: Manual Setup

1. **Clone the repository**:
   ```bash
   git clone https://github.com/krishnakanthb13/reporting-agents.git
   cd reporting-agents
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
   *Optional Gemini LLM support (dynamic Text-to-SQL & AI insights):*
   ```bash
   pip install -r requirements-llm.txt
   ```
   *Development & test tooling:*
   ```bash
   pip install -r requirements-dev.txt
   ```

3. **Configure environment**:
   ```bash
   cp .env.example .env
   ```
   Relative `DB_PATH` values resolve against the project root. `APP_ENV=development` enables the auto-reloader; set `APP_ENV=production` to disable it.

4. **Seed the database**:
   ```bash
   python seed_data.py
   ```

5. **Start the application**:
   ```bash
   python server.py
   ```
   Open your browser at [http://127.0.0.1:8096](http://127.0.0.1:8096). If the database is missing, the server seeds it automatically on startup.

6. **Run the test suite** (optional):
   ```bash
   pytest
   ruff check .
   ```

---

## 📖 How-To Guides

### 1. How to Ask Questions, Inspect Traces, and Clear Workspace
* Type a natural language question in the query input bar or click any of the prompt chips (e.g. *"Sales by Category"*, *"Segment Churn Rates"*).
* Click **Ask Agents** or press `Enter`.
* **Inspect Pipeline Trace**: Click **Pipeline Trace** in the results header or the **Trace** button on any history row to open the Multi-Agent Observability Inspector.
  * Switch between **Stage Tabs** (focused inspection of Stage 1 to 4) and **All Stages** (waterfall timeline view).
  * Review the exact prompt sent to Gemini, raw LLM outputs, audited SQL syntax, execution metrics, and explicit agent handoffs.
  * Use one-click copy buttons for prompts, responses, formatted SQL, and complete trace JSON.
* To clear input and results, use:
  * In-field **`✕` button** for instant input clearing.
  * Header **Clear Workspace** button to reset both input and results.
  * Insights card **Start New Question** button.
  * Keyboard shortcut **`Escape`**.

### 2. How to Interact with Visualizations & Switch Chart Types
* **AI-Grounded Axis Alignment**: The LLM determines the optimal chart type (`bar`, `line`, `doughnut`, `horizontalBar`), X-axis dimension, and Y-axis metric in the first run based on the business question.
* **Explicit Axis Labels**: The chart canvas displays clear horizontal and vertical axis titles (e.g. *X: Customer Segment*, *Y: Total Spend ($)*) rather than unlabeled scales.
* **On-the-Fly Chart Type Switcher**: Click the **Bar**, **Line**, or **Doughnut** buttons in the chart card header to seamlessly re-render the dataset into alternative representations without re-executing the database query.
* **Horizontal Bar Layout**: Entities with long names (e.g. top customers, products) automatically render horizontally for optimal readability.

### 3. How to Verify API Presence & Connectivity
* Look at the **API Status Pill** in the top navigation bar (`🟢 Gemini LLM Active`, `🟡 Gemini Key (SDK Missing)`, or `🟡 Mode: Offline Heuristics`).
* Click the pill or navigate to the **System & API Status** tab.
* Click **Ping & Verify API** to test live round-trip latency to Google Gemini (or verify the offline engine).
* Click **Test 4-Stage Pipeline** to run an automated diagnostic audit through SQL synthesis, SQLite execution, chart generation, and executive insights.
* Inspect real-time execution steps in the **Live Verification Console**.

### 4. How to Export and Import Query History Across Machines
* Go to the **History** tab.
* Click **Download JSON** to download a complete, structured backup of all query runs (`reportagent_history_YYYYMMDD_HHMMSS.json`).
* Click **Download CSV** for tabular export into Excel or Google Sheets (formula-leading cells are neutralized).
* On another computer or instance, open the **History** tab and click **Import JSON** to upload the JSON file. The server validates each record (bounded fields, status enum, UTC timestamp, ≤500 records, ≤5 MB, `Content-Type: application/json`), skips invalid/duplicate entries, and reports counts for each category.
* To download an individual query run, click the **JSON** button on that row.

### 5. How to Cycle Themes
* Click the theme switcher button in the top right (`Dark Obsidian`, `Midnight Cyber`, `Clean Light`, `Warm Paper`).
* Themes cycle sequentially; all backgrounds, card borders, scrollbars, and Chart.js color palettes adapt dynamically and persist across sessions via `localStorage`.

---

## ⚙️ Configuration (`.env`)

Configuration settings are loaded from `.env`:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `HOST` | `127.0.0.1` | Network interface host |
| `PORT` | `8096` | Server listening port (validated 1–65535) |
| `DB_PATH` | `data/reporting_agent.db` | Path to SQLite database file (relative paths resolve against project root) |
| `GEMINI_API_KEY` | *(empty)* | Optional: enables dynamic LLM Text-to-SQL & Insights (requires `requirements-llm.txt`) |
| `LLM_MODEL` | `gemini-3.1-flash-lite` | Gemini model identifier |
| `APP_ENV` | `development` | Runtime environment (`development` enables the dev auto-reloader) |
| `LOG_LEVEL` | `INFO` | Reserved logging level setting |

> **Dual-Engine Architecture**: If `GEMINI_API_KEY` is not provided, ReportAgent operates seamlessly offline using built-in semantic query matching and analytical heuristic engines.

---

## 🔌 API Endpoints Reference

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/` | `GET` | Serves the 6-viewer Single Page Application interface (`Cache-Control: no-store`) |
| `/api/ask` | `POST` | Natural language query endpoint; executes 4-stage pipeline. Returns `success`, `engine_mode`, `truncated`, SQL, rows (capped at 500), chart spec, insights, and trace. Requires `Content-Type: application/json`. |
| `/api/datasets` | `GET` | Returns paginated records, counts, and column metadata (whitelisted tables; `limit` 1–500) |
| `/api/schema` | `GET` | Introspects user-facing tables (excludes `query_history`), primary keys, foreign keys, and child links |
| `/api/dashboard` | `GET` | Aggregates revenue, customer active rate, and CSAT metrics |
| `/api/history` | `GET` | Retrieves recent query runs from `query_history` (`limit` 1–500, default 100) |
| `/api/history/{id}` | `GET` | Retrieves a single query execution run by ID |
| `/api/history/{id}/trace` | `GET` | Retrieves observability trace telemetry and handoffs (legacy rows return an honestly marked reconstructed trace) |
| `/api/history/export` | `GET` | Exports history runs as JSON bundle (`export_version` 1.2) or CSV (`?format=json|csv`), with formula-injection neutralization |
| `/api/history/import` | `POST` | Imports history from a validated JSON bundle/array (≤500 records, ≤5 MB, `application/json`); reports imported, duplicates, and invalid counts |
| `/api/history` | `DELETE` | Clears all query execution history (same-origin guard applied) |
| `/api/diagnostics` | `GET` | System health, database metadata, LLM SDK availability, and masked credentials |
| `/api/diagnostics/test-llm` | `POST` | Live connectivity/latency probe to Gemini with sanitized errors, or offline engine check |
| `/api/diagnostics/test-pipeline`| `POST` | Automated end-to-end 4-stage pipeline verification (not recorded in history) |

> **Request guard:** mutating requests (`POST`/`PUT`/`PATCH`/`DELETE`) are rejected when cross-origin (`Origin` mismatch or `Sec-Fetch-Site: cross-site`); `/api/ask` and `/api/history/import` require `Content-Type: application/json`; heavy endpoints are rate-limited per client (default 60/min; 30/min for `/api/ask`). This POC remains intended for local use (`HOST=127.0.0.1`) and has no user authentication.

---

## 📁 Repository Structure

```
reporting-agents/
│── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.md
│   │   └── feature_request.md
│   ├── workflows/ci.yml       # GitHub Actions: ruff + pytest
│   └── pull_request_template.md
│── api/                       # Modular FastAPI REST API domain routers
│   ├── __init__.py            # Aggregated api_router
│   ├── dashboard.py           # GET /api/dashboard KPI aggregations
│   ├── datasets.py            # GET /api/datasets paginated tables & metadata
│   ├── diagnostics.py         # Diagnostic health probes & pipeline testing
│   ├── history.py             # Query audit history CRUD, JSON/CSV export & import
│   ├── query.py               # POST /api/ask 4-stage pipeline execution
│   └── schema.py              # GET /api/schema introspection & parent/child lineage
│── core/                      # Application core configurations & security
│   ├── __init__.py            # Public core module exports
│   ├── config.py              # Path constants, env validation, DB connection helper
│   └── security.py            # Security headers, key masking, error sanitization, favicon
│── data/
│   └── .gitkeep               # Database directory (reporting_agent.db auto-generated)
│── docs/                      # Architectural specifications & ideation blueprints
│   ├── architecture_blueprint.md # Historical ideation blueprint
│   └── seed_prompt.md         # Original project concept & seed specification
│── static/                    # Dedicated frontend assets
│   ├── css/
│   │   └── styles.css         # Cyclic themes, layout, cards, adaptive scrollbars
│   ├── js/
│   │   ├── app.js             # SPA controller (safe DOM rendering, event delegation, Chart.js managers)
│   │   └── vendor/
│   │       └── chart.umd.min.js # Self-hosted pinned Chart.js 4.4.7 (SRI-checked)
│   └── favicon.svg            # Standalone SVG favicon
│── templates/                 # Semantic HTML templates
│   └── index.html             # Single Page Application HTML markup (no inline event handlers)
│── tests/                     # pytest suite (security, seed, pipeline, API, frontend assets)
│   ├── conftest.py
│   ├── test_api.py
│   ├── test_frontend_assets.py
│   ├── test_pipeline.py
│   ├── test_seed.py
│   └── test_security.py
│── .env.example               # Template environment configuration
│── .gitignore                 # Standard git ignore definitions
│── agent_pipeline.py          # 4-stage autonomous reporting agent pipeline
│── CODE_OF_CONDUCT.md         # Contributor Covenant Code of Conduct
│── CODE_DOCUMENTATION.md      # Deep architectural and module documentation
│── CONTRIBUTING.md            # Guidelines for open source contributors
│── DESIGN_PHILOSOPHY.md       # Problem definition, rationale, and tradeoffs
│── LICENSE                    # GNU General Public License v3.0
│── README.md                  # Project overview and quick start guide
│── pyproject.toml             # Ruff & pytest configuration
│── requirements.txt           # Runtime dependencies (includes sqlparse)
│── requirements-llm.txt       # Optional Gemini SDK dependency (google-genai)
│── requirements-dev.txt       # Test/lint tooling (pytest, httpx, ruff)
│── run.bat                    # Windows zero-click launcher (checks deps/version, seeds, launches)
│── SECURITY.md                # Vulnerability disclosure policy
│── seed_data.py               # Deterministic synthetic database seeder (CHECK-constrained)
├── server.py                  # Streamlined FastAPI application entry point
└── ds.md                      # Code audit findings and resolution status
```

---

## 🤝 Contributing

Contributions are welcomed! Please see [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines, development setup, and code standards.

---

## 🔒 Security

For security vulnerabilities and responsible disclosure guidelines, please review [SECURITY.md](SECURITY.md).

---

## 📄 License & Attribution

This project is licensed under the **GNU General Public License v3.0** (GPLv3). See [LICENSE](LICENSE) for details.

Made by &bull; Developed by **Krishna Kanth B**, along with **Gemini AI**.  
Copyright (C) 2026 Krishna Kanth B.
