import pytest
from django.contrib.auth.models import Permission
from django.db import IntegrityError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.engagement.models import ContentReport
from apps.engagement.services import ContentReportDecisionError, decide_content_report
from apps.observations.models import Observation


pytestmark = pytest.mark.django_db


def grant(user, *codes):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codes))
    return user.__class__.objects.get(pk=user.pk)


def report(owner, reporter, category):
    observation = Observation.objects.create(owner=owner, category=category, title='Reported', description='Details.', observed_at=timezone.now(), status=Observation.Status.VERIFIED)
    return ContentReport.objects.create(reporter=reporter, observation=observation, reason='spam', details='Private report.')


def queue_url(): return reverse('engagement:moderator-report-queue')
def detail_url(item): return reverse('engagement:moderator-report-detail', kwargs={'pk': item.pk})


def test_moderation_access_queue_and_detail_isolation(client, owner, expert, category):
    item = report(owner, expert, category)
    assert client.get(queue_url()).status_code == 302
    client.force_login(expert)
    assert client.get(queue_url()).status_code == client.get(detail_url(item)).status_code == 403
    moderator = grant(owner, 'manage_content_reports')
    client.force_login(moderator)
    assert client.get(queue_url()).status_code == client.get(detail_url(item)).status_code == 200
    assert 'Private report.' not in client.get(reverse('observations:public-detail', kwargs={'pk': item.observation_id})).content.decode()


def test_resolve_dismiss_hide_and_visibility_permission(client, owner, expert, category):
    item = report(owner, expert, category)
    moderator = grant(owner, 'manage_content_reports', 'moderate_observation_visibility')
    client.force_login(moderator)
    response = client.post(detail_url(item), {'decision': 'resolved', 'hide_observation': 'on'})
    item.refresh_from_db(); item.observation.refresh_from_db()
    assert response.status_code == 302
    assert (item.status, item.resolver_id, item.observation.is_hidden) == ('resolved', moderator.pk, True)
    assert client.get(reverse('observations:public-detail', kwargs={'pk': item.observation_id})).status_code == 404
    second = report(expert, owner, category)
    assert client.post(detail_url(second), {'decision': 'dismissed'}).status_code == 302
    second.refresh_from_db(); assert second.status == 'dismissed'


def test_missing_visibility_permission_stale_and_forged_decisions(client, owner, expert, category):
    item = report(owner, expert, category)
    moderator = grant(owner, 'manage_content_reports')
    client.force_login(moderator)
    denied = client.post(detail_url(item), {'decision': 'resolved', 'hide_observation': 'on', 'resolver': expert.pk})
    item.refresh_from_db(); assert denied.status_code == 200 and item.status == 'open' and item.resolver_id is None
    assert client.post(detail_url(item), {'decision': 'resolved', 'status': 'dismissed'}).status_code == 302
    with pytest.raises(ContentReportDecisionError):
        decide_content_report(report_id=item.pk, actor=moderator, decision='dismissed')


def test_dismissal_cannot_hide_observation(client, owner, expert, category):
    item = report(owner, expert, category)
    moderator = grant(owner, 'manage_content_reports', 'moderate_observation_visibility')
    client.force_login(moderator)
    response = client.post(detail_url(item), {'decision': 'dismissed', 'hide_observation': 'on'})
    item.refresh_from_db(); item.observation.refresh_from_db()
    assert response.status_code == 200
    assert 'Only resolved reports may hide an observation.' in response.content.decode()
    assert item.status == 'open' and item.resolver_id is None and item.observation.is_hidden is False
    with pytest.raises(ContentReportDecisionError):
        decide_content_report(report_id=item.pk, actor=moderator, decision='dismissed', hide_observation=True)


def test_decision_get_csrf_and_rollback_preserve_related_records(owner, expert, category, monkeypatch):
    item = report(owner, expert, category)
    moderator = grant(owner, 'manage_content_reports', 'moderate_observation_visibility')
    client = Client(enforce_csrf_checks=True); client.force_login(moderator)
    assert client.get(detail_url(item)).status_code == 200
    assert client.post(detail_url(item), {'decision': 'resolved'}).status_code == 403
    client.get(detail_url(item)); token = client.cookies['csrftoken'].value
    monkeypatch.setattr(ContentReport, 'save', lambda *args, **kwargs: (_ for _ in ()).throw(IntegrityError('fail')))
    with pytest.raises(IntegrityError):
        decide_content_report(report_id=item.pk, actor=moderator, decision='resolved', hide_observation=True)
    item.refresh_from_db(); item.observation.refresh_from_db()
    assert item.status == 'open' and item.observation.is_hidden is False
