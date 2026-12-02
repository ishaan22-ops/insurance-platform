"""Records the current AI eval results as the regression baseline (tests/ai-evals/baselines).

Run after an intentional, reviewed change to an agent, prompt or dataset:
    python scripts/update_eval_baselines.py
CI compares every run against these files and fails on any regression.
"""

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tests" / "ai-evals")]

from harness import Prediction, load_dataset, run_eval  # noqa: E402
from harness.grounding import (  # noqa: E402
    document_issues_grounded,
    fraud_indicators_grounded,
    labels_in_vocabulary,
)
from harness.runner import BASELINES, baseline_from  # noqa: E402
from service_loader import load_service  # noqa: E402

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


def main() -> None:
    BASELINES.mkdir(parents=True, exist_ok=True)
    for name, service, module, labels, check in COMPONENTS:
        load_service(service)
        agent = importlib.import_module(module)
        report = run_eval(
            load_dataset(name), lambda i, a=agent: Prediction(**a.harness_predict(i)), labels, check
        )
        baseline = baseline_from(report)
        path = BASELINES / f"{name}.json"
        path.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
        passing = len(baseline["passing_cases"])
        print(f"{name}: accuracy {report.accuracy}, {passing} passing -> {path.name}")


if __name__ == "__main__":
    main()
