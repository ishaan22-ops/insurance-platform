"""Outbound calls to claim-service and customer-service (api-spec.md, AR-05)."""

import logging
from dataclasses import dataclass
from datetime import date
from typing import Protocol
from urllib.parse import quote

import httpx2 as httpx

from insurance_common.errors import ServiceUnavailableError
from insurance_common.logging import CORRELATION_HEADER, get_correlation_id

logger = logging.getLogger(__name__)


class ClaimServiceUnavailable(ServiceUnavailableError):
    def __init__(self) -> None:
        super().__init__(
            "Claim service is unavailable; please retry shortly", "CLAIM_SERVICE_UNAVAILABLE"
        )


@dataclass(frozen=True)
class ClaimSnapshot:
    id: str
    customer_id: str
    status: str
    incident_date: date
    vehicle_registration_number: str


class ClaimClient(Protocol):
    def get_claim(self, claim_id: str, bearer_token: str) -> ClaimSnapshot | None: ...


class CustomerClient(Protocol):
    def get_name(self, bearer_token: str) -> str | None: ...


def _headers(token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    if correlation_id := get_correlation_id():
        headers[CORRELATION_HEADER] = correlation_id
    return headers


class HttpClaimClient:
    def __init__(self, base_url: str, timeout: float, transport=None) -> None:
        self.base_url, self.timeout, self.transport = base_url.rstrip("/"), timeout, transport

    def get_claim(self, claim_id: str, bearer_token: str) -> ClaimSnapshot | None:
        url = f"{self.base_url}/api/v1/claims/{quote(claim_id, safe='')}"
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.get(url, headers=_headers(bearer_token))
        except httpx.HTTPError as exc:
            logger.warning("claim-service call failed", extra={"error": type(exc).__name__})
            raise ClaimServiceUnavailable() from exc
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            logger.warning("claim-service status", extra={"status_code": response.status_code})
            raise ClaimServiceUnavailable()
        body = response.json()
        return ClaimSnapshot(
            id=body["id"],
            customer_id=body["customer_id"],
            status=body["status"],
            incident_date=date.fromisoformat(body["incident_date"]),
            vehicle_registration_number=body["vehicle_registration_number"],
        )


class HttpCustomerClient:
    """Name lookup is optional context: every failure returns None (check skipped)."""

    def __init__(self, base_url: str, timeout: float, transport=None) -> None:
        self.base_url, self.timeout, self.transport = base_url.rstrip("/"), timeout, transport

    def get_name(self, bearer_token: str) -> str | None:
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.get(
                    f"{self.base_url}/api/v1/customers/me", headers=_headers(bearer_token)
                )
            if response.status_code == 200:
                return response.json().get("full_name")
            logger.info("customer name unavailable", extra={"status_code": response.status_code})
        except httpx.HTTPError as exc:
            logger.info("customer name unavailable", extra={"error": type(exc).__name__})
        return None
