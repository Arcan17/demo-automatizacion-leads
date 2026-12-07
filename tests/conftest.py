import os

import pytest

for k in ("OPENAI_API_KEY", "DATABASE_URL", "GOOGLE_SERVICE_ACCOUNT_JSON", "GOOGLE_SHEET_ID", "SMTP_HOST",
          "TELEGRAM_BOT_TOKEN", "INBOUND_WEBHOOK_SECRET", "CRON_SECRET"):
    os.environ.pop(k, None)

from app import db  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("EXPORT_DIR", str(tmp_path / "exports"))
    monkeypatch.setenv("SCHEDULER_ENABLED", "0")
    monkeypatch.setenv("SEED_ON_EMPTY", "0")
    monkeypatch.setenv("DEMO_ABIERTA", "1")  # las pruebas usan la demo abierta salvo que digan lo contrario
    for k in ("OPENAI_API_KEY", "GOOGLE_SERVICE_ACCOUNT_JSON", "GOOGLE_SHEET_ID", "SMTP_HOST", "SMTP_TO",
              "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "INBOUND_WEBHOOK_SECRET", "CRON_SECRET"):
        monkeypatch.delenv(k, raising=False)
    db.reset_engine()
    db.init_db()
    yield
    db.reset_engine("sqlite:///:memory:")


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def seeded(client):
    from app.seed import seed_if_empty

    with db.session_scope() as s:
        assert seed_if_empty(s) >= 6
    return client


@pytest.fixture
def make_client_rl(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    with TestClient(create_app()) as c:
        yield c
