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
│   └── pull_request_template.md
│── api/                           # Modular FastAPI REST API domain routers
│   ├── __init__.py                # Aggregated api_router
│   ├── dashboard.py               # GET /api/dashboard KPI aggregations
│   ├── datasets.py                # GET /api/datasets paginated tables & metadata
│   ├── diagnostics.py             # Diagnostic health probes & pipeline testing
│   ├── history.py                 # Query audit history CRUD, JSON/CSV export & import
│   ├── query.py                   # POST /api/ask 4-stage pipeline execution
│   └── schema.py                  # GET /api/schema introspection & parent/child lineage
│── core/                          # Application core configurations & security
│   ├── __init__.py                # Public core module exports
│   ├── config.py                  # Path constants, environment, and DB provider
│   └── security.py                # Security headers, key masking & favicon
│── data/
│   ├── .gitkeep                   # Tracks the directory in Git
│   └── reporting_agent.db         # Local SQLite database (auto-seeded)
│── docs/                          # Architectural specifications & ideation blueprints
│   ├── architecture_blueprint.md  # Detailed system architecture & blueprint
│   └── seed_prompt.md             # Original project concept & seed specification
│── static/                        # Dedicated frontend assets
│   ├── css/
│   │   └── styles.css             # Cyclic themes, layout, cards, adaptive scrollbars
│   ├── js/
│   │   └── app.js                 # SPA client, Chart.js managers, lineage chips, diagnostics
│   └── favicon.svg                # Standalone SVG favicon
│── templates/                     # Semantic HTML templates
│   └── index.html                 # Single Page Application HTML markup
│── .env.example                   # Baseline environment variables template
│── .gitignore                     # Repository ignore rules
│── agent_pipeline.py              # 4-stage pipeline: SQL synthesis, healing, viz, insights
│── seed_data.py                   # Standard-library SQLite database seeder
│── server.py                      # Streamlined FastAPI application entry point (<70 lines)
│── run.bat                        # Windows pre-flight and launch script
│── requirements.txt               # Application dependencies (FastAPI, Uvicorn, Aiofiles)
│── LICENSE                        # GNU General Public License v3.0
│── README.md                      # Public project documentation
│── CONTRIBUTING.md                # Contributor guide and PR process
│── CODE_OF_CONDUCT.md             # Contributor Covenant standards
│── SECURITY.md                    # Vulnerability reporting and support policy
└── DESIGN_PHILOSOPHY.md           # Rationale, design principles, and trade-offs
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
The lightweight application entry point (<70 lines). It instantiates the FastAPI application, mounts static assets, serves the Single Page Application (`templates/index.html`), mounts the aggregated `api_router`, and applies security headers via middleware.

| Component | Responsibility |
| :--- | :--- |
| `FastAPI(...)` | Initializes the ASGI app with metadata and title. |
| `StaticFiles(directory=STATIC_DIR)` | Mounts `/static` for CSS, JS, and image assets. |
| `@app.middleware("http")` | Applies strict defense-in-depth security headers to every response via `apply_security_headers()`. |
| `@app.get("/")` | Serves `templates/index.html` as the SPA frontend. |
| `@app.get("/favicon.ico")` | Returns SVG favicon with `image/svg+xml` content-type. |
| `app.include_router(api_router)` | Mounts all modular API domain routes under `/api`. |

---

### `core/` Package (Configuration & Security)

#### `core/config.py`
Centralized application configuration, path resolution, environment loading, and thread-safe database connections.

| Symbol | Signature / Type | Description |
| :--- | :--- | :--- |
| `BASE_DIR`, `DATA_DIR` | `Path` | Absolute paths to root and `data/` directory. |
| `TEMPLATES_DIR`, `STATIC_DIR` | `Path` | Absolute paths to HTML templates and static web assets. |
| `DB_PATH` | `Path` | Path to `reporting_agent.db`. |
| `HOST`, `PORT` | `str`, `int` | Network host (`127.0.0.1`) and listening port (`8096`). |
| `GEMINI_API_KEY`, `LLM_MODEL` | `Optional[str]`, `str` | Gemini API credentials and model name (`gemini-3.1-flash-lite`). |
| `get_db()` | `() -> sqlite3.Connection` | Provides an SQLite connection with `sqlite3.Row` factory. |

#### `core/security.py`
Defensive HTTP headers, Safe Credentials Protocol implementations, and favicon definitions.

