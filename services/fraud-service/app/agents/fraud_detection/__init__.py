"""Fraud Detection Agent (see agent.md)."""

from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.claim_classification import rules_category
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

PROMPT_PATH = Path(__file__).with_name("prompt.md")

# code -> (evidence field, weight). Must match agent.md and the evaluation dataset taxonomy.
TAXONOMY: dict[str, tuple[str, float]] = {
    "EARLY_CLAIM": ("policy_age_days", 0.50),
    "HIGH_CLAIM_FREQUENCY": ("prior_claims_12m", 0.40),
    "AMOUNT_NEAR_IDV": ("claimed_amount", 0.45),
    "AMOUNT_JUST_BELOW_FIR_THRESHOLD": ("claimed_amount", 0.40),
    "LATE_REPORTING": ("days_to_report", 0.50),
    "MISSING_FIR": ("fir_number", 0.40),
    "NIGHT_INCIDENT_NO_WITNESS": ("incident_hour", 0.45),
    "DESCRIPTION_MISMATCH": ("description", 0.45),
    "DUPLICATE_DOCUMENT": ("duplicate_document_count", 0.75),
    "PROMPT_INJECTION_ATTEMPT": ("description", 0.50),
    # LLM-only, and only when retrieval supplied a candidate above the threshold (BR-FRS-15).
    "NARRATIVE_REUSE": ("similarity_score", 0.45),
}
LLM_CODES = ["DESCRIPTION_MISMATCH", "PROMPT_INJECTION_ATTEMPT", "NARRATIVE_REUSE"]
DEFAULT_REUSE_MIN_SIMILARITY = 0.85
# A run of this many words copied from a similar claim's text means the explanation quotes it.
QUOTE_WORDS = 6

FIR_THRESHOLD = Decimal("50000")
NEAR_THRESHOLD = Decimal("45000")
# Categories a description may legitimately have for each selected claim type.
COMPATIBLE = {
    "OWN_DAMAGE": {"COLLISION", "VANDALISM", "NATURAL_CALAMITY", "GLASS", "OTHER"},
    "THEFT": {"THEFT"},
    "FIRE": {"FIRE"},
    "NATURAL_CALAMITY": {"NATURAL_CALAMITY"},
    "GLASS": {"GLASS", "COLLISION"},
    "THIRD_PARTY": {"THIRD_PARTY", "COLLISION"},
}


class SimilarClaim(BaseModel):
    """One retrieved candidate as the agent sees it (BR-FRS-14): no claim or customer ids."""

    ref: str
    narrative: str  # sanitized, untrusted
    claim_type: str
    similarity_score: float = Field(ge=0, le=1)
    same_customer: bool
    outcome: str | None = None  # APPROVED | REJECTED | None; context only, not a fraud label


class FraudInput(BaseModel):
    claim_type: str
    claimed_amount: Decimal
    idv: Decimal
    policy_age_days: int
    prior_claims_12m: int = 0
    days_to_report: int = 0
    fir_number: str | None = None
    incident_hour: int | None = Field(default=None, ge=0, le=23)
    witnesses: int | None = None
    duplicate_document_count: int = 0
    description: str
    classified_category: str | None = None  # from the Claim Classification Agent, if run
    similar_claims: list[SimilarClaim] = Field(default_factory=list)  # BR-FRS-14


@dataclass(frozen=True)
class Indicator:
    code: str
    evidence_field: str
    detail: str


@dataclass
class FraudResult:
    risk_score: float
    risk_level: str
    requires_review: bool
    indicators: list[Indicator]
    source: str
    explanation: str
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    rejected_indicators: int = 0
    meta: dict = field(default_factory=dict)


class _LLMIndicator(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Literal["DESCRIPTION_MISMATCH", "PROMPT_INJECTION_ATTEMPT", "NARRATIVE_REUSE"]
    evidence_field: str
    detail: str = Field(max_length=300)
    candidate_ref: str | None = None


class _LLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    indicators: list[_LLMIndicator]
    explanation: str = Field(max_length=2000)


LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "indicators": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "enum": LLM_CODES},
                    "evidence_field": {
                        "type": "string",
                        "enum": ["description", "similarity_score"],
                    },
                    "detail": {"type": "string"},
                    "candidate_ref": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                },
                "required": ["code", "evidence_field", "detail", "candidate_ref"],
                "additionalProperties": False,
            },
        },
        "explanation": {"type": "string"},
    },
    "required": ["indicators", "explanation"],
    "additionalProperties": False,
}


