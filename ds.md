# ReportAgent — Code Audit Findings (`ds.md`)

> **STATUS: RESOLVED (2026-12-19)** — All findings below were addressed in code, tests, and documentation. Sections 1–5 preserve the original pre-fix audit snapshot for traceability (their line numbers refer to the pre-fix files). See **Section 8: Resolution Log** at the end for per-finding status, implemented fixes, verification, and residual POC limitations.
>
> **Final verification:** `pytest` → 76 tests passed · `ruff check .` → clean · `node --check static/js/app.js` → clean · `python -m py_compile ...` → clean.

**Scope:** Full static review of `server.py`, `core/`, `api/`, `agent_pipeline.py`, `seed_data.py`, `run.bat`, `requirements.txt`, `templates/index.html`, `static/js/app.js`, `static/css/styles.css`, and the project docs.

**Method:** Manual code review + verification checks (`py_compile` passed for all Python files; git hygiene checked; dependency/import availability checked). No application code was modified.

**Verified repo state:**
- Working tree clean; `.env` is untracked and properly ignored by `.gitignore`.
- A non-empty `GEMINI_API_KEY` **is present in local `.env`** (value not printed here). `.env.example` is clean.
- `data/reporting_agent.db` exists (ignored, seeded, 139 KB).
- `sqlparse` is installed in the current environment, **but is not declared in `requirements.txt`**.
- `google-genai` is present in the current environment, **but is commented out in `requirements.txt`**.
- No test suite, no CI workflow, no linter/type-checker configuration.

---

## 1. Executive Summary

> **Post-fix note:** The summary below reflects the original audit. Every actionable item was fixed; the current codebase passes 76 tests and is ruff-clean. See Section 8 for the complete resolution ledger.

The architecture is clean and well-separated for a POC (modular routers, core config/security, decoupled static frontend, dual-engine fallback). The biggest problems are in **reproducibility**, **XSS/escaping on the frontend**, **SQL guardrail robustness**, **connection/resource handling**, **timezone inconsistency in the audit trail**, and **documentation that overstates security/integrity guarantees**.

| Severity | Count | Highlights |
|---|---|---|
| Critical | 3 | Undeclared `sqlparse` dependency (fresh install crashes); multiple stored/reflected XSS sinks in `app.js`; regex-only SQL guardrail can be bypassed / false-positive |
| High | 9 | `run.bat` errorlevel bug; connection leaks; non-2xx handling + false success toast; timezone/debounce bug; import endpoint crash + unvalidated fields; CSRF-like reachable mutation endpoints; unversioned CDN script without SRI; seed/history integrity drift; docs contradict implementation |
| Medium | 15+ | CSV export scope mismatch; `limit` validation gaps; `formatAndHighlightSql` clobbers shared state; spinner race; LLM output parsing gaps; schema includes `query_history`; misc |
| Low / Polish | 10+ | Unused imports/config, hard-coded port labels, fragile tab detection, accessibility gaps, pinning/lint/test setup |

---

## 2. Critical Findings

### C1. `sqlparse` is imported at startup but missing from `requirements.txt` (fatal on clean install)
- **Where:** `agent_pipeline.py:18` (`import sqlparse`), `requirements.txt:1-8`.
- **Impact:** `pip install -r requirements.txt && python server.py` fails immediately with `ModuleNotFoundError: No module named 'sqlparse'` on any clean environment. This is masked locally because `sqlparse` happens to be installed.
- **Note:** `google-genai` is also commented out (`requirements.txt:7-8`) yet imported at runtime in `agent_pipeline.py:195,845` and `api/diagnostics.py:91`. Users who set `GEMINI_API_KEY` will silently fall back in the pipeline (exception swallowed at `agent_pipeline.py:294`), and the diagnostics probe will report “Gemini API verification failed: No module named 'google'”.
- **Fix:** Add `sqlparse>=0.5.0` to `requirements.txt`; either add `google-genai` (extras file / optional group) or clearly document `pip install google-genai` and treat `ImportError` explicitly with an actionable message.

