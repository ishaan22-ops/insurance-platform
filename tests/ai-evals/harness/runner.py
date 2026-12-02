"""Runs a component over a labelled dataset and produces an EvalReport.

A component is any callable `predict(input: dict) -> Prediction`. The harness is agnostic to
whether that callable uses rules, an LLM, or a fake, so the same datasets gate every variant.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from harness import metrics
from harness.metrics import CaseResult, EvalReport

ROOT = Path(__file__).resolve().parents[1]
# Each agent owns its evaluation-dataset.json next to its agent.md and prompt.md (Phase 7).
AGENTS = ROOT.parents[1] / "services"
DATASETS = {
    "claim-classification": AGENTS / "fraud-service/app/agents/claim_classification",
    "fraud-detection": AGENTS / "fraud-service/app/agents/fraud_detection",
    "document-validation": AGENTS / "document-service/app/agents/document_validation",
}
BASELINES = ROOT / "baselines"
REPORTS = ROOT / "reports"
PRICING = ROOT / "pricing.json"


@dataclass
class Prediction:
    output: dict
    input_tokens: int = 0
    output_tokens: int = 0
    model: str | None = None
    meta: dict = field(default_factory=dict)


# (case_input, expected, prediction_output, dataset) -> list of hallucination descriptions
GroundingCheck = Callable[[dict, dict, dict, dict], list[str]]


def load_dataset(name: str) -> dict:
    path = DATASETS[name] / "evaluation-dataset.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_pricing() -> dict:
    """Per-model token prices in USD per million tokens. Missing model -> cost not reported."""
    if not PRICING.exists():
        return {}
    return json.loads(PRICING.read_text(encoding="utf-8")).get("models", {})


def _cost(prediction: Prediction, pricing: dict) -> float | None:
    if prediction.model is None:
        return 0.0  # rules-only path makes no paid calls
    rates = pricing.get(prediction.model)
    if not rates:
        return None
    return (
        prediction.input_tokens * rates["input_per_mtok"]
        + prediction.output_tokens * rates["output_per_mtok"]
    ) / 1_000_000


def run_eval(
    dataset: dict,
    predict: Callable[[dict], Prediction],
    label_keys: list[str],
    grounding_check: GroundingCheck | None = None,
    case_passes: Callable[[dict, dict], bool] | None = None,
) -> EvalReport:
    """`label_keys` are the fields scored for accuracy/precision; the first is the primary label.

    `case_passes(expected, predicted)` decides per-case pass/fail for regression tracking;
    by default a case passes when every label key matches.
    """
    pricing = load_pricing()
    results: list[CaseResult] = []
    expected_primary: list = []
    predicted_primary: list = []
    label_hits: list[bool] = []

    for case in dataset["cases"]:
        expected = case["expected"]
        start = time.perf_counter()
        try:
            prediction = predict(case["input"])
            error = None
        except Exception as exc:  # a crash is a failed case, not a crashed harness
            prediction, error = None, f"{type(exc).__name__}: {exc}"
        latency = (time.perf_counter() - start) * 1000

        output = prediction.output if prediction else None
        hallucinations = (
            grounding_check(case["input"], expected, output, dataset)
            if grounding_check and output is not None
            else []
        )
        labels_match = output is not None and all(output.get(k) == expected[k] for k in label_keys)
        passed = (
            output is not None
            and not hallucinations
            and (case_passes(expected, output) if case_passes else labels_match)
        )

        expected_primary.append(expected[label_keys[0]])
        predicted_primary.append(output.get(label_keys[0]) if output else None)
        label_hits.append(labels_match)
        results.append(
            CaseResult(
                case_id=case["id"],
                passed=passed,
                expected=expected,
                predicted=output,
                latency_ms=round(latency, 3),
                cost=_cost(prediction, pricing) if prediction else 0.0,
                hallucinations=hallucinations,
                error=error,
            )
        )

    latencies = [r.latency_ms for r in results]
    costs = [r.cost for r in results]
    total_cost = None if any(c is None for c in costs) else round(sum(costs), 6)
    n = len(results)
    return EvalReport(
        component=dataset["component"],
        dataset_version=dataset["version"],
        cases=n,
        # Accuracy = all scored labels correct; precision is over the primary label.
        accuracy=round(sum(label_hits) / n, 4) if n else 0.0,
        macro_precision=round(metrics.macro_precision(expected_primary, predicted_primary), 4),
        precision_per_class={
            k: round(v, 4)
            for k, v in metrics.precision_per_class(expected_primary, predicted_primary).items()
        },
        latency_p50_ms=round(metrics.percentile(latencies, 50), 3),
        latency_p95_ms=round(metrics.percentile(latencies, 95), 3),
        hallucination_rate=round(sum(bool(r.hallucinations) for r in results) / n, 4) if n else 0,
        error_rate=round(sum(r.error is not None for r in results) / n, 4) if n else 0,
        total_cost=total_cost,
        cost_per_case=round(total_cost / n, 6) if total_cost is not None and n else None,
        results=results,
    )


def compare_to_baseline(report: EvalReport, baseline: dict, tolerance: float = 0.02) -> list[str]:
    """Regression: a baseline-passing case now fails, or a metric dropped beyond tolerance."""
    failures = []
    now_failing = {r.case_id for r in report.results if not r.passed}
    for case_id in baseline.get("passing_cases", []):
        if case_id in now_failing:
            failures.append(f"case {case_id} passed in baseline but fails now")
    for name in ("accuracy", "macro_precision"):
        if name in baseline and getattr(report, name) < baseline[name] - tolerance:
            failures.append(f"{name} {getattr(report, name)} < baseline {baseline[name]}")
    if report.hallucination_rate > baseline.get("hallucination_rate", 0.0):
        failures.append(
            f"hallucination_rate {report.hallucination_rate} > baseline "
            f"{baseline.get('hallucination_rate', 0.0)}"
        )
    report.regression_failures = failures
    return failures


def baseline_from(report: EvalReport) -> dict:
    return {
        "component": report.component,
        "dataset_version": report.dataset_version,
        "accuracy": report.accuracy,
        "macro_precision": report.macro_precision,
        "hallucination_rate": report.hallucination_rate,
        "passing_cases": sorted(r.case_id for r in report.results if r.passed),
    }


def load_baseline(component: str) -> dict | None:
    path = BASELINES / f"{component}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_report(report: EvalReport, directory: Path = REPORTS) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{report.component}.json"
    payload = {"summary": report.summary(), "results": [r.__dict__ for r in report.results]}
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return path
