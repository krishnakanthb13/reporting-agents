"""
seed_data.py
Creates and populates a lightweight, self-contained SQLite database
with realistic business data for the Reporting Agent POC.
Uses only the Python standard library (sqlite3, random, datetime).
"""

import sqlite3
import random
from datetime import datetime, timedelta
from pathlib import Path

DB_DIR = Path(__file__).parent / "data"
DB_PATH = DB_DIR / "reporting_agent.db"

def init_database():
    DB_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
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
            segment TEXT NOT NULL,           -- Enterprise, Mid-Market, SMB
            region TEXT NOT NULL,            -- North America, Europe, APAC, LATAM
            plan_tier TEXT NOT NULL,         -- Free, Pro, Enterprise
            monthly_spend REAL DEFAULT 0.0,
            signup_date TEXT NOT NULL,
            status TEXT DEFAULT 'active'     -- active, churned, suspended
        );

        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL,          -- Analytics, Reporting, Automation, Storage
            unit_price REAL NOT NULL,
            cost REAL NOT NULL,
            is_active INTEGER DEFAULT 1
        );

        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            order_date TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            discount_percent REAL DEFAULT 0.0,
            total_amount REAL NOT NULL,
            payment_status TEXT NOT NULL,    -- completed, pending, failed, refunded
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
            FOREIGN KEY (product_id) REFERENCES products(product_id)
        );

        CREATE TABLE support_tickets (
            ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            category TEXT NOT NULL,          -- Billing, Technical, Feature Request, Onboarding
            priority TEXT NOT NULL,          -- Low, Medium, High, Urgent
            status TEXT NOT NULL,            -- open, resolved, closed
            created_at TEXT NOT NULL,
            resolved_at TEXT,
            csat_score INTEGER,              -- 1 to 5
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE query_history (
            history_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_query TEXT NOT NULL,
            generated_sql TEXT NOT NULL,
            execution_status TEXT NOT NULL,  -- SUCCESS, ERROR, RETRIED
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

    random.seed(42)
    base_date = datetime.now() - timedelta(days=365)
    
    customers_data = []
    for i in range(1, 101):
        fn = random.choice(first_names)
        ln = random.choice(last_names)
        comp = random.choice(companies)
        name = f"{fn} {ln} ({comp}_{i})"
        email = f"{fn.lower()}.{ln.lower()}{i}@{comp.lower()}corp.com"
        segment = random.choices(segments, weights=[20, 35, 45])[0]
        region = random.choice(regions)
        plan = "Enterprise" if segment == "Enterprise" else random.choice(plan_tiers)
        monthly_spend = round(random.uniform(200, 4500), 2) if plan != "Free" else 0.0
        signup_offset = random.randint(1, 360)
        signup_date = (base_date + timedelta(days=signup_offset)).strftime("%Y-%m-%d")
        status = random.choice(statuses)

        customers_data.append((name, email, segment, region, plan, monthly_spend, signup_date, status))

    cursor.executemany("""
        INSERT INTO customers (name, email, segment, region, plan_tier, monthly_spend, signup_date, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, customers_data)

    # --- Seed Orders ---
    orders_data = []
    for _ in range(350):
        cust_id = random.randint(1, 100)
        prod_id = random.randint(1, len(products_data))
        prod_price = products_data[prod_id - 1][2]
        
        days_ago = random.randint(1, 180)
        order_date = (datetime.now() - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        qty = random.choices([1, 2, 3, 5, 10], weights=[50, 25, 15, 7, 3])[0]
        discount = random.choice([0.0, 0.0, 0.05, 0.10, 0.15])
        total = round(qty * prod_price * (1.0 - discount), 2)
        payment_status = random.choices(["completed", "completed", "completed", "pending", "failed", "refunded"], weights=[80, 5, 5, 5, 3, 2])[0]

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
        cust_id = random.randint(1, 100)
        category = random.choice(ticket_categories)
        priority = random.choices(priorities, weights=[30, 45, 20, 5])[0]
        status = random.choices(ticket_statuses, weights=[60, 25, 15])[0]
        
        days_ago = random.randint(2, 120)
        created_at = (datetime.now() - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        
        if status in ("resolved", "closed"):
            res_offset = random.randint(1, 72)  # 1 to 72 hours later
            resolved_at = (datetime.now() - timedelta(days=days_ago) + timedelta(hours=res_offset)).strftime("%Y-%m-%d %H:%M:%S")
            csat = random.choices([1, 2, 3, 4, 5], weights=[5, 5, 15, 45, 30])[0]
        else:
            resolved_at = None
            csat = None

        tickets_data.append((cust_id, category, priority, status, created_at, resolved_at, csat))

    cursor.executemany("""
        INSERT INTO support_tickets (customer_id, category, priority, status, created_at, resolved_at, csat_score)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, tickets_data)

    # --- Seed Sample Query History ---
    sample_history = [
        (
            "Show total sales by product category for the last 90 days",
            """SELECT p.category, ROUND(SUM(o.total_amount), 2) AS total_revenue, COUNT(o.order_id) AS order_count
FROM orders o
JOIN products p ON o.product_id = p.product_id
WHERE o.order_date >= datetime('now', '-90 days') AND o.payment_status = 'completed'
GROUP BY p.category
ORDER BY total_revenue DESC;""",
            "SUCCESS",
            42.8,
            4,
            "Analytics and Automation generated 68% of total revenue in the last 90 days, led by Agentic BI Pro.",
            (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S")
        ),
        (
            "Which customer segment has the highest churn rate?",
            """SELECT segment, 
       COUNT(*) AS total_customers,
       SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) AS churned_count,
       ROUND(100.0 * SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) / COUNT(*), 1) AS churn_rate_pct
FROM customers
GROUP BY segment
ORDER BY churn_rate_pct DESC;""",
            "SUCCESS",
            35.2,
            3,
            "SMB segment experiences highest churn rate (24.4%), while Enterprise tier churn remains exceptionally low at 5.0%.",
            (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        )
    ]
    cursor.executemany("""
        INSERT INTO query_history (user_query, generated_sql, execution_status, execution_time_ms, row_count, summary_insights, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, sample_history)

    conn.commit()
    conn.close()
    print(f"Database successfully initialized and seeded at: {DB_PATH}")

if __name__ == "__main__":
    init_database()

