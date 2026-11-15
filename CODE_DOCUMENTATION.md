# Code Documentation: ReportAgent

This document provides a comprehensive technical guide to the codebase, component architecture, data flow, API endpoints, and runtime mechanics of the **ReportAgent** framework.

> **Made by &bull; Developed by Krishna Kanth B, along with Gemini AI.**

---

## 1. File & Directory Structure

```
reporting-agents/
│── data/
│   ├── .gitkeep                   # Tracks the directory in Git
│   └── reporting_agent.db         # Local SQLite database (auto-seeded)
│── .env.example                   # Baseline environment variables template
│── .gitignore                     # Repository ignore rules
│── agent_pipeline.py              # 4-stage pipeline: SQL synthesis, healing, viz, insights
│── seed_data.py                   # Standard-library SQLite database seeder
│── server.py                      # FastAPI web server, REST API, and SPA frontend
│── run.bat                        # Windows pre-flight and launch script
│── requirements.txt               # Application dependencies
│── ds.md                          # Initial system design and execution blueprint
│── LICENSE                        # GNU General Public License v3.0
│── README.md                      # Public project documentation
│── CONTRIBUTING.md                # Contributor guide and PR process
│── CODE_OF_CONDUCT.md             # Contributor Covenant standards
│── SECURITY.md                    # Vulnerability reporting and support policy
└── DESIGN_PHILOSOPHY.md           # Rationale, design principles, and trade-offs
```

---

## 2. High-Level Architecture

ReportAgent is structured as a decoupled, event-driven intelligence system combining an autonomous analytical pipeline with an interactive browser interface:

```mermaid
graph TD
    Client["Browser SPA Client<br/>(6 Viewers + Theme Engine)"]
    API["FastAPI REST Server<br/>(server.py)"]
    Pipeline["4-Stage Agent Pipeline<br/>(agent_pipeline.py)"]
    DB[(SQLite Storage<br/>data/reporting_agent.db)]
    Gemini["Google Gemini API<br/>(Optional via google-genai)"]

    Client -->|HTTP GET/POST/DELETE| API
    API -->|Direct Queries / Schema Pragma| DB
    API -->|run_reporting_agent| Pipeline
    API -->|Live Probes / Verification| Gemini
    Pipeline -->|Prompt + Schema RAG| Gemini
    Pipeline -->|Execute SELECT Queries| DB
    Pipeline -->|Audit Logging| DB
    Pipeline -->|Unified Intelligence Payload| API
    API -->|JSON Response| Client
```

---

## 3. Core Modules & Function Reference

### `agent_pipeline.py`
The orchestration engine responsible for processing natural language questions into validated data products through a closed loop.

