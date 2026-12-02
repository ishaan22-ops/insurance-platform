"""End-to-end smoke test against a running platform, through the frontend's origin.

    python scripts/dev.py                      # terminal 1
    cd frontend && npm run dev                 # terminal 2
    python scripts/e2e_smoke.py                # terminal 3 (default base http://localhost:5173)

Exercises every proxy route the UI uses and the asynchronous event flow between processes:
claim.submitted -> fraud-service -> fraud.assessed -> claim-service; document.validated ->
claim-service; status changes -> notification-service.
"""

import argparse
import random
import sys
import time
from datetime import date

import httpx2 as httpx

ADJUSTER = ("adjuster@insurer.example", "Adjuster123")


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


class Smoke:
    def __init__(self, base: str) -> None:
        self.http = httpx.Client(base_url=base, timeout=15)
        self.failures = 0

    def check(self, ok: bool, what: str) -> None:
        print(f"  {'PASS' if ok else 'FAIL'}  {what}")
        self.failures += not ok

    def call(self, method: str, path: str, token: str | None = None, **kw) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.http.request(method, path, headers=headers, **kw)

    def login(self, email: str, password: str) -> str:
        r = self.call("POST", "/api/v1/auth/login", json={"email": email, "password": password})
        r.raise_for_status()
        return r.json()["access_token"]

    def wait(self, what: str, fn, timeout: float = 20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = fn()
            if value:
                return value
            time.sleep(0.5)
        self.check(False, f"{what} (timed out after {timeout:.0f}s)")
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:5173")
    s = Smoke(parser.parse_args().base)
    run = random.randint(10_000, 99_999)  # noqa: S311 - unique test data, not security
    email, password = f"smoke{run}@example.com", "Secret123"
    reg = f"MH12SM{run % 10_000:04d}"
    today = date.today()

    print("Frontend")
    page = s.http.get("/")
    s.check(page.status_code == 200 and '<div id="root">' in page.text, "UI served")

    print("Customer: register, log in, buy a policy")
    r = s.call(
        "POST",
        "/api/v1/customers/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Smoke Tester",
            "phone": "9876543210",
            "date_of_birth": "1990-01-01",
            "address": {"line1": "1 Road", "city": "Pune", "state": "MH", "pincode": "411001"},
        },
    )
    s.check(r.status_code == 201, f"register -> customer-service ({r.status_code})")
    token = s.login(email, password)
    s.check(s.call("GET", "/api/v1/customers/me", token).status_code == 200, "profile")
    r = s.call(
        "POST",
        "/api/v1/policies",
        token,
        json={
            "vehicle": {
                "registration_number": reg,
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
    s.check(r.status_code == 201, f"buy policy -> policy-service ({r.status_code})")
    policy = r.json()

    print("Customer: file a high-risk claim")
    r = s.call(
        "POST",
        "/api/v1/claims",
        token,
        json={
            "policy_id": policy["id"],
            "claim_type": "OWN_DAMAGE",
            "incident_date": today.isoformat(),
            "incident_time": "23:30",
            "witness_count": 0,
            "incident_location": "Baner Road, Pune",
            "description": "Hit a divider at night; bumper and headlamp broken.",
            "claimed_amount": "80000",
            "fir_number": "MH/PUN/2026/1",
        },
    )
    s.check(
        r.status_code == 201, f"submit claim -> claim-service -> policy-service ({r.status_code})"
    )
    claim = r.json()
    s.check(claim["fraud"] is None, "customer cannot see fraud data")

    print("Adjuster: fraud assessment arrives via events")
    staff = s.login(*ADJUSTER)
    assessed = s.wait(
        "fraud.assessed consumed by claim-service",
        lambda: (
            (c := s.call("GET", f"/api/v1/claims/{claim['id']}", staff).json())["fraud"]["assessed"]
            and c
        ),
    )
    if assessed:
        s.check(
            assessed["fraud"]["review_status"] == "PENDING",
            f"fraud review required (risk {assessed['fraud']['risk_level']})",
        )
    r = s.call("GET", f"/api/v1/fraud/assessments/{claim['id']}", staff)
    s.check(r.status_code == 200, "fraud-service assessment readable by adjuster")

    print("Customer: upload the FIR")
    fir = make_pdf(
        f"FIRST INFORMATION REPORT P.S. Baner. FIR No. 1/2026 Date {today:%d/%m/%Y}. "
        f"Complainant: Smoke Tester. Vehicle {reg} damaged."
    )
    r = s.call(
        "POST",
        f"/api/v1/claims/{claim['id']}/documents",
        token,
        data={"document_type": "FIR"},
        files={"file": ("fir.pdf", fir, "application/pdf")},
    )
    s.check(r.status_code == 201, f"upload -> document-service -> claim-service ({r.status_code})")
    doc_id = r.json()["id"]
    valid = s.wait(
        "document validated",
        lambda: (
            s.call("GET", f"/api/v1/documents/{doc_id}", token).json()["validation"]["status"]
            != "PENDING"
        ),
    )
    if valid:
        status = s.call("GET", f"/api/v1/documents/{doc_id}", token).json()["validation"]["status"]
        s.check(status == "VALID", f"FIR validated ({status})")
    s.wait(
        "document.validated consumed by claim-service",
        lambda: s.call("GET", f"/api/v1/claims/{claim['id']}", staff).json()["documents"],
    )
    s.check(s.call("GET", f"/api/v1/documents/{doc_id}/content", token).content == fir, "download")

    print("Adjuster: review and approve")
    url = f"/api/v1/claims/{claim['id']}"
    s.check(
        s.call("POST", f"{url}/transition", staff, json={"to_status": "IN_REVIEW"}).status_code
        == 200,
        "start review",
    )
    blocked = s.call("POST", f"{url}/transition", staff, json={"to_status": "APPROVED"}).json()
    s.check(
        blocked.get("error", {}).get("code") == "FRAUD_REVIEW_REQUIRED",
        "approval blocked by fraud review",
    )
    s.check(
        s.call(
            "POST", f"{url}/fraud-review", staff, json={"outcome": "CLEARED", "notes": "Verified"}
        ).status_code
        == 200,
        "clear review",
    )
    r = s.call("POST", f"{url}/transition", staff, json={"to_status": "APPROVED"})
    s.check(r.status_code == 200, f"approve ({r.status_code})")

    print("Notifications")
    s.wait(
        "customer notified of approval",
        lambda: any(
            "approved" in n["body"]
            for n in s.call("GET", "/api/v1/notifications", token).json()["items"]
        ),
    )
    alerts = s.call("GET", "/api/v1/notifications", staff).json()["items"]
    s.check(any(claim["claim_number"] in a["title"] for a in alerts), "adjuster fraud alert")

    print(f"\n{'ALL CHECKS PASSED' if not s.failures else f'{s.failures} CHECK(S) FAILED'}")
    return 1 if s.failures else 0


if __name__ == "__main__":
    sys.exit(main())
