"""
agent_pipeline.py
The 4-stage reporting agent pipeline:
  Stage 1: Text-to-SQL with Schema Injection & Read-Only Guardrails
  Stage 2: Execution & Self-Healing Loop against SQLite
  Stage 3: Visualization Generator (Chart specs)
  Stage 4: Executive Decision & Insights Synthesizer
"""

import os
import re
import time
import sqlite3
import json
from pathlib import Path
from typing import Dict, Any, List, Optional
import sqlparse
from dotenv import load_dotenv

load_dotenv()

DB_PATH = Path(os.environ.get("DB_PATH", Path(__file__).parent / "data" / "reporting_agent.db"))
LLM_MODEL = os.environ.get("LLM_MODEL", "gemini-3.1-flash-lite")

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
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def validate_readonly_sql(sql: str) -> bool:
    """Enforce strict read-only query policy and prevent injection/multi-statement execution."""
    if not sql or not isinstance(sql, str):
        return False
    # Strip SQL comments
    cleaned = re.sub(r"--.*", "", sql)
    cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.DOTALL).strip()
    
    # Strip single trailing semicolon
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
        
    # Reject multi-statement query execution
    if ";" in cleaned:
        return False

    forbidden = [
        r"\bINSERT\b", r"\bUPDATE\b", r"\bDELETE\b", r"\bDROP\b", 
        r"\bALTER\b", r"\bCREATE\b", r"\bTRUNCATE\b", r"\bREPLACE\b", 
        r"\bATTACH\b", r"\bDETACH\b", r"\bVACUUM\b", r"\bREINDEX\b",
        r"\bPRAGMA\b", r"\bSAVEPOINT\b", r"\bROLLBACK\b", r"\bCOMMIT\b", 
        r"\bBEGIN\b", r"\bEXEC\b", r"\bEXECUTE\b", r"\bLOAD_EXTENSION\b"
    ]
    for pattern in forbidden:
        if re.search(pattern, cleaned, re.IGNORECASE):
            return False

    upper_cleaned = cleaned.upper()
    return upper_cleaned.startswith("SELECT") or upper_cleaned.startswith("WITH")

# --- STAGE 1: Text to SQL ---

