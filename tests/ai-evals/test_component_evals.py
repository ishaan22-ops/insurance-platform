"""Quality gates for the three AI components (fraud-ai-engineer review criteria).

Each agent module exposes `harness_predict(case_input: dict) -> dict` returning
`{"output": {...}, "input_tokens": int, "output_tokens": int, "model": str | None}`.
In CI they run against the deterministic rules path; set EVAL_LIVE=1 to include the LLM.
"""

import importlib
from pathlib import Path

import pytest
from harness import Prediction, compare_to_baseline, load_dataset, run_eval, write_report
from harness.grounding import (
    document_issues_grounded,
    fraud_indicators_grounded,
    labels_in_vocabulary,
)
from harness.runner import load_baseline
from service_loader import SERVICES, load_service

pytestmark = pytest.mark.aieval

GATES = {"accuracy": 0.85, "macro_precision": 0.80, "hallucination_rate": 0.0, "p95_ms": 5000}

COMPONENTS = [
    (
        "claim-classification",
        "fraud-service",
        "app.agents.claim_classification",
        ["category", "severity"],
        labels_in_vocabulary,
    ),
    (
        "fraud-detection",
        "fraud-service",
        "app.agents.fraud_detection",
        ["risk_level", "requires_review"],
        fraud_indicators_grounded,
    ),
    (
        "document-validation",
        "document-service",
        "app.agents.document_validation",
        ["is_valid", "detected_type"],
        document_issues_grounded,
    ),
]


def load_agent(service: str, module: str):
    if not (SERVICES / service / Path(*module.split(".")) / "__init__.py").exists():
        pytest.skip(f"{module} in {service} not implemented yet (Phase 7)")
    load_service(service)
    return importlib.import_module(module)


@pytest.mark.parametrize(
    ("name", "service", "module", "labels", "check"), COMPONENTS, ids=[c[0] for c in COMPONENTS]
)
def test_component_meets_quality_gates(name, service, module, labels, check):
    agent = load_agent(service, module)

    def predict(case_input: dict) -> Prediction:
        return Prediction(**agent.harness_predict(case_input))

    report = run_eval(load_dataset(name), predict, labels, grounding_check=check)
    baseline = load_baseline(name)
    regressions = compare_to_baseline(report, baseline) if baseline else []
    write_report(report)

    assert report.error_rate == 0.0, [r.error for r in report.results if r.error]
    assert report.accuracy >= GATES["accuracy"], report.summary()
    assert report.macro_precision >= GATES["macro_precision"], report.summary()
    assert report.hallucination_rate <= GATES["hallucination_rate"], [
        (r.case_id, r.hallucinations) for r in report.results if r.hallucinations
    ]
    assert report.latency_p95_ms <= GATES["p95_ms"]
    assert not regressions, regressions
