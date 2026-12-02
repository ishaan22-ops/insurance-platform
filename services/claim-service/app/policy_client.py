"""Synchronous call to policy-service (api-spec.md "Outbound call"; BR-CLM-09; AR-05)."""

import logging
from datetime import date
from decimal import Decimal
from typing import Protocol
from urllib.parse import quote

import httpx2 as httpx

from app.domain import PolicySnapshot, PolicyTermSnapshot
from insurance_common.errors import ServiceUnavailableError
from insurance_common.logging import CORRELATION_HEADER, get_correlation_id

logger = logging.getLogger(__name__)


class PolicyServiceUnavailable(ServiceUnavailableError):
    def __init__(self) -> None:
        super().__init__(
            "Policy service is unavailable; please retry shortly", "POLICY_SERVICE_UNAVAILABLE"
        )


class PolicyClient(Protocol):
    def get_policy(self, policy_id: str, bearer_token: str) -> PolicySnapshot | None:
        """None when the policy does not exist or is not visible to the token's owner."""
        ...


class HttpPolicyClient:
    def __init__(
        self, base_url: str, timeout: float, transport: httpx.BaseTransport | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.transport = transport

    def get_policy(self, policy_id: str, bearer_token: str) -> PolicySnapshot | None:
        # Forwarding the customer's own token makes policy-service enforce ownership:
        # someone else's policy comes back as 404, exactly like an unknown one.
        headers = {"Authorization": f"Bearer {bearer_token}"}
        if correlation_id := get_correlation_id():
            headers[CORRELATION_HEADER] = correlation_id
        # Encoded so an id can never change the path (defence in depth; the schema also
        # restricts the format).
        url = f"{self.base_url}/api/v1/policies/{quote(policy_id, safe='')}"
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            logger.warning("policy-service call failed", extra={"error": type(exc).__name__})
            raise PolicyServiceUnavailable() from exc

        if response.status_code == 404:
            return None
        if response.status_code != 200:
            logger.warning(
                "policy-service returned unexpected status",
                extra={"status_code": response.status_code},
            )
            raise PolicyServiceUnavailable()
        return _parse(response.json())


def _parse(body: dict) -> PolicySnapshot:
    return PolicySnapshot(
        id=body["id"],
        policy_number=body["policy_number"],
        customer_id=body["customer_id"],
        registration_number=body["vehicle"]["registration_number"],
        status=body["status"],
        coverage_type=body["coverage_type"],
        terms=[
            PolicyTermSnapshot(
                start_date=date.fromisoformat(t["start_date"]),
                end_date=date.fromisoformat(t["end_date"]),
                idv=Decimal(t["premium"]["idv"]),
            )
            for t in body["terms"]
        ],
    )
