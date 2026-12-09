from django.contrib.auth.models import Permission
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

import pytest

from apps.engagement.models import ContentReport
from apps.engagement.services import create_content_report, decide_content_report
from apps.notifications.models import Notification
from apps.observations.models import Category, Observation
from apps.observations.services import archive_observation


pytestmark = pytest.mark.django_db


def public_observation(owner, category, **overrides):
    values = {
        'owner': owner,
        'category': category,
        'title': 'Public observation',
        'description': 'Public details.',
        'observed_at': timezone.now(),
        'status': Observation.Status.VERIFIED,
        'latitude': '42.700000',
        'longitude': '23.300000',
    }
    values.update(overrides)
    return Observation.objects.create(**values)


def public_urls(observation):
    return {
        'list': reverse('v1:observation-list'),
        'detail': reverse('v1:observation-detail', kwargs={'pk': observation.pk}),
        'map': reverse('v1:map-observation-list'),
        'statistics': reverse('v1:public-statistics'),
    }


def test_sensitive_observation_is_public_for_non_geographic_endpoints_only(client, owner):
    category = Category.objects.create(
        name='Sensitive wildlife',
        slug='sensitive-wildlife',
        sensitive_location=True,
    )
    observation = public_observation(owner, category)
    urls = public_urls(observation)

    listing = client.get(urls['list']).json()
    detail = client.get(urls['detail']).json()
    mapped = client.get(urls['map']).json()
    statistics = client.get(urls['statistics']).json()

    assert listing['results'][0]['id'] == detail['id'] == observation.pk
    assert detail['latitude'] is detail['longitude'] is detail['region_label'] is None
    assert detail['location_protected'] is True
    assert mapped['features'] == []
    assert statistics['total_observations'] == 1
    assert statistics['by_category'] == [{'category': 'Sensitive wildlife', 'count': 1}]


def test_archival_service_revokes_visibility_across_all_public_api_endpoints(client, owner, category):
    observation = public_observation(owner, category)
    urls = public_urls(observation)

    archive_observation(observation_id=observation.pk, actor=owner)

    assert client.get(urls['list']).json()['results'] == []
    assert client.get(urls['detail']).status_code == 404
    assert client.get(urls['map']).json()['features'] == []
    assert client.get(urls['statistics']).json()['total_observations'] == 0


def test_moderation_service_revokes_visibility_across_all_public_api_endpoints(
    client, owner, expert, category,
):
    observation = public_observation(expert, category)
    report = create_content_report(
        observation_id=observation.pk,
        reporter=owner,
        reason=ContentReport.Reason.SPAM,
        details='Needs moderation.',
    )
    expert.user_permissions.add(
        Permission.objects.get(codename='manage_content_reports'),
        Permission.objects.get(codename='moderate_observation_visibility'),
    )
    urls = public_urls(observation)

    decide_content_report(
        report_id=report.pk,
        actor=expert,
        decision=ContentReport.Status.RESOLVED,
        hide_observation=True,
    )

    assert client.get(urls['list']).json()['results'] == []
    assert client.get(urls['detail']).status_code == 404
    assert client.get(urls['map']).json()['features'] == []
    assert client.get(urls['statistics']).json()['total_observations'] == 0


def test_private_statistics_are_user_scoped_never_cached_and_immutable_via_api(
    client, owner, expert, category,
):
    mine = public_observation(owner, category)
    public_observation(expert, category, title='Expert observation')
    Notification.objects.create(
        recipient=owner,
        kind=Notification.Kind.OBSERVATION_VERIFIED,
        message='Owner only.',
        deduplication_key='owner-only',
    )
    client.force_login(owner)
    url = reverse('v1:my-statistics')

    response = client.get(url, {'user': expert.pk})
    mutation = client.patch(url, {'status': Observation.Status.ARCHIVED}, content_type='application/json')

    assert response.json()['total_observations'] == 1
    assert response.json()['unread_notifications'] == 1
    assert 'private' in response['Cache-Control']
    assert 'no-store' in response['Cache-Control']
    assert mutation.status_code == 405
    mine.refresh_from_db()
    assert mine.status == Observation.Status.VERIFIED


def test_map_cap_limits_the_database_query_and_preserves_truncation(client, owner, category):
    Observation.objects.bulk_create(
        [
            Observation(
                owner=owner,
                category=category,
                title=f'Mapped {index}',
                description='Map details.',
                observed_at=timezone.now(),
                status=Observation.Status.VERIFIED,
                latitude='42.700000',
                longitude='23.300000',
            )
            for index in range(501)
        ]
    )
    url = reverse('v1:map-observation-list')

    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)

    assert response.status_code == 200
    assert response.json()['metadata'] == {'limit': 500, 'returned': 500, 'truncated': True}
    assert any('LIMIT 501' in query['sql'].upper() for query in queries.captured_queries)