def _ind(code: str, detail: str) -> Indicator:
    return Indicator(code, TAXONOMY[code][0], detail)


def rule_indicators(inp: FraudInput) -> list[Indicator]:
    found: list[Indicator] = []
    amount, idv = inp.claimed_amount, inp.idv
    if inp.policy_age_days < 15:
        found.append(_ind("EARLY_CLAIM", f"incident {inp.policy_age_days} days after cover began"))
    if inp.prior_claims_12m >= 2:
        found.append(
            _ind("HIGH_CLAIM_FREQUENCY", f"{inp.prior_claims_12m} other claims in 12 months")
        )
    if idv > 0 and amount >= idv * Decimal("0.9"):
        found.append(_ind("AMOUNT_NEAR_IDV", f"claimed {amount} of IDV {idv}"))
    if NEAR_THRESHOLD <= amount < FIR_THRESHOLD:
        found.append(
            _ind("AMOUNT_JUST_BELOW_FIR_THRESHOLD", f"claimed {amount}, FIR needed above 50000")
        )
    if inp.days_to_report > 7:
        found.append(_ind("LATE_REPORTING", f"reported {inp.days_to_report} days after incident"))
    fir_needed = inp.claim_type == "THEFT" or amount > FIR_THRESHOLD
    if fir_needed and not inp.fir_number:
        found.append(_ind("MISSING_FIR", "FIR required but not provided"))
    night = inp.incident_hour is not None and (inp.incident_hour >= 22 or inp.incident_hour < 5)
    if night and inp.witnesses == 0 and inp.claim_type in {"OWN_DAMAGE", "THIRD_PARTY"}:
        found.append(
            _ind("NIGHT_INCIDENT_NO_WITNESS", f"at {inp.incident_hour}:00 with no witnesses")
        )
    category = inp.classified_category or rules_category(inp.claim_type, inp.description)[0]
    if category not in COMPATIBLE.get(inp.claim_type, {category}):
        found.append(
            _ind("DESCRIPTION_MISMATCH", f"described as {category}, filed as {inp.claim_type}")
        )
    if inp.duplicate_document_count >= 1:
        found.append(
            _ind(
                "DUPLICATE_DOCUMENT",
                f"{inp.duplicate_document_count} documents reused from other claims",
            )
        )
    if screen(inp.description)[1]:
        found.append(_ind("PROMPT_INJECTION_ATTEMPT", "description addresses the reviewing system"))
    return found


def score(indicators: list[Indicator]) -> float:
    survival = math.prod(1 - TAXONOMY[i.code][1] for i in indicators)
    return round(1 - survival, 3)


def level(risk_score: float) -> str:
    return "HIGH" if risk_score >= 0.70 else "MEDIUM" if risk_score >= 0.30 else "LOW"