### C2. Multiple unescaped HTML injection sinks in the frontend (XSS)
The CSP allows `'unsafe-inline'` scripts (`core/security.py:48-55`), and inline `onclick` handlers are used throughout, so HTML injection executes script. Several user/LLM/import-controlled values reach `innerHTML` unescaped:
- **Insights from LLM/heuristics:** `static/js/app.js:329` (`li.innerHTML = t.replace(...)`), `app.js:332` (`insightRec.innerHTML = ... recommendation`). LLM output or a prompt-injected query can return `<img src=x onerror=...>`. Takeaway type is not validated either (`(takeaways || []).forEach` throws if it is a string).
- **Importable history fields rendered raw:** `app.js:919` (`h.execution_status`), `app.js:923` (`h.created_at`), `app.js:917` (`history_id`, numeric but unvalidated from import). `/api/history/import` accepts arbitrary strings for `execution_status` and `created_at` (`api/history.py:291-309`), stores them, and `loadHistory()` injects them into `innerHTML` unescaped → **stored XSS via imported JSON file**.
- **Observability trace fields:** `app.js:1407` (`trace.execution_status`), `app.js:1415` (`trace.model`), `app.js:1423` (`trace.timestamp`), `app.js:1570` (`execStatus`), `app.js:1606` (`chartType`) are interpolated unescaped. Imported `observability_trace` JSON is echoed back verbatim by `/api/history/{id}/trace` (`api/history.py:230-237`).
- **Toast messages:** `showToast()` injects `message` via `innerHTML` (`app.js:76-79`); server error `detail`/`err.message` flows into it (`app.js:307,1018,1074`).
- **SQL inline handler escaping bug:** `app.js:926` embeds `reRunQuery('${escapeJs(h.user_query)}')`. `escapeJs` (`app.js:1085-1087`) escapes only `'` and `"`, **not `\` or newlines**. A query ending in `\` breaks the handler; newline/backslash can break out of the attribute/JS string.
- **Dataset/schema header labels:** `app.js:578-587`, `app.js:735-750`, `app.js:753-803` interpolate column/table/type strings unescaped (lower risk, DB-derived, but still unescaped).
- **Docs contradiction:** `SECURITY.md:52` claims “HTML escaping (`escapeHtml`) on all user-controlled text” — this is false as listed above.
- **Fix:** Build DOM with `textContent`/`createElement` (or a single `escapeHtml`/`escapeAttr` helper for every interpolation); render markdown as escaped text + safe `<strong>` wrapping; make `showToast` use `textContent`; replace inline `onclick` with `addEventListener` + `data-*` attributes and `JSON.stringify`-style encoding; validate/normalize imported fields server-side; remove `'unsafe-inline'` from CSP script-src once handlers are moved out.

### C3. `validate_readonly_sql` is fragile: both bypass paths and false positives
- **Where:** `agent_pipeline.py:91-119`.
- **False positives:**
  - Comment stripping runs **before** string-literal awareness: `re.sub(r"--.*", "", sql)` (`agent_pipeline.py:96`) truncates any query containing `--` inside a string literal.
  - The `;` check (`agent_pipeline.py:104`) rejects legitimate semicolons inside string literals (e.g., `WHERE notes LIKE 'a;b'`).
  - The forbidden word list (`agent_pipeline.py:107-113`) is regex over raw text, so it blocks string literals/identifiers containing words like `replace`, `begin`, `delete`, `update`, `commit`. Critically, `REPLACE()` is a standard SQLite scalar function that gets blocked (`\bREPLACE\b`).
- **Bypass/whitespace:**
  - `\bPRAGMA\b` does not match table-valued pragma functions like `pragma_table_info(...)` because `_` is a word character: `SELECT * FROM pragma_table_info('orders')` passes validation.
  - `SELECT` from `sqlite_master` / `sqlite_schema` / `query_history` is allowed — the LLM (or a prompt-injected user question) can read the audit table or schema metadata. Whether intentional or not, it is not documented as allowed and widens information exposure.
  - SQLite `cursor.execute` already rejects multi-statements, so blocking `;` is not the real protection; `PRAGMA query_only = ON` (`agent_pipeline.py:501`) is the strong layer and should remain.
  - No forced `LIMIT` / row cap: a generated `SELECT * FROM orders` returns every row in the API payload and in memory (`agent_pipeline.py:503-509,1088-1089`). Blueprint risk table (`docs/architecture_blueprint.md:195`) says `LIMIT 500/1000` is required, but it is not implemented.
- **Fix:** Keep `PRAGMA query_only = ON` and add a hard read-only SQLite **authorizer** (`conn.set_authorizer`) allowlisting `SQLITE_SELECT`/`SQLITE_READ`/`SQLITE_FUNCTION` (deny `sqlite_master`, `query_history`, `pragma_*`, `load_extension`), plus a progress-handler timeout and row cap (`fetchmany(N)` + truncation flag). Use tokenization (sqlparse) rather than raw regex for keyword checks. Document allowed tables/reads.

---

## 3. High-Severity Findings

### H1. `run.bat` `%errorlevel%` inside parenthesized block is always stale (Windows batch bug)
- **Where:** `run.bat:34-44`.
- **Detail:** Inside `if not exist "data\reporting_agent.db" ( ... )`, `%errorlevel%` is expanded when the block is parsed, not after `python seed_data.py` runs. A seeding failure is not caught (or a prior non-zero exit causes a false failure). Also `run.bat` doesn't verify Python ≥ 3.10 (only `where python`), doesn't install requirements, and uses `pause` on failures.
- **Fix:** Use `if errorlevel 1 (...)` (or `EnableDelayedExpansion` + `!errorlevel!`), add `python -c "import sys; sys.exit(sys.version_info < (3,10))"`, and optionally create/use a venv and run `python -m pip install -r requirements.txt`.

### H2. SQLite connection leaks on error paths
- **Where:**
  - `agent_pipeline.py:499-506` opens `conn`, then `except sqlite3.Error` (`agent_pipeline.py:544-577`) never closes it. Every failed attempt leaks a connection, including across retries.
  - `api/datasets.py:24-61`, `api/schema.py:15-71`, `api/dashboard.py:15-54`, `api/history.py:140-151,157-166,199-208,216-225,269-313,326-330`, `api/diagnostics.py:35-46` — `conn.close()` is not in `finally`, so any exception leaks the connection and leaves the DB potentially locked.
  - `core/config.py:32-41` same pattern in `ensure_db_schema`.
- **Fix:** Centralize a context-manager helper in `core/config.py` (e.g., `@contextmanager def db_connection(): conn = ...; try: yield conn; finally: conn.close()`), use it everywhere, and set `PRAGMA busy_timeout` / WAL mode for concurrent requests.

### H3. `POST /api/ask` failures are reported as success in the UI; non-2xx responses are not handled
- **Where:** `static/js/app.js:288-311`.
- **Detail:** `const data = await res.json()` is called without checking `res.ok` or `data.success`. FastAPI 400/422 responses return `{detail: ...}`, after which `renderQueryResult(data)` throws on `data.insights.headline`, and the catch shows a confusing `Query error: ...`. Even when the pipeline returns `success: false` (guardrail rejection/SQL error), `submitQuery` sets all stage pills to `completed` and shows “Agent pipeline completed successfully”. Empty-query submits silently do nothing (`app.js:274-275`).
- **Fix:** Check `res.ok`, inspect `data.success`, surface `data.error`/`detail` properly, only mark pills completed on success, and show validation feedback on empty/overlong input.

### H4. Audit-trail timestamps mix UTC and local time; debounce is broken outside UTC
- **Where:**
  - `agent_pipeline.py:1064` inserts `created_at` with `datetime('now')` (UTC).
  - `seed_data.py:204,219` inserts local `datetime.now()` timestamps.
  - `api/history.py:280` import default uses local `datetime.datetime.now()`.
  - `agent_pipeline.py:1039-1042` parses stored `created_at` and compares against local `datetime.now()`.
  - `api/diagnostics.py:71` reports local time; `api/history.py:168,187` export filenames/timestamps use local time.
- **Impact:** In any non-UTC timezone, the 10-second duplicate-suppression debounce computes a large offset and never dedupes (or dedupes incorrectly), and the audit trail displays inconsistent timestamps.
- **Fix:** Standardize on UTC ISO-8601 everywhere (`datetime.now(timezone.utc)`); parse with explicit UTC; migrate seeded/imported rows; display with local formatting only in the UI.

### H5. History import accepts unvalidated record shapes and can 500/leak connections
- **Where:** `api/history.py:239-321`.
- **Issues:**
  - `observability_trace` only converts `dict` → JSON string (`api/history.py:302-304`). A list/number/bool raises `sqlite3.InterfaceError` during binding, uncaught → HTTP 500 and leaked connection/transaction.
  - `generated_sql`, `execution_status`, `summary_insights`, `created_at` are all coerced with `str(...)` and stored with no type/length/format validation; these flow into the UI (see C2).
  - No `try/except/finally` around the loop; a mid-batch failure leaves no rollback and no `conn.close()`.
  - No total request-size limit — only record count (`MAX_IMPORT_RECORDS = 500`, line 265) is capped; a 500-record payload with huge strings/JSON still parses fully into memory. The route also accepts a body from any `Content-Type`, including cross-site `text/plain` (`request.json()` ignores content type).
  - `skipped_count` only counts duplicates; non-dict/invalid entries are silently skipped without being reported (`api/history.py:275-279`), while `total_submitted` still counts them.
- **Fix:** Validate each record with a Pydantic model (bounded string lengths, enum status, ISO timestamp, `observability_trace` as optional string/dict), wrap in a transaction with rollback/`finally`, add request size middleware, and enforce `application/json` + origin/CSRF checks.

### H6. Mutating endpoints are unauthenticated and reachable cross-origin without CORS preflight
- **Where:** `api/history.py:239` (`POST /api/history/import`), `api/history.py:323` (`DELETE /api/history`), `api/query.py:17` (`POST /api/ask`), `api/diagnostics.py:75,118` (paid LLM calls).
- **Detail:** Defaults bind `127.0.0.1` (good), but there is no authentication, no Origin/Referer check, no CSRF protection, and no rate limiting. Because `request.json()` parses regardless of `Content-Type`, a malicious webpage can send a cross-site `text/plain` POST with a JSON body (simple CORS request, no preflight) to `/api/history/import` or `/api/ask` to mutate state or trigger LLM calls. If `HOST` is changed to `0.0.0.0`, the exposure becomes network-wide.
- **Fix:** Enforce `Content-Type: application/json` (or a CSRF token / Origin allowlist) on mutations, add rate limiting on `/api/ask` and diagnostic probes, and explicitly warn/refuse non-loopback binding without auth.

### H7. Unversioned third-party CDN script without SRI; weak CSP directives
- **Where:** `templates/index.html:23` (`https://cdn.jsdelivr.net/npm/chart.js`), `core/security.py:48-55`.
- **Detail:** The CDN URL floats on “latest” Chart.js (supply-chain/reproducibility risk) and has no `integrity`/`crossorigin`. CSP lacks `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'`, and `form-action 'self'`; it allows `'unsafe-inline'` for scripts/styles (styles are heavily inline by design; scripts need not be). `X-XSS-Protection` is deprecated but harmless.
- **Fix:** Pin Chart.js to a version (or self-host under `static/`) with SRI; remove inline JS handlers and drop `'unsafe-inline'` from `script-src`; add `object-src 'none'; base-uri 'self'; frame-ancestors 'none'`.

