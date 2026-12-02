"""Local hashed n-gram vectorizer (skill.md §12.1, ADR-014).

Deterministic and offline: no model download, no outbound call. It matches reused wording and
story templates, not paraphrases. Changing anything here changes the vectors, so bump VERSION and
re-index (ADR-015 keeps each version under its own blob prefix).
"""

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise

VERSION = "hng-v1"
DIMENSIONS = 1 << 18

_WORD = re.compile(r"[a-z0-9]+")
# Feature groups and their weights: whole words, word pairs, and 4-character shingles. Shingles
# keep a match when a word is misspelt or inflected; pairs reward reused phrasing.
_WEIGHTS = {"w": 1.0, "b": 1.0, "c": 0.5}


@dataclass(frozen=True)
class SparseVector:
    indices: tuple[int, ...]
    values: tuple[float, ...]

    def as_dict(self) -> dict[int, float]:
        return dict(zip(self.indices, self.values, strict=True))


def _bucket(feature: str) -> int:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % DIMENSIONS


def _features(text: str) -> Counter[str]:
    words = _WORD.findall(text.lower())
    features: Counter[str] = Counter()
    for word in words:
        features[f"w:{word}"] += 1
        padded = f" {word} "
        for i in range(max(1, len(padded) - 3)):
            features[f"c:{padded[i : i + 4]}"] += 1
    for first, second in pairwise(words):
        features[f"b:{first} {second}"] += 1
    return features


def vectorize(text: str) -> SparseVector:
    """Sublinear TF per feature, group-weighted, hashed into DIMENSIONS buckets, L2-normalised."""
    buckets: dict[int, float] = {}
    for feature, count in _features(text).items():
        weight = _WEIGHTS[feature[0]] * (1.0 + math.log(count))
        index = _bucket(feature)
        buckets[index] = buckets.get(index, 0.0) + weight
    norm = math.sqrt(sum(v * v for v in buckets.values()))
    if norm == 0:
        return SparseVector((), ())
    ordered = sorted(buckets.items())
    return SparseVector(tuple(i for i, _ in ordered), tuple(round(v / norm, 6) for _, v in ordered))


def cosine(query: dict[int, float], other: SparseVector) -> float:
    """Both vectors are unit length, so the dot product is the cosine."""
    score = sum(query.get(i, 0.0) * v for i, v in zip(other.indices, other.values, strict=True))
    return round(min(1.0, max(0.0, score)), 4)