| Function / Component | Signature | Responsibility |
| :--- | :--- | :--- |
| `get_db_connection` | `() -> sqlite3.Connection` | Establishes a connection to the SQLite database with `sqlite3.Row` row factories. |
| `validate_readonly_sql` | `(sql: str) -> bool` | Enforces strict AST/regex security checks ensuring only read-only `SELECT` or `WITH` queries execute. Blocks `DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, etc. |
| `generate_sql_llm` | `(user_query: str, error_context: Optional[str]) -> str` | **Stage 1 (SQL Architect)**: Uses Gemini 2.5 Flash if `GEMINI_API_KEY` is present; otherwise triggers the semantic query template engine. |
| `execute_sql_with_healing` | `(sql_query: str, user_query: str, max_retries: int) -> Dict[str, Any]` | **Stage 2 (SQL Runner & Healer)**: Executes SQL against SQLite, measures execution latency in ms, and catches syntax errors to trigger self-healing retry prompts. |
| `generate_visualization_spec` | `(columns: List[str], rows: List[Dict]) -> Dict[str, Any]` | **Stage 3 (Visualizer)**: Inspects data shapes, numeric distributions, and dimensional cardinality to generate Chart.js specifications (Bar, Line, Doughnut). |
| `generate_executive_insights` | `(user_query, columns, rows, sql) -> Dict[str, Any]` | **Stage 4 (Executive Insights)**: Derives a quantifiable headline, key findings, and an operational strategic recommendation. |
| `run_reporting_agent` | `(user_query: str) -> Dict[str, Any]` | Main pipeline entry point: executes stages 1 through 4, logs the run into `query_history`, and returns the unified payload. |

---

### `server.py`
FastAPI backend server that serves the Single Page Application (SPA), exposes data APIs, manages query history export/import, and provides system diagnostic probes.

#### Helper Utilities
* `mask_api_key(key: Optional[str]) -> str`: Implements the Safe Credentials Protocol, returning masked tokens (e.g. `AQ.A...Pecg`) or `"Not Configured"`. Raw keys are never serialized to the frontend or logs.
* `get_db() -> sqlite3.Connection`: Returns a thread-safe connection to `data/reporting_agent.db`.

#### REST Endpoints Reference

| Endpoint | Method | Input | Output | Description |
| :--- | :--- | :--- | :--- | :--- |
| `/` | `GET` | None | `HTMLResponse` | Delivers the complete 6-viewer Single Page Application. |
| `/api/ask` | `POST` | `QueryRequest(query: str)` | `JSONResponse` | Executes the 4-stage reporting pipeline for a natural language question. |
| `/api/datasets` | `GET` | `table, limit, offset` | `JSONResponse` | Returns paginated table rows, precomputed row counts, and column metadata (PK/FK flags). |
| `/api/schema` | `GET` | None | `JSONResponse` | Introspects table structures, primary keys, outgoing foreign keys, and computed incoming child references (`referenced_by`). |
| `/api/dashboard` | `GET` | None | `JSONResponse` | Aggregates business KPIs (revenue, customers, active rate, CSAT) and category distributions. |
| `/api/history` | `GET` | `limit` (default 100) | `JSONResponse` | Retrieves recent query runs from `query_history` in descending chronological order. |
| `/api/history/{id}` | `GET` | `history_id: int` | `JSONResponse` | Retrieves detailed metrics for an individual query run. |
| `/api/history/export` | `GET` | `format: str` (`json` or `csv`) | `JSONResponse` / `Response` | Exports all query history runs as a structured JSON bundle with metadata or as CSV. |
| `/api/history/import` | `POST` | `JSON body` | `JSONResponse` | Validates and imports history runs (supporting bundles or arrays) into SQLite. |
| `/api/history` | `DELETE` | None | `JSONResponse` | Truncates all records from the `query_history` audit table. |
| `/api/diagnostics` | `GET` | None | `JSONResponse` | Returns system health, SQLite file size, table counts, integrity status, and masked credentials. |
| `/api/diagnostics/test-llm` | `POST` | None | `JSONResponse` | Sends a live test ping to Google Gemini (or verifies offline engine) and measures latency. |
| `/api/diagnostics/test-pipeline`| `POST` | None | `JSONResponse` | Audits all 4 reporting stages against a standardized query, verifying end-to-end functionality. |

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

## 4. Frontend Architecture & Subsystems (`server.py`)

The browser interface is implemented as a dependency-free, high-performance Single Page Application (SPA) with 6 dedicated modules:

### 1. Natural Language Query Interface (`#tab-ask`)
* **State Management**: Tracks input value, execution status, and active query results.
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
* **Schema Cards**: Renders column grids with key indicators and nullability rules.
* **Bidirectional Lineage**: Cross-references outgoing foreign keys (`child -> parent`) and incoming references (`parent -> children`), visually represented as color-coded relation chips (`.relation-chip.child-to-parent` and `.relation-chip.parent-to-children`).

### 4. Executive Dashboard (`#tab-dashboard`)
* **KPI Metric Cards**: Real-time business numbers (Total Revenue, Total Customers, Active Rate %, Average CSAT).
* **Category Revenue Chart**: Horizontal/vertical bar chart of sales by product category.
* **Customer Distribution Chart**: Doughnut chart breaking down customer tiers.

### 5. Audit Trail & History Viewer (`#tab-history`)
* **Chronological Table**: Displays run ID, query, status badge, latency (ms), rows, summary insights, and timestamp.
* **Export Engine**:
  * `exportHistoryJSON()`: Downloads all runs as a formatted JSON bundle with metadata.
  * `exportHistoryCSV()`: Downloads query runs in CSV format.
  * `downloadSingleRunJSON(id)`: Exports an individual run for sharing or auditing.
* **Import Engine**:
  * `handleHistoryFileImport(event)`: Reads uploaded `.json` files via `FileReader`, submits them to `/api/history/import`, and refreshes the view.
* **Re-Run Action**: Transcribes any historical query back into the Ask Question input and automatically switches tabs.

### 6. System & API Diagnostics (`#tab-diagnostics`)
* **Header Status Pill**: Real-time status badge in the header (`🟢 Gemini LLM Active` or `🟡 Mode: Offline Heuristics`).
* **3-Card Diagnostic Grid**:
  * **LLM Engine**: Mode, target model (`gemini-2.5-flash`), masked key, handshake status, and ping latency.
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
        Server->>Gemini: generate_content(model="gemini-2.5-flash", contents="Respond with 'PONG'")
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
    created_at TEXT NOT NULL
);
```

---

## 7. Dependencies

### Runtime Dependencies (`requirements.txt`)
* **`fastapi>=0.110.0`**: High-performance ASGI framework.
* **`uvicorn>=0.28.0`**: Production-ready ASGI web server.
* **`pydantic>=2.0.0`**: Type enforcement and request model parsing.
* **`python-dotenv>=1.0.0`**: Configuration loading from `.env`.

### Optional & Standard Library
* **`sqlite3`**: Zero-configuration embedded SQL database (standard library).
* **`google-genai`**: Google DeepMind Gemini SDK (standard when `GEMINI_API_KEY` is present).
* **`Chart.js`**: Frontend charting library loaded via CDN with zero build tooling required.