### H8. Seed data and synthesized traces contain fabricated audit claims (integrity)
- **Where:** `seed_data.py:190-221`; `api/history.py:17-135`.
- **Detail:**
  - The seeded `query_history` rows contain hard-coded insights (“Analytics and Automation generated 68% of total revenue”, “SMB ... 24.4% ... Enterprise ... 5.0%”) that are not computed from the seeded data; the seeded SQL results are not actually executed. This undermines the “audited” audit trail.
  - `generate_synthesized_trace()` fabricates a full Stage 1 prompt, “raw LLM response”, and `"engine_mode": "Gemini API Active"` even for records created in offline heuristic mode or by seed. It sets `is_reconstructed: true`, but the displayed payload still presents invented prompts/responses as if they were real telemetry.
  - Its hard-coded schema prompt lists `orders (... discount_pct)` while the real column is `discount_percent` (`seed_data.py:57`, `agent_pipeline.py:70`).
- **Fix:** Compute seed insights from actual seeded queries (or mark seeded rows clearly as sample data with no fake insights); in synthesized traces use honest neutral text (“trace not captured at execution time”), do not claim a model/engine that wasn’t used, and correct the schema field name.

### H9. Documentation materially contradicts implementation / overstates guarantees
- **Items:**
  - `CODE_DOCUMENTATION.md:355-415` shows `CHECK` constraints and abbreviated columns that do not exist in `seed_data.py:29-87` (no `CHECK`s at all; `orders` has `discount_percent`, extras).
  - `SECURITY.md:52` claims HTML escaping on all user-controlled text (false, see C2).
  - `SECURITY.md:55` claims “Zero unvetted dependencies” and “pinned FastAPI and Pydantic versions” — requirements use loose `>=` bounds and omit `sqlparse`.
  - `SECURITY.md:19` says “AST/regex pattern validation” — only regex is used (`agent_pipeline.py:91-119`).
  - `CODE_DOCUMENTATION.md:121` calls `get_db()` “thread-safe” — it simply opens a new connection without configuration; the docstring overstates it.
  - `README.md:146` duplicates “### 2.” section headings.
  - `README.md:176`, `.env.example:15`, `index.html:491,635` use `gemini-3.1-flash-lite`; verify this model identifier is actually valid for the Google account/SDK in use. `docs/` still describes a Streamlit/Plotly/5-tab/5-viewer design while implementation is FastAPI/Chart.js/6 viewers — should be labeled historical or updated.
- **Fix:** Update docs to match code, or add `CHECK` constraints to `seed_data.py` if the documented schema is desired; soften security claims to actual guarantees; single-source the model name/config.

---

## 4. Medium-Severity Findings

### M1. CSV export scope is misleading and formula-injection prone
- **Where:** `static/js/app.js:624-631`, `app.js:499-506`, `api/history.py:170-182`.
- `exportCurrentTableToCSV` exports only `currentTableData.rows` (default first 100 loaded rows), not the full table and not the currently filtered rows — button tooltip says “Export visible table records” but the filter view is ignored. `exportPreviewToCSV` exports all query rows client-side (fine) though the preview table shows 15.
- CSV cells starting with `=`, `+`, `-`, `@` are not neutralized for spreadsheet formula injection (user/LLM-controlled `summary_insights`/`user_query` in history CSV).
- History CSV omits `observability_trace`, `history_id` of imported records is not preserved; JSON export includes `observability_trace` as a raw string, while `/api/history/{id}` returns it as string too — consistent-ish but per-row export uses `export_version: "1.0"` (`app.js:1039`) vs bulk `"1.1"` (`api/history.py:185`).
- **Fix:** Clarify/implement filtered vs paginated export (or fetch all pages), prefix risky CSV cells with `'`, unify export schema/version.

### M2. `formatAndHighlightSql` mutates global `lastFormattedSql` while rendering traces
- **Where:** `static/js/app.js:113-162`, called from `app.js:1550` inside the observability modal and `app.js:335` for live results.
- Opening a history trace for Stage 1 SQL overwrites `lastFormattedSql`, so the Ask tab’s “Copy” button (`copySqlCode()` uses `lastFormattedSql`, `app.js:490`) can copy the trace’s SQL instead of the live query’s SQL.
- Also, keyword highlighting runs after string highlighting (`app.js:144-159`), so keywords inside strings get nested `<span>` tags; numeric tokens have `.sql-num` CSS but are never highlighted.
- **Fix:** Make `formatAndHighlightSql` a pure function (no global side effect); set `lastFormattedSql` only in `renderQueryResult`; tokenize or highlight in a single pass.

### M3. Frontend race conditions on concurrent submits and clearing
- **Where:** `static/js/app.js:273-312`, `app.js:201-265`.
- `submitQuery` aborts the previous controller but the previous call’s `finally` (`app.js:309-311`) still hides `submitSpinner` while the new request is running. Pills are also reset/completed by stale calls.
- `clearQuery` schedules hiding `queryResultArea` after 200 ms (`app.js:218-222`); if a new query completes within that window, new results get hidden.
- After successful completion `currentAbortController` is never nulled.
- **Fix:** Track a request sequence/token; only mutate UI/spinner/pills if the response matches the latest token; cancel the pending clear timer on new render; null controllers in `finally`.

### M4. `GET /api/history` limit is unbounded and negative limits return all rows
- **Where:** `api/history.py:137-152`.
- `limit: int = 100` has no validation. SQLite treats `LIMIT -1` as no limit; `?limit=100000000` is allowed.
- **Fix:** Use `Query(default=100, ge=1, le=500)` (and same bounds style everywhere).

### M5. `POST /api/diagnostics/test-llm` returns raw upstream exception text
- **Where:** `api/diagnostics.py:107-116`.
- `"error": str(e)` may expose endpoint URLs, quota details, or provider internals; it is also rendered into logs/UI. Mask/truncate to a safe message server-side and log details locally.
- Also `api_key = os.environ.get("GEMINI_API_KEY", "").strip()` here is stripped, while `agent_pipeline.py:187,842` uses `os.environ.get("GEMINI_API_KEY")` unstripped — a whitespace-only value is treated as configured there and causes a failed call/fallback. `core/config.py` doesn't expose `GEMINI_API_KEY` at all (read directly from env in 2+ places).
- `db_size = DB_PATH.stat().st_size` (`api/diagnostics.py:28`) is unprotected against concurrent file changes.

