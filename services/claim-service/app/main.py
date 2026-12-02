"""Composition root."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI

from app.api import router
from app.config import Settings, get_settings
from app.database import Base
from app.policy_client import HttpPolicyClient, PolicyClient
from insurance_common.events import EventPublisher
from insurance_common.web import create_service_app


def create_app(
    settings: Settings | None = None,
    publisher: EventPublisher | None = None,
    clock: Callable[[], datetime] | None = None,
    policy_client: PolicyClient | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    app = create_service_app(settings, Base, publisher, clock)
    app.state.policy_client = policy_client or HttpPolicyClient(
        settings.policy_service_url, settings.policy_service_timeout_seconds
    )
    app.include_router(router)
    return app


def __getattr__(name: str):
    # `uvicorn app.main:app` builds the app lazily so importing this module has no side effects.
    if name == "app":
        return create_app()
    raise AttributeError(name)
