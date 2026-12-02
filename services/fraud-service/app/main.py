"""Composition root."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI

from app.api import router
from app.config import Settings, get_settings
from app.database import Base
from app.narratives.store import CachedIndex, NarrativeStore, build_store
from insurance_common.events import EventPublisher
from insurance_common.llm import LLMClient, build_llm_client
from insurance_common.web import create_service_app


def create_app(
    settings: Settings | None = None,
    publisher: EventPublisher | None = None,
    clock: Callable[[], datetime] | None = None,
    llm: LLMClient | None = None,
    narrative_store: NarrativeStore | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    app = create_service_app(settings, Base, publisher, clock)
    app.state.llm = llm if llm is not None else build_llm_client(settings)
    app.state.narrative_index = build_narrative_index(settings, narrative_store)
    app.include_router(router)
    return app


def build_narrative_index(
    settings: Settings, store: NarrativeStore | None = None
) -> CachedIndex | None:
    """The process-wide retrieval view of the index; None keeps the pre-RAG behaviour."""
    if not settings.rag_enabled:
        return None
    return CachedIndex(store or build_store(settings), settings.narrative_cache_seconds)


def __getattr__(name: str):
    # `uvicorn app.main:app` builds the app lazily so importing this module has no side effects.
    if name == "app":
        return create_app()
    raise AttributeError(name)
