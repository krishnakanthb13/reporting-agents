import datetime
import json
import sqlite3
import sys
import types

import pytest

import agent_pipeline
import core.config as config


@pytest.mark.parametrize(
    ("query", "expected_chart", "expected_rows", "horizontal"),
    [
        ("Show total sales by product category", "bar", 4, False),
        ("Which customer segment has the highest churn rate?", "bar", 3, False),
        ("Show support tickets count and average CSAT by priority", "doughnut", 4, False),
        ("Top 10 customers by lifetime spend", "bar", 10, True),
        ("Show active customer count and monthly revenue by region", "bar", 4, False),
        ("Show monthly revenue trend for the past year", "line", None, False),
    ],
)
def test_pipeline_offline_heuristic_queries(seeded_db, query, expected_chart, expected_rows, horizontal):
    result = agent_pipeline.run_reporting_agent(query, record_history=False)

    assert result["success"] is True
    assert result["error"] is None
    assert result["engine_mode"] == "Offline Heuristic Rules"
    assert result["row_count"] > 0
    if expected_rows is not None:
        assert result["row_count"] == expected_rows
    assert result["sql"].strip().upper().startswith(("SELECT", "WITH"))
    assert isinstance(result["insights"]["headline"], str) and result["insights"]["headline"]
    assert isinstance(result["insights"]["takeaways"], list)

    viz = result["viz"]
    assert viz is not None
    assert viz["chart_type"] == expected_chart
    assert viz["horizontal"] is horizontal
    assert len(viz["labels"]) > 0
    assert len(viz["datasets"]) >= 1
    assert len(viz["datasets"][0]["data"]) == len(viz["labels"])

    stages = result["observability_trace"]["stages"]
    assert len(stages) == 4
    assert [s["stage_number"] for s in stages] == [1, 2, 3, 4]


def test_pipeline_handles_generic_query_fallback(seeded_db):
    result = agent_pipeline.run_reporting_agent("something completely unexpected", record_history=False)
    assert result["success"] is True
    assert result["viz"] is not None
    assert result["row_count"] > 0


def test_authorizer_blocks_internal_tables_and_system_catalog(seeded_db):
    for sql in ("SELECT * FROM query_history", "SELECT name FROM sqlite_master"):
        res = agent_pipeline.execute_sql_with_healing(sql, "test", max_retries=0)
        assert res["success"] is False
        assert res["rows"] == []
        assert "not authorized" in res["error"].lower() or "prohibited" in res["error"].lower()


def test_pragma_table_function_is_rejected_by_guardrail(seeded_db):
    res = agent_pipeline.execute_sql_with_healing("SELECT * FROM pragma_table_info('customers')", "test", max_retries=0)
    assert res["success"] is False
    assert "guardrail" in res["error"].lower()


def test_write_statement_rejected_by_guardrail(seeded_db):
    res = agent_pipeline.execute_sql_with_healing("DROP TABLE customers", "test", max_retries=0)
    assert res["success"] is False
    assert res["retries"] == 0


def test_row_cap_and_truncation_flag(seeded_db):
    conn = sqlite3.connect(seeded_db)
    try:
        conn.execute("CREATE TABLE big (value INTEGER)")
        conn.executemany("INSERT INTO big (value) VALUES (?)", [(i,) for i in range(600)])
        conn.commit()
    finally:
        conn.close()

    res = agent_pipeline.execute_sql_with_healing("SELECT value FROM big", "test", max_retries=0, return_telemetry=True)
    assert res["success"] is True
    assert res["truncated"] is True
    assert len(res["rows"]) == agent_pipeline.MAX_QUERY_ROWS == 500
    assert res["stage_telemetry"]["output"]["truncated"] is True
    assert res["stage_telemetry"]["output"]["row_count"] == 500


