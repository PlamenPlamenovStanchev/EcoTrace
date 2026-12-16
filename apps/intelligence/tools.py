"""Deterministic tools reused from the reference architecture without LangChain."""

from __future__ import annotations


DEFAULT_TOP_K = 4
MAX_TOP_K = 8


def calculate_completeness(valid: int, planned: int) -> dict[str, int | float]:
    """Return a bounded, deterministic completeness percentage."""
    if any(not isinstance(value, int) or isinstance(value, bool) for value in (valid, planned)):
        raise ValueError('valid and planned must be integers.')
    if valid < 0 or planned < 0:
        raise ValueError('valid and planned must not be negative.')
    if planned == 0:
        raise ValueError('planned must be greater than zero.')
    if valid > planned:
        raise ValueError('valid must not exceed planned.')
    return {
        'valid': valid,
        'planned': planned,
        'completeness_percent': round(valid / planned * 100, 2),
    }


def validate_retrieval_request(query: str, top_k: int = DEFAULT_TOP_K) -> tuple[str, int]:
    """Validate an untrusted retrieval request before any future knowledge-base call."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError('query must be a non-empty string.')
    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= MAX_TOP_K:
        raise ValueError(f'top_k must be an integer from 1 to {MAX_TOP_K}.')
    return query.strip(), top_k
