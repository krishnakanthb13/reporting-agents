# Security Policy: ReportAgent

Security, data privacy, and operational resilience are foundational to the **ReportAgent** architecture. Because this framework synthesizes and executes SQL queries derived from natural language prompts, multi-layered defensive guardrails are enforced.

---

## Supported Versions

| Version | Supported | Security Updates |
| :--- | :--- | :--- |
| `1.0.x` (Current POC) | ✅ Supported | Active bug fixes and security patches |
| `< 1.0.0` | ❌ End of Life | None |

---

## Defensive Security Architecture

### 1. Dual-Layer Read-Only SQL Enforcement & Engine-Level Locks
* **Application Guardrail (`validate_readonly_sql`)**: AST/regex pattern validation analyzes all incoming and self-healed SQL queries before execution. It strictly blocks dangerous keywords: `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `REPLACE`, `ATTACH`, `DETACH`, `VACUUM`, `REINDEX`, `PRAGMA`, `SAVEPOINT`, `ROLLBACK`, `COMMIT`, `BEGIN`, `EXEC`, `EXECUTE`, `LOAD_EXTENSION`.
* **Multi-Statement Injection Blocking**: SQL queries are sanitized to reject any semicolons in the query body, preventing stacked injection attacks.
* **SQLite Engine-Level Lock (`PRAGMA query_only = ON;`)**: Every query execution connection enforces SQLite's native C-level read-only lock. Even in the theoretical event of an application bypass, SQLite strictly refuses write operations and throws `attempt to write a readonly database`.

### 2. HTTP Security Headers & Browser Hardening
All server responses are protected via FastAPI ASGI middleware:
* **`X-Content-Type-Options: nosniff`**: Prevents browsers from MIME-sniffing away from the declared content-type.
* **`X-Frame-Options: DENY`**: Prevents clickjacking by forbidding embedding inside external iframes.
* **`X-XSS-Protection: 1; mode=block`**: Activates reflective XSS filtering.
* **`Referrer-Policy: strict-origin-when-cross-origin`**: Limits leakage of request paths across origins.
* **`Content-Security-Policy`**: Restricts external scripts to trusted CDNs (Chart.js via jsDelivr) and fonts (Google Fonts), preventing unauthorized third-party script injection.

### 3. Safe Credentials Protocol
* API keys (e.g. `GEMINI_API_KEY`) are loaded via local `.env` and kept strictly server-side.
* Diagnostics endpoints and web interfaces only expose masked identifiers (`AQ.A...Pecg`) and presence booleans. Raw secrets are never sent to the browser or serialized into query logs.

### 4. Input Validation & DoS Prevention
* **Query Prompts**: Enforced length limits (maximum 2,000 characters) on `POST /api/ask`.
* **Dataset Pagination**: Enforced bounds checking on `limit` (max 500 records) and `offset` (non-negative).
* **History Import Batches**: Guardrails restrict imports to a maximum of 500 records per batch to prevent memory exhaustion and DoS.

### 5. No Arbitrary Python Execution
* Visualization generation produces declarative Chart.js configuration specs rather than executing arbitrary user-provided Python scripts, eliminating Remote Code Execution (RCE) vectors.

---

## Security Audit Log (OWASP Standards)

* **Audit Date**: 2026-11-15
* **Audited By**: Krishna Kanth B & Gemini AI
* **Status**:
  * 🟢 **A01: Broken Access Control**: Whitelisted table introspection; read-only SQLite connections; safe static asset serving.
  * 🟢 **A02: Cryptographic Failures**: Safe Credentials Protocol; no plain-text secret storage; `.env` excluded from version control.
  * 🟢 **A03: Injection (SQL / XSS)**: Multi-statement blocking + regex guardrail + `PRAGMA query_only = ON;` engine locks; HTML escaping (`escapeHtml`) on all user-controlled text.
  * 🟢 **A04: Insecure Design**: Dual-engine architecture with graceful degradation; input bounds validation on all endpoints.
  * 🟢 **A05: Security Misconfiguration**: Strict HTTP security headers enforced via ASGI middleware.
  * 🟢 **A06: Vulnerable Components**: Zero unvetted dependencies; standard library SQLite with pinned FastAPI and Pydantic versions.

---

## Reporting a Vulnerability

If you discover a security vulnerability or potential bypass of the read-only execution guardrails, **please do not open a public issue.**

Instead, please report it privately:

1. **Email**: Send vulnerability details to [krishnakanthb13@users.noreply.github.com](mailto:krishnakanthb13@users.noreply.github.com) or initiate a private security advisory through GitHub:
   * Navigate to `https://github.com/krishnakanthb13/reporting-agents/security/advisories/new`
2. **Details to Include**:
   * Description of the vulnerability.
   * Minimal proof-of-concept (PoC) query or input payload.
   * Potential impact or risk assessment.
   * Suggested remediation.

### Response Timeline
* **Initial Acknowledgement**: Within 48 hours.
* **Assessment & Patch**: Within 7 business days depending on severity.
* **Public Disclosure**: Coordinated after the fix has been merged.
