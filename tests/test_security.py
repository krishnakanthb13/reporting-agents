import pytest
from fastapi import Response

import agent_pipeline
from core.security import apply_security_headers, mask_api_key, sanitize_error_text


@pytest.mark.parametrize("sql", [
    "SELECT 1",
    "  select * from customers;",
    "WITH totals AS (SELECT segment, COUNT(*) AS n FROM customers GROUP BY segment) SELECT * FROM totals",
    "-- DROP TABLE customers\nSELECT 1",
    "/* DELETE FROM customers */ SELECT 1",
    "SELECT 'delete; drop table customers --' AS literal",
    "SELECT REPLACE(name, 'a', 'b') FROM customers",
    "SELECT 'it''s fine; DELETE;' AS quoted",
    "SELECT 1;",
])
def test_validate_readonly_sql_allows_safe_queries(sql):
    assert agent_pipeline.validate_readonly_sql(sql) is True


@pytest.mark.parametrize("sql", [
    "",
    None,
    123,
    "SELECT 1; SELECT 2",
    "SELECT 1; DROP TABLE customers",
    "INSERT INTO customers (name) VALUES ('x')",
    "UPDATE customers SET status = 'churned'",
    "DELETE FROM customers",
    "DROP TABLE customers",
    "ALTER TABLE customers ADD COLUMN x TEXT",
    "CREATE TABLE x (id INTEGER)",
    "ATTACH DATABASE 'x.db' AS x",
    "VACUUM",
    "PRAGMA query_only = OFF",
    "SELECT * FROM pragma_table_info('customers')",
    "EXPLAIN SELECT 1",
    "BEGIN TRANSACTION",
    "LOAD_EXTENSION('evil')",
])
def test_validate_readonly_sql_blocks_unsafe_queries(sql):
    assert agent_pipeline.validate_readonly_sql(sql) is False


def test_validate_readonly_sql_handles_comments_and_strings():
    # Comment stripping must not truncate string literals containing --
    assert agent_pipeline.validate_readonly_sql("SELECT '--not a comment' AS v") is True
    # Semicolon inside a string literal is not a statement separator
    assert agent_pipeline.validate_readonly_sql("SELECT 'a;b' AS v") is True
    # Keywords inside strings do not trigger false positives
    assert agent_pipeline.validate_readonly_sql("SELECT 'replace delete update' AS v") is True


def test_mask_api_key_protects_short_and_long_keys():
    assert mask_api_key(None) == "Not Configured"
    assert mask_api_key("") == "Not Configured"
    assert mask_api_key("   ") == "Not Configured"
    assert mask_api_key("short") == "****"
    assert mask_api_key("12345678") == "****"
    assert mask_api_key("AQ.Ab8RN6LxyzSECRETtoken123Pecg") == "AQ.A...Pecg"


def test_sanitize_error_text_redacts_secret_and_truncates():
    secret = "AIzaSySecretKey1234567890"
    out = sanitize_error_text(f"request failed for key {secret} reason=quota", secret)
    assert secret not in out
    assert "***" in out
    long_out = sanitize_error_text("x" * 500)
    assert len(long_out) <= 241


def test_security_headers_hardened():
    response = apply_security_headers(Response(content="ok"))
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    csp = response.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp
    assert "script-src 'self' 'unsafe-inline'" not in csp
    assert "object-src 'none'" in csp
    assert "base-uri 'self'" in csp
    assert "frame-ancestors 'none'" in csp
