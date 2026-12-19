"""
api/dashboard.py
Executive Dashboard endpoints providing high-level KPIs and
visual metric breakdowns.
"""

from fastapi import APIRouter

from core.config import db_connection

router = APIRouter(tags=["Dashboard"])


@router.get("/dashboard")
def api_dashboard():
    """Aggregates executive KPIs and visual distribution charts."""
    with db_connection() as conn:
        cursor = conn.cursor()

        # KPI 1: Total Revenue
        cursor.execute("SELECT ROUND(SUM(total_amount), 2) FROM orders WHERE payment_status = 'completed'")
        row = cursor.fetchone()
        total_revenue = (row[0] if row and row[0] is not None else 0.0)

        # KPI 2: Total Customers & Active %
        cursor.execute("SELECT COUNT(*), SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) FROM customers")
        total_cust, active_cust = cursor.fetchone()
        total_cust = total_cust or 0
        active_cust = active_cust or 0
        active_rate = round((active_cust / total_cust * 100), 1) if total_cust else 0

        # KPI 3: Avg CSAT Score
        cursor.execute("SELECT ROUND(AVG(csat_score), 2) FROM support_tickets WHERE csat_score IS NOT NULL")
        row = cursor.fetchone()
        avg_csat = (row[0] if row and row[0] is not None else 0.0)

        # KPI 4: Total Orders
        cursor.execute("SELECT COUNT(*) FROM orders")
        row = cursor.fetchone()
        total_orders = (row[0] if row else 0) or 0

        # Chart 1: Revenue by Category
        cursor.execute("""
            SELECT p.category, ROUND(SUM(o.total_amount), 2) as revenue
            FROM orders o
            JOIN products p ON o.product_id = p.product_id
            WHERE o.payment_status = 'completed'
            GROUP BY p.category
            ORDER BY revenue DESC
        """)
        category_rev = [dict(row) for row in cursor.fetchall()]

        # Chart 2: Customer Breakdown by Segment
        cursor.execute("""
            SELECT segment, COUNT(*) as count
            FROM customers
            GROUP BY segment
        """)
        segment_counts = [dict(row) for row in cursor.fetchall()]

    return {
        "kpis": {
            "total_revenue": total_revenue,
            "total_customers": total_cust,
            "active_rate_pct": active_rate,
            "avg_csat": avg_csat,
            "total_orders": total_orders
        },
        "charts": {
            "category_revenue": category_rev,
            "segment_counts": segment_counts
        }
    }
