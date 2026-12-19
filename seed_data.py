"""
seed_data.py
Creates and populates a lightweight, self-contained SQLite database
with realistic business data for the Reporting Agent POC.
Uses only the Python standard library (sqlite3, random, datetime).

Seeding is reproducible for a fixed ``reference_time``; by default it anchors
dates to the current UTC time so relative queries such as "last 90 days"
remain meaningful.
"""

import sqlite3
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import core.config as app_config


def _utc_naive_now(reference_time: Optional[datetime] = None) -> datetime:
    if reference_time is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    if reference_time.tzinfo is not None:
        return reference_time.astimezone(timezone.utc).replace(tzinfo=None)
    return reference_time


def init_database(db_path: Optional[Path | str] = None, reference_time: Optional[datetime] = None) -> Path:
    target = Path(db_path) if db_path is not None else app_config.DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    now = _utc_naive_now(reference_time)
    rng = random.Random(42)

    conn = sqlite3.connect(target)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        cursor = conn.cursor()

        # Drop existing tables for fresh deterministic seed
        cursor.executescript("""
            DROP TABLE IF EXISTS support_tickets;
            DROP TABLE IF EXISTS orders;
            DROP TABLE IF EXISTS products;
            DROP TABLE IF EXISTS customers;
            DROP TABLE IF EXISTS query_history;

            CREATE TABLE customers (
                customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                segment TEXT NOT NULL CHECK(segment IN ('Enterprise', 'Mid-Market', 'SMB')),
                region TEXT NOT NULL CHECK(region IN ('North America', 'Europe', 'APAC', 'LATAM')),
                plan_tier TEXT NOT NULL CHECK(plan_tier IN ('Free', 'Pro', 'Enterprise')),
                monthly_spend REAL DEFAULT 0.0 CHECK(monthly_spend >= 0),
                signup_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'churned', 'suspended'))
            );

            CREATE TABLE products (
                product_id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                category TEXT NOT NULL CHECK(category IN ('Analytics', 'Reporting', 'Automation', 'Storage')),
                unit_price REAL NOT NULL CHECK(unit_price >= 0),
                cost REAL NOT NULL CHECK(cost >= 0),
                is_active INTEGER DEFAULT 1 CHECK(is_active IN (0, 1))
            );

            CREATE TABLE orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                order_date TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                unit_price REAL NOT NULL CHECK(unit_price >= 0),
                discount_percent REAL DEFAULT 0.0 CHECK(discount_percent BETWEEN 0 AND 1),
                total_amount REAL NOT NULL CHECK(total_amount >= 0),
                payment_status TEXT NOT NULL CHECK(payment_status IN ('completed', 'pending', 'failed', 'refunded')),
                FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
                FOREIGN KEY (product_id) REFERENCES products(product_id)
            );

            CREATE TABLE support_tickets (
                ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                category TEXT NOT NULL CHECK(category IN ('Billing', 'Technical', 'Feature Request', 'Onboarding')),
                priority TEXT NOT NULL CHECK(priority IN ('Low', 'Medium', 'High', 'Urgent')),
                status TEXT NOT NULL CHECK(status IN ('open', 'resolved', 'closed')),
                created_at TEXT NOT NULL,
                resolved_at TEXT,
                csat_score INTEGER CHECK(csat_score IS NULL OR csat_score BETWEEN 1 AND 5),
                FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
            );

            CREATE TABLE query_history (
                history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_query TEXT NOT NULL,
                generated_sql TEXT NOT NULL,
                execution_status TEXT NOT NULL,
                execution_time_ms REAL NOT NULL,
                row_count INTEGER DEFAULT 0,
                summary_insights TEXT,
                created_at TEXT NOT NULL,
                observability_trace TEXT
            );
        """)

        # --- Seed Products ---
        products_data = [
            ("Agentic BI Pro", "Analytics", 499.00, 120.00),
            ("SQL AutoPilot", "Automation", 299.00, 75.00),
            ("Executive Dashboard", "Reporting", 199.00, 40.00),
            ("Data Lake Sync", "Storage", 399.00, 110.00),
            ("Realtime Anomaly Alert", "Analytics", 349.00, 90.00),
            ("Enterprise Compliance Vault", "Storage", 899.00, 220.00),
            ("Custom Visualizer SDK", "Reporting", 149.00, 30.00),
            ("Autonomous Workflow Bot", "Automation", 599.00, 160.00),
        ]
        cursor.executemany(
            "INSERT INTO products (product_name, category, unit_price, cost) VALUES (?, ?, ?, ?)",
            products_data
        )

        # --- Seed Customers ---
        first_names = ["Alex", "Jordan", "Taylor", "Morgan", "Sam", "Chris", "Pat", "Riley", "Cameron", "Jesse", "Dana", "Casey", "Avery", "Reese", "Quinn"]
        last_names = ["Chen", "Smith", "Johnson", "Patel", "Garcia", "Kim", "Müller", "Silva", "Taylor", "Tanaka", "Wong", "O'Connor", "Kumar", "Novak"]
        companies = ["Apex", "Nova", "Starlight", "Quantum", "Hyperion", "Vanguard", "Catalyst", "Summit", "Horizon", "Pulse"]
        segments = ["Enterprise", "Mid-Market", "SMB"]
        regions = ["North America", "Europe", "APAC", "LATAM"]
        plan_tiers = ["Free", "Pro", "Enterprise"]
        statuses = ["active", "active", "active", "active", "churned", "suspended"]

        base_date = now - timedelta(days=365)

        customers_data = []
        for i in range(1, 101):
            fn = rng.choice(first_names)
            ln = rng.choice(last_names)
            comp = rng.choice(companies)
            name = f"{fn} {ln} ({comp}_{i})"
            email = f"{fn.lower()}.{ln.lower()}{i}@{comp.lower()}corp.com"
            segment = rng.choices(segments, weights=[20, 35, 45])[0]
            region = rng.choice(regions)
            plan = "Enterprise" if segment == "Enterprise" else rng.choice(plan_tiers)
            monthly_spend = round(rng.uniform(200, 4500), 2) if plan != "Free" else 0.0
            signup_offset = rng.randint(1, 360)
            signup_date = (base_date + timedelta(days=signup_offset)).strftime("%Y-%m-%d")
            status = rng.choice(statuses)

            customers_data.append((name, email, segment, region, plan, monthly_spend, signup_date, status))

        cursor.executemany("""
            INSERT INTO customers (name, email, segment, region, plan_tier, monthly_spend, signup_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, customers_data)

        # --- Seed Orders ---
        orders_data = []
        for _ in range(350):
            cust_id = rng.randint(1, 100)
            prod_id = rng.randint(1, len(products_data))
            prod_price = products_data[prod_id - 1][2]

            days_ago = rng.randint(1, 180)
            order_date = (now - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
            qty = rng.choices([1, 2, 3, 5, 10], weights=[50, 25, 15, 7, 3])[0]
            discount = rng.choice([0.0, 0.0, 0.05, 0.10, 0.15])
            total = round(qty * prod_price * (1.0 - discount), 2)
            payment_status = rng.choices(["completed", "completed", "completed", "pending", "failed", "refunded"], weights=[80, 5, 5, 5, 3, 2])[0]

            orders_data.append((cust_id, prod_id, order_date, qty, prod_price, discount, total, payment_status))

        cursor.executemany("""
            INSERT INTO orders (customer_id, product_id, order_date, quantity, unit_price, discount_percent, total_amount, payment_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, orders_data)

        # --- Seed Support Tickets ---
        ticket_categories = ["Billing", "Technical", "Feature Request", "Onboarding"]
        priorities = ["Low", "Medium", "High", "Urgent"]
        ticket_statuses = ["resolved", "closed", "open"]

        tickets_data = []
        for _ in range(120):
            cust_id = rng.randint(1, 100)
            category = rng.choice(ticket_categories)
            priority = rng.choices(priorities, weights=[30, 45, 20, 5])[0]
            status = rng.choices(ticket_statuses, weights=[60, 25, 15])[0]

            days_ago = rng.randint(2, 120)
            created_dt = now - timedelta(days=days_ago)
            created_at = created_dt.strftime("%Y-%m-%d %H:%M:%S")

            if status in ("resolved", "closed"):
                res_offset = rng.randint(1, 72)  # 1 to 72 hours later
                resolved_dt = min(now, created_dt + timedelta(hours=res_offset))
                resolved_at = resolved_dt.strftime("%Y-%m-%d %H:%M:%S")
                csat = rng.choices([1, 2, 3, 4, 5], weights=[5, 5, 15, 45, 30])[0]
            else:
                resolved_at = None
                csat = None

            tickets_data.append((cust_id, category, priority, status, created_at, resolved_at, csat))

        cursor.executemany("""
            INSERT INTO support_tickets (customer_id, category, priority, status, created_at, resolved_at, csat_score)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, tickets_data)

        # --- Seed Sample Query History derived from the actual seeded data ---
        cutoff = (now - timedelta(days=90)).strftime("%Y-%m-%d %H:%M:%S")
        category_sql = """SELECT p.category, ROUND(SUM(o.total_amount), 2) AS total_revenue, COUNT(o.order_id) AS order_count
FROM orders o
JOIN products p ON o.product_id = p.product_id
WHERE o.order_date >= datetime('now', '-90 days') AND o.payment_status = 'completed'
GROUP BY p.category
ORDER BY total_revenue DESC;"""
        # The seeded rows are relative to the module reference time; execute against that
        # reference cutoff so the stored summary stays truthful even when seeded with a fixed time.
        category_sql_exec = category_sql.replace("datetime('now', '-90 days')", "?")
        t0 = time.perf_counter()
        cursor.execute(category_sql_exec, (cutoff,))
        cat_rows = cursor.fetchall()
        category_ms = round((time.perf_counter() - t0) * 1000, 2)

        churn_sql = """SELECT segment,
       COUNT(*) AS total_customers,
       SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) AS churned_count,
       ROUND(100.0 * SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) / COUNT(*), 1) AS churn_rate_pct
