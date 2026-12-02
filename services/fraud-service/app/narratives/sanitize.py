"""Screening and redaction before a description is indexed or shown to the LLM (BR-FRS-12, SEC-10).

Only the sanitized text is ever stored or retrieved. Redaction covers identifiers with a
recognisable shape; personal names in free text are not detected (known limit, agent.md).
"""

import re
from dataclasses import dataclass

from insurance_common.prompt_safety import screen

MIN_CHARS = 20

# Order matters: specific shapes before the generic digit run.
_REDACTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[EMAIL]"),
    (re.compile(r"\b(CLM|POL|FIR)[-/ ]?\d{2,4}[-/ ]?\d+\b", re.IGNORECASE), "[REFERENCE]"),
    # Indian registration numbers: MH12AB1234, MH 12 AB 1234, KA-05-M-9999, or lower case written
    # without separators (mh12ab1234). Separated lower-case forms are not matched, so ordinary
    # phrases such as "on 12 at 2024" survive.
    (re.compile(r"\b[A-Z]{2}[ -]?\d{1,2}[ -]?[A-Z]{1,3}[ -]?\d{4}\b"), "[VEHICLE]"),
    (re.compile(r"\b[a-z]{2}\d{1,2}[a-z]{1,3}\d{4}\b", re.IGNORECASE), "[VEHICLE]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[ID]"),  # PAN
    (re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b"), "[ID]"),  # Aadhaar
    (re.compile(r"(\+91[ -]?)?\b[6-9]\d{4}[ -]?\d{5}\b"), "[PHONE]"),
    (re.compile(r"\b\d{6,}\b"), "[NUMBER]"),
]


@dataclass(frozen=True)
class SanitizedNarrative:
    text: str | None  # None when the description must not be indexed
    skip_reason: str | None
    injection_found: bool


def sanitize(description: str | None) -> SanitizedNarrative:
    if not description or not description.strip():
        return SanitizedNarrative(None, "empty", False)
    screened, injection = screen(description)
    redacted = screened
    for pattern, token in _REDACTIONS:
        redacted = pattern.sub(token, redacted)
    redacted = " ".join(redacted.split())
    # Too little real text left to compare (e.g. only identifiers or injected instructions).
    if len(re.sub(r"\[[A-Z]+\]", "", redacted).strip()) < MIN_CHARS:
        return SanitizedNarrative(None, "too_short", injection)
    return SanitizedNarrative(redacted, None, injection)
