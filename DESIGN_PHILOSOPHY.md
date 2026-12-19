# Design Philosophy: ReportAgent

> **Made by &bull; Developed by Krishna Kanth B, along with Gemini AI.**

## 1. The Core Problem

Traditional business intelligence (BI) suffers from a fundamental paradox:
1. **The Modern BI Bottleneck**: Tools like Tableau, PowerBI, and Looker require specialized data engineering teams to model schemas, build dimensional cubes, and publish reports. Business stakeholders wait days or weeks for simple exploratory questions.
2. **The Fragile Chat-to-SQL Trap**: Generic LLM wrappers that merely "convert text to SQL" consistently fail in production. Raw text-to-SQL models hallucinate tables, invent nonexistent columns, trigger unhandled database crashes, or dump 5,000 raw rows without visual or executive synthesis.

Business operators do not want raw SQL queries; they want **verified answers, visual trends, and actionable recommendations**.

---

## 2. Why This Solution?

**ReportAgent** bridges the gap between raw relational data and executive decision-making through a **4-stage closed-loop pipeline**:

1. **Schema Grounding**: The LLM is grounded in deterministic schema DDL, foreign keys, and enumerated samples.
2. **Automated Self-Healing**: When a query fails (e.g. syntax error or column mismatch), the agent catches the error, reflects, and repairs the query autonomously.
3. **Automated Chart Selection**: The system infers optimal visual representations (Line charts for time-series, Doughnut for cohort proportions, Bar for categorized comparisons) without manual charting setup.
4. **Data-to-Decision Leap**: Insights are derived quantitatively (e.g., top-performing cohorts, percentage concentration, outlier detection) rather than generic prose.

---

## 3. Core Design Principles

### Principle 1: Zero-Friction Setup (Reality-First)
* No external heavy database servers, containers, or distributed queues required to evaluate the system.
* Built-in embedded SQLite database with configurable reference-time seeding of realistic business entities (`customers`, `products`, `orders`, `support_tickets`).
* Single-click Windows launcher (`run.bat`) that verifies Python 3.10+, installs missing dependencies, populates data, and opens the user's default browser automatically.

