# Security Policy: ReportAgent

Security and data safety are foundational to the **ReportAgent** architecture. Because this framework executes SQL queries derived from natural language prompts, strict defensive guardrails are enforced.

---

## Supported Versions

| Version | Supported | Security Updates |
| :--- | :--- | :--- |
| `1.0.x` (Current POC) | ✅ Supported | Active bug fixes and security patches |
| `< 1.0.0` | ❌ End of Life | None |

---

## Defensive Security Architecture

1. **Read-Only SQL Enforcement**:
   * The pipeline uses AST and regex analysis (`validate_readonly_sql`) to reject destructive keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `REPLACE`, `ATTACH`, `DETACH`).
   * Only `SELECT` and `WITH` query constructs are permitted to execute against the storage layer.

2. **No Arbitrary Python Execution**:
   * Chart generation uses declarative Chart.js specifications rather than executing arbitrary user-provided Python scripts, eliminating remote code execution (RCE) vectors.

3. **Local Storage Sandboxing**:
   * The database engine operates as an embedded SQLite file with no listening network ports, eliminating external database network penetration risks.

---

## Reporting a Vulnerability

If you discover a security vulnerability or bypass of the read-only execution guardrails, **please do not open a public issue.**

Instead, please report it privately:

1. **Email**: Send vulnerability details to [krishnakanthb13@users.noreply.github.com](mailto:krishnakanthb13@users.noreply.github.com) or initiate a private security advisory through GitHub:
   * Navigate to `https://github.com/krishnakanthb13/reporting-agents/security/advisories/new`
2. **Details to Include**:
   * Description of the vulnerability.
   * Minimal proof-of-concept (PoC) query or input payload.
   * Potential impact or risk assessment.
   * Any suggested remediation.

### Response Timeline
* **Initial Acknowledgement**: Within 48 hours.
* **Assessment & Patch**: Within 7 business days depending on severity.
* **Public Disclosure**: Coordinated after the fix has been merged.

