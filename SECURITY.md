# Security Policy: ReportAgent

Security, data privacy, and operational resilience are foundational to the **ReportAgent** architecture. Because this framework synthesizes and executes SQL queries derived from natural language prompts, multi-layered defensive guardrails are enforced.

---

## Supported Versions

| Version | Supported | Security Updates |
| :--- | :--- | :--- |
| `1.2.x` (Current POC) | ✅ Supported | Active bug fixes and security patches |
| `< 1.2.0` | ❌ End of Life | None |

---

## Defensive Security Architecture

### 1. Multi-Layer Read-Only SQL Enforcement
* **String-aware guardrail (`validate_readonly_sql`)**: Strips SQL comments and string literals before validation, then rejects stacked statements, write/DDL/admin keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `ATTACH`, `DETACH`, `VACUUM`, `REINDEX`, `PRAGMA`, `PRAGMA_*`, `SAVEPOINT`, `ROLLBACK`, `COMMIT`, `BEGIN`, `EXEC`, `EXECUTE`, `LOAD_EXTENSION`), and requires the statement to begin with `SELECT` or `WITH`. Comments and semicolons inside string literals do not cause false positives; the SQLite `REPLACE()` scalar function remains usable (write `REPLACE INTO` is blocked by the engine layers below).
* **SQLite authorizer (`conn.set_authorizer`)**: A second engine-level layer permits only `SQLITE_SELECT`, `SQLITE_READ`, `SQLITE_FUNCTION`, and `SQLITE_RECURSIVE`. It denies writes, `PRAGMA`, dangerous functions (`load_extension`, `writefile`, `readfile`, `edit`, `fts3_tokenizer`), and reads of internal tables (`sqlite_master`, `sqlite_schema`, `sqlite_temp_master`, `sqlite_temp_schema`, `sqlite_sequence`, `query_history`) as well as `pragma_*` table-valued functions.
* **SQLite Engine-Level Lock (`PRAGMA query_only = ON;`)**: Every query execution connection enforces SQLite's native C-level read-only lock. Even in the theoretical event of an application bypass, SQLite strictly refuses write operations.
* **Resource bounds**: Query execution is capped at 500 rows (with an explicit `truncated` flag) and guarded by a 5-second progress-handler timeout. Connections are always closed via the `db_connection()` context manager, including on errors and self-healing retries.
* **Execute raw, format for display**: Formatting via `sqlparse` is display-only; the raw synthesized SQL is what executes.

### 2. HTTP Security Headers & Request Guards
All server responses are protected via FastAPI ASGI middleware:
* **`X-Content-Type-Options: nosniff`**: Prevents MIME-sniffing.
* **`X-Frame-Options: DENY`** and **`frame-ancestors 'none'`**: Prevents clickjacking.
* **`X-XSS-Protection: 1; mode=block`**: Enables legacy reflective XSS filtering.
* **`Referrer-Policy: strict-origin-when-cross-origin`**: Limits referrer leakage.
* **`Content-Security-Policy`**: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'`. No inline JavaScript runs; Chart.js 4.4.7 is self-hosted with an SRI hash.
* **Same-origin mutation guard**: Mutating requests (`POST`/`PUT`/`PATCH`/`DELETE`) are rejected with `403` when `Sec-Fetch-Site: cross-site` or when an `Origin` header does not match the request host or configured loopback origins.
* **Content-Type enforcement**: `/api/ask` and `/api/history/import` require `Content-Type: application/json` (otherwise `415`), preventing cross-site `text/plain` simple requests.
* **Rate limiting**: In-memory per-client limits on heavy endpoints (60/min default, 30/min for `/api/ask`, 20/min for diagnostic probes) return `429` with `Retry-After`.
* **Cache control**: The SPA HTML is served with `Cache-Control: no-store`; the favicon is cached for 1 day.

### 3. Safe Credentials Protocol
* API keys (e.g. `GEMINI_API_KEY`) are loaded server-side from the project-root `.env` file (excluded from version control by `.gitignore`), stripped of whitespace, and kept out of client payloads.
* Diagnostics expose only masked identifiers and presence booleans. Keys ≤8 characters mask completely (`****`); longer keys show `first4...last4` (`AQ.A...Pecg`).
* Upstream LLM error messages pass through `sanitize_error_text()`, which redacts the configured secret and key-like fragments before returning to clients, and truncates to 240 characters.
* Optional LLM support is isolated in `requirements-llm.txt`; the app runs offline without it.

