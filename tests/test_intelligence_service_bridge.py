from pathlib import Path

import pytest

from apps.intelligence.configuration import IntelligenceConfiguration
from apps.intelligence.contracts import EvidenceItem
from apps.intelligence.models import IntelligenceAnalysis
from apps.intelligence.runtime import LexicalRetriever, RuntimeLimitExceeded
from apps.intelligence.service import ObservationIntelligenceService


def config(enabled=True):
    return IntelligenceConfiguration(enabled, Path('/tmp/knowledge'), 'synthetic/model' if enabled else '', 10, 400, 12, 8)


class Provider:
    def __init__(self): self.calls = []
    def complete(self, role, prompt, *, max_tokens):
        self.calls.append((role, prompt, max_tokens)); return 'synthetic report'


def service(provider=None, enabled=True):
    return ObservationIntelligenceService(config(enabled), provider=provider, retriever=LexicalRetriever((EvidenceItem('synthetic', 'evidence', 'doc', 1),)))


@pytest.mark.django_db
def test_start_persists_observation_fk_and_does_not_mutate_observation(observation):
    provider = Provider()
    before = (observation.description, observation.status, observation.updated_at)
    result = service(provider).start(observation.pk)
    analysis = IntelligenceAnalysis.objects.get(workflow_id=result.workflow_id)
    observation.refresh_from_db()
    assert result.status == 'needs_expert_review'
    assert analysis.observation_id == observation.pk
    assert (observation.description, observation.status, observation.updated_at) == before
    assert provider.calls and analysis.status == IntelligenceAnalysis.Status.REVIEW_REQUIRED


@pytest.mark.django_db
def test_invalid_observation_fails_safely_and_disabled_mode_touches_no_provider():
    provider = Provider()
    assert service(provider).start(999999).diagnostic_code == 'OBSERVATION_NOT_FOUND'
    assert service(provider, enabled=False).start(999999).status == 'disabled'
    assert provider.calls == []


@pytest.mark.django_db
def test_raw_description_never_reaches_persisted_analysis(observation):
    raw = 'Email sample@example.test and visit https://private.example.test.'
    observation.description = raw
    observation.save(update_fields=['description'])
    result = service(Provider()).start(observation.pk)
    analysis = IntelligenceAnalysis.objects.get(workflow_id=result.workflow_id)
    assert raw not in repr(analysis.draft_report)
    assert 'sample@example.test' not in repr(analysis.citations)
    assert 'https://private.example.test' not in repr(analysis.agent_trace)


@pytest.mark.django_db
def test_reconstructed_approve_reject_revise_and_second_revision_rejected(observation):
    provider = Provider()
    started = service(provider).start(observation.pk)
    assert ObservationIntelligenceService(config(True)).resume(started.workflow_id, 'approve').status == 'approved'
    rejected = service(provider).start(observation.pk)
    assert ObservationIntelligenceService(config(True)).resume(rejected.workflow_id, 'reject').status == 'rejected'
    revised = service(provider).start(observation.pk)
    rebuilt = service(provider)
    assert rebuilt.resume(revised.workflow_id, 'revise').status == 'needs_expert_review'
    with pytest.raises(RuntimeLimitExceeded, match='REVISION_LIMIT'):
        ObservationIntelligenceService(config(True)).resume(revised.workflow_id, 'revise')
