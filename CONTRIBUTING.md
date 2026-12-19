# Contributing to ReportAgent

Thank you for your interest in contributing to **ReportAgent**! We welcome bug reports, feature enhancements, documentation improvements, and architectural ideas from the open-source community.

---

## 🛠️ Code of Conduct

All contributors and participants are expected to adhere to our [Code of Conduct](CODE_OF_CONDUCT.md). Please treat all community members with respect and professionalism.

---

## 🐛 Reporting Bugs

Before creating a bug report, please check existing issues to ensure the problem has not already been reported.

When submitting a bug report:
1. Use the **[Bug Report Template](.github/ISSUE_TEMPLATE/bug_report.md)**.
2. Provide a clear, descriptive title.
3. Detail the exact steps to reproduce the issue.
4. Include sample user queries, error logs, and your operating system / Python version.

---

## 💡 Suggesting Features

We welcome ideas that enhance autonomous reporting, improve query self-healing, or extend data connectors.

When submitting a feature suggestion:
1. Use the **[Feature Request Template](.github/ISSUE_TEMPLATE/feature_request.md)**.
2. Describe the business problem or user limitation the feature addresses.
3. Outline your proposed solution and any alternative approaches considered.

---

## 🔄 Development Workflow

1. **Fork the Repository**:
   Fork [krishnakanthb13/reporting-agents](https://github.com/krishnakanthb13/reporting-agents) to your personal GitHub account.

2. **Clone your Fork**:
   ```bash
   git clone https://github.com/krishnakanthb13/reporting-agents.git
   cd reporting-agents
   ```

3. **Create a Feature Branch**:
   ```bash
   git checkout -b feature/your-feature-name
   ```

4. **Set Up Local Environment**:
   ```bash
   python -m venv venv
   .\venv\Scripts\activate      # Windows
   # source venv/bin/activate    # Linux/macOS
   pip install -r requirements-dev.txt
   # Optional Gemini LLM support:
   # pip install -r requirements-llm.txt
   cp .env.example .env
   python seed_data.py
   ```

5. **Make Changes & Test**:
   Run the full test suite and linter, and verify the key entry points:
   ```bash
   pytest
   ruff check .
   python -c "import agent_pipeline; print(agent_pipeline.run_reporting_agent('Show sales by category', record_history=False)['success'])"
   ```
   Tests use a temporary, freshly seeded SQLite database and force the offline heuristic engine, so they never touch your local database or call an external LLM.

6. **Commit & Push**:
   ```bash
   git add .
   git commit -m "feat: add support for DuckDB analytical connector"
   git push origin feature/your-feature-name
   ```

7. **Open a Pull Request**:
   Submit your pull request against the `main` branch of `krishnakanthb13/reporting-agents`. Fill out the [Pull Request Template](.github/pull_request_template.md).

---

## ✅ Pre-Submission Checklist

Before submitting a PR, ensure:
- [ ] Code follows standard PEP 8 Python formatting and passes `ruff check .`.
- [ ] `pytest` passes, and new behavior is covered by tests in `tests/`.
- [ ] Read-only query security guardrails remain intact (validator + authorizer + `PRAGMA query_only`).
- [ ] Database seeds without external network dependencies.
- [ ] Frontend changes avoid inline event handlers/scripts and escape all dynamic HTML.
- [ ] New endpoints or features are documented in [CODE_DOCUMENTATION.md](CODE_DOCUMENTATION.md) and [README.md](README.md) as needed.
- [ ] No sensitive credentials, keys, or local database binaries are committed.

