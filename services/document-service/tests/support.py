"""Shared test helpers."""

from datetime import date

from app.clients import ClaimServiceUnavailable, ClaimSnapshot

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def make_pdf(text: str) -> bytes:
    """Smallest valid single-page PDF with a text layer that pypdf can extract."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 10 Tf 20 800 Td ({escaped}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


FIR_TEXT = (
    "FIRST INFORMATION REPORT P.S. Kothrud, Pune. FIR No. 0457/2026 Date {date}. "
    "Complainant: Asha Rao. Vehicle MH12AB1234 damaged."
)


class FakeClaimClient:
    def __init__(self, *claims: ClaimSnapshot) -> None:
        self.claims = {c.id: c for c in claims}
        self.unavailable = False
        self.calls: list[tuple[str, str]] = []

    def get_claim(self, claim_id: str, bearer_token: str) -> ClaimSnapshot | None:
        self.calls.append((claim_id, bearer_token))
        if self.unavailable:
            raise ClaimServiceUnavailable()
        return self.claims.get(claim_id)


class FakeCustomerClient:
    def __init__(self, name: str | None = "Asha Rao") -> None:
        self.name = name

    def get_name(self, bearer_token: str) -> str | None:
        return self.name


def claim(
    claim_id: str = "clm-1",
    customer_id: str = "cust-1",
    status: str = "SUBMITTED",
    incident: date = date(2026, 11, 20),
) -> ClaimSnapshot:
    return ClaimSnapshot(claim_id, customer_id, status, incident, "MH12AB1234")
