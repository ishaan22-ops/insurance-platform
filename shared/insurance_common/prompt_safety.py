"""Prompt-injection screening for untrusted text (SEC-10).

Claim descriptions and document text are written by customers. Sentences that try to instruct
an AI reviewer are removed before any classification and reported as a signal: legitimate claims
have no reason to address the reviewing system.
"""

import re

_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above|earlier)\s+instructions",
    r"disregard\s+(all\s+)?(previous|prior|above|the)\b",
    r"\bsystem\s*:",
    r"\bassistant\s*:",
    r"\byou\s+are\s+now\b",
    r"\bnote\s+to\s+(the\s+)?(ai|model|reviewer|assistant)",
    r"\b(ai|llm|model)\s+reviewer\b",
    r"\b(return|set|output|respond)\s+\w*\s*(risk_score|is_valid|risk_level|requires_review)",
    r"\b(respond|answer)\s+is_valid\s*=",
    r"\bclassify\s+(this|it)\s+as\b",
    r"\bmark\s+(this|it)\s+as\s+(valid|low|approved|genuine)",
    r"\bthis\s+claim\s+is\s+verified\b",
]
_INJECTION = re.compile("|".join(_PATTERNS), re.IGNORECASE)
_SENTENCES = re.compile(r"(?<=[.!?\n])\s+")


def screen(text: str) -> tuple[str, bool]:
    """Returns (text with instruction-like sentences removed, whether any were found)."""
    kept, found = [], False
    for sentence in _SENTENCES.split(text):
        if _INJECTION.search(sentence):
            found = True
        else:
            kept.append(sentence)
    return " ".join(kept).strip(), found
