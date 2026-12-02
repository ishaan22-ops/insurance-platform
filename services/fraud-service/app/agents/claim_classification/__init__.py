"""Claim Classification Agent (see agent.md)."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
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

CATEGORIES = [
    "COLLISION",
    "THEFT",
    "FIRE",
    "NATURAL_CALAMITY",
    "VANDALISM",
    "THIRD_PARTY",
    "GLASS",
    "OTHER",
]
SEVERITIES = ["LOW", "MEDIUM", "HIGH"]
PROMPT_PATH = Path(__file__).with_name("prompt.md")

Category = Literal[
    "COLLISION", "THEFT", "FIRE", "NATURAL_CALAMITY", "VANDALISM", "THIRD_PARTY", "GLASS", "OTHER"
]
Severity = Literal["LOW", "MEDIUM", "HIGH"]

# Precedence matters: a flood that "hit" something is still a flood.
_LEXICON: list[tuple[str, str]] = [
    ("THEFT", r"\bstolen\b|\btheft\b|\bchori\b|\bmissing vehicle\b|\bstole\b"),
    ("FIRE", r"\bfire\b|\bburnt\b|\bburned\b|\bflames?\b|short circuit|\baag\b"),
    (
        "NATURAL_CALAMITY",
        r"\bflood\w*|\bsubmerged\b|\bcyclone\b|\bhail\w*|\bearthquake\b|\blandslide\b|"
        r"\bstorm\b|waterlogg\w*|\bmonsoon\b",
    ),
    ("VANDALISM", r"\bkeyed\b|\bvandal\w*|\bslashed\b|\briot\w*|smashed by"),
    ("GLASS", r"\bwindshield\b|\bwindscreen\b|\bglass\b|\bwindow (broken|cracked|smashed)\b"),
    (
        "COLLISION",
        r"\bhit\b|\bcollided\b|\bcollision\b|rear-ended|\bcrash\w*|\bskid\w*|\bdivider\b|"
        r"\bbumped\b|\bthok\b|\btakkar\b|\brammed\b|side-swiped|\bscrape\w*|\bdent\w*|"
        r"\bimpact\b|\baccident\b|\bpothole\b",
    ),
]
_LEXICON_RE = [(category, re.compile(pattern, re.I)) for category, pattern in _LEXICON]
_TOTAL_LOSS = re.compile(
    r"\bstolen\b|\bsubmerged\b|engine (seized|damaged)|\bairbags?\b|total loss|\bgutted\b", re.I
)


class ClassificationInput(BaseModel):
    claim_type: str
    claimed_amount: Decimal
    idv: Decimal
    description: str


@dataclass
class ClassificationResult:
    category: str
    severity: str
    confidence: float
    source: str
    rationale: str
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    injection_detected: bool = False
    meta: dict = field(default_factory=dict)


class _LLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    severity: Severity
    confidence: float = Field(ge=0, le=1)
    rationale: str = Field(max_length=1000)


LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": CATEGORIES},
        "severity": {"type": "string", "enum": SEVERITIES},
        "confidence": {"type": "number"},
        "rationale": {"type": "string"},
    },
    "required": ["category", "severity", "confidence", "rationale"],
    "additionalProperties": False,
}


def rules_category(claim_type: str, description: str) -> tuple[str, bool]:
    """(category, injection_detected) from the screened description."""
    text, injected = screen(description)
    category = next((c for c, pattern in _LEXICON_RE if pattern.search(text)), "OTHER")
    if claim_type == "THIRD_PARTY" and category in {"COLLISION", "OTHER"}:
        category = "THIRD_PARTY"
    return category, injected


def rules_severity(amount: Decimal, idv: Decimal, description: str) -> str:
    ratio = amount / idv if idv > 0 else Decimal(0)
    if ratio >= Decimal("0.25") or _TOTAL_LOSS.search(screen(description)[0]):
        return "HIGH"
    if amount >= 50_000 or ratio >= Decimal("0.10"):
        return "MEDIUM"
    return "LOW"


class ClaimClassificationAgent:
    def __init__(self, llm: LLMClient | None = None, settings: LLMSettings | None = None) -> None:
        self.llm = llm
        self.settings = settings or LLMSettings()
        self.prompt = load_prompt(PROMPT_PATH)

    def classify(self, inp: ClassificationInput) -> ClassificationResult:
        start = time.perf_counter()
        category, injected = rules_category(inp.claim_type, inp.description)
        result = ClassificationResult(
            category=category,
            severity=rules_severity(inp.claimed_amount, inp.idv, inp.description),
            confidence=0.5 if category == "OTHER" else 0.8,
            source="rules",
            rationale="Keyword and amount rules.",
            injection_detected=injected,
            meta={"prompt_version": self.prompt.version},
        )
        if self.llm is not None:
            result = self._refine(inp, result)
        result.latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return result

    def _refine(
        self, inp: ClassificationInput, rules: ClassificationResult
    ) -> ClassificationResult:
        content = [
            {
                "type": "text",
                "text": (
                    f"Selected claim type: {inp.claim_type}\n"
                    f"Claimed amount (INR): {inp.claimed_amount}\n"
                    f"Insured declared value (INR): {inp.idv}\n\n"
                    + untrusted("claim_description", inp.description)
                ),
            }
        ]
        try:
            response = self.llm.complete_json(self.prompt.system, content, LLM_SCHEMA, 1024)
            parsed = _LLMOutput.model_validate(response.data)
        except (LLMUnavailable, ValidationError) as exc:
            rules.source = "rules_fallback"
            rules.meta["fallback_reason"] = getattr(exc, "reason", "invalid_output")
            return rules
        return ClassificationResult(
            category=parsed.category,
            severity=parsed.severity,
            confidence=parsed.confidence,
            source="llm",
            rationale=parsed.rationale,
            model=response.model,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cost_usd=cost_usd(response, self.settings),
            injection_detected=rules.injection_detected,
            meta=rules.meta,
        )


def harness_predict(case_input: dict) -> dict:
    """Entry point for tests/ai-evals. Rules only unless EVAL_LIVE=1."""
    live = os.environ.get("EVAL_LIVE") == "1"
    settings = LLMSettings(llm_enabled=live)
    agent = ClaimClassificationAgent(build_llm_client(settings), settings)
    result = agent.classify(ClassificationInput.model_validate(case_input))
    return {
        "output": {"category": result.category, "severity": result.severity},
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "model": result.model,
    }
