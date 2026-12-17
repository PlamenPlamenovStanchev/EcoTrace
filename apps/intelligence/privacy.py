"""Deterministic local privacy screening for provider-bound intelligence text."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import re


class PrivacyOutcome(StrEnum):
    SAFE = 'safe'
    REDACTED = 'locally_redacted'
    BLOCKED = 'blocked_expert_review_required'


@dataclass(frozen=True)
class PrivacyScreeningResult:
    """Safe screening metadata; it never retains blocked source text."""

    outcome: PrivacyOutcome
    provider_text: str | None
    finding_types: tuple[str, ...] = ()


_BLOCKING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        'identifier',
        re.compile(
            r'\b(?:case|reference|account|passport|licen[cs]e|national)\s*(?:id|number|no\.?)?\s*[:#-]?\s*[a-z0-9][a-z0-9-]{7,}\b',
            re.IGNORECASE,
        ),
    ),
    (
        'direct_address',
        re.compile(
            r'\b\d{1,5}\s+(?:[a-z][a-z.-]*\s+){0,3}(?:street|st\.?|road|rd\.?|avenue|ave\.?|boulevard|blvd\.?|lane|ln\.?|drive|dr\.?|court|ct\.?|place|pl\.?|square|sq\.?)\b',
            re.IGNORECASE,
        ),
    ),
)

_REDACTION_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        'coordinate',
        re.compile(r'(?<!\w)[+-]?(?:90|[0-8]?\d)\.\d+,\s*[+-]?(?:180|1[0-7]\d|[0-9]?\d)\.\d+(?!\w)'),
        '[REDACTED_COORDINATE]',
    ),
    (
        'email',
        re.compile(r'\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b', re.IGNORECASE),
        '[REDACTED_EMAIL]',
    ),
    (
        'phone',
        re.compile(r'(?<!\w)(?:\+?\d[\d(). -]{5,}\d)(?!\w)'),
        '[REDACTED_PHONE]',
    ),
    (
        'url',
        re.compile(r'\bhttps?://[^\s<>]+', re.IGNORECASE),
        '[REDACTED_URL]',
    ),
)


def screen_provider_text(text: str) -> PrivacyScreeningResult:
    """Return safe provider text or a non-disclosing expert-review outcome.

    Pattern matching is deliberately narrow and deterministic.  It reduces known
    disclosure paths but is not a guarantee of anonymity.
    """
    blocked_types = tuple(name for name, pattern in _BLOCKING_PATTERNS if pattern.search(text))
    if blocked_types:
        return PrivacyScreeningResult(PrivacyOutcome.BLOCKED, None, blocked_types)

    provider_text = text
    finding_types: list[str] = []
    for name, pattern, replacement in _REDACTION_PATTERNS:
        if pattern.search(provider_text):
            finding_types.append(name)
            provider_text = pattern.sub(replacement, provider_text)

    outcome = PrivacyOutcome.REDACTED if finding_types else PrivacyOutcome.SAFE
    return PrivacyScreeningResult(outcome, provider_text, tuple(finding_types))
