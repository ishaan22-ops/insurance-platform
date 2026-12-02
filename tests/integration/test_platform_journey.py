"""End-to-end journey across all six services, in-process.

Real HTTP between services (claim→policy, document→claim, document→customer) runs over the
callee's ASGI app. An in-memory router stands in for RabbitMQ: it drains every service's
published events and delivers them to the consumers bound to that routing key, exactly as the
`run_consumer` bindings declare.
"""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from service_loader import load_service

from insurance_common.auth import Role, create_access_token
from insurance_common.events import InMemoryPublisher
from insurance_common.time import business_date

pytestmark = pytest.mark.integration

SECRET = "platform-journey-secret-at-least-32-bytes"
SERVICES = ["customer", "policy", "claim", "document", "fraud", "notification"]


def make_pdf(text: str) -> bytes:
    escaped = text.replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 10 Tf 20 800 Td ({escaped}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


class Router:
    """Delivers published events to bound consumers until the system is quiet."""

    def __init__(self, publishers: dict[str, InMemoryPublisher]) -> None:
        self.publishers = publishers
        self.cursor = {name: 0 for name in publishers}
        self.bindings: list[tuple[set[str], object]] = []
        self.delivered: list[str] = []

    def bind(self, routing_keys, handler) -> None:
        self.bindings.append((set(routing_keys), handler))

    def drain(self) -> None:
        while True:
            batch = []
            for name, publisher in self.publishers.items():
                batch += publisher.events[self.cursor[name] :]
                self.cursor[name] = len(publisher.events)
            if not batch:
                return
            for event in batch:
                self.delivered.append(event.event_type)
                for keys, handler in self.bindings:
                    if event.event_type in keys:
                        handler(event)


@pytest.fixture(scope="module")
def platform(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("platform")
    publishers = {name: InMemoryPublisher() for name in SERVICES}
    router = Router(publishers)
    apps, clients = {}, {}

    def start(name: str, app) -> TestClient:
        apps[name] = app
        clients[name] = TestClient(app).__enter__()
        return clients[name]

    def db(name: str) -> str:
        return f"sqlite:///{tmp / name}.db"

    main = load_service("customer-service")
    from app.config import Settings

    start(
        "customer",
        main.create_app(
            Settings(database_url=db("customer"), jwt_secret=SECRET, password_hash_iterations=1000),
            publisher=publishers["customer"],
        ),
    )

    main = load_service("policy-service")
    from app.config import Settings

    start(
        "policy",
        main.create_app(
            Settings(database_url=db("policy"), jwt_secret=SECRET), publisher=publishers["policy"]
        ),
    )

    main = load_service("claim-service")
    from app.config import Settings
    from app.consumer import ROUTING_KEYS, make_handler
    from app.policy_client import HttpPolicyClient

    claim_settings = Settings(database_url=db("claim"), jwt_secret=SECRET)
    start(
        "claim",
        main.create_app(
            claim_settings,
            publisher=publishers["claim"],
            policy_client=HttpPolicyClient("http://policy", 3.0, clients["policy"]._transport),
        ),
    )
    router.bind(
        ROUTING_KEYS,
        make_handler(claim_settings, publishers["claim"], apps["claim"].state.session_factory),
    )

    main = load_service("document-service")
    from app.clients import HttpClaimClient, HttpCustomerClient
    from app.config import Settings

    start(
        "document",
        main.create_app(
            Settings(
                database_url=db("document"), jwt_secret=SECRET, storage_root=str(tmp / "files")
            ),
            publisher=publishers["document"],
            claim_client=HttpClaimClient("http://claim", 3.0, clients["claim"]._transport),
            customer_client=HttpCustomerClient(
                "http://customer", 3.0, clients["customer"]._transport
            ),
        ),
    )

    main = load_service("fraud-service")
    from app.config import Settings
    from app.consumer import ROUTING_KEYS, make_handler

    fraud_settings = Settings(database_url=db("fraud"), jwt_secret=SECRET)
    start("fraud", main.create_app(fraud_settings, publisher=publishers["fraud"]))
    router.bind(
        ROUTING_KEYS,
        make_handler(
            fraud_settings, publishers["fraud"], apps["fraud"].state.session_factory, None
        ),
    )

    main = load_service("notification-service")
    from app.config import Settings
    from app.consumer import ROUTING_KEYS, make_handler

    start(
        "notification",
        main.create_app(
            Settings(database_url=db("notification"), jwt_secret=SECRET),
            publisher=publishers["notification"],
        ),
    )
    router.bind(ROUTING_KEYS, make_handler(apps["notification"].state.session_factory))

    yield clients, router

    for client in clients.values():
        client.__exit__(None, None, None)
    for app in apps.values():
        app.state.engine.dispose()


def staff(role: Role = Role.ADJUSTER) -> dict:
    from insurance_common.auth import JWTSettings

    token, _ = create_access_token("adj-1", role, JWTSettings(secret=SECRET))
    return {"Authorization": f"Bearer {token}"}


def test_claim_from_registration_to_approval(platform):
    clients, router = platform
    today = business_date(datetime.now(UTC))

    # 1. register, log in, buy a policy
    clients["customer"].post(
        "/api/v1/customers/register",
        json={
            "email": "e2e@example.com",
            "password": "Secret123",
            "full_name": "Asha Rao",
            "phone": "9876543210",
            "date_of_birth": "1990-01-01",
            "address": {"line1": "1 Road", "city": "Pune", "state": "MH", "pincode": "411001"},
        },
    )
    token = (
        clients["customer"]
        .post("/api/v1/auth/login", json={"email": "e2e@example.com", "password": "Secret123"})
        .json()["access_token"]
    )
    me = {"Authorization": f"Bearer {token}"}
    policy = (
        clients["policy"]
        .post(
            "/api/v1/policies",
            headers=me,
            json={
                "vehicle": {
                    "registration_number": "MH12AB1234",
                    "vehicle_type": "PRIVATE_CAR",
                    "make": "Maruti",
                    "model": "Baleno",
                    "manufacture_year": today.year - 1,
                    "engine_cc": 1197,
                    "ex_showroom_price": "700000",
                },
                "coverage_type": "COMPREHENSIVE",
            },
        )
        .json()
    )

    # 2. a late-night claim on day one of the policy: high fraud risk by the rules
    claim = clients["claim"].post(
        "/api/v1/claims",
        headers=me,
        json={
            "policy_id": policy["id"],
            "claim_type": "OWN_DAMAGE",
            "incident_date": today.isoformat(),
            "incident_time": "23:30",
            "witness_count": 0,
            "incident_location": "Baner Road, Pune",
            "description": "Hit a divider at night; front bumper and headlamp broken.",
            "claimed_amount": "80000",
            "fir_number": "MH/PUN/2026/991",
        },
    )
    assert claim.status_code == 201, claim.text
    claim_id = claim.json()["id"]
    router.drain()

    fraud = clients["fraud"].get(f"/api/v1/fraud/assessments/{claim_id}", headers=staff()).json()
    codes = [i["code"] for i in fraud["latest"]["indicators"]]
    assert codes == ["EARLY_CLAIM", "NIGHT_INCIDENT_NO_WITNESS"]
    assert fraud["latest"]["risk_level"] == "HIGH"
    current = clients["claim"].get(f"/api/v1/claims/{claim_id}", headers=staff()).json()
    assert current["fraud"]["review_status"] == "PENDING"
    assert current["classification"]["category"] == "COLLISION"

    # 3. the customer uploads the FIR; document-service checks it against the claim
    fir = make_pdf(
        f"FIRST INFORMATION REPORT P.S. Baner. FIR No. 991/2026 Date "
        f"{today:%d/%m/%Y}. Complainant: Asha Rao. Vehicle MH12AB1234 damaged."
    )
    upload = clients["document"].post(
        f"/api/v1/claims/{claim_id}/documents",
        headers=me,
        data={"document_type": "FIR"},
        files={"file": ("fir.pdf", fir, "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    router.drain()
    document = clients["document"].get(f"/api/v1/documents/{upload.json()['id']}", headers=me)
    assert document.json()["validation"]["status"] == "VALID"

    # 4. adjuster: blocked by the fraud review, clears it, approves
    url = f"/api/v1/claims/{claim_id}"
    assert (
        clients["claim"]
        .post(f"{url}/transition", headers=staff(), json={"to_status": "IN_REVIEW"})
        .status_code
        == 200
    )
    blocked = clients["claim"].post(
        f"{url}/transition", headers=staff(), json={"to_status": "APPROVED"}
    )
    assert blocked.json()["error"]["code"] == "FRAUD_REVIEW_REQUIRED"
    clients["claim"].post(
        f"{url}/fraud-review",
        headers=staff(),
        json={"outcome": "CLEARED", "notes": "Police and garage verified"},
    )
    approved = clients["claim"].post(
        f"{url}/transition", headers=staff(), json={"to_status": "APPROVED"}
    )
    assert approved.status_code == 200, approved.text
    router.drain()

    # 5. notifications: the customer's timeline, and the adjusters' fraud alert
    mine = clients["notification"].get("/api/v1/notifications", headers=me).json()["items"]
    assert [n["category"] for n in reversed(mine)] == [
        "customer.registered",
        "policy.purchased",
        "claim.submitted",
        "claim.status_changed",
        "claim.status_changed",
    ]
    assert mine[0]["body"].endswith("has been approved.")
    alerts = clients["notification"].get("/api/v1/notifications", headers=staff()).json()["items"]
    assert [a["title"] for a in alerts] == [
        f"Fraud review required: {claim.json()['claim_number']}"
    ]
    assert {"claim.submitted", "fraud.assessed", "document.validated"} <= set(router.delivered)
