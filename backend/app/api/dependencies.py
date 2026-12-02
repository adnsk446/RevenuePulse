"""FastAPI dependency injection providers."""

from sqlalchemy import Engine

from backend.app.config import Settings, get_settings
from backend.app.database.connection import get_engine, get_readonly_engine
from backend.app.graph.workflow import get_compiled_workflow


def get_app_settings() -> Settings:
    return get_settings()


def get_rw_engine() -> Engine:
    return get_engine()


def get_ro_engine() -> Engine:
    return get_readonly_engine()


def get_agent_workflow():
    return get_compiled_workflow()
