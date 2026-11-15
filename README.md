# ReportAgent

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![SQLite](https://img.shields.io/badge/Database-SQLite3-003B57.svg)](https://www.sqlite.org/)

> **Autonomous Reporting & Business Intelligence Framework (POC)**  
> Transform plain-English business questions into audited SQL queries, automated data extracts, interactive visualizations, and executive decision summaries.

---

## 🌟 Key Highlights

* **💬 Natural Language to Audited Decisions**: Ask business questions (e.g., *"Show total sales by product category"*, *"Which segment has highest churn?"*) and get SQL queries, execution runtimes, interactive charts, and executive insights in seconds.
* **⚡ 4-Stage Closed-Loop Agent Pipeline**:
  1. **Agent 1 (SQL Architect)**: Schema-aware text-to-SQL synthesis with CTEs and aggregations.
  2. **Agent 2 (SQL Runner & Healer)**: Enforces strict read-only execution guardrails (`SELECT` only) with automated error trapping and retry self-healing.
  3. **Agent 3 (Visualizer)**: Automatically inspects data shapes to generate optimal interactive Chart.js visualizations (Bar, Line, Doughnut).
  4. **Agent 4 (Executive Insights)**: Formulates quantifiable headlines, bulleted takeaways, and actionable strategic recommendations.
* **🖥️ 5 Integrated Viewers**:
  * **Ask Question**: Conversational query bar with prompt chips and real-time agent workflow indicators.
  * **Data Sets Viewer**: Live table browser with row counts, sorting, and pagination.
  * **Metadata / Schema Viewer**: Introspects tables, column datatypes, primary keys, and foreign-key relationships.
  * **Dashboard Viewer**: Executive summary cards (Revenue, Customer Retention, CSAT) and category distributions.
  * **History Viewer**: Chronological audit trail logging past queries, latencies, and output summaries.
* **🪶 Zero Heavy Setup**: Runs entirely on embedded **SQLite** with pre-seeded synthetic SaaS business data.
* **🚀 Zero-Click Windows Launcher**: Run `run.bat` to verify Python, auto-seed the database, start the server, and open `http://127.0.0.1:8096` in your default browser.

---

## 🏗️ Architecture

```mermaid
flowchart TD
    subgraph UI ["Frontend Portal (http://127.0.0.1:8096)"]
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
```

---

## 🚀 Quick Start

### Option A: One-Click Launch (Windows)
Double-click `run.bat` or run:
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

3. **Configure environment**:
   ```bash
   cp .env.example .env
   ```

4. **Seed the database**:
   ```bash
   python seed_data.py
   ```

5. **Start the application**:
   ```bash
   python server.py
   ```
   Open your browser at [http://127.0.0.1:8096](http://127.0.0.1:8096).

---

## ⚙️ Configuration (`.env`)

Configuration settings are loaded from `.env`:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `HOST` | `127.0.0.1` | Network interface host |
| `PORT` | `8096` | Server listening port |
| `DB_PATH` | `data/reporting_agent.db` | Path to SQLite database file |
| `GEMINI_API_KEY` | *(empty)* | Optional: Enables dynamic LLM Text-to-SQL & Insights |
| `LLM_MODEL` | `gemini-2.5-flash` | Gemini model identifier |
| `APP_ENV` | `development` | Application runtime environment |

> **Note**: If `GEMINI_API_KEY` is not provided, ReportAgent operates seamlessly offline using built-in semantic query matching and analytical heuristic engines.

---

## 📁 Repository Structure

```
reporting-agents/
│── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.md
│   │   └── feature_request.md
│   └── pull_request_template.md
│── data/
│   └── .gitkeep               # Database directory (reporting_agent.db auto-generated)
│── .env.example               # Template environment configuration
│── .gitignore                 # Standard git ignore definitions
│── agent_pipeline.py          # 4-stage autonomous reporting agent pipeline
│── CODE_OF_CONDUCT.md         # Contributor Covenant Code of Conduct
│── CODE_DOCUMENTATION.md      # Deep architectural and module documentation
│── CONTRIBUTING.md            # Guidelines for open source contributors
│── DESIGN_PHILOSOPHY.md       # Problem definition, rationale, and tradeoffs
│── ds.md                      # Detailed System Architecture & Execution Blueprint
│── LICENSE                    # GNU General Public License v3.0
│── README.md                  # Project overview and quick start guide
│── requirements.txt           # Minimal lightweight dependencies
│── run.bat                    # Windows zero-click launcher
│── SECURITY.md                # Vulnerability disclosure policy
│── seed_data.py               # Deterministic synthetic database seeder
│── seed_prompt.md             # Original seed concept
└── server.py                  # FastAPI application & SPA interface
```

---

## 🤝 Contributing

Contributions are welcomed! Please see [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines, development setup, and code standards.

---

## 🔒 Security

For security vulnerabilities and responsible disclosure guidelines, please review [SECURITY.md](SECURITY.md).

---

## 📄 License

This project is licensed under the **GNU General Public License v3.0** (GPLv3). See [LICENSE](LICENSE) for details.

Copyright (C) 2026 Krishna Kanth B.

