from datetime import date

import httpx2 as httpx
import pytest

from app.clients import ClaimServiceUnavailable, HttpClaimClient, HttpCustomerClient
from insurance_common.logging import correlation_scope

pytestmark = pytest.mark.unit

CLAIM = {
    "id": "clm-1",
    "customer_id": "cust-1",
    "status": "SUBMITTED",
    "incident_date": "2026-11-20",
    "vehicle_registration_number": "MH12AB1234",
}


def transport(status: int = 200, body: dict | None = None, error: Exception | None = None):
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if error:
            raise error
        return httpx.Response(status, json=body or {})

    return httpx.MockTransport(handle), seen


def test_claim_client_parses_and_forwards_headers():
    mock, seen = transport(body=CLAIM)
    with correlation_scope("corr-1"):
        claim = HttpClaimClient("http://claims/", 3.0, mock).get_claim("clm-1", "tok")
    assert (claim.customer_id, claim.incident_date) == ("cust-1", date(2026, 11, 20))
    assert seen[0].url.path == "/api/v1/claims/clm-1"
    assert seen[0].headers["Authorization"] == "Bearer tok"
    assert seen[0].headers["X-Correlation-ID"] == "corr-1"


def test_claim_client_404_is_none_and_id_is_encoded():
    mock, seen = transport(status=404)
    assert HttpClaimClient("http://claims", 3.0, mock).get_claim("../x", "tok") is None
    assert seen[0].url.raw_path == b"/api/v1/claims/..%2Fx"


@pytest.mark.parametrize(
    ("status", "error"), [(500, None), (401, None), (200, httpx.ConnectTimeout("slow"))]
)
def test_claim_client_failures_are_unavailable(status, error):
    mock, _ = transport(status=status, error=error)
    with pytest.raises(ClaimServiceUnavailable):
        HttpClaimClient("http://claims", 3.0, mock).get_claim("clm-1", "tok")


def test_customer_client_returns_name():
    mock, seen = transport(body={"full_name": "Asha Rao"})
    assert HttpCustomerClient("http://customers", 3.0, mock).get_name("tok") == "Asha Rao"
    assert seen[0].url.path == "/api/v1/customers/me"


@pytest.mark.parametrize(("status", "error"), [(404, None), (200, httpx.ConnectError("down"))])
def test_customer_client_failures_give_none(status, error):
    mock, _ = transport(status=status, error=error)
    assert HttpCustomerClient("http://customers", 3.0, mock).get_name("tok") is None
