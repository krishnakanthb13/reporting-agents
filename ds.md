# Idea-to-Action Blueprint: Autonomous Reporting & Analytics Agent (POC)

## Executive Summary (The Founder's Lens)

* **Product Name**: `ReportAgent` (Autonomous BI & Decision Engine)
* **What is this?**: A self-contained reporting and data intelligence framework where non-technical stakeholders ask plain-English business questions and receive validated SQL queries, automated data extracts, interactive visualizations, and executive decision summaries.
* **Why will it work?**: Traditional BI tools (Tableau, PowerBI) require steep learning curves or overburdened data analyst teams. Standard text-to-SQL LLM wrappers fail because raw SQL generation without self-healing execution, data profiling, and visual/narrative synthesis leaves business users stranded with raw tabular dumps. By chaining a 4-stage closed-loop agent pipeline (Text-to-SQL $\to$ Execution & Self-Correction $\to$ Visualizer $\to$ Executive Synthesizer), the platform provides end-to-end answers rather than raw intermediate code.

---

## Ideation Framework: Divergent & Convergent Analysis

### "How Might We" (HMW)
> *How might we enable any business operator to derive trusted, audit-ready data visualizations and executive decisions from complex databases in under 10 seconds without writing a single line of SQL or Python?*

### Sharpening Questions
1. **Who is the user?** Non-technical business leaders (Product Managers, Operations, Founders, Sales Leads) who need immediate operational reporting, and data teams wanting to eliminate ad-hoc "pull this report" requests.
2. **What does success look like for the POC?** A user selects a dataset, types a natural question (e.g., *"Which customer cohorts had the highest churn last quarter and why?"*), and within 5–8 seconds gets:
   * The executed SQL query with explainability.
   * A preview of the underlying dataset slice.
   * An interactive chart (Plotly).
   * A 3-bullet executive takeaway highlighting actionable anomalies or trends.

### Stress-Testing Strategic Directions

| Lens / Direction | The Concept | User Value | Feasibility (1-5) | Differentiation | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Direction A: Pure Chatbot** | Slack / Chat bot dumping answers | Medium | 5 | Low (Generic ChatGPT wrapper) | ❌ Reject (Poor data exploration UX) |
| **Direction B: Hybrid Workspace (POC Target)** | Streamlit/FastAPI portal with Schema Explorer, Dashboard view, and 4-Stage Agent pipeline | **High** | **4.5** | **High** (Audit trail + Visuals + Insights) | **✅ Selected MVP** |
| **Direction C: Full Autonomous Multi-Agent Swarm** | Microservices with LangGraph, Docker code sandboxes, autonomous alerting | High | 2 | Very High | ⚠️ Post-MVP (Overkill for POC) |

### Hidden Assumptions & Kill Criteria
* **Assumption 1**: The database schema has sufficient semantic clarity or metadata (column names and types) for LLMs to generate valid joins.
  * *Kill Risk*: Dirty or cryptic column names (e.g., `col_01`, `t_fld_x`).
  * *Mitigation*: Introduce a Schema Enricher / Metadata dictionary layer into the Metadata Viewer.
* **Assumption 2**: Arbitrary Python visual code execution can be kept secure and stable.
  * *Kill Risk*: Python script injection or runtime failures due to missing packages.
  * *Mitigation*: Restrict code generation to deterministic Plotly JSON specifications or a strict, sandboxed Python runtime.
* **Assumption 3**: Fast response time.
  * *Kill Risk*: Running 4 serial LLM calls sequentially can take 20–30+ seconds.
  * *Mitigation*: Fast model tier (e.g., Gemini 2.5 Flash / 3.8 Flash), combined prompt stages where appropriate, and SQL streaming.

---

## System Architecture

```mermaid
flowchart TD
    subgraph UI ["Frontend Portal (Streamlit / Modern Web)"]
        UI_DS["Data Sets Viewer"]
        UI_META["Metadata & Schema Viewer"]
        UI_HIST["Query & Report History"]
        UI_DASH["Interactive Dashboard View"]
        UI_ASK["Natural Language 'Ask Question'"]
    end

    subgraph AgentPipeline ["4-Stage Autonomous Pipeline"]
        direction TB
        A1["Agent 1: SQL Architect<br/>(User Prompt + Schema RAG)"]
        A2["Agent 2: SQL Runner & Healer<br/>(Execution, Syntax & Zero-Row Check)"]
        A3["Agent 3: Visualization Generator<br/>(Pandas / Plotly Engine)"]
        A4["Agent 4: Executive Decision Synthesizer<br/>(Insights, Anomalies, Recommendations)"]
        
        A1 -->|Generated SQL| A2
        A2 -- Syntax/Schema Error -->|Self-Correction Feedback Loop| A1
        A2 -->|Validated Data Dump| A3
        A3 -->|Chart Spec & Metrics| A4
    end

    subgraph Storage ["Data & Metadata Layer"]
        DB[(Analytical Database / DuckDB / SQLite)]
        METASTORE[(Schema & Metadata Store)]
        HISTSTORE[(History & Saved Dashboards)]
    end

    UI_ASK --> A1
    UI_META <--> METASTORE
    UI_DS <--> DB
    A2 <--> DB
    A4 --> UI_DASH
    A4 --> HISTSTORE
    UI_HIST <--> HISTSTORE
```

