"""Operator commands: python -m app.cli backfill-narratives (BR-FRS-17)."""

import argparse
import json
import sys
from datetime import UTC, datetime

from app.config import get_settings
from app.database import Base
from app.narratives.indexer import NarrativeIndexer
from app.narratives.store import BlobNarrativeStore, build_store
from app.repository import SqlFraudRepository
from insurance_common.db import make_engine, make_session_factory


def backfill(settings, store=None) -> dict[str, int]:
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    store = store or build_store(settings)
    if isinstance(store, BlobNarrativeStore):
        store.ensure_container()
    try:
        with make_session_factory(engine)() as session:
            repo = SqlFraudRepository(session)
            indexer = NarrativeIndexer(repo, store, lambda: datetime.now(UTC))
            return indexer.backfill(repo.snapshots())
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backfill-narratives", help="index every stored claim snapshot (idempotent)")
    args = parser.parse_args(argv)

    settings = get_settings()
    if args.command == "backfill-narratives":
        if not settings.rag_enabled:
            print("RAG_ENABLED is false; nothing to do", file=sys.stderr)
            return 1
        print(json.dumps(backfill(settings)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
