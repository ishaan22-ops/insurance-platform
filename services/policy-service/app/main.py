"""Composition root."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI

from app.api import router
from app.config import Settings, get_settings
from app.database import Base
from insurance_common.events import EventPublisher
from insurance_common.web import create_service_app


def create_app(
    settings: Settings | None = None,
    publisher: EventPublisher | None = None,
    clock: Callable[[], datetime] | None = None,
) -> FastAPI:
    app = create_service_app(settings or get_settings(), Base, publisher, clock)
    app.include_router(router)
    return app


def __getattr__(name: str):
    # `uvicorn app.main:app` builds the app lazily so importing this module has no side effects.
    if name == "app":
        return create_app()
    raise AttributeError(name)
