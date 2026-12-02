"""SDD gate: every scenario in services/<name>/specs/test-scenarios.md must have a test.

A scenario `CS-TC-07` is satisfied by any test function named `test_cs_tc_07_*` in the
service's tests or in the root tests/ (contract, performance).

Usage: python scripts/check_traceability.py [service ...]   (default: every service with specs)
Exit code 1 if any scenario is untested.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = re.compile(r"^\|\s*([A-Z]{2,4}-TC-\d+)\s*\|", re.MULTILINE)
TEST_FN = re.compile(r"def (test_[a-z]{2,4}_tc_\d+)_", re.MULTILINE)


def scenarios(service: Path) -> list[str]:
    spec = service / "specs" / "test-scenarios.md"
    return SCENARIO.findall(spec.read_text(encoding="utf-8")) if spec.exists() else []


def tested_ids(paths: list[Path]) -> set[str]:
    found = set()
    for base in paths:
        for file in base.rglob("test_*.py"):
            for name in TEST_FN.findall(file.read_text(encoding="utf-8")):
                found.add(name.removeprefix("test_").upper().replace("_", "-"))
    return found


def main(names: list[str]) -> int:
    services = [ROOT / "services" / n for n in names] or sorted(
        p for p in (ROOT / "services").iterdir() if (p / "specs" / "test-scenarios.md").exists()
    )
    failed = False
    for service in services:
        ids = scenarios(service)
        covered = tested_ids([service / "tests", ROOT / "tests"])
        missing = [i for i in ids if i not in covered]
        status = "OK" if not missing else "MISSING " + ", ".join(missing)
        print(f"{service.name}: {len(ids) - len(missing)}/{len(ids)} scenarios tested - {status}")
        failed |= bool(missing)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