### The Moving Parts

1. **Frontend / Viewer Suite**:
   * **Data Sets Viewer**: Browse available tables, view record counts, and inspect raw rows.
   * **Metadata / Schema Viewer**: Deep inspection of primary keys, foreign keys, column datatypes, and human-readable field descriptions.
   * **History Viewer**: Audit log of past queries, execution statuses, runtimes, generated charts, and user bookmarks.
   * **Dashboard Viewer**: Consolidated canvas displaying saved charts and decision summaries.
   * **Ask Question Interface**: Conversational search bar with suggestions based on schema metadata.

2. **The 4-Stage Agent Pipeline**:
   * **Stage 1 (SQL Architect Agent)**: Matches question intent with relevant tables; crafts dialect-accurate, read-only SQL with CTEs and proper aggregations.
   * **Stage 2 (Execution & Healing Agent)**: Executes query against SQLite/DuckDB/PostgreSQL. If an execution error occurs (missing column, syntax mismatch, empty result set), it traps the error traceback, reflects, and re-prompts Stage 1 with error context (max 2 retries).
   * **Stage 3 (Data Viz Agent)**: Inspects dataframe shape and data types; picks the optimal chart type (Time series line, cohort heatmap, breakdown bar, distribution box); generates rendering instructions (Plotly).
   * **Stage 4 (Executive Insight Agent)**: Synthesizes key takeaways, percentage deltas, outliers, and concrete decision recommendations based on the summarized data and visualization context.

3. **The "Secret Sauce" (Key Differentiators)**:
   * **Closed-Loop Self-Healing**: Automated query syntax repair before the user ever sees an error.
   * **Data-to-Decision Leap**: Not just showing raw numbers, but formulating "So What? Now What?" insights.
   * **Zero Lock-in Data Sandbox**: Out-of-the-box local testing via DuckDB/SQLite with instant loading of CSV/Parquet files.

---

## Scope & The "Not Doing" List

> [!IMPORTANT]
> The single biggest trap in building AI data tools is trying to rebuild Snowflake + Tableau on Day 1. Focus on core loop reliability.

### MVP Scope (What We Are Building)
- [x] Streamlit or lightweight Web UI integrating all 5 viewers into a clean tabbed layout.
- [x] Local DuckDB/SQLite database engine pre-loaded with a representative business dataset (e.g., E-commerce / SaaS Sales & Churn).
- [x] Schema introspection module that extracts table DDL and sample values automatically.
- [x] 4-step linear agent chain with 1 automated retry loop for failed SQL.
- [x] Interactive Plotly visualization rendering.
- [x] Local JSON/SQLite history log storing prompts, SQL, charts, and summaries.

### The "Not Doing" List (Explicit Exclusions for POC)
* ❌ **No Natural Language Database Writes**: No `INSERT`, `UPDATE`, `DELETE`, or `DROP`. The agent database connection is strictly read-only.
* ❌ **No Unbounded Distributed Multi-Agent Swarms**: Avoid complex autonomous multi-agent message routing loops that introduce non-deterministic latencies. Stick to a deterministic 4-stage pipeline.
* ❌ **No Enterprise SSO / Multi-tenant RBAC**: Local auth or mock user sessions only for the POC.
* ❌ **No Raw Docker Code Sandboxing**: Generate structured Plotly figure specifications instead of executing arbitrary Python shell code, preventing code injection vulnerabilities.
* ❌ **No Real-time Kafka / Streaming Data**: Batch analytical queries only.

---

## Actionable Execution Plan

### Step-by-Step Implementation Checklist
1. **[Foundation] Environment & Data Layer**:
   * Initialize Python project (`pyproject.toml` or `requirements.txt`).
   * Setup DuckDB instance with synthetic or sample datasets (e.g., Customers, Orders, Subscriptions).
