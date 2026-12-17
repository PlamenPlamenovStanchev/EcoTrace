from pathlib import Path
import json

import pytest

from apps.intelligence.configuration import IntelligenceConfiguration
from apps.intelligence.openrouter import OpenRouterAdapter, PrivacyReviewRequired
from apps.intelligence.privacy import PrivacyOutcome, screen_provider_text


def configuration() -> IntelligenceConfiguration:
    return IntelligenceConfiguration(
        enabled=True,
        knowledge_base_path=Path(__file__).resolve().parent / 'synthetic-knowledge-base',
        model='openrouter/test-model',
        timeout_seconds=10,
        max_tokens=400,
        max_steps=12,
        max_tool_calls=8,
    )


@pytest.mark.parametrize(('text', 'finding', 'raw'), [
    ('Observed at -42.1234, -71.5678 after rainfall.', 'coordinate', '-42.1234, -71.5678'),
    ('Contact sample@example.test for follow-up.', 'email', 'sample@example.test'),
    ('Call +1 (555) 010-2345 after sampling.', 'phone', '+1 (555) 010-2345'),
    ('See https://example.test/evidence for context.', 'url', 'https://example.test/evidence'),
])
def test_redacts_supported_sensitive_values(text, finding, raw):
    result = screen_provider_text(text)

    assert result.outcome is PrivacyOutcome.REDACTED
    assert result.finding_types == (finding,)
    assert raw not in result.provider_text


@pytest.mark.parametrize(('text', 'finding', 'raw'), [
    ('Reference ID: AB-12345678 requires confirmation.', 'identifier', 'AB-12345678'),
    ('Material was left near 15 River Street.', 'direct_address', '15 River Street'),
])
def test_blocks_sensitive_values_that_require_expert_review(text, finding, raw):
    result = screen_provider_text(text)

    assert result.outcome is PrivacyOutcome.BLOCKED
    assert result.provider_text is None
    assert result.finding_types == (finding,)
    assert raw not in repr(result)


def test_safe_text_remains_usable_and_reasonable_boundaries_are_not_findings():
    text = 'Water quality report 2024 notes runoff near Route 5.'

    assert screen_provider_text(text) == screen_provider_text(text)
    assert screen_provider_text(text).outcome is PrivacyOutcome.SAFE
    assert screen_provider_text(text).provider_text == text


def test_multiple_findings_are_redacted_and_redaction_is_idempotent():
    text = 'Email sample@example.test or visit https://example.test at 42.1234, -71.5678.'
    first = screen_provider_text(text)
    second = screen_provider_text(first.provider_text)

    assert first.outcome is PrivacyOutcome.REDACTED
    assert first.finding_types == ('coordinate', 'email', 'url')
    assert all(raw not in first.provider_text for raw in ('sample@example.test', 'https://example.test', '42.1234, -71.5678'))
    assert second.outcome is PrivacyOutcome.SAFE
    assert second.provider_text == first.provider_text


def test_provider_receives_only_locally_redacted_text():
    sent_payloads = []

    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return b'{"choices": [{"message": {"content": "synthetic"}}]}'

    def opener(request, *, timeout):
        sent_payloads.append(json.loads(request.data.decode('utf-8')))
        return Response()

    raw = 'Send results to sample@example.test.'
    result = OpenRouterAdapter(configuration(), 'synthetic-key', opener).complete('report', raw, max_tokens=999)

    assert result == 'synthetic'
    assert len(sent_payloads) == 1
    assert raw not in sent_payloads[0]['messages'][0]['content']
    assert 'sample@example.test' not in sent_payloads[0]['messages'][0]['content']


def test_blocked_input_prevents_provider_call_and_does_not_disclose_input():
    calls = 0

    def forbidden_opener(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError('provider must not be called')

    raw = 'Reference ID: AB-12345678 requires confirmation.'
    adapter = OpenRouterAdapter(configuration(), 'synthetic-key', forbidden_opener)

    with pytest.raises(PrivacyReviewRequired) as raised:
        adapter.complete('report', raw, max_tokens=100)

    assert calls == 0
    assert raw not in str(raised.value)
