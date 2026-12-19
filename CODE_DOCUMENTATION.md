# Code Documentation: ReportAgent

This document provides a comprehensive technical guide to the codebase, component architecture, data flow, API endpoints, and runtime mechanics of the **ReportAgent** framework.

> **Made by &bull; Developed by Krishna Kanth B, along with Gemini AI.**

---

## 1. File & Directory Structure

```
reporting-agents/
│── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.md
│   │   └── feature_request.md
│   ├── workflows/ci.yml             # CI: ruff lint + pytest
│   └── pull_request_template.md
│── api/                             # Modular FastAPI REST API domain routers
│   ├── __init__.py                  # Aggregated api_router
│   ├── dashboard.py                 # GET /api/dashboard KPI aggregations
│   ├── datasets.py                  # GET /api/datasets paginated tables & metadata
│   ├── diagnostics.py               # Diagnostic health probes & pipeline testing
│   ├── history.py                   # Query audit history CRUD, JSON/CSV export & validated import
│   ├── query.py                     # POST /api/ask 4-stage pipeline execution
│   └── schema.py                    # GET /api/schema introspection & parent/child lineage
│── core/                            # Application core configurations & security
│   ├── __init__.py                  # Public core module exports
│   ├── config.py                    # Paths, env validation, db_connection() context manager
│   └── security.py                  # Security headers, key masking, error sanitization, favicon
│── data/
│   ├── .gitkeep                     # Tracks the directory in Git
│   └── reporting_agent.db           # Local SQLite database (auto-seeded)
│── docs/                            # Historical ideation & reference documents
│   ├── architecture_blueprint.md    # Historical ideation blueprint (superseded by implementation)
│   └── seed_prompt.md               # Original project concept & seed specification
│── static/                          # Dedicated frontend assets
│   ├── css/
│   │   └── styles.css               # Cyclic themes, layout, cards, adaptive scrollbars
│   ├── js/
│   │   ├── app.js                   # SPA controller (safe DOM rendering, event delegation, Chart.js)
│   │   └── vendor/
│   │       └── chart.umd.min.js     # Self-hosted pinned Chart.js 4.4.7 (SRI-checked)
│   └── favicon.svg                  # Standalone SVG favicon
│── templates/                       # Semantic HTML templates
│   └── index.html                   # SPA markup; no inline event handlers
│── tests/                           # pytest suite
│   ├── conftest.py                  # Temp seeded DB fixtures + offline config patch
│   ├── test_api.py                  # Endpoint contracts, guards, import/export
│   ├── test_frontend_assets.py      # CSP / no-inline-handler / vendor assertions
│   ├── test_pipeline.py             # Guardrails, pipeline stages, viz/insights, debounce
│   ├── test_seed.py                 # Seed integrity, constraints, reproducibility
│   └── test_security.py             # Validation matrix, masking, sanitization, headers
│── .env.example                     # Baseline environment variables template
│── .gitignore                       # Repository ignore rules
│── agent_pipeline.py                # 4-stage pipeline: SQL synthesis, guardrails, viz, insights
│── seed_data.py                     # Standard-library SQLite seeder with CHECK constraints
│── server.py                        # FastAPI entry point, lifespan auto-seed, request guard
│── run.bat                          # Windows pre-flight (Python 3.10+, deps, seed) and launch script
│── pyproject.toml                   # Ruff + pytest configuration
│── requirements.txt                 # Runtime dependencies (FastAPI, Uvicorn, sqlparse, etc.)
│── requirements-llm.txt             # Optional google-genai SDK
│── requirements-dev.txt             # pytest, httpx, ruff
│── LICENSE                          # GNU General Public License v3.0
│── README.md                        # Public project documentation
│── CONTRIBUTING.md                  # Contributor guide and PR process
│── CODE_OF_CONDUCT.md               # Contributor Covenant standards
│── SECURITY.md                      # Vulnerability reporting and support policy
├── DESIGN_PHILOSOPHY.md             # Rationale, design principles, and trade-offs
└── ds.md                            # Audit findings + resolution status
```

---

## 2. High-Level Architecture

ReportAgent is structured as a decoupled, event-driven intelligence system combining a modular FastAPI backend, an autonomous 4-stage analytical pipeline, and a dedicated static browser interface:

