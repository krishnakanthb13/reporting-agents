"""
agent_pipeline.py
The 4-stage reporting agent pipeline:
  Stage 1: Text-to-SQL with Schema Injection & Read-Only Guardrails
  Stage 2: Execution & Self-Healing Loop against SQLite
  Stage 3: Visualization Generator (Chart specs)
  Stage 4: Executive Decision & Insights Synthesizer
"""

import re
import time
import sqlite3
import json
from typing import Dict, Any, List, Optional
import datetime
import sqlparse

import core.config as app_config

# Execution guardrails
MAX_QUERY_ROWS = 500
QUERY_TIMEOUT_SECONDS = 5.0

# SQLite authorizer action codes (from sqlite3.h)
_SQLITE_OK = 0
_SQLITE_DENY = 1
_SQLITE_READ = 20
_SQLITE_SELECT = 21
_SQLITE_FUNCTION = 31
_SQLITE_RECURSIVE = 33
_ALLOWED_ACTIONS = {_SQLITE_READ, _SQLITE_SELECT, _SQLITE_FUNCTION, _SQLITE_RECURSIVE}
_DENIED_TABLES = {
    "sqlite_master",
    "sqlite_schema",
    "sqlite_temp_master",
    "sqlite_temp_schema",
    "sqlite_sequence",
    "query_history",
}

def format_sql_query(sql: str) -> str:
    """Formats SQL query with proper indentation, newlines, and capitalized keywords using sqlparse."""
    if not sql or not isinstance(sql, str):
        return ""
    try:
        formatted = sqlparse.format(
            sql.strip(),
            reindent=True,
            keyword_case="upper",
            indent_width=2
        ).strip()
        return formatted if formatted else sql.strip()
    except Exception:
        return sql.strip()

# Schema Metadata for Agents
SCHEMA_CONTEXT = """
Database Schema (SQLite):
1. customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT,
    email TEXT,
    segment TEXT,          -- 'Enterprise', 'Mid-Market', 'SMB'
    region TEXT,           -- 'North America', 'Europe', 'APAC', 'LATAM'
    plan_tier TEXT,        -- 'Free', 'Pro', 'Enterprise'
    monthly_spend REAL,
    signup_date TEXT,      -- YYYY-MM-DD
    status TEXT            -- 'active', 'churned', 'suspended'
)
2. products (
    product_id INTEGER PRIMARY KEY,
    product_name TEXT,
    category TEXT,         -- 'Analytics', 'Reporting', 'Automation', 'Storage'
    unit_price REAL,
    cost REAL,
    is_active INTEGER
)
3. orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER,   -- FOREIGN KEY -> customers(customer_id)
    product_id INTEGER,    -- FOREIGN KEY -> products(product_id)
    order_date TEXT,       -- YYYY-MM-DD HH:MM:SS
    quantity INTEGER,
    unit_price REAL,
    discount_percent REAL,
    total_amount REAL,
    payment_status TEXT    -- 'completed', 'pending', 'failed', 'refunded'
)
4. support_tickets (
    ticket_id INTEGER PRIMARY KEY,
    customer_id INTEGER,   -- FOREIGN KEY -> customers(customer_id)
    category TEXT,         -- 'Billing', 'Technical', 'Feature Request', 'Onboarding'
    priority TEXT,         -- 'Low', 'Medium', 'High', 'Urgent'
    status TEXT,           -- 'open', 'resolved', 'closed'
    created_at TEXT,
    resolved_at TEXT,
    csat_score INTEGER     -- 1 to 5
)
"""

def get_db_connection() -> sqlite3.Connection:
    """Returns a configured connection. Prefer ``app_config.db_connection()`` in new code."""
    return app_config.get_db()