def test_connection_is_closed_after_sql_error(seeded_db, monkeypatch):
    # A broken query triggers sqlite3.Error and must not leak its connection.
    opened = []
    real_connect = sqlite3.connect

    def tracking_connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracking_connect)
    res = agent_pipeline.execute_sql_with_healing(
        "SELECT * FROM does_not_exist", "test", max_retries=0
    )
    assert res["success"] is False
    assert len(opened) == 1
    # A closed connection raises ProgrammingError when used
    with pytest.raises(sqlite3.ProgrammingError):
        opened[0].execute("SELECT 1")


def test_history_debounce_and_utc_timestamps(seeded_db):
    query = "Show total sales by product category"
    first = agent_pipeline.run_reporting_agent(query, record_history=True)
    second = agent_pipeline.run_reporting_agent("  show TOTAL sales by product category  ", record_history=True)
    third = agent_pipeline.run_reporting_agent("Which customer segment has the highest churn rate?", record_history=True)

    with config.db_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM query_history").fetchone()[0]
        latest = conn.execute(
            "SELECT user_query, created_at FROM query_history ORDER BY history_id DESC LIMIT 1"
        ).fetchone()

    # 2 seeded rows + 1 new row for the duplicate query pair + 1 for the new query
    assert count == 4
    assert first["success"] and second["success"] and third["success"]
    assert latest["user_query"] == "Which customer segment has the highest churn rate?"

    created = datetime.datetime.strptime(latest["created_at"], "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=datetime.timezone.utc
    )
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    assert abs((now_utc - created).total_seconds()) < 120

    trace_ts = datetime.datetime.strptime(first["observability_trace"]["timestamp"], "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=datetime.timezone.utc
    )
    assert abs((now_utc - trace_ts).total_seconds()) < 120


def test_visualization_spec_no_numeric_returns_none_chart(seeded_db):
    spec = agent_pipeline.generate_visualization_spec(
        ["name"], [{"name": "Alpha"}, {"name": "Beta"}]
    )
    assert spec["chart_type"] == "none"


def test_visualization_spec_ignores_boolean_as_metric(seeded_db):
    spec = agent_pipeline.generate_visualization_spec(
        ["label", "flag", "value"],
        [
            {"label": "A", "flag": True, "value": 10},
            {"label": "B", "flag": False, "value": 20},
        ],
        viz_blueprint={"y_axis_column": "flag", "x_axis_column": "label", "recommended_chart": "bar"},
    )
    assert spec["chart_type"] == "bar"
    assert spec["y_axis_column"] == "value"


def test_visualization_spec_handles_null_labels_and_truncation(seeded_db):
    rows = [{"label": None, "value": 5}] + [{"label": f"row-{i}", "value": i} for i in range(24)]
    spec = agent_pipeline.generate_visualization_spec(
        ["label", "value"], rows, viz_blueprint={"x_axis_column": "label", "y_axis_column": "value"}
    )
    assert spec["labels"][0] == "N/A"
    assert len(spec["labels"]) == 20
    assert spec["truncated"] is True
    assert spec["total_rows"] == 25


def test_visualization_spec_sorts_dates_and_uses_horizontal_for_long_labels(seeded_db):
    date_spec = agent_pipeline.generate_visualization_spec(
        ["order_date", "revenue"],
        [{"order_date": "2026-05-01", "revenue": 2}, {"order_date": "2026-01-01", "revenue": 1}],
        viz_blueprint={"x_axis_column": "order_date", "y_axis_column": "revenue", "recommended_chart": "line"},
    )
    assert date_spec["chart_type"] == "line"
    assert date_spec["labels"] == ["2026-01-01", "2026-05-01"]

    long_rows = [
        {"product_name": "Enterprise Compliance Vault", "sales": 10},
        {"product_name": "Realtime Anomaly Alert Platform", "sales": 20},
        {"product_name": "Autonomous Workflow Bot Suite", "sales": 30},
        {"product_name": "Custom Visualizer SDK Edition", "sales": 40},
    ]
    long_spec = agent_pipeline.generate_visualization_spec(
        ["product_name", "sales"],
        long_rows,
        viz_blueprint={"x_axis_column": "product_name", "y_axis_column": "sales", "recommended_chart": "bar"},
    )
    assert long_spec["horizontal"] is True
    assert long_spec["chart_type"] == "bar"


