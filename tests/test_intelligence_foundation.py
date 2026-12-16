from pathlib import Path

import pytest

from apps.intelligence.configuration import IntelligenceConfiguration
from apps.intelligence.contracts import ObservationAnalysisInput
from apps.intelligence.graph import build_graph_plan
from apps.intelligence.openrouter import OpenRouterAdapter, OpenRouterUnavailable
from apps.intelligence.retrieval import retrieve_evidence
from apps.intelligence.service import ObservationIntelligenceService
from apps.intelligence.state import SIX_AGENT_ORDER, create_initial_state
from apps.intelligence.tools import calculate_completeness, validate_retrieval_request


def configuration(*, enabled=False):
    return IntelligenceConfiguration(
        enabled=enabled,
        knowledge_base_path=Path(__file__).resolve().parent / 'synthetic-knowledge-base',
        model='openrouter/test-model' if enabled else '',
        timeout_seconds=10,
        max_tokens=400,
        max_steps=12,
        max_tool_calls=8,
    )


def test_disabled_feature_returns_without_external_execution():
    result = ObservationIntelligenceService(configuration()).analyze(
        ObservationAnalysisInput(description='Foam observed downstream.', category='Water')
    )

    assert result.status == 'disabled'
    assert result.diagnostic_code == 'FEATURE_DISABLED'
    assert result.human_review_required is True


def test_disabled_openrouter_adapter_never_opens_a_connection():
    opened = False

    def forbidden_opener(*args, **kwargs):
        nonlocal opened
        opened = True
        raise AssertionError('network access must not occur')

    adapter = OpenRouterAdapter(configuration=configuration(), api_key='test-key', opener=forbidden_opener)

    with pytest.raises(OpenRouterUnavailable, match='feature_disabled'):
        adapter.complete('Summarize this untrusted text.')

    assert opened is False


def test_deterministic_completeness_matches_reference_contract():
    assert calculate_completeness(3, 4) == {
        'valid': 3,
        'planned': 4,
        'completeness_percent': 75.0,
    }
    with pytest.raises(ValueError):
        calculate_completeness(5, 4)


def test_contract_rejects_unsupported_version_and_partial_counts():
    with pytest.raises(ValueError):
        ObservationAnalysisInput(description='Observed.', category='Water', contract_version='v2')
    with pytest.raises(ValueError):
        ObservationAnalysisInput(description='Observed.', category='Water', valid_samples=1)


def test_configuration_rejects_relative_knowledge_base_path():
    with pytest.raises(ValueError, match='KNOWLEDGE_BASE_PATH'):
        IntelligenceConfiguration(
            enabled=False,
            knowledge_base_path=Path('relative-knowledge-base'),
            model='',
            timeout_seconds=10,
            max_tokens=400,
            max_steps=12,
            max_tool_calls=8,
        ).validate()


def test_state_preserves_six_roles_and_human_review_boundary():
    state = create_initial_state('Observed foam.', max_steps=12, max_tool_calls=8)

    assert SIX_AGENT_ORDER == (
        'orchestrator', 'environmental_research', 'classification',
        'evidence_review', 'report', 'vision',
    )
    assert state['human_review_required'] is True
    assert state['approval_status'] == 'pending'
    assert build_graph_plan(configuration(enabled=True)).human_review_required is True


def test_retrieval_request_limits_are_deterministic():
    assert validate_retrieval_request(' river pollution ', 4) == ('river pollution', 4)
    with pytest.raises(ValueError):
        validate_retrieval_request('question', 9)


def test_retrieval_boundary_rejects_an_unbounded_adapter_response():
    class UnboundedRetriever:
        def retrieve(self, query, *, top_k):
            return ['not an evidence contract'] * (top_k + 1)

    with pytest.raises(ValueError, match='evidence limit'):
        retrieve_evidence(UnboundedRetriever(), 'river pollution', top_k=1)