| Function / Symbol | Signature / Type | Description |
| :--- | :--- | :--- |
| `apply_security_headers` | `(response: Response) -> Response` | Injects 5 defense-in-depth headers (`X-Content-Type-Options`, `X-Frame-Options`, `X-XSS-Protection`, `Referrer-Policy`, and strict `Content-Security-Policy`). |
| `mask_api_key` | `(key: Optional[str]) -> str` | Masks API secrets (`AQ.A...Pecg`) to prevent token leakage in UI or logs. |
| `FAVICON_SVG` | `str` | Vector SVG string of the ReportAgent brand icon. |

---

### `api/` Package (Domain REST Routers)

All endpoints are organized into modular, single-responsibility routers aggregated into `api_router` (`api/__init__.py`):

| Router Module | Mount Prefix | Endpoints Exposed | Domain Responsibility |
| :--- | :--- | :--- | :--- |
| `api/query.py` | `/api` | `POST /api/ask` | Validates input query length (max 2,000 chars) and invokes the 4-stage reporting pipeline. |
| `api/datasets.py` | `/api` | `GET /api/datasets` | Table whitelist validation, bounds-checked pagination (`limit` 1–500, `offset` $\ge 0$), column types, and PK/FK metadata. |
| `api/schema.py` | `/api` | `GET /api/schema` | SQLite PRAGMA table introspection, foreign key mapping, and bidirectional child/parent lineage generation (`referenced_by`). |
| `api/dashboard.py` | `/api` | `GET /api/dashboard` | Aggregates business KPIs (revenue, customers, active rate, CSAT) and category distributions. |
| `api/history.py` | `/api` | `GET /api/history`<br/>`GET /api/history/{id}`<br/>`GET /api/history/export`<br/>`POST /api/history/import`<br/>`DELETE /api/history` | Query audit trail retrieval, per-run inspections, JSON/CSV exports, batch-capped imports ($\le 500$ records), and table truncation. |
| `api/diagnostics.py` | `/api` | `GET /api/diagnostics`<br/>`POST /api/diagnostics/test-llm`<br/>`POST /api/diagnostics/test-pipeline` | System health inspection, live Gemini latency ping / heuristic fallback verification, and end-to-end 4-stage pipeline audits. |

#### Aggregated REST Endpoints Reference

| Endpoint | Method | Input | Output | Router Module | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `/` | `GET` | None | `HTMLResponse` | `server.py` | Delivers the Single Page Application interface. |
| `/api/ask` | `POST` | `QueryRequest(query: str)` | `JSONResponse` | `api/query.py` | Executes the 4-stage reporting pipeline for a natural language question. |
| `/api/datasets` | `GET` | `table, limit, offset` | `JSONResponse` | `api/datasets.py` | Returns paginated table rows, precomputed row counts, and column metadata (PK/FK flags). |
| `/api/schema` | `GET` | None | `JSONResponse` | `api/schema.py` | Introspects table structures, primary keys, outgoing foreign keys, and computed incoming child references (`referenced_by`). |
| `/api/dashboard` | `GET` | None | `JSONResponse` | `api/dashboard.py` | Aggregates business KPIs (revenue, customers, active rate, CSAT) and category distributions. |
| `/api/history` | `GET` | `limit` (default 100) | `JSONResponse` | `api/history.py` | Retrieves recent query runs from `query_history` in descending chronological order. |
| `/api/history/{id}` | `GET` | `history_id: int` | `JSONResponse` | `api/history.py` | Retrieves detailed metrics for an individual query run. |
| `/api/history/export` | `GET` | `format: str` (`json` or `csv`) | `JSONResponse` / `Response` | `api/history.py` | Exports all query history runs as a structured JSON bundle with metadata or as CSV. |
| `/api/history/import` | `POST` | `JSON body` | `JSONResponse` | `api/history.py` | Validates and imports history runs (supporting bundles or arrays) into SQLite. |
| `/api/history` | `DELETE` | None | `JSONResponse` | `api/history.py` | Truncates all records from the `query_history` audit table. |
| `/api/diagnostics` | `GET` | None | `JSONResponse` | `api/diagnostics.py` | Returns system health, SQLite file size, table counts, integrity status, and masked credentials. |
| `/api/diagnostics/test-llm` | `POST` | None | `JSONResponse` | `api/diagnostics.py` | Sends a live test ping to Google Gemini (or verifies offline engine) and measures latency. |
| `/api/diagnostics/test-pipeline`| `POST` | None | `JSONResponse` | `api/diagnostics.py` | Audits all 4 reporting stages against a standardized query, verifying end-to-end functionality. |

---

### `agent_pipeline.py`
The orchestration engine responsible for processing natural language questions into validated data products through a closed loop.