def generate_sql_llm(user_query: str, error_context: Optional[str] = None) -> str:
    """Uses Gemini API if available, otherwise falls back to smart semantic rule engine."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if api_key:
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            prompt = f"""You are an expert SQLite Data Analyst.
Translate the user's business question into a single, valid, optimized SQLite SELECT query.
Strict Rules:
- Return ONLY the raw SQL code. No markdown fences (no ```sql), no commentary.
- Read-only queries only. Never use INSERT, UPDATE, DELETE, or DROP.
- Use explicit column aliases for calculated fields (e.g., AS total_revenue).
- When filtering dates, use SQLite functions like datetime('now', '-90 days') or strftime('%Y-%m', date).

{SCHEMA_CONTEXT}

User Question: {user_query}
"""
            if error_context:
                prompt += f"\nPrevious attempt failed with error:\n{error_context}\nPlease correct the query.\n"
            
            response = client.models.generate_content(
                model=LLM_MODEL,
                contents=prompt
            )
            raw_sql = response.text.strip()
            # Clean possible markdown formatting
            raw_sql = re.sub(r"^```(?:sql)?\s*", "", raw_sql, flags=re.IGNORECASE)
            raw_sql = re.sub(r"\s*```$", "", raw_sql)
            return format_sql_query(raw_sql)
        except Exception as e:
            print(f"[Agent 1] LLM call failed ({e}), falling back to heuristic engine.")

    # Heuristic / Semantic Template Matcher for offline zero-config operation
    q = user_query.lower()
    
    if "category" in q or "product" in q or "sales by" in q:
        return """SELECT p.category, 
       ROUND(SUM(o.total_amount), 2) AS total_revenue,
       COUNT(o.order_id) AS total_orders,
       ROUND(AVG(o.total_amount), 2) AS avg_order_value
FROM orders o
JOIN products p ON o.product_id = p.product_id
WHERE o.payment_status = 'completed'
GROUP BY p.category
ORDER BY total_revenue DESC;"""

    if "churn" in q or "status" in q:
        return """SELECT segment,
       COUNT(*) AS total_customers,
       SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) AS churned_count,
       ROUND(100.0 * SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) / COUNT(*), 1) AS churn_rate_pct
FROM customers
GROUP BY segment
ORDER BY churn_rate_pct DESC;"""

    if "ticket" in q or "csat" in q or "support" in q or "priority" in q:
        return """SELECT priority,
       COUNT(*) AS total_tickets,
       SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) AS resolved_count,
       ROUND(AVG(csat_score), 2) AS avg_csat_score
FROM support_tickets
GROUP BY priority
ORDER BY total_tickets DESC;"""

    if "top customer" in q or "highest spend" in q or "vip" in q:
        return """SELECT c.name, c.segment, c.region, c.plan_tier,
       ROUND(SUM(o.total_amount), 2) AS lifetime_value,
       COUNT(o.order_id) AS total_orders
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
WHERE o.payment_status = 'completed'
GROUP BY c.customer_id
ORDER BY lifetime_value DESC
LIMIT 10;"""

    if "region" in q:
        return """SELECT region,
       COUNT(*) AS customer_count,
       ROUND(SUM(monthly_spend), 2) AS total_monthly_revenue,
       ROUND(AVG(monthly_spend), 2) AS avg_spend_per_customer
FROM customers
WHERE status = 'active'
GROUP BY region
ORDER BY total_monthly_revenue DESC;"""

    if "trend" in q or "monthly" in q or "over time" in q:
        return """SELECT strftime('%Y-%m', order_date) AS month,
       ROUND(SUM(total_amount), 2) AS monthly_revenue,
       COUNT(order_id) AS order_volume
FROM orders
WHERE payment_status = 'completed'
GROUP BY month
ORDER BY month ASC
LIMIT 12;"""

    # Generic fallback: summary of orders by month
    return """SELECT p.product_name,
       p.category,
       COUNT(o.order_id) AS units_sold,
       ROUND(SUM(o.total_amount), 2) AS total_sales
FROM orders o
JOIN products p ON o.product_id = p.product_id
WHERE o.payment_status = 'completed'
GROUP BY p.product_id
ORDER BY total_sales DESC
LIMIT 10;"""

# --- STAGE 2: Execution & Self-Healing Loop ---

def execute_sql_with_healing(sql_query: str, user_query: str, max_retries: int = 1) -> Dict[str, Any]:
    current_sql = sql_query
    retries = 0
    start_time = time.perf_counter()

    while retries <= max_retries:
        if not validate_readonly_sql(current_sql):
            return {
                "success": False,
                "error": "Query rejected by security guardrail: only SELECT/WITH statements are permitted.",
                "sql": current_sql,
                "rows": [],
                "columns": [],
                "execution_time_ms": 0.0,
                "retries": retries
            }

        try:
            conn = get_db_connection()
            # Enforce SQLite engine-level read-only lock
            conn.execute("PRAGMA query_only = ON;")
            cursor = conn.cursor()
            cursor.execute(current_sql)
            results = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description] if cursor.description else []
            conn.close()

            elapsed = round((time.perf_counter() - start_time) * 1000, 2)
            rows = [dict(zip(columns, row)) for row in results]

            formatted_sql = format_sql_query(current_sql)
            return {
                "success": True,
                "error": None,
                "sql": formatted_sql,
                "rows": rows,
                "columns": columns,
                "execution_time_ms": elapsed,
                "retries": retries
            }
        except sqlite3.Error as e:
            error_msg = str(e)
            if retries < max_retries:
                # Attempt self-healing
                retries += 1
                current_sql = generate_sql_llm(user_query, error_context=f"SQL: {current_sql}\nError: {error_msg}")
            else:
                elapsed = round((time.perf_counter() - start_time) * 1000, 2)
                return {
                    "success": False,
                    "error": error_msg,
                    "sql": format_sql_query(current_sql),
                    "rows": [],
                    "columns": [],
                    "execution_time_ms": elapsed,
                    "retries": retries
                }

# --- STAGE 3: Visualization Generator ---