FROM customers
GROUP BY segment
ORDER BY churn_rate_pct DESC;"""
        t0 = time.perf_counter()
        cursor.execute(churn_sql)
        churn_rows = cursor.fetchall()
        churn_ms = round((time.perf_counter() - t0) * 1000, 2)

        if cat_rows:
            total_rev = sum(r[1] for r in cat_rows)
            top_cat, top_rev = cat_rows[0][0], cat_rows[0][1]
            top2 = cat_rows[1] if len(cat_rows) > 1 else None
            if top2 and total_rev:
                combined_share = round((top_rev + top2[1]) / total_rev * 100, 1)
                cat_insight = f"{top_cat} and {top2[0]} generated {combined_share}% of completed revenue in the last 90 days, led by {top_cat} (${top_rev:,.2f})."
            else:
                cat_insight = f"{top_cat} led completed revenue in the last 90 days at ${top_rev:,.2f}."
        else:
            cat_insight = "No completed orders were recorded in the last 90 days."

        if churn_rows:
            top_churn = churn_rows[0]
            low_churn = churn_rows[-1]
            churn_insight = (
                f"{top_churn[0]} has the highest churn rate at {top_churn[3]}%, "
                f"while {low_churn[0]} has the lowest at {low_churn[3]}%."
            )
        else:
            churn_insight = "No customer records available for churn analysis."

        sample_history = [
            (
                "Show total sales by product category for the last 90 days",
                category_sql,
                "SUCCESS",
                category_ms,
                len(cat_rows),
                cat_insight,
                (now - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"),
            ),
            (
                "Which customer segment has the highest churn rate?",
                churn_sql,
                "SUCCESS",
                churn_ms,
                len(churn_rows),
                churn_insight,
                (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),
            ),
        ]
        cursor.executemany("""
            INSERT INTO query_history (user_query, generated_sql, execution_status, execution_time_ms, row_count, summary_insights, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, sample_history)

        conn.commit()
    finally:
        conn.close()

    print(f"Database successfully initialized and seeded at: {target}")
    return target


if __name__ == "__main__":
    init_database()
