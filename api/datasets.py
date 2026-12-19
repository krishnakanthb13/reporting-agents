"""
api/datasets.py
Data Sets Explorer endpoints for table navigation, schema inspection,
and paginated row extraction.
"""

from fastapi import APIRouter, HTTPException

from core.config import db_connection

router = APIRouter(tags=["Data Sets"])

VALID_TABLES = ["customers", "products", "orders", "support_tickets"]


@router.get("/datasets")
def api_datasets(table: str = "customers", limit: int = 50, offset: int = 0):
    """Returns paginated table rows, table counts, and column schema metadata."""
    if table not in VALID_TABLES:
        raise HTTPException(status_code=400, detail=f"Invalid table name. Allowed: {VALID_TABLES}")
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="Limit must be between 1 and 500 records.")
    if offset < 0:
        raise HTTPException(status_code=400, detail="Offset cannot be negative.")

    with db_connection() as conn:
        cursor = conn.cursor()

        # Precompute row counts for all tables so frontend buttons have counts upfront
        table_counts = {}
        for t in VALID_TABLES:
            cursor.execute(f'SELECT COUNT(*) FROM "{t}"')
            table_counts[t] = cursor.fetchone()[0]

        total_count = table_counts[table]

        # Column schema metadata for table headers
        cursor.execute(f'PRAGMA table_info("{table}")')
        col_metadata = [
            {
                "name": col[1],
                "type": col[2],
                "notnull": bool(col[3]),
                "pk": bool(col[5])
            }
            for col in cursor.fetchall()
        ]

        # Outgoing foreign keys for table
        cursor.execute(f'PRAGMA foreign_key_list("{table}")')
        fk_list = [
            {
                "from_column": fk[3],
                "to_table": fk[2],
                "to_column": fk[4]
            }
            for fk in cursor.fetchall()
        ]

        cursor.execute(f'SELECT * FROM "{table}" LIMIT ? OFFSET ?', (limit, offset))
        rows = [dict(row) for row in cursor.fetchall()]
        columns = [desc[0] for desc in cursor.description] if cursor.description else []

    return {
        "table": table,
        "available_tables": VALID_TABLES,
        "table_counts": table_counts,
        "column_metadata": col_metadata,
        "foreign_keys": fk_list,
        "total_records": total_count,
        "limit": limit,
        "offset": offset,
        "columns": columns,
        "rows": rows
    }