def test_executive_insights_handles_mixed_types_and_ids(seeded_db):
    columns = ["customer_id", "label", "metric"]
    rows = [
        {"customer_id": 1, "label": "Alpha", "metric": 10},
        {"customer_id": 2, "label": "Beta", "metric": "not-a-number"},
    ]
    insights = agent_pipeline.generate_executive_insights("question", columns, rows, "SELECT 1")
    assert "Alpha" in insights["headline"]
    assert "customer_id" not in " ".join(insights["takeaways"]).lower()


def test_insight_json_helpers(seeded_db):
    assert agent_pipeline._parse_json_object('```json\n{"headline": "ok"}\n```') == {"headline": "ok"}
    assert agent_pipeline._parse_json_object('prefix {"headline": "ok"} suffix') == {"headline": "ok"}
    assert agent_pipeline._parse_json_object("not json") is None

    normalized = agent_pipeline._normalize_insights({
        "headline": "Great",
        "takeaways": "single string",
        "recommendation": " do it ",
    })
    assert normalized == {"headline": "Great", "takeaways": ["single string"], "recommendation": "do it"}
    assert agent_pipeline._normalize_insights({"takeaways": []}) is None


def _install_fake_genai(monkeypatch, response_text):
    class FakeResponse:
        def __init__(self, text):
            self.text = text

    class FakeModels:
        def generate_content(self, **kwargs):
            return FakeResponse(response_text)

    class FakeClient:
        def __init__(self, api_key=None):
            self.models = FakeModels()

    fake_genai = types.SimpleNamespace(Client=FakeClient)
    fake_google = types.ModuleType("google")
    fake_google.genai = fake_genai
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)


def test_llm_invalid_output_falls_back_to_heuristic(monkeypatch, seeded_db):
    _install_fake_genai(monkeypatch, '{"unexpected": true')
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")

    sql, trace, blueprint = agent_pipeline.generate_sql_llm(
        "Show total sales by product category", return_telemetry=True
    )
    assert trace["engine_mode"] == "Offline Heuristic Fallback"
    assert "SELECT" in sql.upper()
    assert blueprint["x_axis_column"] == "category"


def test_llm_valid_output_is_parsed_and_raw_sql_returned(monkeypatch, seeded_db):
    payload = {
        "sql": "SELECT p.category, SUM(o.total_amount) AS total_revenue "
               "FROM orders o JOIN products p ON o.product_id = p.product_id "
               "WHERE o.payment_status = 'completed' GROUP BY p.category",
        "visualization": {
            "recommended_chart": "bar",
            "x_axis_column": "category",
            "x_axis_label": "Category",
            "y_axis_column": "total_revenue",
            "y_axis_label": "Revenue",
            "chart_title": "Revenue by Category",
            "reasoning": "Compare categories.",
        },
    }
    _install_fake_genai(monkeypatch, json.dumps(payload))
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")

    sql, trace, blueprint = agent_pipeline.generate_sql_llm(
        "Show total sales by product category", return_telemetry=True
    )
    assert trace["engine_mode"] == "Gemini API Active"
    assert trace["model"] == "gemini-3.1-flash-lite"
    assert sql.startswith("SELECT")
    assert "\n" not in sql  # raw SQL is preserved for execution; formatting is display-only
    assert "SELECT" in trace["output"]["generated_sql"]
    assert blueprint["x_axis_column"] == "category"


def test_llm_rejected_sql_falls_back_to_heuristic(monkeypatch, seeded_db):
    _install_fake_genai(monkeypatch, json.dumps({"sql": "DROP TABLE customers"}))
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")

    sql, trace, _ = agent_pipeline.generate_sql_llm(
        "Show total sales by product category", return_telemetry=True
    )
    assert trace["engine_mode"] == "Offline Heuristic Fallback"
    assert agent_pipeline.validate_readonly_sql(sql) is True