| Function / Component | Signature | Responsibility |
| :--- | :--- | :--- |
| `get_db_connection` | `() -> sqlite3.Connection` | Establishes a connection to the SQLite database with `sqlite3.Row` row factories. |
| `validate_readonly_sql` | `(sql: str) -> bool` | Enforces strict AST/regex security checks ensuring only read-only `SELECT` or `WITH` queries execute. Blocks `DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, etc. |
| `generate_sql_llm` | `(user_query: str, error_context: Optional[str]) -> str` | **Stage 1 (SQL Architect)**: Uses Gemini 3.1 Flash Lite if `GEMINI_API_KEY` is present; otherwise triggers the semantic query template engine. |
| `execute_sql_with_healing` | `(sql_query: str, user_query: str, max_retries: int) -> Dict[str, Any]` | **Stage 2 (SQL Runner & Healer)**: Executes SQL against SQLite, measures execution latency in ms, and catches syntax errors to trigger self-healing retry prompts. |
| `generate_visualization_spec` | `(columns: List[str], rows: List[Dict]) -> Dict[str, Any]` | **Stage 3 (Visualizer)**: Inspects data shapes, numeric distributions, and dimensional cardinality to generate Chart.js specifications (Bar, Line, Doughnut). |
| `generate_executive_insights` | `(user_query, columns, rows, sql) -> Dict[str, Any]` | **Stage 4 (Executive Insights)**: Derives a quantifiable headline, key findings, and an operational strategic recommendation. |
| `run_reporting_agent` | `(user_query: str) -> Dict[str, Any]` | Main pipeline entry point: executes stages 1 through 4, logs the run into `query_history`, and returns the unified payload. |

---

### `seed_data.py`
Deterministic synthetic data generator using Python's standard library.

* **Target Tables**:
  * `customers`: 100 records across 3 tiers (Enterprise, Mid-Market, SMB) and 4 regions (North America, Europe, APAC, LATAM).
  * `products`: 8 software product lines across Analytics, Reporting, Automation, and Storage categories with unit pricing and margins.
  * `orders`: 350 transactions with quantity, unit prices, discounts, and payment statuses.
  * `support_tickets`: 120 customer support cases with priority levels and CSAT scores (1–5).
  * `query_history`: Initial seeded audit trail entries.

---

## 4. Frontend Architecture & Subsystems (`templates/` & `static/`)

The frontend is cleanly decoupled from Python backend logic into dedicated web assets:
* **`templates/index.html`**: Pure semantic HTML structure featuring 6 integrated viewers, accessibility tags, SVG icons, and zero inline CSS or JS scripts.
* **`static/css/styles.css`**: Complete design system with CSS custom properties (`--bg-primary`, `--accent`, etc.), 4 cyclic themes, adaptive custom scrollbars, data-dense cards, responsive grids, and typography.
* **`static/js/app.js`**: Pure vanilla JavaScript Single Page Application controller handling active tabs, Chart.js lifecycle management, relational lineage chips, history import/export, and real-time diagnostics.

### 1. Natural Language Query Interface (`#tab-ask`)
* **State Management**: Tracks input value, execution status, active query results, and live Chart.js instance.
* **AI-Grounded Visualization Engine**:
  * **Stage 1 Dual Intent**: The LLM determines both the SQLite query and the `visualization` blueprint (recommended chart type, X-axis dimension column, Y-axis metric column, human-readable axis titles, and reasoning).
  * **Stage 3 Axis Grounding & Validation**: `generate_visualization_spec()` profiles column data types (numeric, temporal, categorical, primary keys) to guarantee independent dimensions appear on the X-axis and quantitative measures appear on the Y-axis.
  * **Interactive Chart Type Switcher**: Real-time pill buttons (`[Bar] [Line] [Doughnut]`) allow users to switch the active visualization representation on demand without re-querying the database.
  * **Explicit Axis Scale Titles**: Configures Chart.js `scales.x.title` and `scales.y.title` for crystal-clear readability.
* **In-Field Clear (`✕`)**: Instantly clears text input without losing results.
* **Header Clear Workspace**: Resets input, hides results card, destroys Chart.js instance, and aborts in-flight requests.
* **Request Cancellation**: Uses standard `AbortController` to cancel long-running HTTP fetches when the user clears or navigates away.
* **Keyboard Navigation**: `Enter` triggers submission; `Escape` clears active query or resets workspace.