### M6. `agent_pipeline.py` duplicates configuration and can load the wrong `.env`
- **Where:** `agent_pipeline.py:21-24` (`load_dotenv()` with no path, own `DB_PATH`, own `LLM_MODEL`) vs `core/config.py:15-21` (`load_dotenv(BASE_DIR / ".env")`, `DB_PATH`, `LLM_MODEL`).
- Import order matters: `api/query.py` imports `agent_pipeline` before other modules import `core.config`, so the first `.env` load may come from CWD rather than the project root. `seed_data.py:13-14` hardcodes `data/reporting_agent.db` and ignores `DB_PATH` — if a user sets a custom `DB_PATH`, seeding writes the default file while the server reads the configured path (empty/missing DB errors).
- Relative `DB_PATH` values (e.g., `data/reporting_agent.db`) resolve against CWD rather than `BASE_DIR` (`core/config.py:19`), so launching from another directory points at a different DB.
- `int(os.environ.get("PORT", "8096"))` (`core/config.py:18`) raises at import on invalid values with no clear message.
- **Fix:** Have `agent_pipeline.py` and `seed_data.py` import `DB_PATH`/`LLM_MODEL`/`GEMINI_API_KEY` from `core.config`; load dotenv once with `BASE_DIR / ".env"`; resolve relative `DB_PATH` against `BASE_DIR`; validate `PORT` with a helpful error.

### M7. `seed_data.py` determinism and data-integrity gaps
- **Where:** `seed_data.py:13-16,115,147,177`.
- Despite the “deterministic” docstring, dates are relative to `datetime.now()`, so runs differ over time; not reproducible for tests/audits.
- `resolved_at` for tickets can be in the future: `days_ago` can be 2 (48h ago) plus up to 72h (`seed_data.py:175-177`), i.e., up to 24h after now.
- No `PRAGMA foreign_keys = ON` during seed or querying; relationships aren't enforced (documented as REFERENCES only).
- Sample history rows inserted without `observability_trace` (fine; trace synthesis path covers them, but see H8).
- Customers/orders can reference churned customers or inactive products without business-rule constraints (minor realism).
- **Fix:** Anchor dates to a fixed/seeded reference date (parameterize), clamp `resolved_at <= now`, enable foreign keys on connections if desired, compute sample insights from actual data.

### M8. Visualization spec edge cases
- **Where:** `agent_pipeline.py:581-796`, `static/js/app.js:367-479`.
- `resolved_y_cols` fallback (`agent_pipeline.py:667-668`) may pick a non-numeric column (e.g., last column is text), then coercion produces all `0.0` series instead of signaling “not chartable”.
- Chart truncates to first 20 rows silently (`agent_pipeline.py:705`); table preview shows 15; `row_count` may be much larger — no “showing first N” indicator. Also no sort for non-date category charts.
- Doughnut is forced to bar only server-side when `row_count > 6`; the client chart switcher (`app.js:481-487`) lets users switch a 20-label result to doughnut, and the palette only has 8 colors (`app.js:411-418`), leaving labels without distinct colors.
- `display_rows`/labels use `str(None)` → `"None"` (`agent_pipeline.py:706`) rather than `"N/A"`; note `r.get(col, "N/A")` returns `None` if key exists with null.
- Chart-type parsing (`agent_pipeline.py:671`) uses broad `.replace("chart","")`; `switchActiveChartType` resets `horizontal = false`, losing intended horizontal layout when returning to bar (`app.js:484`).
- `col_profiles` marks bool as numeric (`isinstance(True, int)`), and `is_date` uses substring checks (`"day"` matches unrelated names).
- **Fix:** Validate numeric Y selection (fall back to `chart_type: "none"` with message if none), surface truncation, handle null labels, guard doughnut > N or cap slices, preserve orientation per type, use stricter type detection.

### M9. `generate_executive_insights` fragility
- **Where:** `agent_pipeline.py:800-956`.
- Heuristic uses `columns[0]` as the “entity label” (`agent_pipeline.py:902`) even when the first column is an ID or unrelated field (e.g., `customer_id`), producing headlines like “1 leads with ...”.
- Sorting `sorted(rows, key=lambda r: r.get(num_col, 0))` (`agent_pipeline.py:906`) can raise `TypeError` on mixed numeric/string values; exceptions aren't caught in the heuristic path (only the LLM path has `try/except`).
- `top_val:,` formatting (`agent_pipeline.py:913,916`) assumes numeric; `share_pct` on zero/negative totals is unhelpful; `numeric_summary` includes ID columns and sums them (e.g., summing `customer_id`).
- LLM JSON parse only strips fences and calls `json.loads` (`agent_pipeline.py:869-871`); if the model adds prose, json fails and fallback silently loses telemetry; returned `insights` shape (`headline`, `takeaways`, `recommendation`) is not validated before returning to the client (frontend assumes arrays).
- **Fix:** Exclude `*_id` from numeric summary, pick the first non-numeric/non-ID column as label, coerce numeric safely, guard formatting, validate LLM JSON with fallback regex/pydantic, and enforce shape defaults.

### M10. `generate_sql_llm` parsing/fallback issues
- **Where:** `agent_pipeline.py:185-453`.
- On invalid LLM output, it falls back to using the raw response as SQL (`agent_pipeline.py:265`) instead of falling back to the offline semantic engine, so a non-SQL/refusal/JSON-without-`sql` response produces a rejected query and a failed user flow. If `parsed_json["sql"]` is not a string, `format_sql_query` returns `""` (`agent_pipeline.py:28-29`) → guardrail rejection.
- The formatted SQL is what gets executed (`formatted_sql` returned from Stage 1 and passed to `execute_sql_with_healing`, `agent_pipeline.py:964-967`); formatting should be display-only to avoid any `sqlparse` reindent altering semantics/comments.
- Semantic template pattern ordering has overlaps: e.g., query “Show customer by region” matches region before customer; “top products by category” matches `product`/`category` first (`agent_pipeline.py:300`), so chart/intent may not match phrasing. “Which segment has highest churn?” hits `churn` before `segment` (intentional) but “status” broad (`"status" in q`) can hijack unrelated queries.
- `api_key` not `.strip()`-ed (see M5).
- **Fix:** Return raw SQL for execution and formatted SQL only for display; validate `parsed_json["sql"]` is a non-empty string and validation-safe before use; on failure/invalid JSON fall back to the heuristic engine; add ordered/explicit intent matcher + tests.

### M11. `api/schema.py` exposes `query_history` and interpolates DB-derived names into SQL
- **Where:** `api/schema.py:17-50`.
- `SELECT name FROM sqlite_master WHERE type='table'` includes `query_history`; schema view returns its columns, row counts, and **3 sample rows** (`support_tickets` etc. too) — sample rows from `query_history` include user queries/prompts to the UI schema tab. `VALID_TABLES` in datasets excludes `query_history`, so this is likely unintended.
- Table names from `sqlite_master` are inserted into f-strings (`PRAGMA table_info({tbl})`, `SELECT COUNT(*) FROM {tbl}`). Names are DB-derived, but a table with spaces/quotes breaks or can be exploited if an external process creates such a table; use double-quoted identifiers after validation.
- **Fix:** Filter `query_history` (or explicitly whitelist user-facing tables), quote identifiers, and avoid returning sample rows from internal tables.

### M12. `api/schema.py` lineage bug for implicit target columns
- **Where:** `api/schema.py:35-44,61-69`, `static/js/app.js:706`.
- `PRAGMA foreign_key_list` can return `to_column = None` when a FK references the parent primary key without an explicit column. `referenced_by` then stores `parent_column: null`, so inline lineage filtering (`r.parent_column === c.name`, `app.js:706`) never matches and the schema view loses parent/child chips.
- **Fix:** Resolve `to_column` to the parent table's PK when None.

