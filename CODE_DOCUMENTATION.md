# Code Documentation: ReportAgent

This document provides a comprehensive technical guide to the codebase, component architecture, data flow, and runtime mechanics of the **ReportAgent** framework.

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
│── server.py                      # FastAPI web server and SPA frontend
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

ReportAgent is structured as a decoupled, event-driven intelligence system:

```mermaid
graph TD
    Client["Browser SPA Client<br/>(Vanilla JS + Chart.js)"]
    API["FastAPI REST Server<br/>(server.py)"]
    Pipeline["Reporting Pipeline<br/>(agent_pipeline.py)"]
    DB[(SQLite Storage<br/>data/reporting_agent.db)]
    Gemini["Google Gemini API<br/>(Optional via google-genai)"]

    Client -->|HTTP GET/POST| API
    API -->|Direct Queries / Metadata| DB
    API -->|run_reporting_agent| Pipeline
    Pipeline -->|Prompt + Schema RAG| Gemini
    Pipeline -->|Execute SELECT Queries| DB
    Pipeline -->|Audit Logging| DB
    Pipeline -->|Payload: SQL + Data + Viz + Insights| API
    API -->|JSON Response| Client
```

---

## 3. Core Modules & Function Reference

### `agent_pipeline.py`
The orchestration engine responsible for processing natural language questions into validated data products.

| Function / Component | Signature | Responsibility |
| :--- | :--- | :--- |
| `get_db_connection` | `() -> sqlite3.Connection` | Establishes a connection to the SQLite database with `sqlite3.Row` row factories. |
| `validate_readonly_sql` | `(sql: str) -> bool` | Enforces AST/regex security checks ensuring only read-only `SELECT` or `WITH` queries execute. Blocks `DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, etc. |
| `generate_sql_llm` | `(user_query: str, error_context: Optional[str]) -> str` | **Stage 1 (SQL Architect)**: Uses Gemini 2.5 Flash if `GEMINI_API_KEY` is present; otherwise triggers the semantic query template engine. |
| `execute_sql_with_healing` | `(sql_query: str, user_query: str, max_retries: int) -> Dict[str, Any]` | **Stage 2 (SQL Runner & Healer)**: Executes SQL against SQLite, measures execution latency in ms, and catches syntax errors to trigger self-healing. |
| `generate_visualization_spec` | `(columns: List[str], rows: List[Dict]) -> Dict[str, Any]` | **Stage 3 (Visualizer)**: Inspects data types and dimensional cardinality to generate Chart.js specifications (Bar, Line, Doughnut). |
| `generate_executive_insights` | `(user_query, columns, rows, sql) -> Dict[str, Any]` | **Stage 4 (Executive Insights)**: Derives headline conclusions, quantitative takeaways, and actionable strategic recommendations. |
| `run_reporting_agent` | `(user_query: str) -> Dict[str, Any]` | Main pipeline entry point: executes stages 1 through 4, logs the run into `query_history`, and returns the unified payload. |

---

### `server.py`
Provides FastAPI REST endpoints and delivers the single-page application.

| Endpoint | Method | Output | Description |
| :--- | :--- | :--- | :--- |
| `/` | `GET` | `HTMLResponse` | Delivers the 5-viewer SPA interface (Ask Question, Data Sets, Metadata, Dashboard, History). |
| `/api/ask` | `POST` | `JSONResponse` | Accepts `{"query": "..."}` and delegates to `run_reporting_agent()`. |
| `/api/datasets` | `GET` | `JSONResponse` | Returns paginated rows, total counts, and column metadata for a requested table. |
| `/api/schema` | `GET` | `JSONResponse` | Introspects tables, columns, data types, primary keys, and foreign keys via SQLite PRAGMA. |
| `/api/dashboard` | `GET` | `JSONResponse` | Calculates executive business KPIs (Total Revenue, Active Rate, CSAT) and category distributions. |
| `/api/history` | `GET` | `JSONResponse` | Queries the `query_history` table for the last 50 executed queries and latencies. |

---

### `seed_data.py`
Deterministic synthetic data generator using Python's standard library.

* **Target Tables**:
  * `customers`: 100 records across 3 tiers (Enterprise, Mid-Market, SMB) and 4 regions.
  * `products`: 8 software product lines with unit pricing and margins.
  * `orders`: 350 transactions with quantity, discount, and status.
  * `support_tickets`: 120 customer support cases with CSAT scores (1-5).
  * `query_history`: Seeded audit trail queries.

---

## 4. Execution & Data Flow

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

---

## 5. Dependencies

### Runtime Dependencies
Defined in `requirements.txt`:
* **`fastapi>=0.110.0`**: Modern, fast ASGI web framework for Python.
* **`uvicorn>=0.28.0`**: High-performance ASGI web server.
* **`pydantic>=2.0.0`**: Robust data validation and serialization.
* **`python-dotenv>=1.0.0`**: Environment variable parsing from `.env`.

### Optional & Standard Library Dependencies
* **`sqlite3`**: Built into Python; zero installation required.
* **`google-genai`**: Optional; enabled when `GEMINI_API_KEY` is set to provide dynamic multi-turn LLM reasoning.
* **`Chart.js`**: Loaded via CDN in the frontend; zero build step required.