### 4. Input Validation & Integrity
* **Query Prompts**: Maximum 2,000 characters, non-empty after trimming (`400`/`422`).
* **Dataset Pagination**: `limit` bounded 1–500; `offset` non-negative; table names restricted to a whitelist; schema introspection excludes internal tables and quotes identifiers.
* **History Listing**: `limit` bounded 1–500.
* **History Import**: Maximum 500 records and 5 MB per request; each record is validated (bounded query/SQL/insight lengths, status enum `SUCCESS|ERROR|RETRIED`, non-negative bounded numeric metrics, parseable UTC-normalized timestamps, normalized JSON trace objects). Invalid records are skipped and counted; writes happen in a transaction with rollback; duplicate `(user_query, created_at)` pairs are skipped.
* **CSV Exports**: Cells beginning with `=`, `+`, `-`, `@`, tab, or CR are prefixed with `'` to neutralize spreadsheet formula injection.
* **Audit integrity**: All persisted timestamps are UTC-normalized; legacy traces reconstructed from stored metadata are explicitly marked `is_reconstructed: true` and report unavailable fields as “Not recorded” rather than inventing content.

### 5. Frontend Injection Protection
* All dynamic values rendered through `innerHTML` are escaped with `escapeHtml` / `escapeAttr` (including quotes); insights/takeaways/recommendations and toast messages use DOM `textContent` / `createElement`.
* Inline event handlers (`onclick`, `onchange`, etc.) are not used; actions flow through `data-action` attributes handled by a single delegated click listener.
* Removed the unsafe ad-hoc `escapeJs` handler-injection pattern; history actions look up records by ID instead of embedding query text in inline JavaScript.
* SQL highlighting is a pure single-pass tokenizer that escapes every segment and token.
* Chart library is self-hosted (`static/js/vendor/chart.umd.min.js`) with SRI metadata in `templates/index.html`; no third-party script CDN is loaded.

### 6. No Arbitrary Python Execution
* Visualization generation produces declarative Chart.js configuration specs rather than executing user-provided Python scripts, eliminating Remote Code Execution (RCE) vectors.

---

## Known POC Limitations

* **No authentication/RBAC**: This POC is intended for local single-user operation (`HOST=127.0.0.1`). The request guard, origin checks, JSON content-type enforcement, and rate limits reduce browser-based CSRF-style reachability, but they are not a substitute for authentication if exposed to a network or multiple users. Do not bind to `0.0.0.0` without adding an authentication layer and TLS.
* **Pattern-based validation**: `validate_readonly_sql` is a string-aware token barrier; it is intentionally paired with the SQLite authorizer and `PRAGMA query_only` rather than relied on alone.
* **In-memory rate limiter**: Rate-limit buckets live in process memory and reset on restart; a multi-process deployment would need a shared store.

---

## Security Audit Log (OWASP Standards)

* **Audit Date**: 2026-12-19
* **Audited By**: Krishna Kanth B & Gemini AI
* **Status**:
  * 🟢 **A01: Broken Access Control**: Whitelisted table introspection; internal `query_history` excluded from schema samples; read-only SQLite connections; same-origin guards on mutations (authentication intentionally out of scope for local POC).
  * 🟢 **A02: Cryptographic Failures**: Safe Credentials Protocol; sanitized upstream errors; `.env` ignored by git; optional SDK isolated.
  * 🟢 **A03: Injection (SQL / XSS)**: String-aware validator + SQLite authorizer + `PRAGMA query_only` engine locks; escaped DOM rendering with no inline handlers; hardened CSP without inline scripts; formula-neutralized CSV export.
  * 🟢 **A04: Insecure Design**: Dual-engine graceful degradation; explicit POC limitations documented; transactional validated imports; row/timeout bounds.
  * 🟢 **A05: Security Misconfiguration**: Security headers, JSON content-type enforcement, origin guard, rate limiting, `Cache-Control: no-store` for SPA HTML.
  * 🟢 **A06: Vulnerable Components**: Dependencies declared with bounded versions (including `sqlparse`); `google-genai` isolated as optional; Chart.js pinned and vendored with SRI.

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
