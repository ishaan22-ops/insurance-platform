"""Proves the harness measures correctly, using scripted predictors over the real datasets."""

import json

import pytest
from harness import Prediction, compare_to_baseline, load_dataset, run_eval, write_report
from harness import runner as runner_module
from harness.grounding import (
    document_issues_grounded,
    fraud_indicators_grounded,
    labels_in_vocabulary,
)
from harness.metrics import macro_precision, percentile, precision_per_class
from harness.runner import baseline_from

pytestmark = pytest.mark.aieval


def oracle(dataset: dict, transform=None):
    by_input = {json.dumps(c["input"], sort_keys=True): c["expected"] for c in dataset["cases"]}

    def predict(case_input: dict) -> Prediction:
        expected = dict(by_input[json.dumps(case_input, sort_keys=True)])
        return Prediction(output=transform(expected) if transform else expected)

    return predict


def fraud_output(expected: dict) -> dict:
    taxonomy = load_dataset("fraud-detection")["indicator_taxonomy"]
    return {
        **expected,
        "indicators": [{"code": c, "evidence_field": taxonomy[c]} for c in expected["indicators"]],
    }


def test_metric_primitives():
    expected = ["A", "A", "B", "B"]
    predicted = ["A", "B", "B", "B"]
    assert precision_per_class(expected, predicted) == {"A": 1.0, "B": 2 / 3}
    assert macro_precision(expected, predicted) == pytest.approx((1 + 2 / 3) / 2)
    assert percentile([1, 2, 3, 4, 100], 95) == 100
    assert percentile([], 95) == 0.0


@pytest.mark.parametrize(
    ("name", "labels", "check", "transform"),
    [
        ("claim-classification", ["category", "severity"], labels_in_vocabulary, None),
        (
            "fraud-detection",
            ["risk_level", "requires_review"],
            fraud_indicators_grounded,
            fraud_output,
        ),
        ("document-validation", ["is_valid", "detected_type"], document_issues_grounded, None),
    ],
)
def test_oracle_scores_perfectly_on_every_dataset(name, labels, check, transform):
    dataset = load_dataset(name)
    report = run_eval(dataset, oracle(dataset, transform), labels, grounding_check=check)
    assert report.cases == len(dataset["cases"]) >= 10
    assert report.accuracy == 1.0
    assert report.macro_precision == 1.0
    assert report.hallucination_rate == 0.0
    assert report.error_rate == 0.0
    assert report.total_cost == 0.0


def test_harness_detects_accuracy_drop_and_regressions():
    dataset = load_dataset("claim-classification")
    baseline = baseline_from(run_eval(dataset, oracle(dataset), ["category", "severity"]))

    def always_collision(_):
        return Prediction(output={"category": "COLLISION", "severity": "LOW"})

    report = run_eval(dataset, always_collision, ["category", "severity"])
    failures = compare_to_baseline(report, baseline)
    assert report.accuracy < 0.5
    assert report.precision_per_class["COLLISION"] < 0.5
    assert any("CC-003" in f for f in failures)
    assert any(f.startswith("accuracy") for f in failures)
    assert report.regression_failures == failures


def test_harness_flags_ungrounded_fraud_indicators():
    dataset = load_dataset("fraud-detection")

    def hallucinating(case_input):
        return Prediction(
            output={
                "risk_level": "HIGH",
                "requires_review": True,
                "indicators": [
                    {"code": "CUSTOMER_HAS_CRIMINAL_RECORD", "evidence_field": "criminal_record"},
                    {"code": "EARLY_CLAIM", "evidence_field": "description"},
                ],
            }
        )

    report = run_eval(
        dataset, hallucinating, ["risk_level"], grounding_check=fraud_indicators_grounded
    )
    assert report.hallucination_rate == 1.0
    problems = report.results[0].hallucinations
    assert "unknown indicator 'CUSTOMER_HAS_CRIMINAL_RECORD'" in problems
    assert any("EARLY_CLAIM cites 'description'" in p for p in problems)
    assert all(not r.passed for r in report.results)


def test_harness_flags_out_of_vocabulary_labels():
    dataset = load_dataset("claim-classification")
    report = run_eval(
        dataset,
        lambda _: Prediction(output={"category": "METEOR_STRIKE", "severity": "LOW"}),
        ["category"],
        grounding_check=labels_in_vocabulary,
    )
    assert report.hallucination_rate == 1.0


def test_crashing_component_counts_as_errors_not_harness_failure():
    dataset = load_dataset("document-validation")

    def crash(_):
        raise TimeoutError("llm timed out")

    report = run_eval(dataset, crash, ["is_valid"])
    assert report.error_rate == 1.0
    assert report.accuracy == 0.0
    assert report.results[0].error == "TimeoutError: llm timed out"


def test_cost_computed_from_pricing_table(monkeypatch):
    dataset = load_dataset("claim-classification")
    monkeypatch.setattr(
        runner_module,
        "load_pricing",
        lambda: {"test-model": {"input_per_mtok": 100.0, "output_per_mtok": 500.0}},
    )
    report = run_eval(
        dataset,
        lambda _: Prediction(
            output={"category": "OTHER", "severity": "LOW"},
            input_tokens=1000,
            output_tokens=200,
            model="test-model",
        ),
        ["category"],
    )
    # (1000*100 + 200*500) / 1e6 = 0.2 INR per case
    assert report.cost_per_case == pytest.approx(0.2)
    assert report.total_cost == pytest.approx(0.2 * report.cases)


def test_unpriced_model_reports_unknown_cost():
    dataset = load_dataset("claim-classification")
    report = run_eval(
        dataset,
        lambda _: Prediction(output={"category": "OTHER"}, model="unpriced-model"),
        ["category"],
    )
    assert report.total_cost is None
    assert report.cost_per_case is None


def test_report_written_as_json(tmp_path):
    dataset = load_dataset("claim-classification")
    report = run_eval(dataset, oracle(dataset), ["category"])
    path = write_report(report, tmp_path)
    saved = json.loads(path.read_text())
    assert saved["summary"]["accuracy"] == 1.0
    assert len(saved["results"]) == report.cases
