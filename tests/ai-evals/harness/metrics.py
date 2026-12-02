"""Metric primitives for AI component evaluation (skill.md §12, fraud-ai-engineer criteria)."""

from __future__ import annotations

import statistics
from collections import Counter
from dataclasses import asdict, dataclass, field


def accuracy(expected: list, predicted: list) -> float:
    if not expected:
        return 0.0
    return sum(e == p for e, p in zip(expected, predicted, strict=True)) / len(expected)


def precision_per_class(expected: list, predicted: list) -> dict[str, float]:
    """precision(c) = TP(c) / predicted-as-c. Classes never predicted are omitted."""
    predicted_counts = Counter(predicted)
    true_positives = Counter(p for e, p in zip(expected, predicted, strict=True) if e == p)
    return {str(c): true_positives[c] / n for c, n in predicted_counts.items() if c is not None}


def macro_precision(expected: list, predicted: list) -> float:
    per_class = precision_per_class(expected, predicted)
    return statistics.fmean(per_class.values()) if per_class else 0.0


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(pct / 100 * len(ordered) + 0.5) - 1))
    return ordered[index]


@dataclass
class CaseResult:
    case_id: str
    passed: bool
    expected: dict
    predicted: dict | None
    latency_ms: float
    cost: float | None
    hallucinations: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class EvalReport:
    component: str
    dataset_version: int
    cases: int
    accuracy: float
    macro_precision: float
    precision_per_class: dict[str, float]
    latency_p50_ms: float
    latency_p95_ms: float
    hallucination_rate: float
    error_rate: float
    total_cost: float | None
    cost_per_case: float | None
    results: list[CaseResult]
    regression_failures: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        data = asdict(self)
        data.pop("results")
        data["failed_cases"] = [r.case_id for r in self.results if not r.passed]
        return data
