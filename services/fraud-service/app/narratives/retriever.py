"""Assessment-time retrieval of similar narratives (BR-FRS-14, 16)."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from app.agents.fraud_detection import SimilarClaim
from app.narratives.sanitize import sanitize
from app.narratives.store import CachedIndex
from app.narratives.vectorizer import VERSION, cosine, vectorize
from insurance_common.prompt_safety import screen

logger = logging.getLogger(__name__)

MAX_TOP_K = 5


@dataclass
class RetrievalResult:
    status: str  # disabled | skipped | ok | empty | unavailable
    vectorizer_version: str | None = None
    candidates: list[SimilarClaim] = field(default_factory=list)


class NarrativeRetriever:
    def __init__(
        self,
        index: CachedIndex,
        customers_of: Callable[[list[str]], dict[str, str]],
        top_k: int = MAX_TOP_K,
        min_similarity: float = 0.85,
        version: str = VERSION,
    ) -> None:
        self.index = index
        self.customers_of = customers_of
        self.top_k = min(top_k, MAX_TOP_K)
        self.min_similarity = min_similarity
        self.version = version

    def retrieve(self, claim_id: str, customer_id: str, description: str) -> RetrievalResult:
        query_text = sanitize(description).text
        if query_text is None:
            return RetrievalResult("skipped", self.version)
        try:
            entries = self.index.entries(self.version)
            query = vectorize(query_text).as_dict()
            scored = [
                (score, entry)
                for entry in entries
                if entry.claim_id != claim_id
                and entry.vectorizer_version == self.version
                and (score := cosine(query, entry.vector)) >= self.min_similarity
            ]
            scored.sort(key=lambda pair: (-pair[0], pair[1].claim_id))
            top = scored[: self.top_k]
            owners = self.customers_of([entry.claim_id for _, entry in top]) if top else {}
        except Exception as exc:  # any failure degrades to "no similar claims"
            logger.warning(
                "narrative retrieval unavailable",
                extra={"claim_id": claim_id, "error": type(exc).__name__},
            )
            return RetrievalResult("unavailable", self.version)

        candidates = [
            SimilarClaim(
                ref=f"S{rank}",  # opaque and per prompt: never a claim id
                narrative=screen(entry.narrative)[0],  # stored text was screened; screen again
                claim_type=entry.claim_type,
                similarity_score=score,
                same_customer=owners.get(entry.claim_id) == customer_id,
                outcome=entry.outcome,
            )
            for rank, (score, entry) in enumerate(top, start=1)
        ]
        return RetrievalResult("ok" if candidates else "empty", self.version, candidates)