class FraudDetectionAgent:
    def __init__(
        self,
        llm: LLMClient | None = None,
        settings: LLMSettings | None = None,
        amount_threshold: Decimal = Decimal("100000"),
        score_threshold: float = 0.70,
        reuse_min_similarity: float = DEFAULT_REUSE_MIN_SIMILARITY,
    ) -> None:
        self.llm = llm
        self.settings = settings or LLMSettings()
        self.amount_threshold = amount_threshold
        self.score_threshold = score_threshold
        self.reuse_min_similarity = reuse_min_similarity
        self.prompt = load_prompt(PROMPT_PATH)

    @property
    def uses_llm(self) -> bool:
        return self.llm is not None

    def assess(self, inp: FraudInput) -> FraudResult:
        start = time.perf_counter()
        indicators = rule_indicators(inp)
        result = self._result(inp, indicators, "rules", self._rules_explanation(indicators))
        if self.llm is not None:
            result = self._refine(inp, indicators, result)
        result.meta["prompt_version"] = self.prompt.version
        result.latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return result

    def _result(self, inp: FraudInput, indicators, source: str, explanation: str) -> FraudResult:
        risk = score(indicators)
        return FraudResult(
            risk_score=risk,
            risk_level=level(risk),
            # BR-FRD-01
            requires_review=inp.claimed_amount > self.amount_threshold
            or risk >= self.score_threshold,
            indicators=indicators,
            source=source,
            explanation=explanation,
        )

    @staticmethod
    def _rules_explanation(indicators: list[Indicator]) -> str:
        if not indicators:
            return "No rule-based fraud indicators were raised."
        return "Rule indicators: " + "; ".join(f"{i.code} ({i.detail})" for i in indicators) + "."

    def _refine(
        self, inp: FraudInput, rules: list[Indicator], fallback: FraudResult
    ) -> FraudResult:
        facts = inp.model_dump(
            mode="json", exclude={"description", "classified_category", "similar_claims"}
        )
        content = [
            {
                "type": "text",
                "text": (
                    f"Claim facts (JSON): {json.dumps(facts, sort_keys=True)}\n"
                    f"Rule indicators already raised: {[i.code for i in rules] or 'none'}\n\n"
                    + untrusted("claim_description", inp.description)
                    + "\n\n"
                    + _similar_claims_block(inp.similar_claims)
                ),
            }
        ]
        try:
            response = self.llm.complete_json(self.prompt.system, content, LLM_SCHEMA, 1500)
            parsed = _LLMOutput.model_validate(response.data)
        except (LLMUnavailable, ValidationError) as exc:
            fallback.source = "rules_fallback"
            fallback.meta["fallback_reason"] = getattr(exc, "reason", "invalid_output")
            return fallback

        candidates = {c.ref: c for c in inp.similar_claims}
        have = {i.code for i in rules}
        added, rejected = [], 0
        for item in parsed.indicators:
            if item.evidence_field != TAXONOMY[item.code][0]:  # hallucination guard
                rejected += 1
            elif item.code == "NARRATIVE_REUSE":
                indicator = self._narrative_reuse(item, candidates, have)
                if indicator is None:
                    rejected += 1
                else:
                    added.append(indicator)
                    have.add(item.code)
            elif item.code not in have:
                added.append(Indicator(item.code, item.evidence_field, item.detail))
                have.add(item.code)
        explanation = parsed.explanation
        if _quotes_similar_claim(explanation, inp):
            # Another claim's text must not end up in this assessment (skill.md §12.1).
            explanation = self._rules_explanation(rules + added)
        result = self._result(inp, rules + added, "llm", explanation)
        result.model = response.model
        result.input_tokens = response.input_tokens
        result.output_tokens = response.output_tokens
        result.cost_usd = cost_usd(response, self.settings)
        result.rejected_indicators = rejected
        return result

    def _narrative_reuse(
        self, item: _LLMIndicator, candidates: dict[str, SimilarClaim], have: set[str]
    ) -> Indicator | None:
        """BR-FRS-15: must cite a supplied candidate at or above the threshold; at most one."""
        candidate = candidates.get(item.candidate_ref or "")
        if (
            candidate is None
            or candidate.similarity_score < self.reuse_min_similarity
            or "NARRATIVE_REUSE" in have
        ):
            return None
        # The detail is generated here, never from the model, so no candidate text is stored.
        owner = "the same customer" if candidate.same_customer else "a different customer"
        return Indicator(
            "NARRATIVE_REUSE",
            "similarity_score",
            f"description closely matches an earlier claim by {owner} "
            f"(similarity {candidate.similarity_score:.2f})",
        )


def _similar_claims_block(similar: list[SimilarClaim]) -> str:
    if not similar:
        return "<similar_claims>\nnone\n</similar_claims>"
    parts = [
        f"[{c.ref}] similarity={c.similarity_score:.2f} claim_type={c.claim_type} "
        f"same_customer={str(c.same_customer).lower()} outcome={c.outcome or 'unknown'}\n"
        + screen(c.narrative)[0]
        for c in similar
    ]
    # Retrieved narratives were written by other customers: untrusted, like the description.
    return untrusted("similar_claims", "\n\n".join(parts))


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {tuple(words[i : i + QUOTE_WORDS]) for i in range(len(words) - QUOTE_WORDS + 1)}


def _quotes_similar_claim(explanation: str, inp: FraudInput) -> bool:
    if not inp.similar_claims:
        return False
    quoted = _shingles(explanation) - _shingles(inp.description)
    return any(quoted & _shingles(c.narrative) for c in inp.similar_claims)


def harness_predict(case_input: dict) -> dict:
    """Entry point for tests/ai-evals. Rules only unless EVAL_LIVE=1."""
    live = os.environ.get("EVAL_LIVE") == "1"
    settings = LLMSettings(llm_enabled=live)
    agent = FraudDetectionAgent(build_llm_client(settings), settings)
    result = agent.assess(FraudInput.model_validate(case_input))
    return {
        "output": {
            "risk_level": result.risk_level,
            "requires_review": result.requires_review,
            "risk_score": result.risk_score,
            "indicators": [
                {"code": i.code, "evidence_field": i.evidence_field} for i in result.indicators
            ],
            "explanation": result.explanation,
        },
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "model": result.model,
    }
