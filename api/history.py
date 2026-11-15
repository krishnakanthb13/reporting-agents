"""
api/history.py
Query history audit trail, single run retrieval, and cross-instance
JSON and CSV export/import endpoints.
"""

import io
import csv
import datetime
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from core.config import get_db

router = APIRouter(tags=["History"])

@router.get("/history")
def api_history(limit: int = 100):
    """Retrieves recent query runs from the audit log."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT history_id, user_query, generated_sql, execution_status, 
               execution_time_ms, row_count, summary_insights, created_at 
        FROM query_history 
        ORDER BY history_id DESC 
        LIMIT ?
    """, (limit,))
    history = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return history

@router.get("/history/export")
def api_history_export(format: str = "json"):
    """Export all previous query execution runs as a JSON or CSV file."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT history_id, user_query, generated_sql, execution_status, 
               execution_time_ms, row_count, summary_insights, created_at 
        FROM query_history 
        ORDER BY history_id ASC
    """)
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()

    timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    if format.lower() == "csv":
        output = io.StringIO()
        fieldnames = ["history_id", "user_query", "generated_sql", "execution_status", "execution_time_ms", "row_count", "summary_insights", "created_at"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="reportagent_history_{timestamp_str}.csv"'}
        )

    payload = {
        "export_version": "1.0",
        "app": "ReportAgent",
        "export_timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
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
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT history_id, user_query, generated_sql, execution_status, 
               execution_time_ms, row_count, summary_insights, created_at 
        FROM query_history 
        WHERE history_id = ?
    """, (history_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Query history run not found")
    return dict(row)

@router.post("/history/import")
async def api_history_import(request: Request):
    """Import query history runs from a JSON bundle or array."""
    try:
        body = await request.json()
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

    MAX_IMPORT_RECORDS = 500
    if len(records) > MAX_IMPORT_RECORDS:
        raise HTTPException(status_code=400, detail=f"Import exceeds maximum batch limit of {MAX_IMPORT_RECORDS} records.")

    conn = get_db()
    cursor = conn.cursor()
    imported_count = 0

    for r in records:
        if not isinstance(r, dict):
            continue
        query = r.get("user_query")
        if not query or not str(query).strip():
            continue
        sql = r.get("generated_sql", "")
        status = r.get("execution_status", "SUCCESS")
        try:
            exec_time = float(r.get("execution_time_ms", 0.0) or 0.0)
        except (ValueError, TypeError):
            exec_time = 0.0
        try:
            row_count = int(r.get("row_count", 0) or 0)
        except (ValueError, TypeError):
            row_count = 0
        insights = r.get("summary_insights", "")
        created_at = r.get("created_at") or datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
            INSERT INTO query_history (user_query, generated_sql, execution_status, execution_time_ms, row_count, summary_insights, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (str(query).strip(), str(sql), str(status), exec_time, row_count, str(insights), str(created_at)))
        imported_count += 1

    conn.commit()
    conn.close()

    return {
        "success": True,
        "imported_count": imported_count,
        "total_submitted": len(records),
        "message": f"Successfully imported {imported_count} query history runs."
    }

@router.delete("/history")
def api_history_clear():
    """Clear all query history runs from the database."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM query_history")
    conn.commit()
    conn.close()
    return {"success": True, "message": "All query history runs cleared successfully."}
