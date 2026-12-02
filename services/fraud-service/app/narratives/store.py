"""Narrative index storage (ADR-015).

One JSON document per claim at `<vectorizer_version>/<claim_id>.json`. `BlobNarrativeStore` is
the production store (Azure Blob Storage, Entra ID); `LocalNarrativeStore` keeps the same layout on
disk for development; `InMemoryNarrativeStore` is for tests.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from app.narratives.vectorizer import SparseVector
from insurance_common.azure import blob_container, ensure_container

logger = logging.getLogger(__name__)


class StoreUnavailable(Exception):
    """The index could not be read or written; callers retry (indexing) or degrade (retrieval)."""


@dataclass(frozen=True)
class NarrativeEntry:
    claim_id: str
    vectorizer_version: str
    narrative: str  # sanitized
    claim_type: str
    outcome: str | None  # APPROVED | REJECTED | None
    indices: tuple[int, ...]
    values: tuple[float, ...]
    indexed_at: datetime
    updated_at: datetime

    @property
    def vector(self) -> SparseVector:
        return SparseVector(self.indices, self.values)

    def with_outcome(self, outcome: str, at: datetime) -> NarrativeEntry:
        return replace(self, outcome=outcome, updated_at=at)

    def to_json(self) -> bytes:
        data = asdict(self)
        data["indices"], data["values"] = list(self.indices), list(self.values)
        data["indexed_at"] = self.indexed_at.isoformat()
        data["updated_at"] = self.updated_at.isoformat()
        return json.dumps(data, separators=(",", ":")).encode("utf-8")

    @classmethod
    def from_json(cls, raw: bytes | str) -> NarrativeEntry:
        data = json.loads(raw)
        return cls(
            claim_id=data["claim_id"],
            vectorizer_version=data["vectorizer_version"],
            narrative=data["narrative"],
            claim_type=data["claim_type"],
            outcome=data.get("outcome"),
            indices=tuple(data["indices"]),
            values=tuple(data["values"]),
            indexed_at=datetime.fromisoformat(data["indexed_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"]),
        )


def blob_name(version: str, claim_id: str) -> str:
    return f"{version}/{claim_id}.json"


class NarrativeStore(Protocol):
    def get(self, version: str, claim_id: str) -> NarrativeEntry | None: ...
    def put(self, entry: NarrativeEntry) -> None: ...
    def entries(self, version: str) -> list[NarrativeEntry]: ...


class InMemoryNarrativeStore:
    def __init__(self) -> None:
        self.items: dict[str, NarrativeEntry] = {}
        self.fail = False  # tests flip this to simulate an outage

    def _check(self) -> None:
        if self.fail:
            raise StoreUnavailable("in-memory store set to fail")

    def get(self, version: str, claim_id: str) -> NarrativeEntry | None:
        self._check()
        return self.items.get(blob_name(version, claim_id))

    def put(self, entry: NarrativeEntry) -> None:
        self._check()
        self.items[blob_name(entry.vectorizer_version, entry.claim_id)] = entry

    def entries(self, version: str) -> list[NarrativeEntry]:
        self._check()
        return [e for e in self.items.values() if e.vectorizer_version == version]


class LocalNarrativeStore:
    """Development store: same layout as the blob container, under a local directory."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _path(self, version: str, claim_id: str) -> Path:
        return self.root / blob_name(version, claim_id)

    def get(self, version: str, claim_id: str) -> NarrativeEntry | None:
        path = self._path(version, claim_id)
        try:
            return NarrativeEntry.from_json(path.read_bytes())
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise StoreUnavailable(type(exc).__name__) from exc

    def put(self, entry: NarrativeEntry) -> None:
        path = self._path(entry.vectorizer_version, entry.claim_id)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(entry.to_json())
            tmp.replace(path)  # atomic, so readers never see half a document
        except OSError as exc:
            raise StoreUnavailable(type(exc).__name__) from exc

    def entries(self, version: str) -> list[NarrativeEntry]:
        folder = self.root / version
        try:
            return [NarrativeEntry.from_json(p.read_bytes()) for p in sorted(folder.glob("*.json"))]
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise StoreUnavailable(type(exc).__name__) from exc


class BlobNarrativeStore:
    """Azure Blob Storage. `container` is an `azure.storage.blob.ContainerClient`.

    `entries()` lists the version prefix and downloads only blobs whose etag changed since the
    last call, so repeated retrievals cost one list call plus the new or updated documents.
    """

    def __init__(self, container: Any) -> None:
        from azure.core.exceptions import AzureError, ResourceNotFoundError

        self.container = container
        self._errors = AzureError
        self._not_found = ResourceNotFoundError
        self._cache: dict[str, tuple[str, NarrativeEntry]] = {}  # name -> (etag, entry)
        self._lock = threading.Lock()

    def ensure_container(self) -> None:
        # Lacking rights to create is fine when the container was provisioned separately.
        if not ensure_container(self.container):
            logger.warning("could not create narrative container; assuming it exists")

    def get(self, version: str, claim_id: str) -> NarrativeEntry | None:
        try:
            raw = self.container.download_blob(blob_name(version, claim_id)).readall()
        except self._not_found:
            return None
        except self._errors as exc:
            raise StoreUnavailable(type(exc).__name__) from exc
        return NarrativeEntry.from_json(raw)

    def put(self, entry: NarrativeEntry) -> None:
        from azure.storage.blob import ContentSettings

        try:
            self.container.upload_blob(
                blob_name(entry.vectorizer_version, entry.claim_id),
                entry.to_json(),
                overwrite=True,
                content_settings=ContentSettings(content_type="application/json"),
            )
        except self._errors as exc:
            raise StoreUnavailable(type(exc).__name__) from exc

    def entries(self, version: str) -> list[NarrativeEntry]:
        with self._lock:
            try:
                listed = {
                    b.name: b.etag
                    for b in self.container.list_blobs(name_starts_with=f"{version}/")
                }
                for name, etag in listed.items():
                    cached = self._cache.get(name)
                    if cached is None or cached[0] != etag:
                        raw = self.container.download_blob(name).readall()
                        self._cache[name] = (etag, NarrativeEntry.from_json(raw))
            except self._not_found:
                return []
            except self._errors as exc:
                raise StoreUnavailable(type(exc).__name__) from exc
            for name in [n for n in self._cache if n.startswith(f"{version}/") and n not in listed]:
                del self._cache[name]
            return [entry for name, (_, entry) in sorted(self._cache.items()) if name in listed]


class CachedIndex:
    """Process-wide view of the index used by retrieval: reloads at most every `ttl` seconds."""

    def __init__(
        self,
        store: NarrativeStore,
        ttl: float,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.store = store
        self.ttl = ttl
        self.monotonic = monotonic
        self._loaded: dict[str, tuple[float, list[NarrativeEntry]]] = {}
        self._lock = threading.Lock()

    def entries(self, version: str) -> list[NarrativeEntry]:
        with self._lock:
            hit = self._loaded.get(version)
            if hit is not None and self.monotonic() - hit[0] < self.ttl:
                return hit[1]
            entries = self.store.entries(version)  # StoreUnavailable propagates to the caller
            self._loaded[version] = (self.monotonic(), entries)
            return entries


def build_store(settings: Any) -> NarrativeStore:
    if settings.narrative_store == "blob":
        return BlobNarrativeStore(
            blob_container(
                settings.azure_storage_account_url,
                settings.narrative_container,
                settings.azure_storage_connection_string,
            )
        )
    return LocalNarrativeStore(settings.narrative_store_path)
