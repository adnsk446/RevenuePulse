"""FastAPI application entrypoint for RevenuePulse."""

import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.dependencies import get_app_settings
from backend.app.api.routes import analytics, anomalies, chat, reports
from backend.app.config import Settings, get_settings
from backend.app.database.connection import check_database_health
from backend.app.schemas.responses import HealthResponse
from backend.app.utils.error_handler import register_exception_handlers
from backend.app.utils.logging import get_logger, request_id_ctx, setup_logging

logger = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    settings = get_settings()
    settings.reports_path.mkdir(parents=True, exist_ok=True)
    ok, status_msg = check_database_health()
    logger.info("Starting %s (%s) | db_ok=%s (%s)", settings.app_name, settings.app_env, ok, status_msg)
    yield
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    get_settings()
    app = FastAPI(
        title="RevenuePulse API",
        description="Agentic Business Intelligence & Revenue Intelligence Platform",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(app)

    @app.get("/api/health", response_model=HealthResponse, tags=["Health"])
    def health_check(cfg: Settings = Depends(get_app_settings)):
        db_ok, db_msg = check_database_health()
        return HealthResponse(
            status="healthy" if db_ok else "degraded",
            app_name=cfg.app_name,
            environment=cfg.app_env,
            database_connected=db_ok,
            database_status=db_msg,
            gemini_configured=cfg.has_gemini_key,
            gemini_model=cfg.gemini_model,
        )

    app.include_router(chat.router)
    app.include_router(analytics.router)
    app.include_router(anomalies.router)
    app.include_router(reports.router)
    return app


app = create_app()
