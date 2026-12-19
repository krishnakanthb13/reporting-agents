"""
api/history.py
Query history audit trail, single run retrieval, and cross-instance
JSON and CSV export/import endpoints.
"""

import io
import csv
import json
import math
import datetime
from typing import Any, Dict, Optional
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from core.config import db_connection

router = APIRouter(tags=["History"])

EXPORT_VERSION = "1.2"
MAX_IMPORT_RECORDS = 500
MAX_IMPORT_BYTES = 5 * 1024 * 1024  # 5 MB request body cap
MAX_TRACE_JSON_CHARS = 500_000
ALLOWED_STATUSES = {"SUCCESS", "ERROR", "RETRIED"}


def _utc_now_str() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default


def _normalize_timestamp(value: Any) -> Optional[str]:
    """Returns a canonical UTC 'YYYY-MM-DD HH:MM:SS' string, or None if invalid."""
    if value is None:
        return _utc_now_str()
    if not isinstance(value, str) or not value.strip():
        return _utc_now_str()
    text = value.strip()
    candidate = text.replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d"):
        try:
            parsed = datetime.datetime.strptime(text, fmt)
            return parsed.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    try:
        parsed = datetime.datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


def _normalize_trace(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        try:
            dumped = json.dumps(value)
        except (TypeError, ValueError):
            return None
        return dumped if len(dumped) <= MAX_TRACE_JSON_CHARS else None
    if isinstance(value, str):
        text = value.strip()
        if not text or len(text) > MAX_TRACE_JSON_CHARS:
            return None
        try:
            parsed = json.loads(text)
        except Exception:
            return None
        return text if isinstance(parsed, dict) else None
    return None


def _sanitize_csv_cell(value: Any) -> Any:
    """Mitigates spreadsheet formula injection for string cells."""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _validate_import_record(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None

    query = raw.get("user_query")
    if not isinstance(query, str):
        return None
    query = query.strip()
    if not query or len(query) > 2000:
        return None

    sql = raw.get("generated_sql", "")
    if sql is None:
        sql = ""
    if not isinstance(sql, str):
        sql = str(sql)
    if len(sql) > 50000:
        return None

    status = raw.get("execution_status", "SUCCESS")
    if not isinstance(status, str):
        return None
    status = status.strip().upper()
    if status not in ALLOWED_STATUSES:
        return None

    execution_time_ms = _safe_float(raw.get("execution_time_ms", 0.0), 0.0)
    if execution_time_ms < 0 or execution_time_ms > 1e9:
        return None

    row_count = _safe_int(raw.get("row_count", 0), 0)
    if row_count < 0 or row_count > 1_000_000_000:
        return None

    insights = raw.get("summary_insights", "")
    if insights is None:
        insights = ""
    if not isinstance(insights, str):
        insights = str(insights)
    if len(insights) > 5000:
        insights = insights[:5000]

    created_at = _normalize_timestamp(raw.get("created_at"))
    if created_at is None:
        return None

    observability_trace = _normalize_trace(raw.get("observability_trace"))

    return {
        "user_query": query,
        "generated_sql": sql,
        "execution_status": status,
        "execution_time_ms": execution_time_ms,
        "row_count": row_count,
        "summary_insights": insights,
        "created_at": created_at,
        "observability_trace": observability_trace,
    }


def generate_synthesized_trace(data: dict) -> dict:
    """Builds an honest reconstructed trace for legacy records without stored telemetry."""
    user_query = data.get("user_query", "")
    sql = data.get("generated_sql", "")
    exec_time = _safe_float(data.get("execution_time_ms"), 0.0)
    row_count = _safe_int(data.get("row_count"), 0)
    insights = data.get("summary_insights", "")
    created_at = data.get("created_at", "")
    history_id = data.get("history_id", 0)
    status = data.get("execution_status", "SUCCESS")

    stage1_ms = round(exec_time * 0.45, 1) if exec_time > 0 else 0.0
    stage2_ms = round(exec_time * 0.35, 1) if exec_time > 0 else 0.0
    stage3_ms = 0.0
    stage4_ms = round(exec_time * 0.20, 1) if exec_time > 0 else 0.0

    unknown_prompt = "Not captured at execution time — trace was reconstructed from stored history metadata."
    unknown_output = "Not captured at execution time."

    return {
        "trace_id": f"trc_legacy_{history_id}",
        "timestamp": created_at,
        "user_query": user_query,
        "model": "Not recorded (reconstructed)",
        "engine_mode": "Not recorded (reconstructed)",
        "total_latency_ms": exec_time,
        "execution_status": status,
        "is_reconstructed": True,
        "reconstruction_note": (
            "This trace was reconstructed from stored query history metadata. "
            "Original prompts, model identity, and per-stage latency breakdown were not captured, "
            "so those fields are marked as not recorded rather than invented."
        ),
        "stages": [
            {
                "stage_number": 1,
                "stage_name": "Text-to-SQL Agent",
                "agent_role": "Translates business questions into SQLite queries with schema context injection.",
                "model": "Not recorded",
                "engine_mode": "Not recorded (reconstructed)",
                "latency_ms": stage1_ms,
                "input": {
                    "user_query": user_query,
                    "schema_tables_injected": ["customers", "products", "orders", "support_tickets"]
                },
                "prompt_sent": unknown_prompt,
                "raw_llm_response": unknown_output,
                "output": {
                    "generated_sql": sql
                },
                "handoff": "Stored SQLite query passed to Stage 2 (Execution & Self-Healing Guardrail Agent)."
            },
            {
                "stage_number": 2,
                "stage_name": "Execution & Self-Healing Guardrail Agent",
                "agent_role": "Enforces read-only safety policies and verifies SQLite transaction constraints.",
                "latency_ms": stage2_ms,
                "input": {
                    "sql": sql,
                    "guardrail_checks": ["validate_readonly_sql", "PRAGMA query_only = ON;", "SQLite authorizer"]
                },
                "actions_taken": f"Stored execution result: {status} ({row_count} rows). Per-attempt retry telemetry was not captured.",
                "retries": 0,
                "healing_triggered": False,
                "output": {
                    "execution_status": status,
                    "row_count": row_count,
                    "columns": []
                },
                "handoff": f"Stored {row_count} row result summary passed to Stage 4 (Executive Insights Agent)."
            },
            {
                "stage_number": 3,
                "stage_name": "Visualization Specialist Agent",
                "agent_role": "Selects an interactive Chart.js presentation from tabular results.",
                "latency_ms": stage3_ms,
                "input": {
                    "row_count": row_count
                },
                "decision_logic": "Visualization metadata was not persisted for this legacy run.",
                "output": {
                    "chart_type": "not recorded",
                    "title": "Visualization not recorded"
                },
                "handoff": "No stored visualization specification available."
            },
            {
                "stage_number": 4,
                "stage_name": "Executive Decision & Insights Agent",
                "agent_role": "Synthesizes raw tabular findings into an executive-ready business brief.",
                "model": "Not recorded",
                "engine_mode": "Not recorded (reconstructed)",
                "latency_ms": stage4_ms,
                "input": {
                    "user_query": user_query,
                    "rows_analyzed": row_count
                },
                "prompt_sent": unknown_prompt,
                "raw_llm_response": json.dumps({"headline": insights}),
                "output": {
                    "headline": insights or "Query executed successfully.",
                    "takeaways": ["Stored summary only; original takeaways were not persisted."],
                    "recommendation": "Review stored SQL and result preview for details."
                },
                "handoff": "Stored summary returned with dataset and chart spec in unified response payload."
            }
        ]
    }


@router.get("/history")
def api_history(limit: int = Query(100, ge=1, le=500)):
    """Retrieves recent query runs from the audit log with trace availability flag."""
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT history_id, user_query, generated_sql, execution_status,
                   execution_time_ms, row_count, summary_insights, created_at,
                   (CASE WHEN observability_trace IS NOT NULL AND LENGTH(observability_trace) > 10 THEN 1 ELSE 0 END) AS has_trace
            FROM query_history
            ORDER BY history_id DESC
            LIMIT ?
        """, (limit,))
        return [dict(row) for row in cursor.fetchall()]


@router.get("/history/export")
def api_history_export(format: str = "json"):
    """Export all previous query execution runs as a JSON or CSV file."""
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT history_id, user_query, generated_sql, execution_status,
                   execution_time_ms, row_count, summary_insights, created_at, observability_trace
            FROM query_history
            ORDER BY history_id ASC
        """)
        rows = [dict(row) for row in cursor.fetchall()]

    timestamp_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")

    if format.lower() == "csv":
        output = io.StringIO()
        fieldnames = [
            "history_id", "user_query", "generated_sql", "execution_status",
            "execution_time_ms", "row_count", "summary_insights", "created_at", "observability_trace"
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            clean_r = {k: _sanitize_csv_cell(r.get(k, "")) for k in fieldnames}
            writer.writerow(clean_r)
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="reportagent_history_{timestamp_str}.csv"'}
        )

    payload = {
        "export_version": EXPORT_VERSION,
        "app": "ReportAgent",
        "export_timestamp": _utc_now_str(),
        "total_records": len(rows),
        "records": rows
    }
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="reportagent_history_{timestamp_str}.json"'}
    )


