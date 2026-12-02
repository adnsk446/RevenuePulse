"""Database engine, session management, read-only connection, and health checks."""

from collections.abc import Generator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import PROJECT_ROOT, get_settings, redact_database_url
from backend.app.database.models import Base
from backend.app.utils.error_handler import DatabaseUnavailableError
from backend.app.utils.logging import get_logger

logger = get_logger("database.connection")


def _build_engine(dsn: str, *, pool_size: int = 5, max_overflow: int = 10) -> Engine:
    is_sqlite = dsn.startswith("sqlite")
    kwargs: dict = {
        "pool_pre_ping": True,
        "future": True,
    }
    if is_sqlite:
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_size"] = pool_size
        kwargs["max_overflow"] = max_overflow
    return create_engine(dsn, **kwargs)


@lru_cache
def get_engine() -> Engine:
    """Return primary read-write SQLAlchemy engine."""
    settings = get_settings()
    dsn = settings.effective_database_url
    if not dsn:
        raise DatabaseUnavailableError(
            "PostgreSQL credentials are not configured in .env. "
            "Set POSTGRES_USER and POSTGRES_PASSWORD (or DATABASE_URL)."
        )
    logger.info("Initializing primary DB engine: %s", redact_database_url(dsn))
    return _build_engine(dsn)


@lru_cache
def get_readonly_engine() -> Engine:
    """Return read-only analytical SQLAlchemy engine."""
    settings = get_settings()
    dsn = settings.effective_readonly_database_url
    if not dsn:
        raise DatabaseUnavailableError(
            "PostgreSQL credentials are not configured in .env. "
            "Set POSTGRES_USER and POSTGRES_PASSWORD (or DATABASE_URL / READONLY_DATABASE_URL)."
        )
    logger.info("Initializing read-only DB engine: %s", redact_database_url(dsn))
    return _build_engine(dsn, pool_size=4, max_overflow=6)


def reset_engines() -> None:
    """Clear cached engines (useful in tests or after DSN changes)."""
    for factory in (get_engine, get_readonly_engine):
        try:
            factory.cache_clear()
        except Exception:
            pass


def get_session_factory(engine: Engine | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=engine or get_engine(), autoflush=False, autocommit=False, future=True)


@contextmanager
def get_db_session(engine: Engine | None = None) -> Generator[Session, None, None]:
    """Transactional read-write session context manager."""
    session = get_session_factory(engine)()
    try:
        yield session
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        logger.error("Database transaction failed: %s", exc)
        raise DatabaseUnavailableError(f"Database operation failed: {exc}") from exc
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def get_readonly_session(
    engine: Engine | None = None,
    *,
    timeout_seconds: int | None = None,
) -> Generator[Session, None, None]:
    """Read-only analytical session enforcing PostgreSQL read-only mode & statement timeout."""
    settings = get_settings()
    timeout_ms = (timeout_seconds or settings.sql_query_timeout_seconds) * 1000
    target_engine = engine or get_readonly_engine()
    session = get_session_factory(target_engine)()
    try:
        if target_engine.dialect.name == "postgresql":
            session.execute(text("SET TRANSACTION READ ONLY"))
            session.execute(text(f"SET LOCAL statement_timeout = {int(timeout_ms)}"))
        yield session
    except SQLAlchemyError as exc:
        session.rollback()
        raise DatabaseUnavailableError(f"Read-only analytical query failed: {exc}") from exc
    finally:
        session.rollback()
        session.close()


def check_database_health(engine: Engine | None = None) -> tuple[bool, str]:
    """Check whether the database is reachable and responsive."""
    try:
        target_engine = engine or get_engine()
        with target_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, f"Connected ({target_engine.dialect.name})"
    except Exception as exc:
        return False, str(exc)


def initialize_database_schema(engine: Engine | None = None, *, apply_views: bool = True) -> None:
    """Create tables via SQLAlchemy metadata and apply PostgreSQL views if applicable."""
    target_engine = engine or get_engine()
    Base.metadata.create_all(bind=target_engine)
    if apply_views and target_engine.dialect.name == "postgresql":
        views_path: Path = PROJECT_ROOT / "database" / "views.sql"
        if views_path.exists():
            sql_text = views_path.read_text(encoding="utf-8")
            with target_engine.begin() as conn:
                conn.execute(text(sql_text))
            logger.info("Applied analytical PostgreSQL views from %s", views_path)