### Principle 2: Safe by Construction (Read-Only Guardrails & Credentials Safety)
* The database execution engine strictly forbids destructive operations (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`).
* Defense in depth: string-aware token validation runs before execution, a SQLite authorizer denies writes/PRAGMA/internal-table reads at the engine layer, `PRAGMA query_only = ON` locks the connection read-only, and row/timeout caps bound resource use.
* **Safe Credentials Protocol**: API keys are never transmitted in unmasked plain-text to the browser, never logged in terminal output, never committed to source control, and upstream errors are redacted/truncated before returning to clients.
* **Frontend hardening**: No inline event handlers or inline scripts (CSP `script-src 'self'`), self-hosted pinned Chart.js with SRI, escaped DOM rendering everywhere, and formula-neutralized CSV exports.

### Principle 3: Graceful Degradation & Dual-Engine Resilience
* While ReportAgent supports Google DeepMind Gemini models (`gemini-3.1-flash-lite`), it does **not** hard-fail when an API key is missing or when the system is offline.
* A built-in deterministic semantic pattern matcher handles core operational queries out-of-the-box, ensuring zero-configuration evaluation and 100% operational uptime.

### Principle 4: Full Auditability & Trust
* Business leaders only trust AI outputs when they can inspect the underlying math.
* ReportAgent displays the exact generated SQL query, execution latency, row count, and raw data extract directly beside every chart and insight.
* Legacy traces without stored telemetry are explicitly labeled `is_reconstructed: true`; unavailable prompts/models/latencies are reported as “Not recorded” rather than fabricated.
* A dedicated **System & API Diagnostics** viewer provides live connectivity probes, latency measurements, database integrity verification, and an activity stream log.

### Principle 5: Portability & Cross-Environment Reproducibility
* Insights and audit histories should not remain trapped inside an ephemeral local machine.
* ReportAgent provides standardized, versioned JSON bundles and CSV exports that allow query runs and executive findings to be backed up, archived, or imported seamlessly into another ReportAgent instance.

### Principle 6: Data-Dense & Ergonomic User Experience
* Professional analytical tools must avoid wasteful consumer-app whitespace.
* ReportAgent emphasizes data density: clickable table button pills with upfront row counts, rich column headers with PK/FK tags, bidirectional relational lineage chips, frictionless clear controls (`✕`, `Esc`, `AbortController`), and 4 cyclic light and dark themes tailored to executive comfort.

### Principle 7: Clean Compartmentalization & Modular Maintainability
* Rapid prototyping often births a single monolithic file where HTML, CSS, JavaScript, database helpers, security headers, and API endpoints coalesce into several thousand lines.
* While acceptable for an initial spike, maintainable software requires strict separation of concerns:
  * **Core Foundations (`core/`)**: Dedicated to configuration, path invariants, environment resolution, and security middleware.
  * **Domain Routers (`api/`)**: Each functional capability (`query`, `datasets`, `schema`, `dashboard`, `history`, `diagnostics`) resides in an isolated router with its own validation and error handling.
  * **Presentation Separation (`templates/` & `static/`)**: Semantic HTML templates, CSS style systems, and client-side JavaScript controllers are decoupled from Python execution strings, enabling standard linting, asset caching, and intuitive developer extension.
  * **Slim Entry Point (`server.py`)**: The application runner remains concise (<70 lines), serving purely as an assembly and mounting hub.

### Principle 8: Glass-Box Multi-Agent Observability & Explainability
* Black-box AI chains where users cannot inspect prompts or intermediate transitions breed skepticism and hinder debugging.
* ReportAgent turns the 4-stage pipeline into a completely transparent, glass-box experience:
  * **Full Stage Telemetry**: Captures the exact prompt sent to AI, raw LLM text, audited SQL artifacts, execution metrics, and latency per stage.
  * **Documented Agent Handoffs**: Every stage documents the exact payload passed to and consumed by the next agent in line.
  * **Interactive Dual-Mode Inspection**: Supports focused Stage Tabs (for zero-distraction examination) and Waterfall Timeline view (for end-to-end flow).
  * **Deduplication Guardrails**: Enforces debounce protection and isolates diagnostic test probes to preserve an immaculate compliance audit log.

### Principle 9: Grounded Visualization & Cognitive Axis Alignment
* Traditional automated charting often makes critical visualization errors: blindly assigning whatever column appears first in a SELECT query to the X-axis, putting numeric measurements on category axes, plotting continuous trends with pie charts, or displaying unreadable 20-slice doughnuts.
* ReportAgent solves this with a two-tiered grounded visualizer:
  * **First-Run AI Intent**: In Stage 1, the LLM analyzes the business question to formulate a structured `visualization` blueprint declaring the optimal chart type, X-axis dimension, and Y-axis measure.
  * **Programmatic Data Profiling & Guardrails**: Stage 3 evaluates the executed SQLite result set, cross-references column data types and cardinality, ignores booleans/identifiers as measures, enforces independent entities on the horizontal axis and metrics on the vertical axis, sorts time series chronologically, caps plotted rows with an explicit truncation indicator, and returns `chart_type: "none"` when no numeric measure exists.
  * **User Sovereignty**: Users retain interactive control through an on-the-fly chart switcher (`[Bar] [Line] [Doughnut]`), allowing immediate perspective shifts without query re-execution.

---

## 4. Target Audience & Primary Use Cases

| Persona | Core Pain Point | How ReportAgent Helps |
| :--- | :--- | :--- |
| **Product Managers** | Waiting for analytics sprints to check feature adoption or churn by plan. | Ask: *"Which customer segment had the highest churn?"* $\to$ Instant answer + chart. |
| **Operations Leads** | Monitoring ticket backlogs and customer satisfaction trends. | Ask: *"Show ticket volume and average CSAT by priority."* $\to$ Immediate operational breakdown. |
| **Executive Leadership** | Needing instant revenue and performance visibility before meetings. | Real-time Dashboard KPIs + ad-hoc natural language queries + exportable findings. |
| **Data Engineers** | Overwhelmed by repetitive "pull this report" requests. | Deploy ReportAgent to enable self-service business reporting with guaranteed read-only safety. |

---

## 5. Architectural Trade-offs & Constraints

| Decision | Chosen Path | Trade-off Accepted |
| :--- | :--- | :--- |
| **Storage Engine** | Embedded SQLite | High portability and zero setup; not suited for multi-terabyte distributed analytical queries (easily swappable to DuckDB or PostgreSQL). |
| **Code Structure** | Modular Layered Packages (`core/`, `api/`, `static/`, `templates/`) | Multiple smaller files instead of one giant script; vastly superior readability, maintainability, and testability. |
| **Frontend Framework** | Vanilla JS + Chart.js SPA via FastAPI | Zero build steps (no `npm run build`), instant startup; less component reusability than full React/Next.js. |
| **Agent Topology** | Deterministic Linear 4-Stage Chain | Highly predictable latency (30–80ms locally); less open-ended exploration than unbounded multi-agent swarms. |
| **History Portability** | JSON & CSV Bundles | Lightweight, universally importable across instances; requires manual file transfer rather than centralized cloud syncing. |
