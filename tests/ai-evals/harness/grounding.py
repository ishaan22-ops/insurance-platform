"""Hallucination checks: every AI claim must be supported by the input or an allowed vocabulary."""


def labels_in_vocabulary(
    case_input: dict, expected: dict, output: dict, dataset: dict
) -> list[str]:
    """Any label outside the dataset's declared label set is a hallucinated label."""
    problems = []
    for key, allowed in dataset.get("labels", {}).items():
        if key in output and output[key] not in allowed:
            problems.append(f"{key}={output[key]!r} not in allowed labels")
    return problems


def fraud_indicators_grounded(
    case_input: dict, expected: dict, output: dict, dataset: dict
) -> list[str]:
    """Each indicator must be a known code AND cite the input field the taxonomy ties it to."""
    problems = labels_in_vocabulary(case_input, expected, output, dataset)
    taxonomy = dataset["indicator_taxonomy"]
    for indicator in output.get("indicators", []):
        code = indicator.get("code")
        if code not in taxonomy:
            problems.append(f"unknown indicator {code!r}")
        elif indicator.get("evidence_field") != taxonomy[code]:
            problems.append(
                f"{code} cites {indicator.get('evidence_field')!r}, not {taxonomy[code]}"
            )
        elif taxonomy[code] not in case_input:
            problems.append(f"{code} cites a field absent from the input")
    return problems


def document_issues_grounded(
    case_input: dict, expected: dict, output: dict, dataset: dict
) -> list[str]:
    problems = labels_in_vocabulary(case_input, expected, output, dataset)
    allowed = set(dataset["issue_codes"])
    problems += [f"unknown issue code {i!r}" for i in output.get("issues", []) if i not in allowed]
    return problems