### M13. `api/datasets.py` per-request table scans and no error handling
- **Where:** `api/datasets.py:27-31`.
- Counts all 4 tables on every request (`SELECT COUNT(*)`), which is unnecessary overhead as data grows; acceptable for seeded POC but worth caching or accepting a count parameter. `limit=100` requested by frontend but default 50 in API. No `res.ok`/error handling in `loadDataset` (`app.js:509-513`) so invalid table/network errors become unhandled rejections.
- **Fix:** Try/finally connection close, fetch counts only as needed or return totals separately, add frontend error handling and `offset` pagination controls.

### M14. `api/dashboard.py` null/edge handling mostly okay; minor
- **Where:** `api/dashboard.py:18-66`.
- `active_rate` guarded when `total_cust` is 0; good. But uses `or 0.0` on `ROUND(SUM(...))` — correct for NULL; `active_cust` could be `None` only if `total_cust` is 0, guarded. No try/finally close (H2). Charts hard-code segment colors (`app.js:873`) with only 3 colors; adding a new segment yields undefined color. `loadDashboard` has no `res.ok`/error handling.
- Also dashboard `category_revenue` joins all orders; fine.
- **Fix:** Context-manage connection; generate palette dynamically.

### M15. `api/history.py` route/order/edge details
- `/history/export` and `/history/{history_id}` ordering is correct (static before dynamic). `/history/{id}/trace` works.
- `generate_synthesized_trace` uses `float(data.get("execution_time_ms", ...) or 10.0)` — a legitimate 0.0 latency becomes 10.0; `int(row_count)` could throw on malformed imported strings (e.g., `row_count="abc"` → `int()` raises, endpoint 500s when opening trace). `api_history_import` accepts `row_count` parsed safely with fallback 0, so DB values are numeric; but manual DB edits or other imports could break. `exec_time` similarly float conversion without try. Wrap defensively.
- `api_history_single` and `trace` return `observability_trace` raw; fine but validate/JSON-parse consistency.
- `delete /history` doesn't reset `sqlite_sequence`; minor (IDs keep increasing, fine).
- **Fix:** Safe parsing helpers, `is_reconstructed` honest payload (H8), consistent JSON shape.