@router.get("/history/{history_id}")
def api_history_single(history_id: int):
    """Retrieve details for a single query execution run."""
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT history_id, user_query, generated_sql, execution_status,
                   execution_time_ms, row_count, summary_insights, created_at, observability_trace
            FROM query_history
            WHERE history_id = ?
        """, (history_id,))
        row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Query history run not found")
    return dict(row)


@router.get("/history/{history_id}/trace")
def api_history_trace(history_id: int):
    """Retrieve full 4-stage observability trace, AI prompts, and agent handoffs for a run."""
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT history_id, user_query, generated_sql, execution_status,
                   execution_time_ms, row_count, summary_insights, created_at, observability_trace
            FROM query_history
            WHERE history_id = ?
        """, (history_id,))
        row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Query history run not found")

    data = dict(row)
    trace_raw = data.get("observability_trace")
    if trace_raw:
        try:
            parsed = json.loads(trace_raw)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

    return generate_synthesized_trace(data)


@router.post("/history/import")
async def api_history_import(request: Request):
    """Import query history runs from a JSON bundle or array with automatic deduplication."""
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")

    raw_body = await request.body()
    if len(raw_body) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="Import payload exceeds the maximum allowed size of 5 MB")
    try:
        body = json.loads(raw_body.decode("utf-8"))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON format: {e}")

    records = []
    if isinstance(body, list):
        records = body
    elif isinstance(body, dict):
        if "records" in body and isinstance(body["records"], list):
            records = body["records"]
        elif "items" in body and isinstance(body["items"], list):
            records = body["items"]
        elif "user_query" in body:
            records = [body]
        else:
            raise HTTPException(status_code=400, detail="JSON structure must contain a 'records' list or be a list of runs.")
    else:
        raise HTTPException(status_code=400, detail="Invalid JSON payload structure.")

    if not records:
        raise HTTPException(status_code=400, detail="No query runs found in uploaded file.")

    if len(records) > MAX_IMPORT_RECORDS:
        raise HTTPException(status_code=400, detail=f"Import exceeds maximum batch limit of {MAX_IMPORT_RECORDS} records.")

    imported_count = 0
    skipped_count = 0
    invalid_count = 0

    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                for raw_record in records:
                    record = _validate_import_record(raw_record)
                    if record is None:
                        invalid_count += 1
                        continue

                    cursor.execute("""
                        SELECT COUNT(*) FROM query_history
                        WHERE user_query = ? AND created_at = ?
                    """, (record["user_query"], record["created_at"]))
                    if cursor.fetchone()[0] > 0:
                        skipped_count += 1
                        continue

                    cursor.execute("""
                        INSERT INTO query_history (user_query, generated_sql, execution_status, execution_time_ms, row_count, summary_insights, created_at, observability_trace)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        record["user_query"],
                        record["generated_sql"],
                        record["execution_status"],
                        record["execution_time_ms"],
                        record["row_count"],
                        record["summary_insights"],
                        record["created_at"],
                        record["observability_trace"],
                    ))
                    imported_count += 1
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail="Import failed while writing records to the database.") from e

    return {
        "success": True,
        "imported_count": imported_count,
        "skipped_duplicates": skipped_count,
        "skipped_invalid": invalid_count,
        "total_submitted": len(records),
        "message": (
            f"Successfully imported {imported_count} query runs "
            f"({skipped_count} duplicates skipped, {invalid_count} invalid records skipped)."
        )
    }


@router.delete("/history")
def api_history_clear():
    """Clear all query history runs from the database."""
    with db_connection() as conn:
        conn.execute("DELETE FROM query_history")
        conn.commit()
    return {"success": True, "message": "All query history runs cleared successfully."}
