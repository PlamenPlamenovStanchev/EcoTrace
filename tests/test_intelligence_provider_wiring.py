from pathlib import Path

import pytest

from apps.intelligence.configuration import IntelligenceConfiguration
from apps.intelligence.contracts import EvidenceItem
from apps.intelligence.models import IntelligenceAnalysis
from apps.intelligence.openrouter import OpenRouterUnavailable
from apps.intelligence.runtime import LexicalRetriever
from apps.intelligence.service import ObservationIntelligenceService
from apps.intelligence.tasks import build_intelligence_service, start_intelligence_analysis_task


class Provider:
    def __init__(self, error=None): self.error, self.calls = error, 0
    def complete(self, role, prompt, *, max_tokens):
        self.calls += 1
        if self.error: raise self.error
        return 'safe provider report'


def config():
    return IntelligenceConfiguration(True, Path('/tmp/knowledge'), 'synthetic/model', 10, 400, 12, 8)


@pytest.mark.django_db
def test_missing_key_fails_closed_and_disabled_constructs_no_provider(settings, observation, monkeypatch):
    settings.INTELLIGENCE_ENABLED = False
    assert build_intelligence_service().start(observation.pk).status == 'disabled'
    settings.INTELLIGENCE_ENABLED = True
    settings.INTELLIGENCE_OPENROUTER_MODEL = 'synthetic/model'
    settings.INTELLIGENCE_OPENROUTER_API_KEY = ''
    result = build_intelligence_service().start(observation.pk)
    assert result.diagnostic_code == 'RUNTIME_DEPENDENCY_UNAVAILABLE'


@pytest.mark.django_db
def test_enabled_factory_is_lazy_and_fake_provider_runs_bounded_graph(settings, observation, monkeypatch):
    settings.INTELLIGENCE_ENABLED = True
    settings.INTELLIGENCE_OPENROUTER_MODEL = 'synthetic/model'
    settings.INTELLIGENCE_OPENROUTER_API_KEY = 'test-key'
    provider = Provider()
    monkeypatch.setattr('apps.intelligence.tasks.OpenRouterAdapter', lambda configuration, api_key: provider)
    result = build_intelligence_service().start(observation.pk)
    assert result.status == 'needs_expert_review'
    assert provider.calls == 3
    assert result.usage['provider_calls'] <= 4


@pytest.mark.django_db
def test_provider_failure_persists_safe_code_without_observation_mutation(observation):
    before = (observation.description, observation.status, observation.updated_at)
    bridge = ObservationIntelligenceService(config(), provider=Provider(OpenRouterUnavailable('secret exception body')), retriever=LexicalRetriever((EvidenceItem('safe', 'safe'),)))
    result = bridge.start(observation.pk)
    analysis = IntelligenceAnalysis.objects.get(workflow_id=result.workflow_id)
    observation.refresh_from_db()
    assert result.diagnostic_code == 'PROVIDER_UNAVAILABLE'
    assert 'secret exception body' not in repr(analysis)
    assert (observation.description, observation.status, observation.updated_at) == before


def test_intelligence_tasks_have_no_automatic_retries():
    assert not getattr(start_intelligence_analysis_task, 'autoretry_for', ())
