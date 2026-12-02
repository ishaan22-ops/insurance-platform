"""Common FastAPI app bootstrap: logging, middleware, error envelope, health, state."""

from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import FastAPI
from pydantic import BaseModel
from sqlalchemy.orm import DeclarativeBase

from insurance_common.bus import publisher_for
from insurance_common.config import ServiceSettings
from insurance_common.db import make_engine, make_session_factory
from insurance_common.errors import register_exception_handlers
from insurance_common.events import EventPublisher
from insurance_common.logging import RequestContextMiddleware, configure_logging


class HealthResponse(BaseModel):
    status: str
    service: str


def utc_now() -> datetime:
    return datetime.now(UTC)


def create_service_app(
    settings: ServiceSettings,
    base: type[DeclarativeBase],
    publisher: EventPublisher | None = None,
    clock: Callable[[], datetime] | None = None,
    version: str = "1.0.0",
) -> FastAPI:
    """Builds the app shell; the service adds its routers. Sets app.state: settings, engine,
    session_factory, jwt_settings, publisher, clock."""
    configure_logging(settings.service_name, settings.log_level)

    engine = make_engine(settings.database_url)
    base.metadata.create_all(engine)

    is_prod = settings.env == "prod"
    app = FastAPI(
        title=settings.service_name,
        version=version,
        docs_url=None if is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/openapi.json",
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.jwt_settings = settings.jwt
    app.state.publisher = publisher or publisher_for(settings)
    app.state.clock = clock or utc_now

    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    @app.get("/health", response_model=HealthResponse, tags=["ops"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", service=settings.service_name)

    return app
