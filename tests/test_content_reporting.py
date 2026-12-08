import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.engagement.models import ContentReport
from apps.engagement.services import ContentReportNotAllowed, create_content_report
from apps.observations.models import Observation


pytestmark = pytest.mark.django_db


def public_observation(owner, category, **overrides):
    values = {
        'owner': owner, 'category': category, 'title': 'Public observation',
        'description': 'Public details.', 'observed_at': timezone.now(),
        'status': Observation.Status.VERIFIED,
    }
    values.update(overrides)
    return Observation.objects.create(**values)


def report_url(observation):
    return reverse('engagement:content-report-create', kwargs={'observation_pk': observation.pk})


def test_authenticated_report_creation_validation_and_prg(client, owner, expert, category):
    observation = public_observation(expert, category)
    client.force_login(owner)
    invalid = client.post(report_url(observation), {'reason': '', 'details': 'x'})
    assert invalid.status_code == 200 and not ContentReport.objects.exists()
    response = client.post(report_url(observation), {'reason': 'spam', 'details': '  Needs review.  '})
    report = ContentReport.objects.get()
    assert response.status_code == 302
    assert (report.reporter_id, report.observation_id, report.reason, report.details, report.status, report.resolver_id) == (
        owner.pk, observation.pk, 'spam', 'Needs review.', ContentReport.Status.OPEN, None,
    )


def test_report_requires_authentication_and_public_visibility(client, owner, expert, category):
    public = public_observation(expert, category)
    assert client.get(report_url(public)).status_code == 302
    client.force_login(owner)
    for observation in (
        public_observation(expert, category, status=Observation.Status.SUBMITTED),
        public_observation(expert, category, is_hidden=True),
        public_observation(expert, category, status=Observation.Status.ARCHIVED),
    ):
        assert client.get(report_url(observation)).status_code == 404
        assert client.post(report_url(observation), {'reason': 'spam'}).status_code == 404


def test_duplicate_open_report_and_forged_fields_are_rejected(client, owner, expert, category):
    observation = public_observation(expert, category)
    client.force_login(owner)
    payload = {
        'reason': 'abuse', 'details': 'Unsafe content.', 'reporter': expert.pk,
        'observation': 999999, 'status': ContentReport.Status.RESOLVED, 'resolver': expert.pk,
    }
    assert client.post(report_url(observation), payload).status_code == 302
    report = ContentReport.objects.get()
    assert (report.reporter_id, report.observation_id, report.status, report.resolver_id) == (
        owner.pk, observation.pk, ContentReport.Status.OPEN, None,
    )
    duplicate = client.post(report_url(observation), {'reason': 'other'})
    assert duplicate.status_code == 200
    assert ContentReport.objects.count() == 1
    assert 'already have an open report' in duplicate.content.decode()


def test_report_get_is_safe_and_post_requires_csrf(owner, expert, category):
    observation = public_observation(expert, category)
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)
    assert client.get(report_url(observation)).status_code == 200
    assert not ContentReport.objects.exists()
    assert client.post(report_url(observation), {'reason': 'spam'}).status_code == 403
    token = client.cookies['csrftoken'].value
    assert client.post(report_url(observation), {'reason': 'spam'}, HTTP_X_CSRFTOKEN=token).status_code == 302


def test_stale_visibility_is_rechecked_and_reports_never_leak_publicly(client, owner, expert, category):
    observation = public_observation(expert, category)
    observation.is_hidden = True
    observation.save(update_fields=['is_hidden'])
    with pytest.raises(ContentReportNotAllowed):
        create_content_report(observation_id=observation.pk, reporter=owner, reason='spam', details='Private report.')
    public = public_observation(expert, category)
    ContentReport.objects.create(reporter=owner, observation=public, reason='other', details='Private report details.')
    content = client.get(reverse('observations:public-detail', kwargs={'pk': public.pk})).content.decode()
    assert 'Private report details.' not in content
    assert owner.username not in content
