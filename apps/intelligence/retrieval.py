"""Evidence retrieval boundary; no ChromaDB dependency or startup initialization."""

from __future__ import annotations

from typing import Protocol, Sequence

from .contracts import EvidenceItem
from .tools import validate_retrieval_request


class EvidenceRetriever(Protocol):
    """A future allowlisted corpus adapter must implement this explicit boundary."""

    def retrieve(self, query: str, *, top_k: int) -> Sequence[EvidenceItem]: ...


def retrieve_evidence(retriever: EvidenceRetriever, query: str, *, top_k: int = 4) -> tuple[EvidenceItem, ...]:
    """Retrieve bounded evidence; callers must treat all returned text as untrusted."""
    normalized_query, bounded_top_k = validate_retrieval_request(query, top_k)
    evidence = tuple(retriever.retrieve(normalized_query, top_k=bounded_top_k))
    if len(evidence) > bounded_top_k:
        raise ValueError('retriever exceeded the requested evidence limit.')
    return evidence