### 2. Data Sets Explorer (`#tab-datasets`)
* **Interactive Table Pills**: Replaces traditional select dropdowns with pill buttons displaying live row count badges (e.g. `customers (100)`, `orders (350)`).
* **Rich Column Headers**: Displays column names alongside badges for `PK` (Primary Key) and `FK` (Foreign Key), plus data types (`INTEGER`, `TEXT`, `REAL`).
* **Active Table Banner**: Shows active table, total row count, column count, and primary key at a glance.
* **Client-Side Search**: Instant in-memory text filtering across displayed table rows.
* **CSV Export**: Direct client-side CSV download of visible dataset records.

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
  * 10-second debounce in `run_reporting_agent()` updates recent identical queries rather than polluting the database.
  * Diagnostic test runs (`/api/diagnostics/test-pipeline`) pass `record_history=False` to isolate test runs from user audit logs.
  * Import deduplication skips already-recorded `(user_query, created_at)` tuples.
* **Export Engine**:
  * `exportHistoryJSON()`: Downloads all runs as a formatted JSON bundle with metadata.
  * `exportHistoryCSV()`: Downloads query runs in CSV format.
  * `downloadSingleRunJSON(id)`: Exports an individual run for sharing or auditing.
* **Import Engine**:
  * `handleHistoryFileImport(event)`: Reads uploaded `.json` files via `FileReader`, submits them to `/api/history/import`, and refreshes the view.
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
* **Legacy Run Synthesizer**: Generates retroactive, deterministic trace payloads for historical runs recorded prior to schema migration.

### 6. System & API Diagnostics (`#tab-diagnostics`)
* **Header Status Pill**: Real-time status badge in the header (`🟢 Gemini LLM Active` or `🟡 Mode: Offline Heuristics`).
* **3-Card Diagnostic Grid**:
  * **LLM Engine**: Mode, target model (`gemini-3.1-flash-lite`), masked key, handshake status, and ping latency.
  * **SQLite Database**: File size, path, `PRAGMA quick_check` result, and table record counts.
  * **Server Runtime**: Host, port, Python version, host OS, and process state.
* **Live Verification Console**: Terminal log box with timestamped event logging (`[INFO]`, `[SUCCESS]`, `[WARN]`, `[ERROR]`), scroll-to-bottom, and copy-to-clipboard functionality.

### 7. Cyclic Theme System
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
    segment TEXT CHECK(segment IN ('Enterprise', 'Mid-Market', 'SMB')),
    region TEXT CHECK(region IN ('North America', 'Europe', 'APAC', 'LATAM')),
    plan_tier TEXT CHECK(plan_tier IN ('Free', 'Pro', 'Enterprise')),
    monthly_spend REAL DEFAULT 0.0,
    signup_date TEXT NOT NULL,
    status TEXT CHECK(status IN ('active', 'churned', 'suspended')) DEFAULT 'active'
);

-- Products Table
CREATE TABLE products (
    product_id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_name TEXT NOT NULL,
    category TEXT CHECK(category IN ('Analytics', 'Reporting', 'Automation', 'Storage')),
    unit_price REAL NOT NULL,
    cost REAL NOT NULL,
    is_active INTEGER DEFAULT 1
);

-- Orders Table
CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER REFERENCES customers(customer_id),
    product_id INTEGER REFERENCES products(product_id),
    order_date TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    discount_percent REAL DEFAULT 0.0,
    total_amount REAL NOT NULL,
    payment_status TEXT CHECK(payment_status IN ('completed', 'pending', 'failed', 'refunded'))
);

-- Support Tickets Table
CREATE TABLE support_tickets (
    ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER REFERENCES customers(customer_id),
    category TEXT CHECK(category IN ('Billing', 'Technical', 'Feature Request', 'Onboarding')),
    priority TEXT CHECK(priority IN ('Low', 'Medium', 'High', 'Urgent')),
    status TEXT CHECK(status IN ('open', 'resolved', 'closed')),
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    csat_score INTEGER CHECK(csat_score BETWEEN 1 AND 5)
);

-- Query History Audit Table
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
* **`fastapi>=0.110.0`**: High-performance ASGI framework.
* **`uvicorn>=0.28.0`**: Production-ready ASGI web server.
* **`pydantic>=2.0.0`**: Type enforcement and request model parsing.
* **`python-dotenv>=1.0.0`**: Configuration loading from `.env`.
* **`aiofiles>=23.0.0`**: Asynchronous file handling required for FastAPI static asset streaming.

### Optional & Standard Library
* **`sqlite3`**: Zero-configuration embedded SQL database (standard library).
* **`google-genai`**: Google DeepMind Gemini SDK (standard when `GEMINI_API_KEY` is present).
* **`Chart.js`**: Frontend charting library loaded via CDN with zero build tooling required.
