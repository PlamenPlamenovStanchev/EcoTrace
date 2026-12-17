import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.intelligence.models import IntelligenceAnalysis
from apps.observations.models import Observation


def grant_expert(user):
    user.user_permissions.add(*Permission.objects.filter(codename__in=(
        'access_review_queue', 'decide_observation_verification',
    )))


def assign(observation, expert):
    observation.assigned_expert = expert
    observation.status = Observation.Status.UNDER_REVIEW
    observation.save(update_fields=['assigned_expert', 'status'])


@pytest.mark.django_db
def test_expert_start_and_review_use_identifier_only_tasks(client, observation, expert, monkeypatch):
    grant_expert(expert); assign(observation, expert)
    calls = []
    monkeypatch.setattr('apps.observations.views.start_intelligence_analysis_task.delay', lambda *args: calls.append(args))
    client.force_login(expert)
    original = (observation.status, observation.description, observation.updated_at)
    response = client.post(reverse('observations:intelligence-start', args=[observation.pk]))
    assert response.status_code == 302 and calls == [(observation.pk,)]
    analysis = IntelligenceAnalysis.objects.create(observation=observation, status='review_required', draft_report='safe report', citations=[{'source': 'safe', 'excerpt': 'safe evidence'}], agent_trace=[{'agent': 'report', 'status': 'completed'}], usage={'provider_calls': 3}, limitations=['expert review required'])
    response = client.get(reverse('observations:intelligence-detail', args=[observation.pk, analysis.workflow_id]))
    assert response.status_code == 200 and b'safe report' in response.content
    observation.refresh_from_db()
    assert (observation.status, observation.description, observation.updated_at) == original


@pytest.mark.django_db
def test_non_experts_and_foreign_workflows_are_denied(client, observation, expert, owner):
    grant_expert(expert); assign(observation, expert)
    analysis = IntelligenceAnalysis.objects.create(observation=observation, status='review_required')
    detail = reverse('observations:intelligence-detail', args=[observation.pk, analysis.workflow_id])
    assert client.get(detail).status_code in (302, 403)
    client.force_login(owner)
    assert client.get(detail).status_code in (302, 403)
    client.force_login(expert)
    foreign_observation = Observation.objects.create(owner=owner, category=observation.category, title='Other', description='Other', observed_at=observation.observed_at)
    foreign = IntelligenceAnalysis.objects.create(observation=foreign_observation, status='review_required')
    assert client.get(reverse('observations:intelligence-detail', args=[observation.pk, foreign.workflow_id])).status_code == 404


@pytest.mark.django_db
def test_actions_are_safe_and_second_revision_is_rejected(client, observation, expert, monkeypatch):
    grant_expert(expert); assign(observation, expert)
    analysis = IntelligenceAnalysis.objects.create(observation=observation, status='review_required')
    calls = []
    monkeypatch.setattr('apps.observations.views.resume_intelligence_analysis_task.delay', lambda *args: calls.append(args))
    client.force_login(expert)
    action = reverse('observations:intelligence-decision', args=[observation.pk, analysis.workflow_id])
    assert client.post(action, {'decision': 'approve', 'feedback': 'ignored'}).status_code == 302
    assert calls == [(str(analysis.workflow_id), 'approve')]
    rejected = IntelligenceAnalysis.objects.create(observation=observation, status='review_required')
    reject_action = reverse('observations:intelligence-decision', args=[observation.pk, rejected.workflow_id])
    assert client.post(reject_action, {'decision': 'reject'}).status_code == 302
    assert calls[-1] == (str(rejected.workflow_id), 'reject')
    revision = IntelligenceAnalysis.objects.create(observation=observation, status='review_required')
    revision_action = reverse('observations:intelligence-decision', args=[observation.pk, revision.workflow_id])
    assert client.post(revision_action, {'decision': 'revise', 'feedback': 'do not persist this'}).status_code == 302
    assert calls[-1] == (str(revision.workflow_id), 'revise')
    revision.resume_state = {'revisions': 1}; revision.save(update_fields=['resume_state'])
    response = client.post(revision_action, {'decision': 'revise', 'feedback': 'do not persist this'})
    assert response.status_code == 400
    assert all('do not persist this' not in repr(call) for call in calls)


@pytest.mark.django_db
def test_intelligence_page_renders_only_safe_persisted_fields(client, observation, expert):
    grant_expert(expert); assign(observation, expert)
    observation.description = 'private prompt https://private.example.test 42.1234, -71.5678'
    observation.save(update_fields=['description'])
    analysis = IntelligenceAnalysis.objects.create(observation=observation, status='review_required', draft_report='safe report', citations=[], agent_trace=[], usage={}, limitations=[])
    client.force_login(expert)
    response = client.get(reverse('observations:intelligence-detail', args=[observation.pk, analysis.workflow_id]))
    assert response.status_code == 200
    assert b'private prompt' not in response.content
    assert b'private.example.test' not in response.content
    assert b'42.1234' not in response.content
