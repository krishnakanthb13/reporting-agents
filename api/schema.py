"""
api/schema.py
Metadata and schema introspection endpoints for relational lineage
and bidirectional foreign key dependencies.
"""

from fastapi import APIRouter

from core.config import db_connection

router = APIRouter(tags=["Schema"])

# Internal tables that should not be exposed in the user-facing schema viewer
INTERNAL_TABLES = {"query_history"}


@router.get("/schema")
def api_schema():
    """Introspects database schema, column datatypes, and bidirectional relational links."""
    schema_data = {}

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
        tables = [row[0] for row in cursor.fetchall() if row[0] not in INTERNAL_TABLES]

        for tbl in tables:
            quoted = '"' + tbl.replace('"', '""') + '"'
            cursor.execute(f"PRAGMA table_info({quoted})")
            columns = [
                {
                    "cid": col[0],
                    "name": col[1],
                    "type": col[2],
                    "notnull": bool(col[3]),
                    "default_value": col[4],
                    "pk": bool(col[5])
                }
                for col in cursor.fetchall()
            ]

            cursor.execute(f"PRAGMA foreign_key_list({quoted})")
            fks = [
                {
                    "id": fk[0],
                    "from_column": fk[3],
                    "to_table": fk[2],
                    "to_column": fk[4]
                }
                for fk in cursor.fetchall()
            ]

            cursor.execute(f"SELECT COUNT(*) FROM {quoted}")
            row_count = cursor.fetchone()[0]

            cursor.execute(f"SELECT * FROM {quoted} LIMIT 3")
            sample_rows = [dict(r) for r in cursor.fetchall()]

            schema_data[tbl] = {
                "columns": columns,
                "foreign_keys": fks,
                "referenced_by": [],  # Populated below
                "total_rows": row_count,
                "sample_rows": sample_rows
            }

    # Resolve implicit FK target columns to the parent table's primary key
    for info in schema_data.values():
        for fk in info["foreign_keys"]:
            if not fk.get("to_column"):
                parent_cols = schema_data.get(fk["to_table"], {}).get("columns", [])
                pk_cols = [c["name"] for c in parent_cols if c.get("pk")]
                if pk_cols:
                    fk["to_column"] = pk_cols[0]

    # Cross-link parent & child relations (incoming foreign key links)
    for child_tbl, info in schema_data.items():
        for fk in info["foreign_keys"]:
            parent_tbl = fk["to_table"]
            if parent_tbl in schema_data:
                schema_data[parent_tbl]["referenced_by"].append({
                    "child_table": child_tbl,
                    "child_column": fk["from_column"],
                    "parent_column": fk["to_column"]
                })

    return schema_data
