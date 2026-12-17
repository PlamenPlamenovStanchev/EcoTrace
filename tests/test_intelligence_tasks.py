from pathlib import Path

import pytest

from apps.intelligence.configuration import IntelligenceConfiguration
from apps.intelligence.contracts import EvidenceItem
from apps.intelligence.models import IntelligenceAnalysis
from apps.intelligence.repository import IntelligenceAnalysisRepository, StaleAnalysisTransition
from apps.intelligence.runtime import LexicalRetriever
from apps.intelligence.service import ObservationIntelligenceService
from apps.intelligence.tasks import (
    resume_intelligence_analysis_task,
    start_intelligence_analysis_task,
)


class Provider:
    def __init__(self, fail=False): self.fail, self.calls = fail, 0
    def complete(self, role, prompt, *, max_tokens):
        self.calls += 1
        if self.fail: raise RuntimeError('provider payload must never be stored')
        return 'safe report'


def config(enabled=True):
    return IntelligenceConfiguration(enabled, Path('/tmp/knowledge'), 'synthetic/model' if enabled else '', 10, 400, 12, 8)


def bridge(provider=None, enabled=True):
    return ObservationIntelligenceService(config(enabled), provider=provider, retriever=LexicalRetriever((EvidenceItem('source', 'evidence'),)))


@pytest.mark.django_db
def test_start_task_serializes_only_observation_identifier(monkeypatch, observation):
    monkeypatch.setattr('apps.intelligence.tasks.build_intelligence_service', lambda: bridge(Provider()))
    signature = start_intelligence_analysis_task.signature(args=(observation.pk,))
    assert signature.args == (observation.pk,)
    assert observation.description not in repr(signature.args)
    result = start_intelligence_analysis_task.run(observation.pk)
    assert set(result) == {'status', 'workflow_id', 'diagnostic_code'}
    assert start_intelligence_analysis_task.run(observation.pk) == result


@pytest.mark.django_db
def test_duplicate_terminal_resume_is_idempotent_and_stale_transition_is_rejected(monkeypatch, observation):
    monkeypatch.setattr('apps.intelligence.tasks.build_intelligence_service', lambda: bridge(Provider()))
    started_output = bridge(Provider()).start(observation.pk)
    started = {'workflow_id': started_output.workflow_id}
    first = resume_intelligence_analysis_task.run(started['workflow_id'], 'approve')
    assert resume_intelligence_analysis_task.run(started['workflow_id'], 'approve') == first
    with pytest.raises(StaleAnalysisTransition):
        IntelligenceAnalysisRepository().transition(started['workflow_id'], expected='review_required', target='rejected')


@pytest.mark.django_db
def test_failure_disabled_revision_limit_and_observation_unchanged(monkeypatch, observation):
    original = (observation.description, observation.status, observation.updated_at)
    monkeypatch.setattr('apps.intelligence.tasks.build_intelligence_service', lambda: bridge(Provider(fail=True)))
    failed = start_intelligence_analysis_task.run(observation.pk)
    analysis = IntelligenceAnalysis.objects.get(workflow_id=failed['workflow_id'])
    assert failed['diagnostic_code'] == 'ANALYSIS_EXECUTION_FAILED'
    assert 'provider payload' not in repr(analysis)
    monkeypatch.setattr('apps.intelligence.tasks.build_intelligence_service', lambda: bridge(Provider()))
    started_output = bridge(Provider()).start(observation.pk)
    started = {'workflow_id': started_output.workflow_id}
    assert resume_intelligence_analysis_task.run(started['workflow_id'], 'revise')['status'] == 'needs_expert_review'
    with pytest.raises(Exception, match='REVISION_LIMIT'):
        resume_intelligence_analysis_task.run(started['workflow_id'], 'revise')
    monkeypatch.setattr('apps.intelligence.tasks.build_intelligence_service', lambda: bridge(enabled=False))
    assert start_intelligence_analysis_task.run(observation.pk)['status'] == 'disabled'
    observation.refresh_from_db()
    assert (observation.description, observation.status, observation.updated_at) == original


def test_resume_task_accepts_only_uuid_and_allowlisted_decision():
    with pytest.raises(ValueError, match='workflow_id'):
        resume_intelligence_analysis_task.run('not-a-uuid', 'approve')
    with pytest.raises(ValueError, match='decision'):
        resume_intelligence_analysis_task.run('00000000-0000-0000-0000-000000000001', 'raw description')