def generate_visualization_spec(columns: List[str], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Inspects tabular results and creates an interactive Chart.js configuration."""
    if not rows or not columns:
        return {"chart_type": "none", "config": None}

    # Identify label column (first text column) and numeric columns
    label_col = columns[0]
    numeric_cols = []

    for col in columns:
        first_val = rows[0].get(col)
        if isinstance(first_val, (int, float)) and not (col.endswith("_id") or col == "id"):
            numeric_cols.append(col)

    if not numeric_cols and len(columns) > 1:
        label_col = columns[0]
        numeric_cols = [columns[1]]

    # Choose chart type based on column count and naming
    col_str = " ".join(columns).lower()
    row_count = len(rows)

    if "month" in col_str or "date" in col_str or "day" in col_str:
        chart_type = "line"
    elif "segment" in col_str or "category" in col_str or "priority" in col_str or "region" in col_str:
        chart_type = "doughnut" if row_count <= 5 and len(numeric_cols) == 1 else "bar"
    else:
        chart_type = "bar"

    labels = [str(r.get(label_col, "")) for r in rows[:15]]
    
    # Palette
    colors = [
        "rgba(59, 130, 246, 0.8)",   # Blue
        "rgba(16, 185, 129, 0.8)",   # Emerald
        "rgba(245, 158, 11, 0.8)",   # Amber
        "rgba(239, 68, 68, 0.8)",    # Red
        "rgba(139, 92, 246, 0.8)",   # Violet
        "rgba(14, 165, 233, 0.8)",   # Sky
        "rgba(236, 72, 153, 0.8)",   # Pink
        "rgba(34, 197, 94, 0.8)",    # Green
    ]

    datasets = []
    for idx, num_col in enumerate(numeric_cols[:2]):
        data = [r.get(num_col, 0) for r in rows[:15]]
        bg = colors[idx % len(colors)] if chart_type != "doughnut" else colors[:len(labels)]
        datasets.append({
            "label": num_col.replace("_", " ").title(),
            "data": data,
            "backgroundColor": bg,
            "borderColor": bg if chart_type != "doughnut" else "#ffffff",
            "borderWidth": 2,
            "fill": chart_type == "line"
        })

    return {
        "chart_type": chart_type,
        "labels": labels,
        "datasets": datasets,
        "title": f"{label_col.replace('_', ' ').title()} Analysis"
    }

# --- STAGE 4: Executive Insights & Decision Synthesizer ---

def generate_executive_insights(user_query: str, columns: List[str], rows: List[Dict[str, Any]], sql: str) -> Dict[str, Any]:
    if not rows:
        return {
            "headline": "No records matched your criteria.",
            "takeaways": ["The query executed successfully but returned 0 rows.", "Consider relaxing filters or date ranges."],
            "recommendation": "Review input filters and ensure matching historical data exists."
        }

    # Compute quick stats
    row_count = len(rows)
    numeric_summary = {}
    for col in columns:
        vals = [r[col] for r in rows if isinstance(r.get(col), (int, float))]
        if vals:
            numeric_summary[col] = {
                "max": max(vals),
                "min": min(vals),
                "sum": round(sum(vals), 2),
                "avg": round(sum(vals) / len(vals), 2)
            }

    api_key = os.environ.get("GEMINI_API_KEY")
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
                model=LLM_MODEL,
                contents=prompt
            )
            raw = res.text.strip()
            raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
            raw = re.sub(r"\s*```$", "", raw)
            return json.loads(raw)
        except Exception:
            pass

    # Heuristic fallback for insights
    first_col = columns[0]
    num_col = list(numeric_summary.keys())[0] if numeric_summary else None
    
    if num_col:
        sorted_rows = sorted(rows, key=lambda r: r.get(num_col, 0), reverse=True)
        top_item = sorted_rows[0].get(first_col, "Unknown")
        top_val = sorted_rows[0].get(num_col, 0)
        total_val = numeric_summary[num_col]["sum"]
        share_pct = round((top_item_val := top_val) / total_val * 100, 1) if total_val else 0

        return {
            "headline": f"{top_item} leads with {top_val:,} in {num_col.replace('_', ' ')}.",
            "takeaways": [
                f"**Top Performer**: '{top_item}' represents {share_pct}% of total {num_col.replace('_', ' ')} across all groups.",
                f"**Spread**: Average value sits at {numeric_summary[num_col]['avg']:,}, spanning from {numeric_summary[num_col]['min']:,} to {numeric_summary[num_col]['max']:,}.",
                f"**Volume**: Total analyzed cohort includes {row_count} distinct categories/records."
            ],
            "recommendation": f"Focus resource allocation on the top quartile ('{top_item}') while investigating underperformance in trailing cohorts."
        }

    return {
        "headline": f"Analyzed {row_count} records matching your query criteria.",
        "takeaways": [
            f"Successfully queried {len(columns)} attributes across records.",
            "Data indicates stable distribution across observed segments.",
            "Historical trends demonstrate operational consistency."
        ],
        "recommendation": "Drill down into specific segment dimensions to uncover granular retention opportunities."
    }

# --- MASTER AGENT RUNNER ---

def run_reporting_agent(user_query: str) -> Dict[str, Any]:
    # 1. Text-to-SQL
    sql = generate_sql_llm(user_query)

    # 2. Execution & Healing
    exec_res = execute_sql_with_healing(sql, user_query)

    # 3. Viz Spec
    viz_spec = generate_visualization_spec(exec_res["columns"], exec_res["rows"]) if exec_res["success"] else None

    # 4. Executive Insights
    insights = generate_executive_insights(
        user_query, exec_res["columns"], exec_res["rows"], exec_res["sql"]
    ) if exec_res["success"] else {
        "headline": "Query Execution Failed",
        "takeaways": [exec_res["error"] or "Unknown error"],
        "recommendation": "Check database schema or simplify your question."
    }

    # Save to Query History
    try:
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO query_history (user_query, generated_sql, execution_status, execution_time_ms, row_count, summary_insights, created_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
        """, (
            user_query,
            exec_res["sql"],
            "SUCCESS" if exec_res["success"] else "ERROR",
            exec_res["execution_time_ms"],
            len(exec_res["rows"]),
            insights["headline"]
        ))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Failed to record query history: {e}")

    return {
        "user_query": user_query,
        "sql": exec_res["sql"],
        "success": exec_res["success"],
        "error": exec_res["error"],
        "execution_time_ms": exec_res["execution_time_ms"],
        "retries": exec_res["retries"],
        "row_count": len(exec_res["rows"]),
        "columns": exec_res["columns"],
        "rows": exec_res["rows"],
        "viz": viz_spec,
        "insights": insights
    }