```mermaid
graph TD
    Client["Browser SPA Client<br/>(templates/index.html + static/)"]
    Server["FastAPI Application<br/>(server.py)"]
    Core["Core Config & Security<br/>(core/config.py, core/security.py)"]
    Router["API Router Aggregator<br/>(api/__init__.py)"]
    SubRouters["Domain API Routers<br/>(query, datasets, schema, dashboard, history, diagnostics)"]
    Pipeline["4-Stage Agent Pipeline<br/>(agent_pipeline.py)"]
    DB[(SQLite Storage<br/>data/reporting_agent.db)]
    Gemini["Google Gemini API<br/>(Optional via google-genai)"]

    Client -->|HTTP GET / & Static Assets| Server
    Client -->|REST API Requests /api/*| Server
    Server --> Core
    Server --> Router
    Router --> SubRouters
    SubRouters -->|Direct Queries / PRAGMA| DB
    SubRouters -->|run_reporting_agent| Pipeline
    SubRouters -->|Live Diagnostics / Ping| Gemini
    Pipeline -->|Prompt + Schema RAG| Gemini
    Pipeline -->|Execute SELECT Queries| DB
    Pipeline -->|Audit Logging| DB
    Pipeline -->|Unified Intelligence Payload| SubRouters
    SubRouters -->|JSON Response| Client
```

---

## 3. Core Modules & Function Reference

### `server.py`
The application entry point. It instantiates the FastAPI application with a `lifespan` hook that auto-seeds the database when missing and applies schema migrations, mounts static assets, serves the Single Page Application, mounts the aggregated `api_router`, and applies the combined security/guard middleware.

| Component | Responsibility |
| :--- | :--- |
| `FastAPI(..., lifespan=lifespan)` | Initializes the ASGI app with metadata, title, and startup DB bootstrap (`seed_data.init_database` if missing, then `ensure_db_schema`). |
| `@app.middleware("http")` | Applies defensive security headers **and** request guards: same-origin check for mutating methods (`Origin` allowlist and `Sec-Fetch-Site: cross-site` rejection), `Content-Type: application/json` enforcement on `/api/ask` and `/api/history/import`, and in-memory per-client rate limiting on heavy endpoints. |
| `StaticFiles(directory=STATIC_DIR)` | Mounts `/static` for CSS, JS, vendored Chart.js, and image assets. |
| `@app.get("/")` | Serves `templates/index.html` with `Cache-Control: no-store`. |
| `@app.get("/favicon.ico")` | Returns SVG favicon with `image/svg+xml` content-type. |
| `uvicorn.run(..., reload=APP_ENV == "development")` | Auto-reload only in development; disabled when `APP_ENV=production`. |

---

### `core/` Package (Configuration & Security)

#### `core/config.py`
Centralized configuration (single source of truth), path resolution, environment validation, and managed database connections.

| Symbol | Signature / Type | Description |
| :--- | :--- | :--- |
| `BASE_DIR`, `DATA_DIR` | `Path` | Absolute paths to root and `data/` directory. |
| `TEMPLATES_DIR`, `STATIC_DIR` | `Path` | Absolute paths to HTML templates and static web assets. |
| `DB_PATH` | `Path` | Resolved database path (`DB_PATH` env; relative values resolve against `BASE_DIR`). |
| `HOST`, `PORT` | `str`, `int` | Network host and validated port (`1–65535`; invalid values raise a clear `ValueError`). |
| `GEMINI_API_KEY`, `LLM_MODEL` | `str`, `str` | Stripped Gemini API key (empty when unset) and model name (`gemini-3.1-flash-lite`). |
| `APP_ENV`, `LOG_LEVEL` | `str`, `str` | Runtime mode (`development` enables reloader) and reserved logging level. |
| `db_connection(path=None)` | `@contextmanager -> Iterator[sqlite3.Connection]` | Yields a `sqlite3.Row` connection with `busy_timeout=5000` and `PRAGMA foreign_keys = ON`; always closes in `finally`. Preferred DB helper. |
| `get_db()` | `() -> sqlite3.Connection` | Legacy helper returning an open connection; callers must close it. |
| `ensure_db_schema()` | `() -> None` | Adds `observability_trace` to legacy `query_history` tables if missing. |

#### `core/security.py`
Defensive HTTP headers, Safe Credentials Protocol implementations, upstream error sanitization, and favicon definitions.

