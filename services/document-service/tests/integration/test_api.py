from pathlib import Path

import pytest

from insurance_common.auth import Role
from tests.support import FIR_TEXT, JPEG, PNG, make_pdf

pytestmark = pytest.mark.integration

FIR_PDF = make_pdf(FIR_TEXT.format(date="20/11/2026"))


def upload(
    client,
    headers,
    claim_id="clm-1",
    data=FIR_PDF,
    document_type="FIR",
    filename="fir.pdf",
    subject="cust-1",
    content_type="application/pdf",
):
    return client.post(
        f"/api/v1/claims/{claim_id}/documents",
        data={"document_type": document_type},
        files={"file": (filename, data, content_type)},
        headers=headers(subject),
    )


def test_ds_tc_01_upload_validate_and_events(client, headers, publisher, settings, claims):
    response = upload(client, headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert response.headers["Location"] == f"/api/v1/documents/{body['id']}"
    assert body["validation"]["status"] == "PENDING"  # response is sent before validation
    assert body["content_type"] == "application/pdf"
    assert claims.calls[0][0] == "clm-1"

    stored = list(Path(settings.storage_root).rglob("*.pdf"))
    assert [p.name for p in stored] == [f"{body['id']}.pdf"]

    # background task has run by the time TestClient returns
    fetched = client.get(f"/api/v1/documents/{body['id']}", headers=headers()).json()
    assert fetched["validation"]["status"] == "VALID"
    assert fetched["validation"]["detected_type"] == "FIR"
    assert fetched["validation"]["source"] == "rules"
    assert [e.event_type for e in publisher.events] == ["document.uploaded", "document.validated"]


def test_ds_tc_02_foreign_claim_404(client, headers):
    response = upload(client, headers, claim_id="clm-2")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CLAIM_NOT_FOUND"


def test_ds_tc_02_claim_service_down_503(client, headers, claims):
    claims.unavailable = True
    response = upload(client, headers)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "CLAIM_SERVICE_UNAVAILABLE"


def test_ds_tc_03_size_limits(client, headers, settings):
    empty = upload(client, headers, data=b"")
    assert (empty.status_code, empty.json()["error"]["code"]) == (422, "FILE_EMPTY")
    big = upload(client, headers, data=b"%PDF-" + b"0" * settings.max_upload_bytes)
    assert (big.status_code, big.json()["error"]["code"]) == (413, "FILE_TOO_LARGE")


def test_ds_tc_04_disguised_file_rejected(client, headers):
    response = upload(client, headers, data=b"MZ\x90\x00 not really a pdf", filename="fir.pdf")
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_ds_tc_04_header_content_type_ignored(client, headers):
    body = upload(
        client,
        headers,
        data=PNG,
        document_type="VEHICLE_PHOTO",
        filename="x.pdf",
        content_type="application/pdf",
    ).json()
    assert body["content_type"] == "image/png"


def test_ds_tc_05_pdf_as_photo_rejected(client, headers):
    response = upload(client, headers, document_type="VEHICLE_PHOTO")
    assert response.json()["error"]["code"] == "INVALID_FILE_FOR_TYPE"


def test_unknown_document_type_rejected(client, headers):
    response = upload(client, headers, document_type="SELFIE")
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_ds_tc_06_duplicate_on_same_claim(client, headers):
    assert upload(client, headers).status_code == 201
    response = upload(client, headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DUPLICATE_DOCUMENT"


def test_ds_tc_07_duplicate_across_claims_flagged(client, headers, publisher):
    upload(client, headers)
    body = upload(client, headers, claim_id="clm-3").json()
    assert body["duplicate_count"] == 1
    assert publisher.of_type("document.validated")[-1].data["duplicate_count"] == 1


def test_ds_tc_08_closed_claim(client, headers):
    response = upload(client, headers, claim_id="clm-closed")
    assert response.json()["error"]["code"] == "CLAIM_CLOSED_FOR_DOCUMENTS"


def test_ds_tc_09_document_limit(client, headers):
    for i in range(3):
        assert (
            upload(
                client,
                headers,
                data=JPEG + bytes([i]),
                document_type="VEHICLE_PHOTO",
                filename=f"{i}.jpg",
            ).status_code
            == 201
        )
    response = upload(client, headers, data=JPEG + b"\x09", document_type="VEHICLE_PHOTO")
    assert response.json()["error"]["code"] == "DOCUMENT_LIMIT_REACHED"


def test_ds_tc_10_traversal_filename_neutralised(client, headers, settings):
    body = upload(client, headers, filename="../../../etc/passwd").json()
    assert body["original_filename"] == "passwd"


def test_ds_tc_11_download_and_access(client, headers):
    doc = upload(client, headers).json()
    url = f"/api/v1/documents/{doc['id']}/content"
    response = client.get(url, headers=headers())
    assert response.status_code == 200
    assert response.content == FIR_PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get(url, headers=headers("cust-2")).status_code == 404
    assert (
        client.get(f"/api/v1/documents/{doc['id']}", headers=headers("cust-2")).status_code == 404
    )
    assert client.get(url, headers=headers("adj", Role.ADJUSTER)).status_code == 200


def test_ds_tc_12_listing_and_revalidation(client, headers, publisher):
    doc = upload(client, headers).json()
    mine = client.get("/api/v1/claims/clm-1/documents", headers=headers()).json()["items"]
    assert [d["id"] for d in mine] == [doc["id"]]
    assert (
        client.get("/api/v1/claims/clm-1/documents", headers=headers("cust-2")).json()["items"]
        == []
    )
    staff = client.get("/api/v1/claims/clm-1/documents", headers=headers("adj", Role.ADJUSTER))
    assert len(staff.json()["items"]) == 1

    url = f"/api/v1/documents/{doc['id']}/revalidate"
    assert client.post(url, headers=headers()).status_code == 403
    response = client.post(url, headers=headers("adj", Role.ADJUSTER))
    assert response.status_code == 200
    assert len(publisher.of_type("document.validated")) == 2


def test_only_customers_upload(client, headers):
    response = client.post(
        "/api/v1/claims/clm-1/documents",
        data={"document_type": "FIR"},
        files={"file": ("f.pdf", FIR_PDF, "application/pdf")},
        headers=headers("adj", Role.ADJUSTER),
    )
    assert response.status_code == 403


def test_ds_tc_19_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "document-service"}


@pytest.fixture
def blob_client(settings, publisher, claims):
    """The API over BlobStorage on a fake container (ADR-016)."""
    from fastapi.testclient import TestClient

    from app.files import BlobStorage
    from app.main import create_app
    from tests.support import FakeCustomerClient
    from tests.unit.test_blob_storage import FakeContainer

    container = FakeContainer()
    app = create_app(
        settings=settings,
        publisher=publisher,
        claim_client=claims,
        customer_client=FakeCustomerClient(),
        storage=BlobStorage(container),
    )
    with TestClient(app) as c:
        yield c, container
    app.state.engine.dispose()


def test_ds_tc_20_upload_and_download_through_blob(blob_client, headers):
    client, container = blob_client
    doc = upload(client, headers).json()
    assert list(container.blobs) == [f"clm-1/{doc['id']}.pdf"]
    assert container.blobs[f"clm-1/{doc['id']}.pdf"] == (FIR_PDF, "application/pdf")
    after = client.get(f"/api/v1/documents/{doc['id']}", headers=headers()).json()
    assert after["validation"]["status"] == "VALID"  # background validation read the blob
    response = client.get(f"/api/v1/documents/{doc['id']}/content", headers=headers())
    assert response.status_code == 200 and response.content == FIR_PDF


def test_ds_tc_21_storage_outage(blob_client, headers, publisher):
    client, container = blob_client
    doc = upload(client, headers).json()

    container.down = True
    failed = upload(client, headers, data=make_pdf("another FIR"), filename="b.pdf")
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    items = client.get("/api/v1/claims/clm-1/documents", headers=headers()).json()["items"]
    assert [d["id"] for d in items] == [doc["id"]]  # no row kept for the failed upload

    content = client.get(f"/api/v1/documents/{doc['id']}/content", headers=headers())
    assert content.status_code == 503

    revalidated = client.post(
        f"/api/v1/documents/{doc['id']}/revalidate", headers=headers("adj", Role.ADJUSTER)
    )
    assert revalidated.json()["validation"]["status"] == "ERROR"

    container.down = False
    content = client.get(f"/api/v1/documents/{doc['id']}/content", headers=headers())
    assert content.status_code == 200
