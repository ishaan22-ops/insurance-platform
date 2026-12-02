"""Operator commands: python -m app.cli migrate-files-to-blob (BR-DOC-19, ADR-016)."""

import argparse
import hashlib
import json
import logging
import sys
from collections.abc import Iterable

from sqlalchemy import select

from app.config import get_settings
from app.database import Base
from app.files import BlobStorage, LocalStorage
from app.models import Document
from insurance_common.azure import blob_container, ensure_container
from insurance_common.db import make_engine, make_session_factory

logger = logging.getLogger(__name__)


def migrate(
    documents: Iterable[tuple[str, str, str]], source: LocalStorage, target: BlobStorage
) -> dict[str, int]:
    """Copy (storage_path, sha256, content_type) entries; idempotent, never deletes the source."""
    counts = {"copied": 0, "already_present": 0, "missing_locally": 0, "checksum_mismatch": 0}
    for key, sha256, content_type in documents:
        if target.exists(key):
            counts["already_present"] += 1
            continue
        try:
            data = source.read(key)
        except FileNotFoundError:
            counts["missing_locally"] += 1
            continue
        if hashlib.sha256(data).hexdigest() != sha256:
            counts["checksum_mismatch"] += 1
            logger.warning("checksum mismatch, not copied", extra={"storage_path": key})
            continue
        claim_id, name = key.split("/", 1)
        document_id, ext = name.rsplit(".", 1)
        target.save(claim_id, document_id, ext, data, content_type)
        counts["copied"] += 1
    return counts


def main(argv: list[str] | None = None, target: BlobStorage | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate-files-to-blob", help="copy STORAGE_ROOT files into the blob container")
    parser.parse_args(argv)

    settings = get_settings()
    if target is None:
        container = blob_container(
            settings.azure_storage_account_url,
            settings.documents_container,
            settings.azure_storage_connection_string,
        )
        ensure_container(container)
        target = BlobStorage(container)
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    try:
        with make_session_factory(engine)() as session:
            rows = session.execute(
                select(Document.storage_path, Document.sha256, Document.content_type)
            ).all()
        counts = migrate(rows, LocalStorage(settings.storage_root), target)
    finally:
        engine.dispose()
    print(json.dumps(counts))
    return 1 if counts["checksum_mismatch"] or counts["missing_locally"] else 0


if __name__ == "__main__":
    sys.exit(main())
