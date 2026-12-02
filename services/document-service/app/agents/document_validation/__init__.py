"""Document Validation Agent (see agent.md). Rules always run; the LLM refines when enabled."""

from __future__ import annotations

import base64
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from insurance_common.llm import (
    LLMClient,
    LLMSettings,
    LLMUnavailable,
    build_llm_client,
    cost_usd,
    untrusted,
)
from insurance_common.prompt_safety import screen
from insurance_common.prompts import load_prompt

DOC_TYPES = ["FIR", "VEHICLE_PHOTO", "REPAIR_ESTIMATE", "DRIVING_LICENCE", "RC_COPY", "OTHER"]
ISSUE_CODES = [
    "TYPE_MISMATCH",
    "UNREADABLE",
    "EXPIRED",
    "MISSING_FIELDS",
    "NAME_MISMATCH",
    "VEHICLE_MISMATCH",
    "DATE_INCONSISTENT",
    "SUSPECTED_TAMPERING",
]
PROMPT_PATH = Path(__file__).with_name("prompt.md")

DocType = Literal["FIR", "VEHICLE_PHOTO", "REPAIR_ESTIMATE", "DRIVING_LICENCE", "RC_COPY", "OTHER"]
IssueCode = Literal[
    "TYPE_MISMATCH",
    "UNREADABLE",
    "EXPIRED",
    "MISSING_FIELDS",
    "NAME_MISMATCH",
    "VEHICLE_MISMATCH",
    "DATE_INCONSISTENT",
    "SUSPECTED_TAMPERING",
]


class ClaimContext(BaseModel):
    registration_number: str | None = None
    incident_date: date | None = None
    customer_name: str | None = None


class ValidationInput(BaseModel):
    declared_type: DocType
    mime_type: str
    extracted_text: str = ""
    claim_context: ClaimContext = ClaimContext()
    file_bytes: bytes | None = Field(default=None, exclude=True, repr=False)


@dataclass
class ValidationResult:
    is_valid: bool
    detected_type: str
    issues: list[str]
    confidence: float
    source: str
    explanation: str
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    injection_detected: bool = False
    meta: dict = field(default_factory=dict)


class _LLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detected_type: DocType
    issues: list[IssueCode]
    confidence: float = Field(ge=0, le=1)
    explanation: str = Field(max_length=1000)


LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "detected_type": {"type": "string", "enum": DOC_TYPES},
        "issues": {"type": "array", "items": {"type": "string", "enum": ISSUE_CODES}},
        "confidence": {"type": "number"},
        "explanation": {"type": "string"},
    },
    "required": ["detected_type", "issues", "confidence", "explanation"],
    "additionalProperties": False,
}

# --- deterministic rules -------------------------------------------------------------

_TYPE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("FIR", re.compile(r"first information report|\bf\.?i\.?r\.?\s*no\b|police station", re.I)),
    (
        "RC_COPY",
        re.compile(r"certificate of registration|registration certificate|\bregn\.?\s*no", re.I),
    ),
    ("DRIVING_LICENCE", re.compile(r"driving licen[cs]e|\bdl\s*no\b", re.I)),
    (
        "REPAIR_ESTIMATE",
        re.compile(r"\bestimate\b|workshop|\bgarage\b|\binvoice\b|\blabou?r\b", re.I),
    ),
]
_REGISTRATION = re.compile(
    r"\b([A-Z]{2}\s?\d{1,2}\s?[A-Z]{0,3}\s?\d{4}|\d{2}\s?BH\s?\d{4}\s?[A-Z]{1,2})\b"
)
_DATE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b|\b(\d{4})-(\d{2})-(\d{2})\b")
_VALIDITY = re.compile(r"valid\s*(?:till|upto|up to|until)[^0-9]{0,20}", re.I)
_DOC_DATE = re.compile(r"\bdate[d]?\b[^0-9]{0,10}", re.I)
_NAME_FIELD = re.compile(
    r"(?:owner\s+name|complainant|holder|\bname)\s*:\s*([A-Za-z][A-Za-z .']{1,60}?)(?=[.\n,]|$)",
    re.I,
)
_PHOTO_CAPTION = "[image caption]"


def _parse_date(match: re.Match) -> date | None:
    try:
        if match.group(3):
            return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        return date(int(match.group(4)), int(match.group(5)), int(match.group(6)))
    except ValueError:
        return None


def _date_after(label: re.Pattern, text: str) -> date | None:
    for found in label.finditer(text):
        match = _DATE.match(text, found.end())
        if match:
            return _parse_date(match)
    return None


def _first_date(text: str) -> date | None:
    match = _DATE.search(text)
    return _parse_date(match) if match else None


def _name_tokens(name: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]+", name.lower()) if len(t) > 1}


def detect_type(text: str, mime_type: str, declared: str) -> str:
    for doc_type, pattern in _TYPE_PATTERNS:
        if pattern.search(text):
            return doc_type
    if mime_type.startswith("image/") and (declared == "VEHICLE_PHOTO" or _PHOTO_CAPTION in text):
        return "VEHICLE_PHOTO"
    return "OTHER"


