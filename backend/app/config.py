"""Centralized application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus, urlparse, urlunparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def redact_database_url(url: str) -> str:
    """Return a database URL with any embedded password replaced by '***'."""
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        if parsed.password:
            netloc = parsed.hostname or ""
            if parsed.port:
                netloc = f"{netloc}:{parsed.port}"
            if parsed.username:
                netloc = f"{parsed.username}:***@{netloc}"
            return urlunparse(parsed._replace(netloc=netloc))
        return url
    except Exception:
        return "<redacted-dsn>"


def _normalize_sync_pg_dsn(dsn: str) -> str:
    """Normalize PostgreSQL DSN schemes to synchronous psycopg3 for SQLAlchemy."""
    cleaned = dsn.strip()
    if cleaned.startswith("postgresql+asyncpg://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql+asyncpg://") :]
    if cleaned.startswith("postgresql+psycopg2://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql+psycopg2://") :]
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


def _build_postgres_dsn(host: str, port: int, db: str, user: str, password: str) -> str:
    if not (host.strip() and db.strip() and user.strip() and password):
        return ""
    safe_user = quote_plus(user.strip())
    safe_pass = quote_plus(password)
    return f"postgresql+psycopg://{safe_user}:{safe_pass}@{host.strip()}:{port}/{db.strip()}"


class Settings(BaseSettings):
    """Application settings sourced from `.env` and environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="RevenuePulse", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    api_host: str = Field(default="127.0.0.1", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT")
    backend_url: str = Field(default="http://127.0.0.1:8000", alias="BACKEND_URL")

    # Component PostgreSQL configuration
    postgres_host: str = Field(default="localhost", alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, ge=1, le=65535, alias="POSTGRES_PORT")
    postgres_db: str = Field(default="revenuepulse_db", alias="POSTGRES_DB")
    postgres_user: str = Field(default="", alias="POSTGRES_USER")
    postgres_password: str = Field(default="", alias="POSTGRES_PASSWORD")
    postgres_readonly_user: str = Field(default="", alias="POSTGRES_READONLY_USER")
    postgres_readonly_password: str = Field(default="", alias="POSTGRES_READONLY_PASSWORD")

    # Explicit DSN overrides (take precedence when non-empty)
    database_url: str = Field(default="", alias="DATABASE_URL")
    readonly_database_url: str = Field(default="", alias="READONLY_DATABASE_URL")

    sql_query_timeout_seconds: int = Field(default=25, ge=1, le=120, alias="SQL_QUERY_TIMEOUT_SECONDS")
    sql_max_rows: int = Field(default=500, ge=1, le=5000, alias="SQL_MAX_ROWS")

    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.8-flash", alias="GEMINI_MODEL")
    llm_timeout_seconds: int = Field(default=30, ge=5, le=120, alias="LLM_TIMEOUT_SECONDS")
    llm_max_retries: int = Field(default=2, ge=0, le=5, alias="LLM_MAX_RETRIES")

    anomaly_zscore_threshold: float = Field(default=2.5, ge=1.0, le=10.0, alias="ANOMALY_ZSCORE_THRESHOLD")
    anomaly_if_contamination: float = Field(default=0.05, gt=0.0, lt=0.5, alias="ANOMALY_IF_CONTAMINATION")
    anomaly_rolling_window: int = Field(default=14, ge=3, le=90, alias="ANOMALY_ROLLING_WINDOW")

    data_raw_dir: str = Field(default="data/raw", alias="DATA_RAW_DIR")
    data_processed_dir: str = Field(default="data/processed", alias="DATA_PROCESSED_DIR")
    data_sample_dir: str = Field(default="data/sample", alias="DATA_SAMPLE_DIR")
    reports_dir: str = Field(default="reports", alias="REPORTS_DIR")

    @property
    def effective_database_url(self) -> str:
        """Resolve primary DB DSN from explicit `DATABASE_URL` or `POSTGRES_*` fields."""
        if self.database_url.strip():
            return _normalize_sync_pg_dsn(self.database_url)
        return _build_postgres_dsn(
            self.postgres_host,
            self.postgres_port,
            self.postgres_db,
            self.postgres_user,
            self.postgres_password,
        )

    @property
    def effective_readonly_database_url(self) -> str:
        """Resolve read-only DSN when configured, otherwise fall back to primary DSN."""
        if self.readonly_database_url.strip():
            return _normalize_sync_pg_dsn(self.readonly_database_url)
        ro_dsn = _build_postgres_dsn(
            self.postgres_host,
            self.postgres_port,
            self.postgres_db,
            self.postgres_readonly_user,
            self.postgres_readonly_password,
        )
        return ro_dsn or self.effective_database_url

    @property
    def has_database_credentials(self) -> bool:
        return bool(self.effective_database_url)

    @property
    def raw_path(self) -> Path:
        p = Path(self.data_raw_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def processed_path(self) -> Path:
        p = Path(self.data_processed_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def sample_path(self) -> Path:
        p = Path(self.data_sample_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def reports_path(self) -> Path:
        p = Path(self.reports_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
