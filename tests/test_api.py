import csv
import io
import json

import core.config as config


def _history_count():
    with config.db_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM query_history").fetchone()[0]


def test_index_and_security_headers(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert res.headers["Cache-Control"] == "no-store"
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    csp = res.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp
    assert "script-src 'self' 'unsafe-inline'" not in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    body = res.text
    assert "/static/js/vendor/chart.umd.min.js" in body
    assert "cdn.jsdelivr.net" not in body
    assert "onclick=" not in body.lower()
    assert "onkeyup=" not in body.lower()
    assert "onchange=" not in body.lower()


def test_favicon(client):
    res = client.get("/favicon.ico")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/svg+xml")


def test_ask_endpoint_success(client):
    res = client.post("/api/ask", json={"query": "Show total sales by product category"})
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["engine_mode"] == "Offline Heuristic Rules"
    assert data["row_count"] == 4
    assert data["viz"]["chart_type"] == "bar"
    assert data["viz"]["labels"]
    assert data["insights"]["headline"]
    assert data["truncated"] is False
    stages = data["observability_trace"]["stages"]
    assert len(stages) == 4
    assert stages[0]["engine_mode"] == "Offline Heuristic Rules"


def test_ask_endpoint_validation_and_guard(client):
    assert client.post("/api/ask", json={"query": "   "}).status_code == 400
    assert client.post("/api/ask", json={"query": ""}).status_code == 422
    assert client.post("/api/ask", json={"query": "x" * 2001}).status_code == 422

    wrong_type = client.post(
        "/api/ask",
        content=json.dumps({"query": "Show total sales by product category"}),
        headers={"Content-Type": "text/plain"},
    )
    assert wrong_type.status_code == 415

    cross_origin = client.post(
        "/api/ask",
        json={"query": "Show total sales by product category"},
        headers={"Origin": "http://evil.example"},
    )
    assert cross_origin.status_code == 403

    cross_site = client.post(
        "/api/ask",
        json={"query": "Show total sales by product category"},
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert cross_site.status_code == 403

    same_origin = client.post(
        "/api/ask",
        json={"query": "Show total sales by product category"},
        headers={"Origin": "http://127.0.0.1:8096"},
    )
    assert same_origin.status_code == 200


def test_datasets_endpoint_contract_and_bounds(client):
    res = client.get("/api/datasets?table=customers&limit=10&offset=5")
    assert res.status_code == 200
    data = res.json()
    assert data["table"] == "customers"
    assert data["total_records"] == 100
    assert len(data["rows"]) == 10
    assert data["offset"] == 5
    assert set(data["available_tables"]) == {"customers", "products", "orders", "support_tickets"}
    assert data["table_counts"]["orders"] == 350
    assert data["column_metadata"]
    assert data["columns"]

    assert client.get("/api/datasets?table=query_history").status_code == 400
    assert client.get("/api/datasets?table=customers&limit=0").status_code == 400
    assert client.get("/api/datasets?table=customers&limit=501").status_code == 400
    assert client.get("/api/datasets?table=customers&offset=-1").status_code == 400


def test_schema_endpoint_excludes_internal_table_and_resolves_lineage(client):
    res = client.get("/api/schema")
    assert res.status_code == 200
    schema = res.json()
    assert set(schema) == {"customers", "products", "orders", "support_tickets"}
    assert "query_history" not in schema

    customers = schema["customers"]
    child_tables = {(r["child_table"], r["child_column"], r["parent_column"]) for r in customers["referenced_by"]}
    assert ("orders", "customer_id", "customer_id") in child_tables
    assert ("support_tickets", "customer_id", "customer_id") in child_tables

    orders_fks = {(f["from_column"], f["to_table"], f["to_column"]) for f in schema["orders"]["foreign_keys"]}
    assert ("customer_id", "customers", "customer_id") in orders_fks
    assert ("product_id", "products", "product_id") in orders_fks
    assert len(customers["sample_rows"]) <= 3

    # query_history is never sampled through the schema endpoint
    assert "user_query" not in json.dumps(schema)


def test_dashboard_endpoint(client):
    res = client.get("/api/dashboard")
    assert res.status_code == 200
    data = res.json()
    kpis = data["kpis"]
    assert kpis["total_customers"] == 100
    assert kpis["total_orders"] == 350
    assert kpis["total_revenue"] > 0
    assert 0 < kpis["active_rate_pct"] <= 100
    assert 0 < kpis["avg_csat"] <= 5
    assert len(data["charts"]["category_revenue"]) == 4
    assert len(data["charts"]["segment_counts"]) == 3


def test_diagnostics_endpoints(client):
    res = client.get("/api/diagnostics")
    assert res.status_code == 200
    data = res.json()
    assert data["llm"]["api_key_configured"] is False
    assert data["llm"]["masked_key"] == "Not Configured"
    assert isinstance(data["llm"]["sdk_installed"], bool)
    assert data["database"]["exists"] is True
    assert data["database"]["integrity"].lower() == "ok"
    assert data["database"]["table_counts"]["customers"] == 100
    assert data["server"]["port"] == 8096
    assert data["server"]["timestamp"].endswith("UTC")

    probe = client.post("/api/diagnostics/test-llm")
    assert probe.status_code == 200
    assert probe.json()["success"] is True
    assert probe.json()["mode"] == "heuristic"

    before = _history_count()
    pipeline = client.post("/api/diagnostics/test-pipeline")
    assert pipeline.status_code == 200
    pdata = pipeline.json()
    assert pdata["success"] is True
    assert pdata["row_count"] == 4
    assert pdata["chart_type"] == "bar"
    assert pdata["engine_mode"] == "Offline Heuristic Rules"
    assert _history_count() == before


def test_rate_limit_returns_429(client, monkeypatch):
    import server

    server._rate_buckets.clear()
    monkeypatch.setitem(server._route_limits, "/api/diagnostics/test-llm", 1)
    first = client.post("/api/diagnostics/test-llm")
    assert first.status_code == 200
    second = client.post("/api/diagnostics/test-llm")
    assert second.status_code == 429
    assert second.headers.get("Retry-After") == str(server.RATE_LIMIT_WINDOW_SECONDS)


def test_history_listing_bounds_and_single_lookup(client):
    res = client.get("/api/history")
    assert res.status_code == 200
    records = res.json()
    assert len(records) == 2
    assert records[0]["history_id"] > records[1]["history_id"]
    assert "has_trace" in records[0]

    assert client.get("/api/history?limit=1").json().__len__() == 1
    assert client.get("/api/history?limit=0").status_code == 422
    assert client.get("/api/history?limit=-1").status_code == 422
    assert client.get("/api/history?limit=501").status_code == 422

    first_id = records[-1]["history_id"]
    single = client.get(f"/api/history/{first_id}")
    assert single.status_code == 200
    assert single.json()["history_id"] == first_id
    assert client.get("/api/history/999999").status_code == 404


def test_legacy_trace_is_honestly_reconstructed(client):
    records = client.get("/api/history").json()
    legacy_id = records[-1]["history_id"]
    res = client.get(f"/api/history/{legacy_id}/trace")
    assert res.status_code == 200
    trace = res.json()
    assert trace["is_reconstructed"] is True
    assert "reconstruction_note" in trace
    assert trace["model"] == "Not recorded (reconstructed)"
    text = json.dumps(trace)
    assert "Gemini API Active" not in text
    assert "discount_pct" not in text
    assert trace["stages"][0]["prompt_sent"].startswith("Not captured")
    assert trace["stages"][0]["output"]["generated_sql"]


def test_live_query_trace_is_stored_and_returned(client):
    ask = client.post("/api/ask", json={"query": "Show total sales by product category"})
    assert ask.status_code == 200
    latest = client.get("/api/history?limit=1").json()[0]
    trace = client.get(f"/api/history/{latest['history_id']}/trace").json()
    assert "is_reconstructed" not in trace
    assert trace["engine_mode"] == "Offline Heuristic Rules"
    assert len(trace["stages"]) == 4


def test_history_export_json_and_csv(client):
    res = client.get("/api/history/export?format=json")
    assert res.status_code == 200
    payload = res.json()
    assert payload["export_version"] == "1.2"
    assert payload["total_records"] == 2
    assert len(payload["records"]) == 2
    assert "attachment" in res.headers["content-disposition"]

    csv_res = client.get("/api/history/export?format=csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    reader = csv.DictReader(io.StringIO(csv_res.text))
    fields = reader.fieldnames or []
    assert fields[0] == "history_id"
    assert "observability_trace" in fields
    csv_records = list(reader)
    assert len(csv_records) == 2
    assert csv_records[0]["user_query"]


def test_history_import_validation_transaction_and_dedupe(client):
    payload = {
        "export_version": "1.2",
        "records": [
            {
                "user_query": "Imported valid query",
                "generated_sql": "SELECT 1",
                "execution_status": "SUCCESS",
                "execution_time_ms": 1.5,
                "row_count": 1,
                "summary_insights": "Imported insight",
                "created_at": "2026-01-02T03:04:05Z",
                "observability_trace": {"trace_id": "trc_imported"},
            },
            {
                "user_query": "Trace list normalization",
                "generated_sql": "SELECT 2",
                "execution_status": "ERROR",
                "execution_time_ms": 2,
                "row_count": 0,
                "summary_insights": "=SUM(A1:A2)",
                "created_at": "2026-01-02 03:04:05",
                "observability_trace": [1, 2, 3],
            },
            {"user_query": "", "generated_sql": "SELECT 3"},
            {"user_query": "Bad status", "generated_sql": "SELECT 4", "execution_status": "MAYBE"},
            "not-a-dict",
            {"user_query": "Invalid timestamp", "generated_sql": "SELECT 5", "created_at": "not-a-date"},
            {
                "user_query": "Numeric trace ignored",
                "generated_sql": "SELECT 6",
                "execution_status": "SUCCESS",
                "observability_trace": 42,
            },
        ],
    }

    res = client.post("/api/history/import", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["imported_count"] == 3
    assert data["skipped_invalid"] == 4
    assert data["skipped_duplicates"] == 0

    # Re-importing the same valid records dedupes them
    again = client.post("/api/history/import", json=payload).json()
    assert again["imported_count"] == 0
    assert again["skipped_duplicates"] == 3
    assert again["skipped_invalid"] == 4

    records = client.get("/api/history?limit=100").json()
    imported = [r for r in records if r["user_query"] == "Imported valid query"][0]
    assert imported["created_at"] == "2026-01-02 03:04:05"

    trace = client.get(f"/api/history/{imported['history_id']}/trace").json()
    assert trace["trace_id"] == "trc_imported"

    list_trace = client.get(
        f"/api/history/{[r for r in records if r['user_query'] == 'Trace list normalization'][0]['history_id']}/trace"
    ).json()
    assert list_trace["is_reconstructed"] is True

    # CSV export neutralizes formula-leading cells
    csv_text = client.get("/api/history/export?format=csv").text
    assert "'=SUM(A1:A2)" in csv_text


def test_history_import_error_paths(client):
    assert client.post(
        "/api/history/import",
        content="not-json",
        headers={"Content-Type": "application/json"},
    ).status_code == 400

    assert client.post(
        "/api/history/import",
        content=json.dumps({"foo": "bar"}),
        headers={"Content-Type": "application/json"},
    ).status_code == 400

    assert client.post(
        "/api/history/import",
        content=json.dumps([]),
        headers={"Content-Type": "application/json"},
    ).status_code == 400

    too_many = [{"user_query": f"q{i}", "generated_sql": "SELECT 1", "execution_status": "SUCCESS"} for i in range(501)]
    assert client.post(
        "/api/history/import",
        content=json.dumps({"records": too_many}),
        headers={"Content-Type": "application/json"},
    ).status_code == 400

    wrong_type = client.post(
        "/api/history/import",
        content=json.dumps({"records": []}),
        headers={"Content-Type": "text/plain"},
    )
    assert wrong_type.status_code == 415

    cross_origin = client.post(
        "/api/history/import",
        json={"records": [{"user_query": "x", "generated_sql": "SELECT 1"}]},
        headers={"Origin": "http://evil.example"},
    )
    assert cross_origin.status_code == 403

    # Single-record object form is accepted
    single = client.post(
        "/api/history/import",
        json={"user_query": "single record import", "generated_sql": "SELECT 1", "execution_status": "SUCCESS"},
    )
    assert single.status_code == 200
    assert single.json()["imported_count"] == 1


def test_history_clear_and_cross_origin_delete_guard(client):
    blocked = client.delete("/api/history", headers={"Origin": "http://evil.example"})
    assert blocked.status_code == 403
    assert _history_count() == 2

    cleared = client.delete("/api/history")
    assert cleared.status_code == 200
    assert cleared.json()["success"] is True
    assert _history_count() == 0
    assert client.get("/api/history").json() == []