def _strip_comments_and_strings(sql: str) -> str:
    """Replaces comments with spaces and string literals with empty quotes.

    This lets keyword/semicolon checks operate only on executable SQL tokens,
    avoiding false positives/negatives from content inside string literals.
    """
    out: List[str] = []
    i = 0
    n = len(sql)
    quote: Optional[str] = None
    while i < n:
        ch = sql[i]
        if quote:
            if ch == quote:
                # SQLite escapes a quote by doubling it
                if i + 1 < n and sql[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            out.append("''")
            i += 1
            continue
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            while i < n and sql[i] not in "\r\n":
                i += 1
            out.append(" ")
            continue
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i += 2 if i + 1 < n else 1
            out.append(" ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def validate_readonly_sql(sql: str) -> bool:
    """Enforce strict read-only query policy and prevent injection/multi-statement execution."""
    if not sql or not isinstance(sql, str):
        return False

    cleaned = _strip_comments_and_strings(sql).strip()

    # Allow a single optional trailing semicolon, reject stacked statements
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        return False

    forbidden = [
        r"\bINSERT\b", r"\bUPDATE\b", r"\bDELETE\b", r"\bDROP\b",
        r"\bALTER\b", r"\bCREATE\b", r"\bTRUNCATE\b",
        r"\bATTACH\b", r"\bDETACH\b", r"\bVACUUM\b", r"\bREINDEX\b",
        r"\bPRAGMA\b", r"\bPRAGMA_\w+", r"\bSAVEPOINT\b", r"\bROLLBACK\b",
        r"\bCOMMIT\b", r"\bBEGIN\b", r"\bEXEC\b", r"\bEXECUTE\b",
        r"\bLOAD_EXTENSION\b",
    ]
    for pattern in forbidden:
        if re.search(pattern, cleaned, re.IGNORECASE):
            return False

    return bool(re.match(r"^\s*(SELECT|WITH)\b", cleaned, re.IGNORECASE))


def _query_authorizer(action: int, arg1: Optional[str], arg2: Optional[str], dbname: Optional[str], source: Optional[str]) -> int:
    """SQLite authorizer callback that only permits read-only statements on public tables."""
    if action not in _ALLOWED_ACTIONS:
        return _SQLITE_DENY
    if action == _SQLITE_READ:
        table_name = (arg1 or "").lower()
        if table_name in _DENIED_TABLES or table_name.startswith("pragma_"):
            return _SQLITE_DENY
    if action == _SQLITE_FUNCTION:
        fn_name = (arg2 or "").lower()
        if fn_name in {"load_extension", "writefile", "readfile", "edit", "fts3_tokenizer"}:
            return _SQLITE_DENY
    return _SQLITE_OK

# --- STAGE 1: Text to SQL & Visualization Intent ---

def infer_semantic_viz_blueprint(user_query: str, sql: str) -> Dict[str, Any]:
    """Infers the optimal visualization blueprint (X-axis, Y-axis, chart type) based on query semantics and SQL structure."""
    q = user_query.lower()
    sql_lower = sql.lower()

    # 1. Determine Chart Type
    if any(k in q or k in sql_lower for k in ["trend", "month", "monthly", "over time", "daily", "timeline", "by date", "order_date", "signup_date"]):
        chart_type = "line"
    elif any(k in q for k in ["proportion", "breakdown", "share of", "percentage", "distribution"]) and any(k in q for k in ["segment", "status", "tier", "priority"]):
        chart_type = "doughnut"
    elif any(k in q for k in ["top customer", "top 5", "top 10", "product name", "customer name", "highest spend", "ranking"]):
        chart_type = "horizontalBar"
    else:
        chart_type = "bar"

    # 2. Determine X-axis and Y-axis from question & SQL
    x_col = "category"
    x_label = "Product Category"
    y_col = "total_revenue"
    y_label = "Total Revenue ($)"

    if "category" in q or "product" in q or "sales by" in q:
        x_col = "category" if "category" in sql_lower else "product_name"
        x_label = "Product Category" if x_col == "category" else "Product Name"
        y_col = "total_revenue" if "total_revenue" in sql_lower else "total_sales"
        y_label = "Total Revenue ($)"
    elif "segment" in q:
        x_col = "segment"
        x_label = "Customer Segment"
        y_col = "total_monthly_spend" if "monthly_spend" in sql_lower else "total_customers"
        y_label = "Total Spend ($)" if "spend" in sql_lower else "Customer Count"
    elif "region" in q:
        x_col = "region"
        x_label = "Geographic Region"
        y_col = "total_monthly_revenue" if "revenue" in sql_lower else "customer_count"
        y_label = "Monthly Revenue ($)" if "revenue" in sql_lower else "Active Customers"
    elif "ticket" in q or "csat" in q or "support" in q or "priority" in q:
        x_col = "priority" if "priority" in sql_lower else "category"
        x_label = "Ticket Priority" if x_col == "priority" else "Ticket Category"
        y_col = "avg_csat_score" if "csat" in sql_lower else "total_tickets"
        y_label = "Average CSAT Score" if "csat" in sql_lower else "Ticket Volume"
    elif "trend" in q or "month" in q or "date" in sql_lower:
        x_col = "month" if "month" in sql_lower else "order_date"
        x_label = "Month"
        y_col = "monthly_revenue" if "monthly_revenue" in sql_lower else "total_amount"
        y_label = "Monthly Revenue ($)"
    elif "name" in q or "customer" in q:
        x_col = "name"
        x_label = "Customer Name"
        y_col = "lifetime_value" if "lifetime_value" in sql_lower else "total_orders"
        y_label = "Lifetime Value ($)" if "value" in sql_lower else "Total Orders"

    return {
        "recommended_chart": chart_type,
        "x_axis_column": x_col,
        "x_axis_label": x_label,
        "y_axis_column": y_col,
        "y_axis_label": y_label,
        "chart_title": f"{y_label} by {x_label}",
        "reasoning": f"Grounded semantic selection: {chart_type} chart with '{x_col}' as independent dimension and '{y_col}' as primary metric."
    }

def generate_sql_llm(user_query: str, error_context: Optional[str] = None, return_telemetry: bool = False):
    """Uses Gemini API if available, otherwise falls back to smart semantic rule engine.

    Returns raw (executable) SQL plus optional telemetry; formatting is display-only.
    """
    api_key = app_config.GEMINI_API_KEY
    start_time = time.perf_counter()
    prompt = ""
    raw_response = ""
    viz_blueprint = {}

    if api_key:
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            prompt = f"""You are an expert SQLite Data Analyst and Business Intelligence Visualizer.
Translate the user's business question into a single, valid, optimized SQLite SELECT query and determine the optimal chart visualization blueprint.

Strict Rules:
- Read-only queries only. Never use INSERT, UPDATE, DELETE, or DROP.
- Use explicit column aliases for calculated fields (e.g., AS total_revenue).
- When filtering dates, use SQLite functions like datetime('now', '-90 days') or strftime('%Y-%m', date).
- You MUST include the exact column needed for the horizontal category/dimension (X-axis) and the numeric measure (Y-axis).

Visualization Selection Guidelines:
- recommended_chart:
  - "bar": For comparing categorical metrics across discrete entities (categories, segments, regions, priorities).
  - "horizontalBar": When entity names are long (e.g., product names, customer names) or when ranking top N entities.
  - "line": For continuous time-series, monthly/daily trends, or chronological sequences.
  - "doughnut": For proportional distribution of a whole with <= 6 distinct segments.
- x_axis_column: The exact column name from your SELECT query to plot on the horizontal X-axis (dimension/label).
- x_axis_label: Clear, human-readable title for the X-axis (e.g., "Product Category", "Month", "Customer Segment").
- y_axis_column: The exact numeric column name from your SELECT query to plot on the vertical Y-axis (metric/measure).
- y_axis_label: Clear, human-readable title for the Y-axis with units (e.g., "Total Revenue ($)", "Average CSAT", "Total Orders").
- chart_title: Concise, executive-ready chart title.
- reasoning: 1 concise sentence explaining why this chart type and axis pairing best answers the user question.

{SCHEMA_CONTEXT}

User Question: {user_query}
"""
            if error_context:
                prompt += f"\nPrevious attempt failed with error:\n{error_context}\nPlease correct the query.\n"

            prompt += """
Respond in valid JSON format ONLY with these exact keys:
{
  "sql": "<Raw SQLite SELECT query>",
  "visualization": {
    "recommended_chart": "<bar | horizontalBar | line | doughnut>",
    "x_axis_column": "<exact column or alias from SELECT>",
    "x_axis_label": "<User-friendly label for horizontal axis>",
    "y_axis_column": "<exact numeric column or alias from SELECT>",
    "y_axis_label": "<User-friendly label for vertical axis>",
    "chart_title": "<Descriptive chart title>",
    "reasoning": "<1-sentence reasoning on why this chart type and axes best answer the question>"
  }
}
"""

            response = client.models.generate_content(
                model=app_config.LLM_MODEL,
                contents=prompt
            )
            raw_response = (response.text or "").strip()
            cleaned = re.sub(r"^```(?:json)?\s*", "", raw_response, flags=re.IGNORECASE)
            cleaned = re.sub(r"\s*```$", "", cleaned).strip()

            parsed_json = None
            try:
                parsed_json = json.loads(cleaned)
            except Exception:
                match = re.search(r"(\{[\s\S]*\})", cleaned)
                if match:
                    try:
                        parsed_json = json.loads(match.group(1))
                    except Exception:
                        pass

            if not (isinstance(parsed_json, dict) and isinstance(parsed_json.get("sql"), str)):
                raise ValueError("LLM response did not contain a valid 'sql' string")

            raw_sql = parsed_json["sql"].strip()
            if not raw_sql or not validate_readonly_sql(raw_sql):
                raise ValueError("LLM synthesized SQL failed read-only validation")

            viz_blueprint = parsed_json.get("visualization", {})
            if not isinstance(viz_blueprint, dict) or not viz_blueprint:
                viz_blueprint = infer_semantic_viz_blueprint(user_query, raw_sql)

            formatted_sql = format_sql_query(raw_sql)
            elapsed = round((time.perf_counter() - start_time) * 1000, 2)

            if return_telemetry:
                telemetry = {
                    "stage_number": 1,
                    "stage_name": "Text-to-SQL & Visualization Intent Agent",
                    "agent_role": "Translates business questions into optimized SQLite queries and formulates the AI visualization blueprint (X-Axis, Y-Axis, chart type).",
                    "model": app_config.LLM_MODEL,
                    "engine_mode": "Gemini API Active",
                    "latency_ms": elapsed,
                    "input": {
                        "user_query": user_query,
                        "schema_tables_injected": ["customers", "products", "orders", "support_tickets"],
                        "error_context": error_context
                    },
                    "prompt_sent": prompt,
                    "raw_llm_response": raw_response,
                    "output": {
                        "generated_sql": formatted_sql,
                        "visualization_blueprint": viz_blueprint
                    },
                    "handoff": f"Formatted SQLite query passed to Stage 2; Recommended X-axis '{viz_blueprint.get('x_axis_column')}' and Y-axis '{viz_blueprint.get('y_axis_column')}' with '{viz_blueprint.get('recommended_chart')}' chart forwarded to Stage 3."
                }
                return raw_sql, telemetry, viz_blueprint
            return raw_sql
        except Exception as e:
            print(f"[Agent 1] LLM call failed ({e}), falling back to heuristic engine.")

    # Heuristic / Semantic Template Matcher for offline zero-config operation
    q = user_query.lower()

    if "category" in q or "product" in q or "sales by" in q:
        fallback_sql = """SELECT p.category,
       ROUND(SUM(o.total_amount), 2) AS total_revenue,
       COUNT(o.order_id) AS total_orders,
       ROUND(AVG(o.total_amount), 2) AS avg_order_value
FROM orders o
JOIN products p ON o.product_id = p.product_id
WHERE o.payment_status = 'completed'
GROUP BY p.category
ORDER BY total_revenue DESC;"""
        viz_blueprint = {
            "recommended_chart": "bar",
            "x_axis_column": "category",
            "x_axis_label": "Product Category",
            "y_axis_column": "total_revenue",
            "y_axis_label": "Total Revenue ($)",
            "chart_title": "Total Revenue by Product Category",
            "reasoning": "Bar chart allows clear comparison of revenue across product categories."
        }
    elif "churn" in q or "status" in q:
        fallback_sql = """SELECT segment,
       COUNT(*) AS total_customers,
       SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) AS churned_count,
       ROUND(100.0 * SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) / COUNT(*), 1) AS churn_rate_pct
FROM customers
GROUP BY segment
ORDER BY churn_rate_pct DESC;"""
        viz_blueprint = {
            "recommended_chart": "bar",
            "x_axis_column": "segment",
            "x_axis_label": "Customer Segment",
            "y_axis_column": "churn_rate_pct",
            "y_axis_label": "Churn Rate (%)",
            "chart_title": "Customer Churn Rate by Segment",
            "reasoning": "Bar chart effectively compares churn percentages across customer segments."
        }
    elif "ticket" in q or "csat" in q or "support" in q or "priority" in q:
        fallback_sql = """SELECT priority,
       COUNT(*) AS total_tickets,
       SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) AS resolved_count,
       ROUND(AVG(csat_score), 2) AS avg_csat_score
FROM support_tickets
GROUP BY priority
ORDER BY total_tickets DESC;"""
        viz_blueprint = {
            "recommended_chart": "doughnut",
            "x_axis_column": "priority",
            "x_axis_label": "Ticket Priority",
            "y_axis_column": "total_tickets",
            "y_axis_label": "Total Tickets",
            "chart_title": "Support Ticket Volume by Priority",
            "reasoning": "Doughnut chart shows proportion of support ticket volumes by priority level."
        }
    elif (
        "top customer" in q
        or "top 10 customer" in q
        or "top customers" in q
        or "highest spend" in q
        or "lifetime spend" in q
        or "vip" in q
    ):
        fallback_sql = """SELECT c.name, c.segment, c.region, c.plan_tier,
       ROUND(SUM(o.total_amount), 2) AS lifetime_value,
       COUNT(o.order_id) AS total_orders
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
WHERE o.payment_status = 'completed'
GROUP BY c.customer_id
ORDER BY lifetime_value DESC
LIMIT 10;"""
        viz_blueprint = {
            "recommended_chart": "horizontalBar",
            "x_axis_column": "name",
            "x_axis_label": "Customer Name",
            "y_axis_column": "lifetime_value",
            "y_axis_label": "Lifetime Value ($)",
            "chart_title": "Top 10 Customers by Lifetime Value",
            "reasoning": "Horizontal bar chart provides legible layout for customer names and ranked spending."
        }
    elif "region" in q:
        fallback_sql = """SELECT region,
       COUNT(*) AS customer_count,
       ROUND(SUM(monthly_spend), 2) AS total_monthly_revenue,
       ROUND(AVG(monthly_spend), 2) AS avg_spend_per_customer
FROM customers
WHERE status = 'active'
GROUP BY region
ORDER BY total_monthly_revenue DESC;"""
        viz_blueprint = {
            "recommended_chart": "bar",
            "x_axis_column": "region",
            "x_axis_label": "Geographic Region",
            "y_axis_column": "total_monthly_revenue",
            "y_axis_label": "Monthly Revenue ($)",
            "chart_title": "Monthly Revenue by Region",
            "reasoning": "Bar chart allows easy comparison of regional revenue contributions."
        }
    elif "trend" in q or "monthly" in q or "over time" in q:
        fallback_sql = """SELECT strftime('%Y-%m', order_date) AS month,
       ROUND(SUM(total_amount), 2) AS monthly_revenue,
       COUNT(order_id) AS order_volume
FROM orders
WHERE payment_status = 'completed'
GROUP BY month
ORDER BY month ASC
LIMIT 12;"""
        viz_blueprint = {
            "recommended_chart": "line",
            "x_axis_column": "month",
            "x_axis_label": "Month",
            "y_axis_column": "monthly_revenue",
            "y_axis_label": "Monthly Revenue ($)",
            "chart_title": "Monthly Revenue Trend",
            "reasoning": "Line chart clearly demonstrates sequential monthly revenue trajectory over time."
        }
    else:
        fallback_sql = """SELECT p.product_name,
       p.category,
       COUNT(o.order_id) AS units_sold,
       ROUND(SUM(o.total_amount), 2) AS total_sales
FROM orders o
JOIN products p ON o.product_id = p.product_id
WHERE o.payment_status = 'completed'
GROUP BY p.product_id
ORDER BY total_sales DESC
LIMIT 10;"""
        viz_blueprint = {
            "recommended_chart": "horizontalBar",
            "x_axis_column": "product_name",
            "x_axis_label": "Product Name",
            "y_axis_column": "total_sales",
            "y_axis_label": "Total Sales ($)",
            "chart_title": "Top Products by Total Sales",
            "reasoning": "Horizontal bar chart provides legible layout for longer product names."
        }

    formatted_sql = format_sql_query(fallback_sql)
    elapsed = round((time.perf_counter() - start_time) * 1000, 2)
    raw_fallback_sql = fallback_sql.strip()
    if return_telemetry:
        telemetry = {
            "stage_number": 1,
            "stage_name": "Text-to-SQL & Visualization Intent Agent",
            "agent_role": "Translates business questions into optimized SQLite queries and infers the visualization blueprint using semantic pattern matching.",
            "model": "Offline Semantic Pattern Engine",
            "engine_mode": "Offline Heuristic Fallback" if api_key else "Offline Heuristic Rules",
            "latency_ms": elapsed,
            "input": {
                "user_query": user_query,
                "schema_tables_injected": ["customers", "products", "orders", "support_tickets"],
                "error_context": error_context
            },
            "prompt_sent": f"Semantic token pattern match on: '{user_query}' against business query templates.",
            "raw_llm_response": json.dumps({"sql": raw_fallback_sql, "visualization": viz_blueprint}, indent=2),
            "output": {
                "generated_sql": formatted_sql,
                "visualization_blueprint": viz_blueprint
            },
            "handoff": f"Formatted SQLite query passed to Stage 2; Recommended X-axis '{viz_blueprint.get('x_axis_column')}' and Y-axis '{viz_blueprint.get('y_axis_column')}' with '{viz_blueprint.get('recommended_chart')}' chart forwarded to Stage 3."
        }
        return raw_fallback_sql, telemetry, viz_blueprint
    return raw_fallback_sql

# --- STAGE 2: Execution & Self-Healing Loop ---

def execute_sql_with_healing(sql_query: str, user_query: str, max_retries: int = 1, return_telemetry: bool = False) -> Dict[str, Any]:
    current_sql = sql_query
    retries = 0
    start_time = time.perf_counter()
    healing_log = []

    while retries <= max_retries:
        if not validate_readonly_sql(current_sql):
            elapsed = round((time.perf_counter() - start_time) * 1000, 2)
            formatted_sql = format_sql_query(current_sql)
            res = {
                "success": False,
                "error": "Query rejected by security guardrail: only SELECT/WITH statements are permitted.",
                "sql": formatted_sql,
                "rows": [],
                "columns": [],
                "execution_time_ms": elapsed,
                "retries": retries,
                "truncated": False
            }
            if return_telemetry:
                res["stage_telemetry"] = {
                    "stage_number": 2,
                    "stage_name": "Execution & Self-Healing Guardrail Agent",
                    "agent_role": "Enforces read-only safety policies and verifies SQLite transaction constraints.",
                    "latency_ms": elapsed,
                    "input": {
                        "sql": formatted_sql,
                        "guardrail_checks": ["validate_readonly_sql", "PRAGMA query_only = ON;", "SQLite authorizer"]
                    },
                    "actions_taken": "Security guardrail REJECTED query containing unauthorized statements.",
                    "retries": retries,
                    "healing_triggered": False,
                    "output": {
                        "execution_status": "REJECTED",
                        "row_count": 0,
                        "columns": []
                    },
                    "handoff": "Execution rejected; passing security violation to error synthesizer."
                }
            return res

        try:
            deadline = time.monotonic() + QUERY_TIMEOUT_SECONDS
            with app_config.db_connection() as conn:
                # Enforce SQLite engine-level read-only lock before attaching the authorizer
                conn.execute("PRAGMA query_only = ON;")
                conn.set_progress_handler(
                    lambda: 1 if time.monotonic() > deadline else 0,
                    1000
                )
                conn.set_authorizer(_query_authorizer)
                cursor = conn.cursor()
                cursor.execute(current_sql)
                columns = [desc[0] for desc in cursor.description] if cursor.description else []
                raw_rows = cursor.fetchmany(MAX_QUERY_ROWS + 1)
                truncated = len(raw_rows) > MAX_QUERY_ROWS
                if truncated:
                    raw_rows = raw_rows[:MAX_QUERY_ROWS]

            elapsed = round((time.perf_counter() - start_time) * 1000, 2)
            rows = [dict(zip(columns, row)) for row in raw_rows]
            formatted_sql = format_sql_query(current_sql)

            res = {
                "success": True,
                "error": None,
                "sql": formatted_sql,
                "rows": rows,
                "columns": columns,
                "execution_time_ms": elapsed,
                "retries": retries,
                "truncated": truncated
            }
            if return_telemetry:
                res["stage_telemetry"] = {
                    "stage_number": 2,
                    "stage_name": "Execution & Self-Healing Guardrail Agent",
                    "agent_role": "Validates read-only safety policies, executes queries under SQLite transaction locks, and invokes automated self-healing if errors occur.",
                    "latency_ms": elapsed,
                    "input": {
                        "sql": formatted_sql,
                        "guardrail_checks": [
                            "validate_readonly_sql (string-aware token barrier)",
                            "PRAGMA query_only = ON;",
                            "SQLite authorizer (deny writes, PRAGMA, internal tables)"
                        ]
                    },
                    "actions_taken": "Read-only validation passed. Executed query against SQLite reporting_agent.db." if retries == 0 else f"Self-healed query executed successfully after {retries} retry.",
                    "retries": retries,
                    "healing_triggered": retries > 0,
                    "healing_log": healing_log,
                    "output": {
                        "execution_status": "SUCCESS",
                        "row_count": len(rows),
                        "truncated": truncated,
                        "columns": columns,
                        "sample_rows": rows[:5]
                    },
                    "handoff": f"Returned {len(rows)} records across {len(columns)} columns passed concurrently to Stage 3 (Visualization Specialist) and Stage 4 (Executive Insights Agent)."
                }
            return res
        except sqlite3.Error as e:
            error_msg = str(e)
            healing_log.append({"attempt": retries + 1, "failed_sql": current_sql, "error": error_msg})
            if retries < max_retries:
                # Attempt self-healing
                retries += 1
                current_sql = generate_sql_llm(user_query, error_context=f"SQL: {current_sql}\nError: {error_msg}")
            else:
                elapsed = round((time.perf_counter() - start_time) * 1000, 2)
                formatted_sql = format_sql_query(current_sql)
                res = {
                    "success": False,
                    "error": error_msg,
                    "sql": formatted_sql,
                    "rows": [],
                    "columns": [],
                    "execution_time_ms": elapsed,
                    "retries": retries,
                    "truncated": False
                }
                if return_telemetry:
                    res["stage_telemetry"] = {
                        "stage_number": 2,
                        "stage_name": "Execution & Self-Healing Guardrail Agent",
                        "agent_role": "Executes query against SQLite database with error recovery.",
                        "latency_ms": elapsed,
                        "input": {"sql": formatted_sql},
                        "actions_taken": f"Execution failed after {retries} attempts: {error_msg}",
                        "retries": retries,
                        "healing_triggered": True,
                        "healing_log": healing_log,
                        "output": {"execution_status": "ERROR", "error_message": error_msg, "row_count": 0, "columns": []},
                        "handoff": "Query execution failed; passed error trace to Stage 4 (Insights Agent)."
                    }
                return res

# --- STAGE 3: Visualization Generator ---

def generate_visualization_spec(
    columns: List[str],
    rows: List[Dict[str, Any]],
    viz_blueprint: Optional[Dict[str, Any]] = None,
    user_query: str = "",
    return_telemetry: bool = False
):
    """
    Stage 3: Visualization Specialist Agent.
    Evaluates executed tabular dataset, validates AI-recommended axis mappings and chart type,
    enforces structural axis invariants (independent dimension on X, quantitative metric on Y),
    and synthesizes an interactive Chart.js specification.
    """
    start_time = time.perf_counter()
    if not rows or not columns:
        res = {"chart_type": "none", "config": None, "title": "No Data Plotted"}
        if return_telemetry:
            telemetry = {
                "stage_number": 3,
                "stage_name": "Visualization Specialist Agent",
                "agent_role": "Evaluates tabular data shape and metric types to design an interactive Chart.js configuration.",
                "latency_ms": 0.1,
                "input": {"columns": columns, "row_count": len(rows)},
                "decision_logic": "No tabular data returned; chart generation bypassed.",
                "output": {"chart_type": "none"},
                "handoff": "Empty visualization spec passed to client."
            }
            return res, telemetry
        return res

    row_count = len(rows)
    blueprint = viz_blueprint or {}

    # 1. Column Metadata Profiling
    date_tokens = {"date", "month", "year", "time", "day", "created", "signup", "timestamp"}
    col_profiles = {}
    for col in columns:
        vals = [r.get(col) for r in rows if r.get(col) is not None]
        is_num = len(vals) > 0 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals)
        is_id = col.endswith("_id") or col == "id"
        col_lower = col.lower()
        is_date = any(tok in date_tokens for tok in re.split(r"[^a-z0-9]+", col_lower) if tok)
        distinct_vals = set(vals)
        col_profiles[col] = {
            "is_numeric": is_num,
            "is_id": is_id,
            "is_date": is_date,
            "distinct_count": len(distinct_vals)
        }

    # 2. X-Axis (Category / Dimension / Timeline) Selection
    target_x_col = blueprint.get("x_axis_column")
    resolved_x_col = None

    if target_x_col:
        for c in columns:
            if c.lower() == str(target_x_col).lower():
                resolved_x_col = c
                break

    # Fallback X-axis resolution: Prefer non-ID text/date columns
    if not resolved_x_col:
        text_cols = [c for c in columns if not col_profiles[c]["is_numeric"] and not col_profiles[c]["is_id"]]
        if text_cols:
            resolved_x_col = text_cols[0]
        else:
            # All columns are numeric or IDs; pick column with most distinct values or first column
            non_ids = [c for c in columns if not col_profiles[c]["is_id"]]
            resolved_x_col = non_ids[0] if non_ids else columns[0]

    # 3. Y-Axis (Metric / Measure / Value) Selection
    target_y_col = blueprint.get("y_axis_column")
    resolved_y_cols = []

    if target_y_col:
        for c in columns:
            if c.lower() == str(target_y_col).lower() and col_profiles[c]["is_numeric"]:
                resolved_y_cols.append(c)
                break

    # If target Y not found or not numeric, find all legitimate numeric metrics (excluding X-col and IDs)
    if not resolved_y_cols:
        for c in columns:
            if c != resolved_x_col and col_profiles[c]["is_numeric"] and not col_profiles[c]["is_id"]:
                resolved_y_cols.append(c)

    # Edge case: no numeric metric columns available (e.g. query returned only text)
    if not resolved_y_cols:
        res = {
            "chart_type": "none",
            "config": None,
            "title": "No Numeric Metric Available",
            "reasoning": "No quantitative numeric column was found in the result set, so no chart can be plotted."
        }
        elapsed = round((time.perf_counter() - start_time) * 1000, 2)
        if return_telemetry:
            telemetry = {
                "stage_number": 3,
                "stage_name": "Visualization Specialist Agent",
                "agent_role": "Evaluates tabular data shape and metric types to design an interactive Chart.js configuration.",
                "decision_logic": "Result set contains no numeric measure columns; chart generation skipped.",
                "latency_ms": elapsed,
                "input": {"columns": columns, "row_count": len(rows)},
                "output": {"chart_type": "none", "reason": "no_numeric_columns"},
                "handoff": "Non-chartable result set passed through; client displays tabular preview only."
            }
            return res, telemetry
        return res

    # 4. Chart Type Determination
    raw_chart = str(blueprint.get("recommended_chart") or "bar").lower().replace("_chart", "").replace("chart", "").strip()
    if raw_chart in ["column", "verticalbar"]:
        chart_type = "bar"
    elif raw_chart in ["horizontalbar", "horizontal"]:
        chart_type = "horizontalBar"
    elif raw_chart in ["line", "area"]:
        chart_type = "line"
    elif raw_chart in ["doughnut", "pie"]:
        if row_count > 6:
            chart_type = "bar"
        else:
            chart_type = "doughnut"
    else:
        chart_type = "bar"

    # Additional heuristics:
    if col_profiles[resolved_x_col]["is_date"] and chart_type != "line":
        chart_type = "line"

    # If category labels are long (> 16 chars) and row_count >= 4, horizontal bar prevents label squashing
    is_horizontal = (chart_type == "horizontalBar")
    if not is_horizontal and chart_type == "bar":
        sample_lens = [len(str(r.get(resolved_x_col, ""))) for r in rows[:10]]
        if sample_lens and (sum(sample_lens) / len(sample_lens)) > 15 and row_count >= 4:
            is_horizontal = True

    # 5. Extract Sorted Labels & Data Series
    plot_rows = list(rows)
    if chart_type == "line" and col_profiles[resolved_x_col]["is_date"]:
        try:
            plot_rows = sorted(plot_rows, key=lambda r: str(r.get(resolved_x_col, "")))
        except Exception:
            pass

    display_rows = plot_rows[:20]
    labels = [
        "N/A" if r.get(resolved_x_col) is None else str(r.get(resolved_x_col))
        for r in display_rows
    ]

    # Human-readable Axis Labels
    x_label = blueprint.get("x_axis_label") or resolved_x_col.replace("_", " ").title()
    primary_y = resolved_y_cols[0] if resolved_y_cols else "Value"
    y_label = blueprint.get("y_axis_label") or primary_y.replace("_", " ").title()
    chart_title = blueprint.get("chart_title") or f"{y_label} by {x_label}"

    # Rich Palette
    colors = [
        "rgba(59, 130, 246, 0.85)",   # Blue
        "rgba(16, 185, 129, 0.85)",   # Emerald
        "rgba(245, 158, 11, 0.85)",   # Amber
        "rgba(239, 68, 68, 0.85)",    # Red
        "rgba(139, 92, 246, 0.85)",   # Violet
        "rgba(14, 165, 233, 0.85)",   # Sky
        "rgba(236, 72, 153, 0.85)",   # Pink
        "rgba(34, 197, 94, 0.85)",    # Green
    ]

    datasets = []
    for idx, num_col in enumerate(resolved_y_cols[:2]):
        raw_vals = [r.get(num_col, 0) for r in display_rows]
        num_vals = []
        for v in raw_vals:
            try:
                num_vals.append(float(v) if v is not None else 0.0)
            except Exception:
                num_vals.append(0.0)

        if chart_type == "doughnut":
            bg = [colors[i % len(colors)] for i in range(max(len(labels), 1))]
        else:
            bg = colors[idx % len(colors)]
        series_label = num_col.replace("_", " ").title() if len(resolved_y_cols) > 1 else y_label

        datasets.append({
            "label": series_label,
            "data": num_vals,
            "backgroundColor": bg,
            "borderColor": bg if chart_type != "doughnut" else "#ffffff",
            "borderWidth": 2,
            "fill": chart_type == "line",
            "tension": 0.3 if chart_type == "line" else 0
        })

    final_chart_type = "bar" if is_horizontal else chart_type

    spec = {
        "chart_type": final_chart_type,
        "horizontal": is_horizontal,
        "labels": labels,
        "datasets": datasets,
        "title": chart_title,
        "x_axis_column": resolved_x_col,
        "x_axis_label": x_label,
        "y_axis_column": primary_y,
        "y_axis_label": y_label,
        "total_rows": row_count,
        "truncated": row_count > len(display_rows),
        "reasoning": blueprint.get("reasoning") or f"Grounded {final_chart_type} visualization mapping '{resolved_x_col}' to X-axis and '{primary_y}' to Y-axis."
    }

    elapsed = round((time.perf_counter() - start_time) * 1000, 2)
    if return_telemetry:
        telemetry = {
            "stage_number": 3,
            "stage_name": "Visualization Specialist Agent",
            "agent_role": "Evaluates user query intent, validates AI-recommended axis mappings against executed SQLite dataset, and enforces axis consistency.",
            "model": "AI Axis Grounding & Chart.js Engine",
            "engine_mode": "LLM Blueprint Grounded" if blueprint else "Deterministic Semantic Engine",
            "latency_ms": elapsed,
            "input": {
                "columns": columns,
                "row_count": len(rows),
                "ai_blueprint_provided": bool(blueprint),
                "recommended_x": blueprint.get("x_axis_column"),
                "recommended_y": blueprint.get("y_axis_column"),
                "recommended_chart": blueprint.get("recommended_chart")
            },
            "decision_logic": f"Plotted '{resolved_x_col}' ({x_label}) on X-axis and '{primary_y}' ({y_label}) on Y-axis with '{final_chart_type}' chart ({'horizontal orientation' if is_horizontal else 'standard orientation'}). {spec['reasoning']}",
            "output": {
                "chart_type": final_chart_type,
                "horizontal": is_horizontal,
                "x_axis_column": resolved_x_col,
                "x_axis_label": x_label,
                "y_axis_column": primary_y,
                "y_axis_label": y_label,
                "chart_title": chart_title,
                "labels_count": len(labels),
                "datasets_count": len(datasets)
            },
            "handoff": f"Interactive Chart.js specification with X-axis '{x_label}' and Y-axis '{y_label}' handed off to client canvas renderer."
        }
        return spec, telemetry
    return spec

# --- STAGE 4: Executive Insights & Decision Synthesizer ---

def _is_id_column(col: str) -> bool:
    return col == "id" or col.endswith("_id")


def _to_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fmt_num(value: Any) -> str:
    number = _to_float(value)
    if number is None:
        return str(value)
    if number.is_integer():
        return f"{int(number):,}"
    return f"{number:,.2f}"


def _parse_json_object(text: str) -> Optional[Dict[str, Any]]:
    cleaned = re.sub(r"^```(?:json)?\s*", "", text or "", flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        match = re.search(r"(\{[\s\S]*\})", cleaned)
        if match:
            try:
                parsed = json.loads(match.group(1))
                return parsed if isinstance(parsed, dict) else None
            except Exception:
                return None
    return None


def _normalize_insights(payload: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    headline = payload.get("headline")
    if not isinstance(headline, str) or not headline.strip():
        return None
    raw_takeaways = payload.get("takeaways")
    if isinstance(raw_takeaways, str):
        raw_takeaways = [raw_takeaways]
    if isinstance(raw_takeaways, list):
        takeaways = [str(item).strip() for item in raw_takeaways if isinstance(item, (str, int, float)) and str(item).strip()]
    else:
        takeaways = []
    recommendation = payload.get("recommendation")
    recommendation = recommendation.strip() if isinstance(recommendation, str) and recommendation.strip() else ""
    return {
        "headline": headline.strip(),
        "takeaways": takeaways,
        "recommendation": recommendation or "Review metric trends across target dimensions."
    }


def generate_executive_insights(user_query: str, columns: List[str], rows: List[Dict[str, Any]], sql: str, return_telemetry: bool = False):
    start_time = time.perf_counter()
    prompt = ""
    raw_response = ""

    if not rows:
        insights = {
            "headline": "No records matched your criteria.",
            "takeaways": ["The query executed successfully but returned 0 rows.", "Consider relaxing filters or date ranges."],
            "recommendation": "Review input filters and ensure matching historical data exists."
        }
        elapsed = round((time.perf_counter() - start_time) * 1000, 2)
        if return_telemetry:
            telemetry = {
                "stage_number": 4,
                "stage_name": "Executive Decision & Insights Agent",
                "agent_role": "Synthesizes raw tabular findings into an executive-ready business brief.",
                "model": "Zero-row Diagnostic Handler",
                "engine_mode": "Deterministic Rules",
                "latency_ms": elapsed,
                "input": {"user_query": user_query, "row_count": 0},
                "prompt_sent": "Bypassed LLM due to 0 records returned.",
                "raw_llm_response": json.dumps(insights),
                "output": insights,
                "handoff": "Zero-record guidance packaged into response."
            }
            return insights, telemetry
        return insights

    # Compute quick stats, excluding identifiers and boolean flags
    row_count = len(rows)
    numeric_summary: Dict[str, Dict[str, Any]] = {}
    for col in columns:
        if _is_id_column(col):
            continue
        vals = [
            v for v in (r.get(col) for r in rows)
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        ]
        if vals:
            numeric_summary[col] = {
                "max": max(vals),
                "min": min(vals),
                "sum": round(sum(vals), 2),
                "avg": round(sum(vals) / len(vals), 2)
            }

    api_key = app_config.GEMINI_API_KEY
    if api_key and row_count > 0:
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            prompt = f"""You are a Chief Analytics Officer. Based on this data extract, generate a concise, executive-grade briefing.
User Question: {user_query}
Data (first 5 rows): {json.dumps(rows[:5])}
Data Stats: {json.dumps(numeric_summary)}

Respond in valid JSON format ONLY with these exact keys:
{{
  "headline": "<One punchy, quantifiable headline>",
  "takeaways": [
    "<Key quantitative finding 1>",
    "<Key quantitative finding 2>",
    "<Key quantitative finding 3>"
  ],
  "recommendation": "<Specific strategic or operational action to take now>"
}}
"""
            res = client.models.generate_content(
                model=app_config.LLM_MODEL,
                contents=prompt
            )
            raw = (res.text or "").strip()
            raw_response = raw
            normalized = _normalize_insights(_parse_json_object(raw))
            if not normalized:
                raise ValueError("LLM response did not contain a valid insights object")
            insights = normalized
            elapsed = round((time.perf_counter() - start_time) * 1000, 2)

            if return_telemetry:
                telemetry = {
                    "stage_number": 4,
                    "stage_name": "Executive Decision & Insights Agent",
                    "agent_role": "Synthesizes raw tabular findings into an executive-ready business brief with quantitative takeaways and strategic recommendations.",
                    "model": app_config.LLM_MODEL,
                    "engine_mode": "Gemini API Active",
                    "latency_ms": elapsed,
                    "input": {
                        "user_query": user_query,
                        "rows_analyzed": len(rows),
                        "numeric_aggregations": numeric_summary
                    },
                    "prompt_sent": prompt,
                    "raw_llm_response": raw_response,
                    "output": {
                        "headline": insights.get("headline"),
                        "takeaways_count": len(insights.get("takeaways", [])),
                        "recommendation": insights.get("recommendation")
                    },
                    "handoff": "Executive summary merged with dataset and chart spec into unified response payload."
                }
                return insights, telemetry
            return insights
        except Exception as e:
            print(f"[Agent 4] LLM call failed ({e}), falling back to heuristic insights.")

    # Heuristic fallback for insights
    numeric_cols = [c for c in columns if all(
        isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool)
        for r in rows if r.get(c) is not None
    ) and any(r.get(c) is not None for r in rows)]
    label_col = next(
        (c for c in columns if not _is_id_column(c) and c not in numeric_cols),
        columns[0] if columns else ""
    )
    num_col = list(numeric_summary.keys())[0] if numeric_summary else None

    if num_col:
        def sort_key(row: Dict[str, Any]) -> float:
            val = _to_float(row.get(num_col))
            return float("-inf") if val is None else val

        sorted_rows = sorted(rows, key=sort_key, reverse=True)
        top_row = sorted_rows[0]
        top_item = top_row.get(label_col, "Unknown")
        top_val = top_row.get(num_col, 0)
        total_val = numeric_summary[num_col]["sum"]
        top_num = _to_float(top_val) or 0.0
        share_pct = round(top_num / total_val * 100, 1) if total_val else 0

        insights = {
            "headline": f"{top_item} leads with {_fmt_num(top_val)} in {num_col.replace('_', ' ')}.",
            "takeaways": [
                f"**Top Performer**: '{top_item}' represents {share_pct}% of total {num_col.replace('_', ' ')} across all groups.",
                f"**Spread**: Average value sits at {_fmt_num(numeric_summary[num_col]['avg'])}, spanning from {_fmt_num(numeric_summary[num_col]['min'])} to {_fmt_num(numeric_summary[num_col]['max'])}.",
                f"**Volume**: Total analyzed cohort includes {row_count} distinct categories/records."
            ],
            "recommendation": f"Focus resource allocation on the top quartile ('{top_item}') while investigating underperformance in trailing cohorts."
        }
    else:
        insights = {
            "headline": f"Analyzed {row_count} records matching your query criteria.",
            "takeaways": [
                f"Successfully queried {len(columns)} attributes across records.",
                "Data indicates stable distribution across observed segments.",
                "Historical trends demonstrate operational consistency."
            ],
            "recommendation": "Drill down into specific segment dimensions to uncover granular retention opportunities."
        }

    elapsed = round((time.perf_counter() - start_time) * 1000, 2)
    if return_telemetry:
        telemetry = {
            "stage_number": 4,
            "stage_name": "Executive Decision & Insights Agent",
            "agent_role": "Synthesizes tabular metrics using deterministic statistical heuristics.",
            "model": "Statistical Heuristic Synthesizer",
            "engine_mode": "Offline Heuristic Fallback" if api_key else "Deterministic Heuristic",
            "latency_ms": elapsed,
            "input": {
                "user_query": user_query,
                "rows_analyzed": len(rows),
                "numeric_aggregations": numeric_summary
            },
            "prompt_sent": f"Statistical aggregation over {len(rows)} records: {numeric_summary}",
            "raw_llm_response": json.dumps(insights),
            "output": {
                "headline": insights.get("headline"),
                "takeaways_count": len(insights.get("takeaways", [])),
                "recommendation": insights.get("recommendation")
            },
            "handoff": "Executive summary merged with dataset and chart spec into unified response payload."
        }
        return insights, telemetry
    return insights

# --- MASTER AGENT RUNNER ---

def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _utc_now_str() -> str:
    return _utc_now().strftime("%Y-%m-%d %H:%M:%S")


def _parse_utc_datetime(value: Any) -> Optional[datetime.datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().split(".")[0]
    if text.endswith("Z"):
        text = text[:-1]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text, fmt).replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
    try:
        parsed = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def run_reporting_agent(user_query: str, record_history: bool = True) -> Dict[str, Any]:
    total_start = time.perf_counter()

    # 1. Text-to-SQL & Visualization Intent (returns raw executable SQL)
    sql, stage1_trace, viz_blueprint = generate_sql_llm(user_query, return_telemetry=True)

    # 2. Execution & Healing
    exec_res = execute_sql_with_healing(sql, user_query, return_telemetry=True)
    stage2_trace = exec_res.get("stage_telemetry", {})

    # 3. Viz Spec Grounded in AI Blueprint and SQLite Dataset
    if exec_res["success"]:
        viz_spec, stage3_trace = generate_visualization_spec(
            exec_res["columns"],
            exec_res["rows"],
            viz_blueprint=viz_blueprint,
            user_query=user_query,
            return_telemetry=True
        )
    else:
        viz_spec = None
        stage3_trace = {
            "stage_number": 3,
            "stage_name": "Visualization Specialist Agent",
            "agent_role": "Visualization generation skipped due to query execution failure.",
            "latency_ms": 0.0,
            "output": {"chart_type": "none"}
        }

    # 4. Executive Insights
    if exec_res["success"]:
        insights, stage4_trace = generate_executive_insights(user_query, exec_res["columns"], exec_res["rows"], exec_res["sql"], return_telemetry=True)
    else:
        insights = {
            "headline": "Query Execution Failed",
            "takeaways": [exec_res["error"] or "Unknown error"],
            "recommendation": "Check database schema or simplify your question."
        }
        stage4_trace = {
            "stage_number": 4,
            "stage_name": "Executive Decision & Insights Agent",
            "agent_role": "Error diagnostic assessment generated.",
            "latency_ms": 0.0,
            "output": insights
        }

    total_time_ms = round((time.perf_counter() - total_start) * 1000, 2)
    engine_mode = stage1_trace.get("engine_mode") or "Unknown"

    trace_payload = {
        "trace_id": f"trc_{int(time.time() * 1000)}",
        "timestamp": _utc_now_str(),
        "user_query": user_query,
        "model": app_config.LLM_MODEL,
        "engine_mode": engine_mode,
        "total_latency_ms": total_time_ms,
        "execution_status": "SUCCESS" if exec_res["success"] else "ERROR",
        "stages": [
            stage1_trace,
            stage2_trace,
            stage3_trace,
            stage4_trace
        ]
    }

    # Save to Query History (with debounce and duplicate prevention)
    if record_history:
        try:
            now_utc = _utc_now()
            created_at_utc = now_utc.strftime("%Y-%m-%d %H:%M:%S")
            with app_config.db_connection() as conn:
                cur = conn.cursor()
                cur.execute("""
                    SELECT history_id, user_query, created_at
                    FROM query_history
                    ORDER BY history_id DESC
                    LIMIT 1
                """)
                last_record = cur.fetchone()

                should_insert = True
                if last_record and (last_record["user_query"] or "").strip().lower() == user_query.strip().lower():
                    last_time = _parse_utc_datetime(last_record["created_at"])
                    if last_time is not None:
                        diff_sec = abs((now_utc - last_time).total_seconds())
                        if diff_sec <= 10:
                            should_insert = False
                            cur.execute("""
                                UPDATE query_history
                                SET generated_sql = ?, execution_status = ?, execution_time_ms = ?,
                                    row_count = ?, summary_insights = ?, observability_trace = ?
                                WHERE history_id = ?
                            """, (
                                exec_res["sql"],
                                "SUCCESS" if exec_res["success"] else "ERROR",
                                exec_res["execution_time_ms"],
                                len(exec_res["rows"]),
                                insights["headline"],
                                json.dumps(trace_payload),
                                last_record["history_id"]
                            ))

                if should_insert:
                    cur.execute("""
                        INSERT INTO query_history (user_query, generated_sql, execution_status, execution_time_ms, row_count, summary_insights, created_at, observability_trace)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        user_query,
                        exec_res["sql"],
                        "SUCCESS" if exec_res["success"] else "ERROR",
                        exec_res["execution_time_ms"],
                        len(exec_res["rows"]),
                        insights["headline"],
                        created_at_utc,
                        json.dumps(trace_payload)
                    ))
                conn.commit()
        except Exception as e:
            print(f"Failed to record query history: {e}")

    return {
        "user_query": user_query,
        "sql": exec_res["sql"],
        "success": exec_res["success"],
        "error": exec_res["error"],
        "execution_time_ms": exec_res["execution_time_ms"],
        "total_latency_ms": total_time_ms,
        "retries": exec_res["retries"],
        "row_count": len(exec_res["rows"]),
        "truncated": exec_res.get("truncated", False),
        "columns": exec_res["columns"],
        "rows": exec_res["rows"],
        "viz": viz_spec,
        "insights": insights,
        "engine_mode": engine_mode,
        "observability_trace": trace_payload
    }