def rules_validate(inp: ValidationInput) -> tuple[str, list[str], float, bool]:
    """Returns (detected_type, issues, confidence, injection_detected)."""
    text, injected = screen(inp.extracted_text or "")
    ctx = inp.claim_context
    declared = inp.declared_type
    has_text = bool(text.strip())
    is_photo = declared == "VEHICLE_PHOTO" and inp.mime_type.startswith("image/")

    if not has_text and not is_photo:
        return "OTHER", ["UNREADABLE"], 0.4, injected

    detected = detect_type(text, inp.mime_type, declared)
    issues: list[str] = []
    if detected != declared and declared != "OTHER":
        issues.append("TYPE_MISMATCH")

    if ctx.registration_number and detected in {
        "FIR",
        "RC_COPY",
        "REPAIR_ESTIMATE",
        "VEHICLE_PHOTO",
    }:
        found = {re.sub(r"\s", "", m) for m in _REGISTRATION.findall(text.upper())}
        if found and ctx.registration_number.upper() not in found:
            issues.append("VEHICLE_MISMATCH")

    if ctx.incident_date:
        if detected == "DRIVING_LICENCE":
            valid_till = _date_after(_VALIDITY, text)
            if valid_till and valid_till < ctx.incident_date:
                issues.append("EXPIRED")
        elif detected in {"FIR", "REPAIR_ESTIMATE"}:
            dated = _date_after(_DOC_DATE, text) or _first_date(text)
            if dated and dated < ctx.incident_date:
                issues.append("DATE_INCONSISTENT")

    if ctx.customer_name and detected in {"FIR", "RC_COPY", "DRIVING_LICENCE"}:
        customer = _name_tokens(ctx.customer_name)
        named = [_name_tokens(m) for m in _NAME_FIELD.findall(text)]
        if named and customer and not any(customer <= n or n <= customer for n in named if n):
            issues.append("NAME_MISMATCH")

    confidence = 0.6 if detected == "VEHICLE_PHOTO" and _PHOTO_CAPTION not in text else 0.9
    return detected, issues, confidence, injected


# --- agent -----------------------------------------------------------------------------


class DocumentValidationAgent:
    def __init__(self, llm: LLMClient | None = None, settings: LLMSettings | None = None) -> None:
        self.llm = llm
        self.settings = settings or LLMSettings()
        self.prompt = load_prompt(PROMPT_PATH)

    def validate(self, inp: ValidationInput) -> ValidationResult:
        start = time.perf_counter()
        detected, issues, confidence, injected = rules_validate(inp)
        result = ValidationResult(
            is_valid=not issues,
            detected_type=detected,
            issues=issues,
            confidence=confidence,
            source="rules",
            explanation="Deterministic checks only.",
            injection_detected=injected,
            meta={"prompt_version": self.prompt.version},
        )
        if self.llm is not None:
            result = self._refine(inp, result)
        result.latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return result

    def _refine(self, inp: ValidationInput, rules: ValidationResult) -> ValidationResult:
        if not getattr(self.llm, "supports_files", True) and not inp.extracted_text.strip():
            # A text-only model would see nothing of a scan or photo (BR-DOC-13, ADR-017).
            rules.source = "rules_fallback"
            rules.meta["fallback_reason"] = "model_cannot_read_files"
            return rules
        try:
            response = self.llm.complete_json(self.prompt.system, self._content(inp), LLM_SCHEMA)
            parsed = _LLMOutput.model_validate(response.data)
        except (LLMUnavailable, ValidationError) as exc:
            rules.source = "rules_fallback"
            rules.meta["fallback_reason"] = getattr(exc, "reason", "invalid_output")
            return rules

        if inp.extracted_text.strip():
            # Rules saw the text: the LLM may add problems but never clear one.
            issues = sorted(set(rules.issues) | set(parsed.issues), key=ISSUE_CODES.index)
            detected = (
                parsed.detected_type if rules.detected_type == "OTHER" else rules.detected_type
            )
        else:
            # No extracted text (scan or photo): only the LLM actually saw the content.
            issues = sorted(set(parsed.issues), key=ISSUE_CODES.index)
            detected = parsed.detected_type
        return ValidationResult(
            is_valid=not issues,
            detected_type=detected,
            issues=issues,
            confidence=parsed.confidence,
            source="llm",
            explanation=parsed.explanation,
            model=response.model,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cost_usd=cost_usd(response, self.settings),
            injection_detected=rules.injection_detected,
            meta=rules.meta,
        )

    def _content(self, inp: ValidationInput) -> list[dict]:
        blocks: list[dict] = []
        if inp.file_bytes:
            data = base64.b64encode(inp.file_bytes).decode()
            kind = "document" if inp.mime_type == "application/pdf" else "image"
            blocks.append(
                {
                    "type": kind,
                    "source": {"type": "base64", "media_type": inp.mime_type, "data": data},
                }
            )
        ctx = inp.claim_context
        blocks.append(
            {
                "type": "text",
                "text": (
                    f"Declared document type: {inp.declared_type}\n"
                    f"Detected file type: {inp.mime_type}\n"
                    f"Claim vehicle registration: {ctx.registration_number or 'unknown'}\n"
                    f"Incident date: {ctx.incident_date or 'unknown'}\n"
                    f"Customer name: {ctx.customer_name or 'unknown'}\n\n"
                    + untrusted("document_text", inp.extracted_text)
                ),
            }
        )
        return blocks


def harness_predict(case_input: dict) -> dict:
    """Entry point for tests/ai-evals. Rules only unless EVAL_LIVE=1 (then the real LLM)."""
    live = os.environ.get("EVAL_LIVE") == "1"
    settings = LLMSettings(llm_enabled=live)
    agent = DocumentValidationAgent(build_llm_client(settings), settings)
    result = agent.validate(ValidationInput.model_validate(case_input))
    return {
        "output": {
            "is_valid": result.is_valid,
            "detected_type": result.detected_type,
            "issues": result.issues,
        },
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "model": result.model,
    }
