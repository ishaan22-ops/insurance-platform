"""CL-TC-12: HttpPolicyClient against a mock transport."""

from decimal import Decimal

import httpx2 as httpx
import pytest

from app.policy_client import HttpPolicyClient, PolicyServiceUnavailable
from insurance_common.logging import correlation_scope

pytestmark = pytest.mark.unit

POLICY = {
    "id": "pol-1",
    "policy_number": "MOT-2026-000001",
    "customer_id": "cust-1",
    "status": "ACTIVE",
    "coverage_type": "COMPREHENSIVE",
    "vehicle": {"registration_number": "MH12AB1234"},
    "terms": [
        {
            "term_number": 1,
            "start_date": "2026-06-01",
            "end_date": "2027-05-31",
            "premium": {"idv": "560000.00"},
        },
    ],
}


def client_with(handler) -> tuple[HttpPolicyClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return HttpPolicyClient("http://policy:8002/", 3.0, transport=httpx.MockTransport(record)), seen


def test_cl_tc_12_success_parses_and_forwards_headers():
    client, seen = client_with(lambda r: httpx.Response(200, json=POLICY))
    with correlation_scope("corr-9"):
        policy = client.get_policy("pol-1", "tok")
    assert policy.customer_id == "cust-1"
    assert policy.terms[0].idv == Decimal("560000.00")
    [request] = seen
    assert str(request.url) == "http://policy:8002/api/v1/policies/pol-1"
    assert request.headers["Authorization"] == "Bearer tok"
    assert request.headers["X-Correlation-ID"] == "corr-9"


def test_cl_tc_12_not_found_returns_none():
    client, _ = client_with(lambda r: httpx.Response(404, json={}))
    assert client.get_policy("pol-1", "tok") is None


@pytest.mark.parametrize("status", [500, 502, 401])
def test_cl_tc_12_unexpected_status_is_unavailable(status):
    client, _ = client_with(lambda r: httpx.Response(status))
    with pytest.raises(PolicyServiceUnavailable):
        client.get_policy("pol-1", "tok")


@pytest.mark.parametrize("error", [httpx.ReadTimeout("slow"), httpx.ConnectError("down")])
def test_cl_tc_12_network_errors_are_unavailable(error):
    def boom(request):
        raise error

    client, _ = client_with(boom)
    with pytest.raises(PolicyServiceUnavailable) as exc:
        client.get_policy("pol-1", "tok")
    assert exc.value.code == "POLICY_SERVICE_UNAVAILABLE"


def test_policy_id_cannot_escape_path():
    client, seen = client_with(lambda r: httpx.Response(404))
    client.get_policy("../../admin", "tok")
    assert seen[0].url.raw_path == b"/api/v1/policies/..%2F..%2Fadmin"


def test_timeout_is_configured():
    client = HttpPolicyClient("http://policy", 3.0)
    assert client.timeout == 3.0
