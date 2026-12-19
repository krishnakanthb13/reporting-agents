import datetime
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core.config as config  # noqa: E402
import seed_data  # noqa: E402


@pytest.fixture
def reference_time():
    return datetime.datetime(2026, 6, 1, 12, 0, 0)


@pytest.fixture
def seeded_db(tmp_path, monkeypatch, reference_time):
    db_path = tmp_path / "reporting_agent_test.db"
    seed_data.init_database(db_path, reference_time=reference_time)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "LLM_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setattr(config, "HOST", "127.0.0.1")
    monkeypatch.setattr(config, "PORT", 8096)
    monkeypatch.setattr(config, "APP_ENV", "development")
    return db_path


@pytest.fixture
def client(seeded_db):
    from fastapi.testclient import TestClient
    import server

    server._rate_buckets.clear()
    with TestClient(server.app) as test_client:
        yield test_client
