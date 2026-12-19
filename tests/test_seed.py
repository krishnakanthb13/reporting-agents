import sqlite3
import datetime

import pytest

import seed_data


def test_seed_creates_expected_tables_and_counts(tmp_path, reference_time):
    db_path = tmp_path / "seeded.db"
    result = seed_data.init_database(db_path, reference_time=reference_time)
    assert result == db_path

    conn = sqlite3.connect(db_path)
    try:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("customers", "products", "orders", "support_tickets", "query_history")
        }
    finally:
        conn.close()

    assert counts == {
        "customers": 100,
        "products": 8,
        "orders": 350,
        "support_tickets": 120,
        "query_history": 2,
    }


def test_seed_is_reproducible_with_fixed_reference_time(tmp_path, reference_time):
    db_a = tmp_path / "a.db"
    db_b = tmp_path / "b.db"
    seed_data.init_database(db_a, reference_time=reference_time)
    seed_data.init_database(db_b, reference_time=reference_time)

    def snapshot(path):
        conn = sqlite3.connect(path)
        try:
            customers = conn.execute("SELECT * FROM customers ORDER BY customer_id").fetchall()
            orders = conn.execute("SELECT * FROM orders ORDER BY order_id").fetchall()
            history = conn.execute("SELECT user_query, summary_insights, created_at FROM query_history ORDER BY history_id").fetchall()
        finally:
            conn.close()
        return customers, orders, history

    assert snapshot(db_a) == snapshot(db_b)


def test_seed_enforces_check_constraints_and_past_dates(tmp_path, reference_time):
    db_path = tmp_path / "seeded.db"
    seed_data.init_database(db_path, reference_time=reference_time)
    ref_str = reference_time.strftime("%Y-%m-%d %H:%M:%S")

    conn = sqlite3.connect(db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO customers (name, email, segment, region, plan_tier, monthly_spend, signup_date, status) "
                "VALUES ('Bad', 'bad@example.com', 'InvalidSeg', 'Europe', 'Pro', 10, '2026-01-01', 'active')"
            )
        future_resolved = conn.execute(
            "SELECT COUNT(*) FROM support_tickets WHERE resolved_at IS NOT NULL AND resolved_at > ?",
            (ref_str,),
        ).fetchone()[0]
        assert future_resolved == 0
    finally:
        conn.close()


def test_seed_history_insights_are_derived_from_seeded_data(tmp_path, reference_time):
    db_path = tmp_path / "seeded.db"
    seed_data.init_database(db_path, reference_time=reference_time)
    cutoff = (reference_time - datetime.timedelta(days=90)).strftime("%Y-%m-%d %H:%M:%S")

    conn = sqlite3.connect(db_path)
    try:
        top_category = conn.execute(
            """
            SELECT p.category
            FROM orders o JOIN products p ON o.product_id = p.product_id
            WHERE o.order_date >= ? AND o.payment_status = 'completed'
            GROUP BY p.category
            ORDER BY SUM(o.total_amount) DESC
            LIMIT 1
            """,
            (cutoff,),
        ).fetchone()[0]
        top_segment = conn.execute(
            """
            SELECT segment FROM customers
            GROUP BY segment
            ORDER BY 100.0 * SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) / COUNT(*) DESC
            LIMIT 1
            """
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT user_query, summary_insights FROM query_history ORDER BY history_id"
        ).fetchall()
    finally:
        conn.close()

    assert top_category in rows[0][1]
    assert top_segment in rows[1][1]
