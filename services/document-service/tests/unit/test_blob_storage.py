"""DS-TC-20..22: Azure Blob document storage (ADR-016, BR-DOC-11/18/19)."""

import hashlib

import pytest
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError, ServiceRequestError

from app import cli
from app.files import BlobStorage, LocalStorage, StorageUnavailable, build_storage

pytestmark = pytest.mark.unit


class _Download:
    def __init__(self, data):
        self.data = data

    def readall(self):
        return self.data


class _BlobClient:
    def __init__(self, container, name):
        self.container, self.name = container, name

    def exists(self):
        self.container.check()
        return self.name in self.container.blobs


class FakeContainer:
    """Stands in for azure.storage.blob.ContainerClient."""

    def __init__(self):
        self.blobs: dict[str, tuple[bytes, str]] = {}
        self.down = False

    def check(self):
        if self.down:
            raise ServiceRequestError("storage unreachable")

    def upload_blob(self, name, data, overwrite, content_settings):
        self.check()
        if name in self.blobs and not overwrite:
            raise ResourceExistsError("exists")
        self.blobs[name] = (bytes(data), content_settings.content_type)

    def download_blob(self, name):
        self.check()
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        return _Download(self.blobs[name][0])

    def delete_blob(self, name):
        self.check()
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        del self.blobs[name]

    def get_blob_client(self, name):
        return _BlobClient(self, name)


@pytest.fixture
def container():
    return FakeContainer()


@pytest.fixture
def storage(container):
    return BlobStorage(container)


def test_ds_tc_20_round_trip_with_generated_key_and_content_type(storage, container):
    key = storage.save("clm-1", "doc-1", "pdf", b"%PDF-1.4 data", "application/pdf")
    assert key == "clm-1/doc-1.pdf"
    assert container.blobs[key] == (b"%PDF-1.4 data", "application/pdf")
    assert storage.read(key) == b"%PDF-1.4 data"
    storage.delete(key)
    storage.delete(key)  # already gone: no error
    with pytest.raises(FileNotFoundError):
        storage.read(key)


def test_ds_tc_20_existing_blob_never_overwritten(storage, container):
    storage.save("clm-1", "doc-1", "pdf", b"first", "application/pdf")
    with pytest.raises(ValueError):
        storage.save("clm-1", "doc-1", "pdf", b"second", "application/pdf")
    assert container.blobs["clm-1/doc-1.pdf"][0] == b"first"


@pytest.mark.parametrize(
    "key", ["../outside.pdf", "clm-1/../../x.pdf", "clm-1/doc.exe", "a/b/c.pdf", "/abs.pdf", ""]
)
def test_ds_tc_20_invalid_keys_refused(storage, key):
    with pytest.raises(ValueError):
        storage.read(key)


def test_ds_tc_20_generated_parts_validated_on_save(storage):
    with pytest.raises(ValueError):
        storage.save("clm/../1", "doc-1", "pdf", b"x", "application/pdf")


def test_ds_tc_21_outage_raises_503_error(storage, container):
    container.down = True
    for call in (
        lambda: storage.save("clm-1", "doc-1", "pdf", b"x", "application/pdf"),
        lambda: storage.read("clm-1/doc-1.pdf"),
        lambda: storage.delete("clm-1/doc-1.pdf"),
        lambda: storage.exists("clm-1/doc-1.pdf"),
    ):
        with pytest.raises(StorageUnavailable) as info:
            call()
        assert (info.value.status_code, info.value.code) == (503, "STORAGE_UNAVAILABLE")


def test_build_storage_selects_backend(tmp_path, monkeypatch):
    from app.config import Settings

    local = build_storage(Settings(storage_root=str(tmp_path)))
    assert isinstance(local, LocalStorage)

    made = []
    monkeypatch.setattr(
        "insurance_common.azure.blob_container",
        lambda url, name, conn: made.append((url, name)) or FakeContainer(),
    )
    blob = build_storage(
        Settings(
            storage_backend="blob",
            azure_storage_account_url="https://acct.blob.core.windows.net",
        )
    )
    assert isinstance(blob, BlobStorage)
    assert made == [("https://acct.blob.core.windows.net", "claim-documents")]


def test_blob_backend_requires_account_url():
    from insurance_common.azure import blob_container

    with pytest.raises(ValueError):
        blob_container(None, "claim-documents")


def test_ds_tc_22_migration_copies_verifies_and_is_idempotent(tmp_path, storage, container):
    local = LocalStorage(tmp_path)
    good = local.save("clm-1", "doc-1", "pdf", b"%PDF-good")
    tampered = local.save("clm-1", "doc-2", "png", b"\x89PNG-changed")
    rows = [
        (good, hashlib.sha256(b"%PDF-good").hexdigest(), "application/pdf"),
        (tampered, hashlib.sha256(b"\x89PNG-original").hexdigest(), "image/png"),
        ("clm-2/doc-3.jpg", "0" * 64, "image/jpeg"),  # row without a local file
    ]
    first = cli.migrate(rows, local, storage)
    assert first == {
        "copied": 1,
        "already_present": 0,
        "missing_locally": 1,
        "checksum_mismatch": 1,
    }
    assert container.blobs[good] == (b"%PDF-good", "application/pdf")
    assert tampered not in container.blobs
    assert cli.migrate(rows[:1], local, storage)["already_present"] == 1
    assert local.read(good) == b"%PDF-good"  # source kept


def test_ds_tc_22_migrate_command(tmp_path, monkeypatch, capsys, container):
    import json
    from datetime import UTC, date, datetime

    from sqlalchemy.orm import sessionmaker

    from app.config import Settings
    from app.database import Base
    from app.models import Document
    from insurance_common.db import make_engine

    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'doc.db').as_posix()}",
        storage_root=str(tmp_path / "files"),
    )
    key = LocalStorage(settings.storage_root).save("clm-1", "doc-1", "pdf", b"%PDF-x")
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as s:
        s.add(
            Document(
                id="doc-1",
                claim_id="clm-1",
                customer_id="cust-1",
                document_type="FIR",
                original_filename="fir.pdf",
                content_type="application/pdf",
                size_bytes=6,
                sha256=hashlib.sha256(b"%PDF-x").hexdigest(),
                storage_path=key,
                claim_incident_date=date(2026, 1, 5),
                claim_vehicle_registration="MH12AB1234",
                validation_status="VALID",
                issues=[],
                duplicate_count=0,
                uploaded_at=datetime.now(UTC),
            )
        )
        s.commit()
    engine.dispose()

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["migrate-files-to-blob"], target=BlobStorage(container)) == 0
    assert json.loads(capsys.readouterr().out)["copied"] == 1
    assert container.blobs[key][0] == b"%PDF-x"
