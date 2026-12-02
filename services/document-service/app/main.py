"""Composition root."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI

from app.api import router
from app.clients import ClaimClient, CustomerClient, HttpClaimClient, HttpCustomerClient
from app.config import Settings, get_settings
from app.database import Base
from app.files import StorageBackend, build_storage
from insurance_common.events import EventPublisher
from insurance_common.llm import LLMClient, build_llm_client
from insurance_common.web import create_service_app


def create_app(
    settings: Settings | None = None,
    publisher: EventPublisher | None = None,
    clock: Callable[[], datetime] | None = None,
    claim_client: ClaimClient | None = None,
    customer_client: CustomerClient | None = None,
    llm: LLMClient | None = None,
    storage: StorageBackend | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    app = create_service_app(settings, Base, publisher, clock)
    app.state.storage = storage or build_storage(settings)
    app.state.claim_client = claim_client or HttpClaimClient(
        settings.claim_service_url, settings.http_timeout_seconds
    )
    app.state.customer_client = customer_client or HttpCustomerClient(
        settings.customer_service_url, settings.http_timeout_seconds
    )
    app.state.llm = llm if llm is not None else build_llm_client(settings)
    app.include_router(router)
    return app


def __getattr__(name: str):
    # `uvicorn app.main:app` builds the app lazily so importing this module has no side effects.
    if name == "app":
        return create_app()
    raise AttributeError(name)
