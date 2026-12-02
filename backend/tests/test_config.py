"""Unit tests for configuration and PostgreSQL DSN resolution."""

from backend.app.config import Settings, redact_database_url


def test_builds_dsn_from_postgres_fields(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("POSTGRES_HOST", "localhost")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DB", "revenuepulse_db")
    monkeypatch.setenv("POSTGRES_USER", "rp_user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss:word")

    s = Settings(_env_file=None)
    assert s.has_database_credentials is True
    assert s.effective_database_url == "postgresql+psycopg://rp_user:p%40ss%3Aword@localhost:5432/revenuepulse_db"
    assert redact_database_url(s.effective_database_url) == "postgresql+psycopg://rp_user:***@localhost:5432/revenuepulse_db"


def test_missing_postgres_credentials_returns_empty(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("POSTGRES_USER", "")
    monkeypatch.setenv("POSTGRES_PASSWORD", "")

    s = Settings(_env_file=None)
    assert s.has_database_credentials is False
    assert s.effective_database_url == ""