| Function / Symbol | Signature / Type | Description |
| :--- | :--- | :--- |
| `apply_security_headers` | `(response: Response) -> Response` | Injects defensive headers including hardened CSP (`script-src 'self'`, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'`, `form-action 'self'`). |
| `mask_api_key` | `(key: Optional[str]) -> str` | Masks API secrets; keys ≤8 chars become `****`, longer keys show `first4...last4`. |
| `sanitize_error_text` | `(message, secret=None, max_length=240) -> str` | Redacts supplied secrets and key-like fragments and truncates upstream errors before returning them to clients. |
| `FAVICON_SVG` | `str` | Vector SVG string of the ReportAgent brand icon. |

---

### `api/` Package (Domain REST Routers)

All endpoints are organized into modular, single-responsibility routers aggregated into `api_router` (`api/__init__.py`):

| Router Module | Mount Prefix | Endpoints Exposed | Domain Responsibility |
| :--- | :--- | :--- | :--- |
| `api/query.py` | `/api` | `POST /api/ask` | Validates input query length (max 2,000 chars) and invokes the 4-stage pipeline; returns `success`, `engine_mode`, `truncated`, SQL, rows, chart spec, insights, and trace. |
| `api/datasets.py` | `/api` | `GET /api/datasets` | Table whitelist validation, bounds-checked pagination (`limit` 1–500, `offset` ≥ 0), column types, and PK/FK metadata; context-managed connection. |
| `api/schema.py` | `/api` | `GET /api/schema` | SQLite PRAGMA introspection of user-facing tables (excludes `query_history`), FK mapping, implicit target-column resolution to parent PK, and bidirectional child/parent lineage (`referenced_by`). |
| `api/dashboard.py` | `/api` | `GET /api/dashboard` | Aggregates business KPIs (revenue, customers, active rate, CSAT) and category/segment distributions with null-safe handling. |
| `api/history.py` | `/api` | `GET /api/history`<br/>`GET /api/history/{id}`<br/>`GET /api/history/{id}/trace`<br/>`GET /api/history/export`<br/>`POST /api/history/import`<br/>`DELETE /api/history` | Bounded listing (`limit` 1–500), per-run retrieval, real or honestly marked reconstructed traces, JSON/CSV export (formula-injection neutralization; `export_version` 1.2), validated/transactional import (≤500 records, ≤5 MB, status enum, UTC timestamps, trace normalization), and truncation. |
| `api/diagnostics.py` | `/api` | `GET /api/diagnostics`<br/>`POST /api/diagnostics/test-llm`<br/>`POST /api/diagnostics/test-pipeline` | System health inspection, SDK availability (`google-genai`), sanitized upstream errors, masked credentials, heuristic fallback verification, and end-to-end 4-stage pipeline audits (excluded from history). |

#### Aggregated REST Endpoints Reference

| Endpoint | Method | Input | Output | Router Module | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `/` | `GET` | None | `HTMLResponse` | `server.py` | Delivers the Single Page Application interface (`Cache-Control: no-store`). |
| `/api/ask` | `POST` | `QueryRequest(query: str)` (`application/json`) | `JSONResponse` | `api/query.py` | Executes the 4-stage reporting pipeline; returns `success`, `engine_mode`, `truncated`, SQL, rows (≤500), chart spec, insights, and trace. |
| `/api/datasets` | `GET` | `table, limit (1–500), offset (≥0)` | `JSONResponse` | `api/datasets.py` | Returns paginated table rows, precomputed row counts, and column metadata (PK/FK flags). |
| `/api/schema` | `GET` | None | `JSONResponse` | `api/schema.py` | Introspects user-facing table structures (excludes `query_history`), primary keys, outgoing FKs, resolved incoming child references (`referenced_by`). |
| `/api/dashboard` | `GET` | None | `JSONResponse` | `api/dashboard.py` | Aggregates business KPIs (revenue, customers, active rate, CSAT) and category/segment distributions. |
| `/api/history` | `GET` | `limit` (1–500, default 100) | `JSONResponse` | `api/history.py` | Retrieves recent query runs from `query_history` in descending ID order. |
| `/api/history/{id}` | `GET` | `history_id: int` | `JSONResponse` | `api/history.py` | Retrieves detailed metrics for an individual query run (404 if missing). |
| `/api/history/{id}/trace` | `GET` | `history_id: int` | `JSONResponse` | `api/history.py` | Returns stored observability trace, or an honestly marked reconstructed trace for legacy rows. |
| `/api/history/export` | `GET` | `format: str` (`json` or `csv`) | `JSONResponse` / `Response` | `api/history.py` | Exports history as JSON bundle (`export_version` 1.2) or CSV with formula-injection neutralization. |
| `/api/history/import` | `POST` | JSON bundle/array/object (`application/json`, ≤5 MB, ≤500 records) | `JSONResponse` | `api/history.py` | Validates records (bounded fields, status enum, UTC timestamp, trace normalization), imports transactionally, dedupes, and reports invalid/duplicate counts. |
| `/api/history` | `DELETE` | None | `JSONResponse` | `api/history.py` | Truncates all records from the `query_history` audit table (same-origin guard). |
| `/api/diagnostics` | `GET` | None | `JSONResponse` | `api/diagnostics.py` | Returns system health, SQLite file size, table counts, integrity status, SDK availability, and masked credentials. |
| `/api/diagnostics/test-llm` | `POST` | None | `JSONResponse` | `api/diagnostics.py` | Sends a live test ping to Google Gemini (or verifies offline engine) with sanitized errors and latency. |
| `/api/diagnostics/test-pipeline`| `POST` | None | `JSONResponse` | `api/diagnostics.py` | Audits all 4 reporting stages against a standardized query without recording history. |

**Request guard middleware:** mutating requests require same-origin (`Origin` allowlist or matching host; `Sec-Fetch-Site: cross-site` rejected); `/api/ask` and `/api/history/import` require `Content-Type: application/json`; heavy endpoints are rate-limited per client (60/min default, 30/min for `/api/ask`, 20/min for diagnostic probes/import).

---

### `agent_pipeline.py`
The orchestration engine responsible for processing natural language questions into validated data products through a closed loop.

| Function / Component | Signature | Responsibility |
| :--- | :--- | :--- |
| `get_db_connection` | `() -> sqlite3.Connection` | Legacy helper delegating to `app_config.get_db()`; new code uses `app_config.db_connection()`. |
| `validate_readonly_sql` | `(sql: str) -> bool` | String-aware token barrier: strips comments and string literals before checking, rejects multi-statements, write/DDL/admin keywords, `PRAGMA` and `pragma_*` functions, and requires leading `SELECT`/`WITH`. `REPLACE()` remains usable as a scalar function. |
| `_query_authorizer` | SQLite authorizer callback | Defense-in-depth engine check: permits only `SELECT`, `READ`, `FUNCTION`, `RECURSIVE`; denies writes, PRAGMA, dangerous functions, internal tables (`sqlite_master`, `sqlite_schema`, `sqlite_sequence`, `query_history`), and `pragma_*`. |
| `generate_sql_llm` | `(user_query, error_context=None, return_telemetry=False)` | **Stage 1 (SQL Architect)**: Uses Gemini if `GEMINI_API_KEY` is set and SDK is installed, validates the returned SQL, and falls back to the semantic template engine on invalid JSON/unreadable output/invalid SQL. Returns raw executable SQL (formatting is display-only). |
| `execute_sql_with_healing` | `(sql_query, user_query, max_retries=1, return_telemetry=False)` | **Stage 2 (SQL Runner & Healer)**: Runs under `PRAGMA query_only = ON`, authorizer, 5-second progress-handler timeout, and a 500-row cap (`truncated` flag); uses a context-managed connection that always closes on errors/retries. |
| `generate_visualization_spec` | `(columns, rows, viz_blueprint=None, user_query="", return_telemetry=False)` | **Stage 3 (Visualizer)**: Profiles types (excluding booleans/IDs), enforces dimension X / numeric Y, returns `chart_type: "none"` when no numeric metric exists, normalizes null labels to `N/A`, sorts date series, truncates to 20 plotted rows with `truncated`/`total_rows` metadata, and generates Chart.js specs. |
| `generate_executive_insights` | `(user_query, columns, rows, sql, return_telemetry=False)` | **Stage 4 (Executive Insights)**: Excludes ID columns from numeric summaries, picks a non-numeric label column, sorts safely across mixed types, formats numbers defensively, validates/normalizes LLM JSON output, and falls back to deterministic heuristics. |
| `run_reporting_agent` | `(user_query: str, record_history: bool = True)` | Main entry point: runs stages 1–4, records history with UTC timestamps and 10-second debounce, and returns `success`, `engine_mode`, `truncated`, SQL, rows, viz, insights, and trace. |

---

### `seed_data.py`
Synthetic data generator using Python's standard library. Reproducible for a supplied `reference_time` (defaults to current UTC); uses a private seeded RNG, enables foreign keys, clamps resolved ticket timestamps to the reference time, enforces documented `CHECK` constraints, and computes sample history insights from the actual seeded rows.

* **Target Tables**:
  * `customers`: 100 records across 3 constraints-validated segments (Enterprise, Mid-Market, SMB) and 4 regions (North America, Europe, APAC, LATAM).
  * `products`: 8 software product lines across Analytics, Reporting, Automation, and Storage categories with unit pricing and margins.
  * `orders`: 350 transactions with quantity, unit prices, discounts, totals, and payment statuses (with `CHECK` constraints).
  * `support_tickets`: 120 customer support cases with priority levels, statuses, non-future resolution timestamps, and CSAT scores (1–5).
  * `query_history`: 2 seeded sample runs whose `summary_insights` are derived from executing the seeded data and whose `observability_trace` remains empty (legacy reconstruction path).

---

## 4. Frontend Architecture & Subsystems (`templates/` & `static/`)

The frontend is cleanly decoupled from Python backend logic into dedicated web assets:
* **`templates/index.html`**: Semantic HTML structure featuring 6 integrated viewers, accessibility attributes (`role="tab"`, `aria-selected`, dialog semantics), SVG icons, and **no inline event handlers or inline scripts** — every action uses `data-action` delegation so CSP `script-src 'self'` is enforced.
* **`static/css/styles.css`**: Complete design system with CSS custom properties, 4 cyclic themes, adaptive custom scrollbars, data-dense cards, responsive grids, and typography.
* **`static/js/app.js`**: Vanilla JS SPA controller: safe DOM rendering (escaped HTML helpers / `textContent`), delegated click handling, pure single-pass SQL highlighter, sequential request-token race protection, Chart.js lifecycle management, relational lineage chips, history import/export, and real-time diagnostics. Insights and toast messages are rendered without raw HTML injection; CSV exports neutralize formula-leading cells.
* **`static/js/vendor/chart.umd.min.js`**: Self-hosted pinned Chart.js 4.4.7 with SRI hash in the HTML (no third-party runtime CDN dependency).

### 1. Natural Language Query Interface (`#tab-ask`)
* **State Management**: Tracks input value, execution status, sequential request token (`activeQuerySeq`), local `AbortController`, pending clear timer, active query results, and Chart.js instance.
* **Response Handling**: Verifies `res.ok` and `data.success`; distinguishes validation/server errors from pipeline failures; displays `truncated` metadata when result or chart rows are capped.
* **AI-Grounded Visualization Engine**:
  * **Stage 1 Dual Intent**: The LLM determines both the SQLite query and the `visualization` blueprint (recommended chart type, X-axis dimension column, Y-axis metric column, human-readable axis titles, and reasoning).
  * **Stage 3 Axis Grounding & Validation**: `generate_visualization_spec()` profiles column data types (numeric excluding booleans, temporal, categorical, primary keys) to guarantee independent dimensions appear on the X-axis and quantitative measures appear on the Y-axis; returns `none` when no numeric metric exists.
  * **Interactive Chart Type Switcher**: Real-time pill buttons (`[Bar] [Line] [Doughnut]`) allow users to switch the active visualization representation on demand without re-querying the database; original orientation is preserved when returning to Bar.
  * **Explicit Axis Scale Titles**: Configures Chart.js `scales.x.title` and `scales.y.title` for crystal-clear readability; shows a truncation note when only the first 20 plotted rows are displayed.
* **In-Field Clear (`✕`)**: Instantly clears text input without losing results.
* **Header Clear Workspace**: Resets input, hides results card, destroys Chart.js instance, and aborts in-flight requests.
* **Request Cancellation**: Uses standard `AbortController` to cancel long-running HTTP fetches when the user clears or navigates away.
* **Keyboard Navigation**: `Enter` triggers submission; `Escape` clears active query or resets workspace.

### 2. Data Sets Explorer (`#tab-datasets`)
* **Interactive Table Pills**: Replaces traditional select dropdowns with pill buttons displaying live row count badges (e.g. `customers (100)`, `orders (350)`).
* **Rich Column Headers**: Displays column names alongside badges for `PK` (Primary Key) and `FK` (Foreign Key), plus data types (`INTEGER`, `TEXT`, `REAL`).
* **Active Table Banner**: Shows active table, total row count, column count, and primary key at a glance.
* **Client-Side Search**: Instant in-memory text filtering across displayed table rows.
* **CSV Export**: Direct client-side CSV download of the currently loaded/filtered rows (dataset loads `limit=500`), with formula-injection neutralization; the button tooltip clarifies the exported scope.

### 3. Metadata & Schema Lineage Viewer (`#tab-schema`)
* **Structured Schema Tables**: Renders all entity column definitions in a normalized relational table format (`#`, `Column Name`, `Data Type`, `Key / Constraint`, `Nullability`, `Default Value`, `Relational Lineage`), aligning with standard database administration and schema exploration standards.
* **Bidirectional Lineage**: Cross-references outgoing foreign keys (`child -> parent`) and incoming references (`parent -> children`), visually represented as color-coded relation chips (`.relation-chip.child-to-parent` and `.relation-chip.parent-to-children`) both in the relational connectivity panel and inline within each column row.

### 4. Executive Dashboard (`#tab-dashboard`)
* **KPI Metric Cards**: Real-time business numbers (Total Revenue, Total Customers, Active Rate %, Average CSAT).
* **Category Revenue Chart**: Horizontal/vertical bar chart of sales by product category.
* **Customer Distribution Chart**: Doughnut chart breaking down customer tiers.

### 5. Audit Trail & History Viewer (`#tab-history`)
* **Chronological Table & Responsive Text Wrapping**: Displays run ID, query (wrapped cleanly with `.history-query-cell` without horizontal clipping), status badge, latency (ms), rows, summary insights, and timestamp.
* **Pipeline Observability & Trace Action**: Each historical record provides a dedicated **Trace** action button (`openObservabilityModal(historyId)`) allowing deep inspection of prompt telemetry, raw LLM outputs, metrics, and agent handoffs.
* **Anti-Duplicate History Protection**:
  * 10-second debounce in `run_reporting_agent()` updates recent identical queries rather than polluting the database; timestamps are UTC-normalized so the comparison behaves consistently across timezones.
  * Diagnostic test runs (`/api/diagnostics/test-pipeline`) pass `record_history=False` to isolate test runs from user audit logs.
  * Import deduplication skips already-recorded `(user_query, created_at)` tuples; invalid records are skipped and counted separately.
* **Export Engine**:
  * `exportHistoryJSON()`: Downloads all runs as a formatted JSON bundle (`export_version` 1.2).
  * `exportHistoryCSV()`: Fetches and downloads query runs in CSV format (with error handling).
  * `downloadSingleRunJSON(id)`: Exports an individual run for sharing or auditing.
* **Import Engine**:
  * `handleHistoryFileImport(event)`: Validates file size (≤5 MB), reads uploaded `.json` files via `FileReader`, submits them with `application/json` to `/api/history/import`, and refreshes the view.
* **Re-Run Action**: Transcribes any historical query back into the Ask Question input and automatically switches tabs.

### 6. Multi-Agent Observability & Trace Inspector (`#observabilityModal`)
* **Glass-Box Telemetry**: End-to-end auditability into what happened at each level of the 4-stage pipeline.
* **Interactive Navigation**:
  * **Stage Tabs (Focused View)**: Allows dedicated inspection of Stage 1 (Text-to-SQL), Stage 2 (Execution & Guardrails), Stage 3 (Visualization Specialist), or Stage 4 (Executive Insights).
  * **All Stages (Waterfall View)**: Renders the continuous end-to-end execution sequence with visual handoff flow connectors (`Stage N ➔ Stage N+1`).
* **Stage Telemetry Components**:
  * **Prompt Sent to AI / Engine Input**: Shows exact prompt text and schema context injected, with one-click "Copy Prompt".
  * **Raw AI Output / Direct LLM Response**: Unfiltered LLM output or deterministic rule evaluation, with one-click "Copy Response".
  * **Structured Output Artifact**: Audited SQL syntax (with syntax highlighting tokens), execution metric cards, chart specification, or executive briefing cards.
  * **Downstream Agent Handoff**: Explains explicitly what data was passed and how the downstream agent consumed it.
* **Legacy Run Synthesizer**: Generates reconstructed trace payloads that are explicitly marked `is_reconstructed: true` with a reconstruction notice; unavailable prompt/model/latency fields are reported as “Not recorded” rather than invented. All trace fields are HTML-escaped and SQL highlighting is side-effect free (does not overwrite the live query copy buffer).

### 7. System & API Diagnostics (`#tab-diagnostics`)
* **Header Status Pill**: Real-time status badge in the header (`🟢 Gemini LLM Active`, `🟡 Gemini Key (SDK Missing)`, or `🟡 Mode: Offline Heuristics`).
* **3-Card Diagnostic Grid**:
  * **LLM Engine**: Mode, target model (`gemini-3.1-flash-lite`), SDK availability, masked key, handshake status, and ping latency; upstream errors are sanitized/redacted.
  * **SQLite Database**: File size, path, `PRAGMA quick_check` result, and table record counts.
  * **Server Runtime**: Host, port, Python version, host OS, and process state; port badge reflects the configured port.
* **Live Verification Console**: Terminal log box with timestamped event logging (`[INFO]`, `[SUCCESS]`, `[WARN]`, `[ERROR]`), scroll-to-bottom, and copy-to-clipboard functionality.

### 8. Cyclic Theme System
* **4 Themes**:
  1. `Dark Obsidian` (Default dark theme with deep slate tones and blue accents).
  2. `Midnight Cyber` (High-contrast dark theme with cyan/neon accents).
  3. `Clean Light` (Professional light theme with crisp borders and blue highlights).
  4. `Warm Paper` (Soft editorial theme with warm parchment tones and amber accents).
* **Dynamic Adaptation**:
  * Native adaptive scrollbars (`scrollbar-color` and `::-webkit-scrollbar`).
  * Chart.js tick, grid, and legend colors dynamically update on theme cycle.
  * Active theme selection is persisted in browser `localStorage`.

---

## 5. Execution Sequences

### 1. Natural Language Query Execution
```mermaid
sequenceDiagram
    autonumber
    actor User as Business User
    participant UI as Browser SPA
    participant Server as FastAPI (server.py)
    participant Agent as Pipeline (agent_pipeline.py)
    participant DB as SQLite (reporting_agent.db)

    User->>UI: Enters natural language question
    UI->>Server: POST /api/ask { query }
    Server->>Agent: run_reporting_agent(query)
    Agent->>Agent: Stage 1: Generate SQL (LLM or Semantic Rule)
    Agent->>DB: Stage 2: Execute SQL Query
    alt Execution Error
        DB-->>Agent: Returns SQLite Error Traceback
        Agent->>Agent: Self-Healing: Repair Query with Error Context
        Agent->>DB: Re-execute Repaired Query
    end
    DB-->>Agent: Raw Tabular Result Set (Rows, Columns)
    Agent->>Agent: Stage 3: Generate Chart.js Visualization Spec
    Agent->>Agent: Stage 4: Synthesize Headline, Takeaways & Recommendation
    Agent->>DB: Record Execution in query_history Table
    Agent-->>Server: Return Unified Intelligence Payload
    Server-->>UI: 200 OK JSON (SQL + Stats + Chart + Insights)
    UI-->>User: Renders Visualizer, Executive Insights & Data Table
```

### 2. API Diagnostics & Verification Probe
```mermaid
sequenceDiagram
    autonumber
    actor User as Admin / Developer
    participant UI as Diagnostics Viewer
    participant Server as FastAPI (server.py)
    participant Gemini as Google Gemini API

    User->>UI: Clicks "Ping & Verify API"
    UI->>Server: POST /api/diagnostics/test-llm
    alt GEMINI_API_KEY Configured
        Server->>Gemini: generate_content(model="gemini-3.1-flash-lite", contents="Respond with 'PONG'")
        Gemini-->>Server: "PONG" (HTTP 200)
        Server-->>UI: { success: true, mode: "gemini", latency_ms: 1240.5, response: "PONG" }
    else GEMINI_API_KEY Not Configured
        Server-->>UI: { success: true, mode: "heuristic", latency_ms: 0.5, message: "Offline Heuristics Active" }
    end
    UI->>UI: Updates LLM status card, logs result in Live Console, displays toast
```

### 3. History Export and Cross-Instance Import
```mermaid
sequenceDiagram
    autonumber
    actor User as Analyst
    participant InstanceA as ReportAgent (Machine A)
    participant Disk as Local File (reportagent_history.json)
    participant InstanceB as ReportAgent (Machine B)

    User->>InstanceA: Clicks "Download JSON"
    InstanceA->>InstanceA: GET /api/history/export?format=json
    InstanceA-->>Disk: Saves reportagent_history_YYYYMMDD_HHMMSS.json
    User->>InstanceB: Opens History Viewer on Machine B
    User->>InstanceB: Clicks "Import JSON" & selects file
    InstanceB->>InstanceB: POST /api/history/import (JSON payload)
    InstanceB->>InstanceB: Validates and inserts records into local query_history
    InstanceB-->>User: Success toast: "Successfully imported N query history runs"
```

---

## 6. Database Schema (SQLite)

The local SQLite database (`data/reporting_agent.db`) defines 5 relational tables:

```sql
-- Customers Table
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    segment TEXT NOT NULL CHECK(segment IN ('Enterprise', 'Mid-Market', 'SMB')),
    region TEXT NOT NULL CHECK(region IN ('North America', 'Europe', 'APAC', 'LATAM')),
    plan_tier TEXT NOT NULL CHECK(plan_tier IN ('Free', 'Pro', 'Enterprise')),
    monthly_spend REAL DEFAULT 0.0 CHECK(monthly_spend >= 0),
    signup_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'churned', 'suspended'))
);

-- Products Table
CREATE TABLE products (
    product_id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL CHECK(category IN ('Analytics', 'Reporting', 'Automation', 'Storage')),
    unit_price REAL NOT NULL CHECK(unit_price >= 0),
    cost REAL NOT NULL CHECK(cost >= 0),
    is_active INTEGER DEFAULT 1 CHECK(is_active IN (0, 1))
);

-- Orders Table
CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    order_date TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price REAL NOT NULL CHECK(unit_price >= 0),
    discount_percent REAL DEFAULT 0.0 CHECK(discount_percent BETWEEN 0 AND 1),
    total_amount REAL NOT NULL CHECK(total_amount >= 0),
    payment_status TEXT NOT NULL CHECK(payment_status IN ('completed', 'pending', 'failed', 'refunded')),
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

-- Support Tickets Table
CREATE TABLE support_tickets (
    ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    category TEXT NOT NULL CHECK(category IN ('Billing', 'Technical', 'Feature Request', 'Onboarding')),
    priority TEXT NOT NULL CHECK(priority IN ('Low', 'Medium', 'High', 'Urgent')),
    status TEXT NOT NULL CHECK(status IN ('open', 'resolved', 'closed')),
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    csat_score INTEGER CHECK(csat_score IS NULL OR csat_score BETWEEN 1 AND 5),
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

-- Query History Audit Table (timestamps stored as UTC 'YYYY-MM-DD HH:MM:SS')
CREATE TABLE query_history (
    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_query TEXT NOT NULL,
    generated_sql TEXT NOT NULL,
    execution_status TEXT NOT NULL,
    execution_time_ms REAL NOT NULL,
    row_count INTEGER DEFAULT 0,
    summary_insights TEXT,
    created_at TEXT NOT NULL,
    observability_trace TEXT
);
```

---

## 7. Dependencies

### Runtime Dependencies (`requirements.txt`)
* **`fastapi>=0.110.0,<1.0.0`**: High-performance ASGI framework.
* **`uvicorn>=0.28.0,<1.0.0`**: Production-ready ASGI web server.
* **`pydantic>=2.0.0,<3.0.0`**: Type enforcement and request model parsing.
* **`python-dotenv>=1.0.0,<2.0.0`**: Configuration loading from `.env`.
* **`aiofiles>=23.0.0,<25.0.0`**: Asynchronous file handling for static asset streaming.
* **`sqlparse>=0.5.0,<1.0.0`**: SQL display formatting and token-aware guardrail support (required at startup).

### Optional Dependencies (`requirements-llm.txt`)
* **`google-genai>=1.0.0`**: Google DeepMind Gemini SDK. Required only when `GEMINI_API_KEY` is configured; without it the app runs on the offline heuristic engine and diagnostics reports `sdk_installed: false`.

### Development Dependencies (`requirements-dev.txt`)
* **`pytest>=8.0.0`**, **`httpx>=0.27.0`**, **`ruff>=0.6.0`**: Test runner, HTTP client for FastAPI `TestClient`, and linter.

### Standard Library & Frontend
* **`sqlite3`**: Zero-configuration embedded SQL database (standard library).
* **`Chart.js 4.4.7`**: Vendored at `static/js/vendor/chart.umd.min.js` with SRI hash in `templates/index.html` (no third-party CDN script at runtime).

### Testing & CI
* `pytest` (configured in `pyproject.toml`, `testpaths = ["tests"]`) covers security validation, seed integrity, pipeline stages, API contracts, and frontend asset invariants (no inline handlers, hardened CSP, vendored Chart.js).
* `.github/workflows/ci.yml` runs `ruff check .` and `pytest` on push/PR with Python 3.12.