### M16. Diagnostics pipeline test reports "success" based only on pipeline flag; LLM errors masked
- `api/diagnostics.py:124-135`: `success: res.get("success", False)` is good, but `agent_pipeline` LLM exceptions are printed and silently swallowed (`agent_pipeline.py:294-295,898-899`), so diagnostics says “Gemini LLM Active” while queries silently use heuristics. `/api/diagnostics/test-llm` tests connectivity separately, but `/api/ask` gives no indication of fallback mode. Add `engine_mode` to `/api/ask` response/trace (stage 1 trace has it, but top-level result doesn't) and return an explicit warning when LLM fails.
- `api_test_llm` `from google import genai` import error is reported as generic verification failure; distinguish “SDK not installed” from auth/network errors.

---

## 5. Low-Severity / Quality Findings

1. **Unused imports/config:** `server.py:9` `sys`; `server.py` doesn't use `APP_ENV` (but imports indirectly via config); `.env.example:19` `LOG_LEVEL` never read; `agent_pipeline.py:16` `Tuple` unused; `api/query.py:8` `JSONResponse` used yes; `api/history.py` `Request` used.
2. **`server.py` always runs `reload=True`** (`server.py:69`). That's a dev reloader in all environments; `APP_ENV` exists but is unused. Use `reload=(APP_ENV == "development")`, fail fast with a clear message if DB is missing, and consider seeding/migrating in a FastAPI lifespan event. The browser-open thread is only in `__main__` (good), but `reload=True` spawns a child process; verify the browser opens exactly once across reloaders.
3. **Hard-coded “8096” in UI copy** even when `PORT` is configured: `app.js:1285` (“initialized on port 8096”), `index.html:556` (“Port 8096”). Diagnostics shows actual host/port once loaded; the badge does not update (`app.js:1195` updates `diagHostPort` only). Read port from diagnostics payload for the badge.
4. **Fragile tab activation logic:** `app.js:93-97` matches tab buttons by `textContent.toLowerCase().includes(tabId)` as a fallback; `data-tab` already exists. Prefer strict `data-tab === tabId`. `switchTab` doesn't handle unknown tab gracefully (no-op).
5. **`loadSchema`/`loadDashboard`/`loadDiagnostics` error handling:** `loadSchema` (653-655) and `loadDashboard` (810-812) don't check `res.ok`; failed requests throw inside unawaited async calls, producing unhandled rejections and leaving stale/blank UI. `loadDiagnostics` has try/catch. Add consistent error toasts and loading/empty states.
6. **`renderQueryResult` assumptions:** `data.insights` / `data.columns` / `data.rows` assumed present; add defaults (`const insights = data.insights || {}`). `takeaways` assumed array of strings (see C2/M9). `rowCountPreview` shows number; fine.
7. **`renderChart` when `Chart` is unavailable** (CDN blocked/offline) throws uncaught, aborting rendering after SQL/table were set; add a graceful fallback notice and `typeof Chart === 'undefined'` guard.
8. **`activeVizData` not cleared** when `renderChart` gets an empty spec (`app.js:373-377` returns before resetting); stale data remains reachable programmatically. Set `activeVizData = null` and destroy/reset chart first (it does destroy before check; good).
9. **Clipboard calls have no `.catch`:** `copySqlCode` (`app.js:491-496`), `copySnippetText` (`1381-1389`), `copyTraceJSON` (`1715-1722`), `copyConsoleLogs` has catch. Add rejection handling/toast on unsupported contexts.
10. **`testPipelineHealth` regex typo:** `app.js:1262` uses `result.generated_sql.replace(/\\s+/g, ' ')` (matches literal `\s+`), so whitespace is not collapsed as intended. Use `/\s+/g`. Also guard `result.generated_sql` undefined.
11. **Toast type `'warning'`** is passed from `openLiveObservabilityModal` (`app.js:1312`) but `showToast` only styles `success`/`error`, else accent; harmless but inconsistent. Standardize toast types.
12. **`index.html` favicon links**: `type="image/svg+xml"` for `/favicon.ico` (which serves SVG) and `og:image` points to an SVG `.ico` path; most platforms expect PNG for `og:image`. Minor.
13. **Accessibility:** tabs lack `aria-selected`/`aria-controls` and keyboard arrow navigation; modal lacks `role="dialog"`, `aria-modal`, focus trap, and focus restoration; `.prompt-chip` is a `<span>` with `onclick` (not keyboard focusable — should be `<button>`); custom `.api-status-pill` also clickable `div`. Improve semantics.
14. **`escapeHtml` doesn't escape `'`** (`app.js:1082`), which is fine for text contexts but dangerous if ever used in single-quoted attributes; add `escapeAttr` or include `&#39;`.
15. **README/Docs:** duplicate section heading “### 2. How to Verify API Presence...” after another “### 2.” (`README.md:140-150`); `docs/architecture_blueprint.md` references Streamlit/Plotly/DuckDB/LangChain while implementation is FastAPI/Chart.js/SQLite (historical blueprint — label as such). `CODE_DOCUMENTATION.md:197` says “zero inline CSS or JS scripts” — template contains extensive inline `style` attributes and inline handlers/quote-heavy markup; app.js is external though.
16. **`server.py` index endpoint** reads template from disk per request without caching/control headers (`server.py:52-56`); fine for dev, add `Cache-Control: no-store` for HTML or cache with invalidation.
17. **No `Content-Type` enforcement on `/api/ask` beyond FastAPI/Pydantic**: Pydantic will parse; cross-site text/plain JSON still reaches it (H6). Consider `StrictJSON` middleware or CSRF/origin check.
18. **SQL formatting call on every path** (`format_sql_query`) uses sqlparse even for heuristic results; okay, but if sqlparse fails it silently returns raw `sql.strip()` (`agent_pipeline.py:38-39`), which is good.
19. **`api/query.py` validation:** `QueryRequest.max_length=2000` applies before strip; `cleaned_query` check duplicates it; fine. It returns HTTP 200 even when pipeline fails (`success: false`) — consider 200 with explicit `success` (by design) but documented.
20. **`seed_data.py` “query_history” table gets seeded sample rows with `execution_time_ms` values but no `observability_trace`**; legacy trace synthesis handles it. Good to keep if H8 fixed.

---

## 6. Suggested Quality & Solid Improvements (Prioritized)

### P0 — Correctness & Safety (do first)
1. **Fix `requirements.txt`:** add `sqlparse` (required), add an optional extras section or docs for `google-genai`; pin upper bounds/tight versions for reproducibility. Add `requirements-dev.txt` with `pytest`, `httpx`, `ruff`, `pytest-cov`.
2. **Harden SQL execution:**
   - Keep `PRAGMA query_only = ON` and add `conn.set_authorizer` allowlist (deny `sqlite_master`, internal tables, pragma functions, `load_extension`, writes).
   - Enforce row cap + query timeout (progress handler), return `truncated` flag.
   - Execute raw (unformatted) SQL; format only for display.
   - Replace regex keyword checks with token-based checks (or keep regex as secondary after tokenization); allow `REPLACE()` function while blocking write opcodes via authorizer.
   - Add unit tests covering bypass strings, comments, literals, `WITH`, `pragma_*`, multi-statement attempts.
3. **Fix XSS everywhere in `app.js`:** default to `textContent`/DOM nodes; escape all interpolations; remove inline handlers; use `data-*` + delegated listeners; fix `escapeJs` (or eliminate it); make `showToast` text-only; add CSP hardening once inline handlers are gone.
4. **Unify config & DB lifecycle:**
   - `core/config.py` is the single source of `DB_PATH`, `LLM_MODEL`, `GEMINI_API_KEY` (with `.strip()`), host/port, `APP_ENV`.
   - Resolve relative `DB_PATH` against `BASE_DIR`.
   - Provide `@contextmanager def db_connection()` closing connections in `finally`, `row_factory`, `busy_timeout`, optional WAL; use in every router and pipeline.
   - Make `seed_data.py` import `DB_PATH` from `core.config` and become importable/idempotent with a `--force`/CLI flag.
5. **Standardize timestamps to UTC ISO-8601** everywhere (inserts, seed, import defaults, debounce comparisons, exports) and update frontend formatting.
6. **Fix history import/export:**
   - Pydantic-validate each record; bound string lengths and payload size; enum-check status; normalize trace field to JSON string.
   - Wrap batch in transaction with rollback + `finally` close.
   - Enforce `application/json` + origin allowlist/CSRF token on mutations; rate-limit `/api/ask` and LLM probes.
   - Bounds-check `limit` with `Query(ge=1, le=500)`; add `offset`/cursor pagination for history if needed.
   - Unify export schema/version and add CSV formula-injection guard.
7. **Fix `run.bat`:** use `if errorlevel 1` / delayed expansion; verify Python version; optionally install requirements; keep messages accurate; consider a cross-platform `run.sh`/`python -m` guidance in README.
8. **Align docs with reality:** update `CODE_DOCUMENTATION.md` schema/behavior, `SECURITY.md` audit matrix, fix `discount_pct` typo in synthesized trace, mark historical docs, remove duplicate README headings.

### P1 — Robustness & Integrity
9. **Make seed data honest and deterministic:** fixed reference date (or env-configured anchor), compute sample insights by running the seeded sample queries or label sample rows clearly, clamp resolved dates, add `PRAGMA foreign_keys = ON` if relationships should be enforced; optionally add CHECK constraints if documented schema is desired.
10. **Fix synthesized traces:** never claim Gemini/engine mode or fake prompt/response when not captured; label reconstructed telemetry prominently in UI.
11. **Frontend state/race hardening:** request tokens for stale-response handling, cancel clear timer on render, null abort controllers, pure SQL highlighter, per-chart orientation state, `res.ok` checking in all loaders, graceful Chart.js-offline fallback, clipboard rejection handling, `activeVizData` reset.
12. **Pipeline resilience:** validate LLM SQL output before executing; fall back to heuristic on invalid JSON/non-string SQL; add JSON extraction fallback for Stage 4; validate insights shape; safe numeric sorting; exclude ID columns from summaries; return `engine_mode`/warnings in `/api/ask` and trace top-level.
13. **Schema/dataset hygiene:** exclude internal `query_history` from `/api/schema` sample rows; quote identifiers; resolve implicit FK parent columns to parent PK for lineage; consider caching table counts.
14. **Diagnostics privacy:** mask upstream error details; report `google-genai` availability distinctly; avoid returning raw exception strings to clients; add `/api/health` liveness endpoint without DB-heavy checks.
15. **Server lifecycle:** `reload` only in development (`APP_ENV`); fail fast or auto-seed when DB missing; clear startup log; consider adding CORS-free origin middleware and security headers for static assets too.

### P2 — Maintainability & DX
16. **Add tests:**
    - Unit: `validate_readonly_sql` matrix, `format_sql_query`, visualization spec invariants, insights heuristics, seed determinism.
    - API: FastAPI `TestClient` tests for `/api/ask`, `/api/datasets` bounds, `/api/schema` lineage, `/api/history` export/import roundtrip + invalid payloads, `/api/diagnostics`.
    - Frontend: at minimum lint (ESLint) and a small Playwright/agent-browser smoke test for the tabs, query flow, trace modal, chart switcher, and import.
    - Add CI (GitHub Actions) running ruff + pytest + compile on Windows/Ubuntu.
17. **Tooling:** `pyproject.toml` with ruff/black config, mypy/pyright (optional), pre-commit hooks; consistent line lengths; remove unused imports.
18. **Frontend structure:** consider extracting helpers (`escapeHtml`, `formatSql`, `downloadCsv`, `apiFetch`) into modules or a small bundle; replace ad-hoc inline styles with CSS classes; centralize API fetch with error handling; add loading skeletons/empty states; use `localStorage` safely (try/catch for privacy modes).
19. **Accessibility & UX:** semantic buttons for chips/pills; ARIA tabs/dialog; focus trap/restore for modal; visible focus states (exists); reduced motion already handled; add keyboard-accessible modal close and `aria-live` for toasts.
20. **Config clarity:** surface `LOG_LEVEL` (or remove from `.env.example`), document optional `google-genai` install, document that history/import endpoints are local-only/unauthenticated POC, and add `.env` security note.

---

## 7. Quick-Win Checklist

- [x] Add `sqlparse` to `requirements.txt`; document/install `google-genai` separately (`requirements-llm.txt`).
- [x] Escape HTML in `app.js` insights, recommendation, toasts, history rows, observability meta strip.
- [x] Replace `escapeJs` + inline `onclick` in history rows with event delegation/data attributes.
- [x] Check `res.ok` and `data.success` in `submitQuery`; do not show success toast on failed pipeline.
- [x] Close SQLite connections in `finally` (pipeline, routers, diagnostics) via `db_connection()`.
- [x] Normalize all timestamps to UTC and fix the 10-second debounce comparison.
- [x] Bounds-check `/api/history` `limit`; validate import records; reject non-JSON content types on mutations.
- [x] Fix `run.bat` errorlevel handling and Python version check.
- [x] Pin Chart.js version + SRI; tighten CSP directives (self-hosted Chart.js 4.4.7, no inline scripts).
- [x] Reconcile `CODE_DOCUMENTATION.md`/`SECURITY.md` with implementation; fix `discount_pct` typo.
- [x] Remove fake seeded insights or compute them from real queries; mark synthesized traces honestly.
- [x] Add tests/CI and `ruff`.

---

## 8. Resolution Log (Completed 2026-12-19)

### 8.1 Verification Snapshot

| Check | Result |
|---|---|
| `pytest` | **76 passed** (0 failed) |
| `ruff check .` | **All checks passed** |
| `node --check static/js/app.js` | **Exit 0** |
| `python -m py_compile` (all Python modules) | **Exit 0** |
| Manual offline pipeline smoke run | `success=True`, 4 rows, `bar` chart, `Offline Heuristic Rules` |

### 8.2 Per-Finding Status

#### Critical
| ID | Status | Resolution |
|---|---|---|
| C1 | ✅ Fixed | Added `sqlparse>=0.5.0,<1.0.0` to `requirements.txt`; isolated optional `google-genai` in new `requirements-llm.txt`; diagnostics reports `sdk_installed` and distinguishes missing SDK (`error_code: "sdk_missing"`); docs updated. |
| C2 | ✅ Fixed | `app.js` rewritten to escape all dynamic HTML (`escapeHtml`/`escapeAttr`, `textContent`, DOM construction); insights/recommendations render via safe DOM nodes; `showToast` text-only; history rows and trace modal fully escaped; `escapeJs` removed; all inline handlers replaced with `data-action` delegation; CSP now `script-src 'self'`; test coverage in `tests/test_api.py`, `tests/test_frontend_assets.py`. |
| C3 | ✅ Fixed | `validate_readonly_sql` now strips comments/string literals before token checks (no string false positives; allows `REPLACE()`); blocks `PRAGMA_*`; execution adds SQLite authorizer (deny writes/PRAGMA/dangerous functions/internal tables), `PRAGMA query_only = ON`, 5s progress-handler timeout, 500-row cap with `truncated` flag; raw SQL executed, formatting display-only; matrix tests in `tests/test_security.py`, `tests/test_pipeline.py`. |

#### High
| ID | Status | Resolution |
|---|---|---|
| H1 | ✅ Fixed | `run.bat` uses `if errorlevel 1` (no stale `%errorlevel%`), validates Python ≥3.10, installs missing dependencies when needed, resolves DB path via `core.config`, and propagates launch errors. |
| H2 | ✅ Fixed | Added `core.config.db_connection()` context manager; all routers, diagnostics, seed, and pipeline use it; `get_db()` retained as documented legacy helper. Error-path connection-closed test added (`test_connection_is_closed_after_sql_error`). |
| H3 | ✅ Fixed | `submitQuery` checks `res.ok`/`data.success`, handles 400/422/415/429 details, resets pills on failure, and only reports success for successful pipelines; empty/overlong input gets feedback. |
| H4 | ✅ Fixed | UTC used consistently: pipeline history inserts/trace timestamps, seed data, import normalization, diagnostics, export filenames; debounce parses timestamps as UTC. Tested in `test_history_debounce_and_utc_timestamps`. |
| H5 | ✅ Fixed | History import enforces `application/json`, 5 MB body cap (`413`), 500-record cap, per-record validation (bounded fields, status enum, UTC timestamp, trace normalization), transaction with rollback, and reports `skipped_invalid`; tests cover malformed types/list traces/dupes. |
| H6 | ✅ Fixed (POC scope) | Added same-origin guard (`Origin` allowlist + `Sec-Fetch-Site`), JSON content-type enforcement, and per-client rate limiting; documented no-auth local-only limitation in `SECURITY.md`/`README.md`. |
| H7 | ✅ Fixed | Chart.js 4.4.7 downloaded/vendored at `static/js/vendor/chart.umd.min.js` with `sha384-...` integrity in HTML; no CDN script; CSP adds `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'`, `form-action 'self'`, removes inline script allowance. |
| H8 | ✅ Fixed | Seeded history insights are now computed by executing the seeded data; legacy traces are honestly marked (`is_reconstructed`, `reconstruction_note`, fields “Not recorded”, no Gemini claim); schema typo corrected; no fabricated prompts. Tests assert honesty. |
| H9 | ✅ Fixed | Updated `README.md`, `CODE_DOCUMENTATION.md` (schema DDL with CHECK constraints, endpoints, config, frontend, dependencies), `SECURITY.md` (accurate controls/limitations/audit log), `DESIGN_PHILOSOPHY.md`, `CONTRIBUTING.md`; added historical note to `docs/architecture_blueprint.md`; fixed duplicate README headings. |

#### Medium
| ID | Status | Resolution |
|---|---|---|
| M1 | ✅ Fixed | Dataset CSV export now uses the currently loaded/filtered rows (loads `limit=500`) with truthful tooltip; client+server CSV neutralize formula-leading cells; history CSV/JSON export versions unified to `1.2` and CSV includes `observability_trace`. |
| M2 | ✅ Fixed | SQL formatting/highlighting is pure (`formatSqlText`/`highlightSql` single-pass tokenizer); `lastFormattedSql` set only in `renderQueryResult`; trace rendering no longer clobbers live copy state; numbers styled via `.sql-num`. |
| M3 | ✅ Fixed | Request sequence token (`activeQuerySeq`) ignores stale responses; spinner/pill updates gated to latest request; clear hide timer cancelled on new render; abort controllers nulled in `finally`. |
| M4 | ✅ Fixed | `/api/history` uses `Query(100, ge=1, le=500)`; negative/unbounded limits rejected (`422`), tested. |
| M5 | ✅ Fixed | Diagnostics uses central config key (stripped), reports SDK availability, sanitizes/redacts upstream errors via `sanitize_error_text`; DB stat guarded; tests assert masking/sanitization. |
| M6 | ✅ Fixed | Single source of truth in `core.config` (DB_PATH resolved against `BASE_DIR`, validated PORT, stripped key, LLM_MODEL); `agent_pipeline.py`/`seed_data.py` import config; single `load_dotenv(BASE_DIR/.env)`; tests patch only config. |
| M7 | ✅ Fixed | `seed_data.init_database(db_path=None, reference_time=None)`: private seeded RNG, emits `PRAGMA foreign_keys = ON`, clamps `resolved_at <= reference_time`, adds documented CHECK constraints, uses config DB path. Reproducibility/constraint tests added. |
| M8 | ✅ Fixed | Visualization spec excludes booleans/IDs from measures, returns `chart_type: "none"` when no numeric metric, normalizes null labels to `N/A`, emits `truncated`/`total_rows` (UI shows truncation note), token-based date detection, doughnut palette cycled, orientation preserved via `originalHorizontal`; tests added. |
| M9 | ✅ Fixed | Insights excludes `*_id` from numeric summary, picks a non-numeric label column, safe mixed-type sort, defensive number formatting, JSON fence/regex parsing, shape normalization fallback; tests added. |
| M10 | ✅ Fixed | Stage 1 validates LLM JSON/SQL and falls back to heuristic on invalid/unreadable/unsafe output; returns raw SQL for execution (format display-only); improved `top customers / lifetime spend` pattern; LLM fake-SDK tests added for valid/invalid/unsafe responses. |
| M11 | ✅ Fixed | `/api/schema` filters internal `query_history`, quotes identifiers, and no longer samples internal audit rows; tested (`test_schema_endpoint_excludes_internal_table_and_resolves_lineage`). |
| M12 | ✅ Fixed | Implicit FK target columns (`to_column` null) resolved to parent table primary key before building `referenced_by`. |
| M13 | ✅ Fixed | Datasets router uses context-managed connections; frontend checks `res.ok` and reports errors; loads `limit=500`. Table counts are still computed per request (acceptable for the tiny embedded dataset; noted as future caching optimization). |
| M14 | ✅ Fixed | Dashboard null-safe and connection-managed; segment colors generated from palette dynamically; frontend loader checks errors. |
| M15 | ✅ Fixed | History endpoints context-managed; safe numeric parsing helpers prevent trace crashes; export schema/version unified; trace JSON validated (dict only) else honest reconstruction. |
| M16 | ✅ Fixed | Top-level `engine_mode` returned by `/api/ask` and test-pipeline; diagnostics differentiates SDK missing vs configured; LLM failures logged server-side and flagged via `Offline Heuristic Fallback`. |

#### Low / Polish
| ID | Status | Resolution |
|---|---|---|
| L1 | ✅ Fixed | Removed unused imports (`sys`, `Tuple`, `json`); `LOG_LEVEL` centralized in config (reserved). |
| L2 | ✅ Fixed | `reload=(APP_ENV == "development")`; FastAPI lifespan auto-seeds missing DB and runs migrations. |
| L3 | ✅ Fixed | Hard-coded port copy removed from JS init and diagnostics badge updated from API payload. |
| L4 | ✅ Fixed | `switchTab` uses strict `data-tab` matching and updates `aria-selected`. |
| L5 | ✅ Fixed | `loadSchema`, `loadDashboard`, `loadDataset`, `loadHistory`, `loadDiagnostics` all handle non-OK/network errors with toasts. |
| L6 | ✅ Fixed | `renderQueryResult` defaults insights/columns/rows and validates takeaways arrays. |
| L7 | ✅ Fixed | `renderChart` and dashboard guard `typeof Chart === 'undefined'` with graceful toast/fallback. |
| L8 | ✅ Fixed | `activeVizData` cleared at start of `renderChart`, including empty-spec path. |
| L9 | ✅ Fixed | All clipboard operations route through `copyTextToClipboard` with `.catch` error toasts. |
| L10 | ✅ Fixed | Whitespace collapse regex corrected to `/\s+/g`; `generated_sql` string-guarded. |
| L11 | ✅ Fixed | Toast supports `warning` amber styling consistently. |
| L12 | ➖ Accepted (cosmetic) | `og:image` still references `/favicon.ico` (SVG); harmless for the noindex local POC, left unchanged. |
| L13 | ✅ Fixed | Prompt chips/status pill are semantic buttons; tabs have `aria-selected`; modal has `role="dialog"`, `aria-modal`, `aria-labelledby`, close-button `aria-label`, initial focus, focus restoration, and Tab focus trapping; stepper cards support Enter/Space. |
| L14 | ✅ Fixed | `escapeHtml` escapes single quotes; `escapeAttr` added; attribute interpolations use it. |
| L15 | ✅ Fixed | Docs reconciled (see H9); duplicate headings fixed; model name documented; blueprint marked historical. |
| L16 | ✅ Fixed | `/` HTML served with `Cache-Control: no-store`; favicon keeps public cache policy. |
| L17 | ✅ Fixed | Content-Type enforcement for JSON body endpoints + same-origin/Sec-Fetch-Site guard on all mutations; covered by API tests. |
| L18 | ✅ Fixed (by design) | `format_sql_query` remains safe fallback to raw `sql.strip()` on parse errors; now display-only. |
| L19 | ✅ Documented | `/api/ask` returns HTTP 200 with explicit `success: false` and error details for pipeline failures (by design, documented). |
| L20 | ✅ Fixed | Seed history entries no longer carry fake traces; legacy trace path covered by honest reconstruction tests. |

#### Quality / Solid Improvements (Section 6)
| Area | Status | Notes |
|---|---|---|
| P0 correctness & safety | ✅ Complete | Dependencies, guardrails/authorizer/row cap/timeout, XSS/CSP, config/DB lifecycle, UTC, validated imports, request guards, `run.bat`, docs. |
| P1 robustness & integrity | ✅ Complete | Honest seed/trace integrity, frontend race/content-type/error handling, LLM validation/fallback, schema hygiene, diagnostics redaction, lifespan auto-seed. |
| P2 maintainability & DX | ✅ Complete (core) | Added 76-test pytest suite, ruff config (`pyproject.toml`), CI workflow (`.github/workflows/ci.yml`), split optional/dev requirements, semantic accessibility. Deeper frontend module bundling and full logging-framework wiring remain future niceties. |

### 8.3 Residual / Accepted POC Limitations (Documented)

- **No authentication/RBAC** — the app remains a local single-user POC (`HOST=127.0.0.1`). Same-origin checks, JSON content-type enforcement, and rate limits reduce cross-site reachability but do not replace auth for shared/network deployment.
- **In-memory rate limiter** — buckets reset on restart and are per-process.
- **Dataset table counts** — computed per `/api/datasets` request; fine for the embedded dataset, cache if data grows.
- **`LOG_LEVEL`** — stored in config for future logging integration; no Python `logging` handler is wired.
- **Legacy helpers** — `get_db()` / `get_db_connection()` retained for backwards compatibility; all internal paths use `db_connection()`.
- **`og:image`** remains the SVG favicon path (cosmetic).
- **No full browser E2E automation** — frontend invariants are statically asserted (no inline handlers, CSP, vendored Chart.js, safe rendering patterns) and backend/API behavior is covered by `TestClient`; adding Playwright/browser smoke tests is recommended next.

### 8.4 Files Added / Changed

- **Added:** `requirements-llm.txt`, `requirements-dev.txt`, `pyproject.toml`, `.github/workflows/ci.yml`, `static/js/vendor/chart.umd.min.js`, `tests/conftest.py`, `tests/test_security.py`, `tests/test_seed.py`, `tests/test_pipeline.py`, `tests/test_api.py`, `tests/test_frontend_assets.py`, `ds.md` (audit + resolution ledger).
- **Changed:** `core/config.py`, `core/security.py`, `core/__init__.py`, `agent_pipeline.py`, `seed_data.py`, `server.py`, `api/datasets.py`, `api/schema.py`, `api/dashboard.py`, `api/history.py`, `api/diagnostics.py`, `api/query.py` (whitespace), `templates/index.html`, `static/js/app.js`, `static/css/styles.css`, `run.bat`, `requirements.txt`, `.env.example`, `README.md`, `CODE_DOCUMENTATION.md`, `SECURITY.md`, `DESIGN_PHILOSOPHY.md`, `CONTRIBUTING.md`, `docs/architecture_blueprint.md`.

---

*Audit completed and fully remediated on 2026-12-19. Sections 1–5 above are retained as the historical pre-fix audit; Section 8 is the authoritative completion record.*