2. **[Core] Schema & Metadata Engine**:
   * Build schema extractor returning JSON definitions of tables, columns, primary/foreign keys, and 3 representative sample rows per table.
3. **[Agent 1] Text-to-SQL Prompt & Generator**:
   * Write dialect-specific system prompt injecting schema context.
   * Implement token-capped prompt formatting and output parsing.
4. **[Agent 2] Execution & Self-Healing Loop**:
   * Wrap execution in `try-except` block.
   * If error: construct repair prompt with `original_query + error_message + schema` and re-run.
5. **[Agent 3] Plotly Visualizer**:
   * Implement automated chart recommendation logic (aggregations $\to$ Bar/Line, distributions $\to$ Histogram, multi-metric $\to$ Scatter).
6. **[Agent 4] Decision Synthesizer**:
   * Extract summary statistics (min, max, mean, top 3, total volume).
   * Instruct LLM to produce: 1-line headline, 3-bullet quantitative findings, and 1 actionable recommendation.
7. **[Frontend] The 5-Viewer UI**:
   * Build Streamlit dashboard with tabs: **Ask Question**, **Data Sets**, **Schema Explorer**, **History**, **Saved Dashboard**.
8. **[Validation] End-to-End Stress Test**:
   * Test 10 diverse queries (aggregation, multi-table joins, date math, out-of-domain questions).

### Rapid Schedule (7-Day Sprint)

```
Day 1: Project Setup + Sample DuckDB Schema + Schema Extractor
Day 2: Stage 1 (Text-to-SQL) & Stage 2 (Execution + Self-Healing)
Day 3: Stage 3 (Plotly Viz) & Stage 4 (Decision Insights)
Day 4: Streamlit UI (Ask Question + Data Sets + Schema Viewers)
Day 5: History Viewer & Dashboard Pinning
Day 6: Guardrails, Edge-Case Hardening & Read-Only Safety Filters
Day 7: Demo Recording, Evaluation Run & Documentation
```

---

## Risk Analysis & Mitigations

### Technical Risks
| Risk | Severity | Probability | Mitigation Strategy |
| :--- | :--- | :--- | :--- |
| **SQL Injection / Destructive Queries** | Critical | Low | Strict AST / regex validation enforcing `SELECT` only; read-only DB user session. |
| **Hallucinated Joins & Columns** | High | Medium | Pass explicit foreign key relations and enum value samples directly in the system prompt. |
| **Excessive Execution Latency** | Medium | Medium | Use lightweight models (Flash tier); stream intermediate agent thoughts/steps to UI so user sees instant progress. |
| **Oversized Data Dumps** | High | Low | Enforce mandatory `LIMIT 500` or `LIMIT 1000` on generated queries to prevent memory overflow. |

### Product & Market Risks
* **Risk**: Users don't trust AI-generated numbers.
  * **Mitigation**: Always provide a "View SQL" toggle and an "Export Data to CSV" button alongside the chart, allowing instant human auditing.
* **Risk**: Vague questions lead to irrelevant charts.
  * **Mitigation**: Stage 1 asks clarifying questions if ambiguity is detected, or proposes 2–3 suggested interpretations before executing.

---

## Multilevel Explanations

### The Pitch (ELI5 / Investor Lens)
> *"Imagine if every manager in your company had their own world-class data analyst sitting right beside them 24/7. Instead of waiting two weeks for the data engineering team to build a dashboard, you simply type: 'Show me which products had declining sales this month.' In seconds, the agent writes the database query, runs it, renders a clean interactive chart, and tells you: 'Product X is down 18% because of inventory delays in Region Y; recommend shifting stock from Region Z.' That is ReportAgent."*

### The Specs (Engineering Lens)
* **Architecture**: Event-driven Python pipeline orchestrating LLM calls via LangChain/LiteLLM/Gemini SDK.
* **Data Store**: In-process DuckDB (swappable to PostgreSQL/Snowflake via SQLAlchemy).
* **Execution Flow**:
  1. `POST /api/query` $\to$ Orchestrator queries `SchemaRegistry`.
  2. Prompt formatted with Schema DDL + user query $\to$ Agent 1 (SQL Generator).
  3. SQL passed to `DBExecutor` with 5-second timeout and regex read-only guardrails.
  4. On SQL execution failure $\to$ Feed stderr back to Agent 1 with backoff (retry count $\le$ 2).
  5. Resulting Pandas DataFrame summary stats $\to$ Agent 3 (Plotly JSON config generator).
  6. Aggregated JSON + metadata $\to$ Agent 4 (Structured Markdown summary).
  7. State saved to SQLite audit table $\to$ Streamlit UI re-renders with reactive state.

