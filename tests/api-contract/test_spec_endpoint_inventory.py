"""SDD gate (AR-01): every service implements exactly the endpoints its api-spec.md documents.

Endpoints are read from spec headings (`### POST /path`) and endpoint-table rows
(`| `GET /path` | ...`); outbound-call tables are ignored because their rows don't start
with a backticked method.
"""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from service_loader import SERVICES, load_service

from insurance_common.events import InMemoryPublisher

pytestmark = pytest.mark.contract

ENDPOINT = re.compile(r"^(?:###\s+|\|\s*`)(GET|POST|PATCH|PUT|DELETE)\s+(/[\w/{}\-]*)", re.M)
ALL = sorted(p.name for p in SERVICES.iterdir() if (p / "specs" / "api-spec.md").exists())


def documented(service: str) -> set[tuple[str, str]]:
    spec = (SERVICES / service / "specs" / "api-spec.md").read_text(encoding="utf-8")
    return set(ENDPOINT.findall(spec))


def implemented(service: str, tmp_path: Path) -> set[tuple[str, str]]:
    main = load_service(service)
    from app.config import Settings

    settings = Settings(database_url=f"sqlite:///{tmp_path / 'c.db'}")
    if hasattr(settings, "storage_root"):
        settings.storage_root = str(tmp_path / "files")
    app = main.create_app(settings=settings, publisher=InMemoryPublisher())
    with TestClient(app) as client:
        paths = client.get("/openapi.json").json()["paths"]
    app.state.engine.dispose()
    return {(method.upper(), path) for path, ops in paths.items() for method in ops}


def test_all_six_services_have_specs():
    assert ALL == [
        "claim-service",
        "customer-service",
        "document-service",
        "fraud-service",
        "notification-service",
        "policy-service",
    ]


@pytest.mark.parametrize("service", ALL)
def test_implementation_matches_spec(service, tmp_path):
    spec = documented(service)
    assert spec, f"no endpoints parsed from {service} api-spec.md"
    assert implemented(service, tmp_path) == spec
