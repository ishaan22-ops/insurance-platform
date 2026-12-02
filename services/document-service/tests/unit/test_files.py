import pytest

from app import files
from app.files import LocalStorage
from tests.support import JPEG, PNG, make_pdf

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (JPEG, ("image/jpeg", "jpg")),
        (PNG, ("image/png", "png")),
        (make_pdf("x"), ("application/pdf", "pdf")),
    ],
)
def test_ds_tc_04_accepted_types_detected_from_content(data, expected):
    assert files.detect_type(data) == expected


@pytest.mark.parametrize(
    "data",
    [
        b"MZ\x90\x00executable",
        b"plain text pretending to be a pdf",
        b"PK\x03\x04zip",
        b"GIF89a",
        b"",
    ],
)
def test_ds_tc_04_other_types_rejected(data):
    assert files.detect_type(data) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("..\\..\\windows\\system32\\evil.pdf", "evil.pdf"),
        ("fir\x00\x1f scan.pdf", "fir scan.pdf"),
        ("  spaced   name.pdf ", "spaced name.pdf"),
        (None, "upload"),
        ("", "upload"),
        ("a" * 300 + ".pdf", "a" * 255),
    ],
)
def test_ds_tc_10_filename_sanitised(raw, expected):
    assert files.sanitise_filename(raw) == expected


def test_ds_tc_17_pdf_text_extracted():
    text = files.extract_pdf_text(make_pdf("FIRST INFORMATION REPORT FIR No. 12/2026"))
    assert "FIRST INFORMATION REPORT" in text


def test_ds_tc_17_corrupt_pdf_gives_empty_text():
    assert files.extract_pdf_text(b"%PDF-1.4\nthis is not a real pdf") == ""


def test_storage_round_trip_and_containment(tmp_path):
    storage = LocalStorage(tmp_path)
    relative = storage.save("clm-1", "doc-1", "pdf", b"data")
    assert relative == "clm-1/doc-1.pdf"
    assert (tmp_path / "clm-1" / "doc-1.pdf").read_bytes() == b"data"
    assert storage.read(relative) == b"data"
    with pytest.raises(ValueError, match="escapes"):
        storage.read("../outside.txt")
    storage.delete(relative)
    assert not (tmp_path / "clm-1" / "doc-1.pdf").exists()
