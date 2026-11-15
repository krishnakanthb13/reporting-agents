# Design Philosophy: ReportAgent

## 1. The Core Problem

Traditional business intelligence (BI) suffers from a fundamental paradox:
1. **The Modern BI Bottleneck**: Tools like Tableau, PowerBI, and Looker require specialized data teams to model schemas and build dashboards. Business stakeholders wait days or weeks for simple exploratory questions.
2. **The Fragile Chat-to-SQL Trap**: Generic LLM wrappers that simply "convert text to SQL" consistently fail in production. Raw text-to-SQL models generate hallucinations, invent nonexistent columns, trigger unhandled database syntax crashes, or dump 5,000 raw rows without visual or executive synthesis.

Business operators do not want raw SQL queries; they want **verified answers, visual trends, and actionable recommendations**.

---

## 2. Why This Solution?

**ReportAgent** bridges the gap between raw data and executive decision-making through a **4-stage closed-loop pipeline**:

1. **Schema Grounding**: The LLM is grounded in deterministic schema DDL, foreign keys, and enumerated samples.
2. **Automated Self-Healing**: When a query fails (e.g. syntax error or column mismatch), the agent catches the error, reflects, and repairs the query autonomously.
3. **Automated Chart Selection**: The system infers optimal visual representations (Line charts for time-series, Doughnut for cohort proportions, Bar for categorized comparisons) without manual charting setup.
4. **Data-to-Decision Leap**: Insights are derived quantitatively (e.g., top-performing cohorts, percentage concentration, outlier detection) rather than generic prose.

---

## 3. Core Design Principles

### Principle 1: Zero-Friction Setup (Reality-First)
* No external heavy database servers, containers, or distributed queues required to evaluate the system.
* Built-in embedded SQLite database with automatic deterministic seeding of realistic business entities (`customers`, `products`, `orders`, `tickets`).
* Single-click Windows launcher (`run.bat`) that verifies the environment, populates data, and opens the user's browser.

### Principle 2: Safe by Construction (Read-Only Guardrails)
* The database connection and execution engine strictly forbid destructive operations (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`).
* AST/regex validation blocks write attempts before queries ever reach SQLite.

### Principle 3: Graceful Degradation (Offline First)
* While ReportAgent supports Google Gemini models (`gemini-2.5-flash`), it does **not** hard-fail when an API key is missing.
* A built-in semantic pattern matcher handles core operational queries out-of-the-box, ensuring zero-configuration evaluation.

### Principle 4: Full Auditability & Trust
* Business leaders only trust AI outputs when they can inspect the underlying math.
* ReportAgent displays the exact generated SQL query, execution latency, row count, and raw data extract directly beside every chart and insight.

---

## 4. Target Audience & Primary Use Cases

| Persona | Core Pain Point | How ReportAgent Helps |
| :--- | :--- | :--- |
| **Product Managers** | Waiting for analytics sprints to check feature adoption or churn by plan. | Ask: *"Which customer segment had the highest churn?"* $\to$ Instant answer + chart. |
| **Operations Leads** | Monitoring ticket backlogs and customer satisfaction trends. | Ask: *"Show ticket volume and average CSAT by priority."* $\to$ Immediate operational breakdown. |
| **Executive Leadership** | Needing instant revenue and performance visibility before meetings. | Real-time Dashboard KPIs + ad-hoc natural language queries. |
| **Data Engineers** | Overwhelmed by repetitive "pull this report" requests. | Deploy ReportAgent to enable self-service business reporting. |

---

## 5. Architectural Trade-offs & Constraints

| Decision | Chosen Path | Trade-off Accepted |
| :--- | :--- | :--- |
| **Storage Engine** | Embedded SQLite | High portability and zero setup; not suited for multi-terabyte distributed analytical queries (easily swappable to PostgreSQL or DuckDB). |
| **Frontend Framework** | Vanilla JS + Chart.js SPA via FastAPI | Zero build steps (no `npm run build`), instant startup; less component reusability than full React/Next.js. |
| **Agent Topology** | Deterministic Linear 4-Stage Chain | Highly predictable latency (30–80ms locally); less open-ended exploration than unbounded multi-agent swarms. |

