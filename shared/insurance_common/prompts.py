"""Loads versioned prompts from an agent's prompt.md (single source for code and evals)."""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

_VERSION = re.compile(r"^version:\s*(\d+)\s*$", re.MULTILINE)
_SYSTEM = re.compile(r"## System prompt\s*\n+```text\n(.*?)\n```", re.DOTALL)


@dataclass(frozen=True)
class Prompt:
    version: int
    system: str


@cache
def load_prompt(path: Path) -> Prompt:
    text = Path(path).read_text(encoding="utf-8")
    version, system = _VERSION.search(text), _SYSTEM.search(text)
    if not version or not system:
        raise ValueError(f"{path} must contain 'version: N' and a '## System prompt' text block")
    return Prompt(version=int(version.group(1)), system=system.group(1).strip())
