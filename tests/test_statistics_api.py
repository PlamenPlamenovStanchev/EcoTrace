from datetime import date, datetime, time

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.engagement.models import Collection
from apps.notifications.models import Notification
from apps.observations.models import Category, Observation


pytestmark = pytest.mark.django_db


def public_url():
    return reverse('v1:public-statistics')


def mine_url():
    return reverse('v1:my-statistics')


def observed_at(year, month, day=1):
    return timezone.make_aware(datetime.combine(date(year, month, day), time.min))


def observation(owner, category, *, status=Observation.Status.VERIFIED, **overrides):
    values = {
        'owner': owner,
        'category': category,
        'title': 'Observation',
        'description': 'Observation details.',
        'observed_at': timezone.now(),
        'status': status,
    }
    values.update(overrides)
    return Observation.objects.create(**values)


def test_public_statistics_are_anonymous_and_only_aggregate_visible_observations(
    client, owner, category,
):
    sensitive = Category.objects.create(
        name='Sensitive wildlife',
        slug='sensitive-wildlife',
        sensitive_location=True,
    )
    observation(owner, category)
    observation(owner, sensitive, latitude='42.123456', longitude='23.654321')
    observation(owner, category, is_hidden=True)
    observation(owner, category, status=Observation.Status.ARCHIVED)
    observation(owner, category, status=Observation.Status.REJECTED)
    observation(owner, category, status=Observation.Status.SUBMITTED)
    observation(owner, category, status=Observation.Status.DRAFT)

    response = client.get(public_url())
    payload = response.json()

    assert response.status_code == 200
    assert payload['total_observations'] == 2
    assert payload['by_category'] == [
        {'category': 'Sensitive wildlife', 'count': 1},
        {'category': 'Water Pollution', 'count': 1},
    ]
    assert not {'latitude', 'longitude', 'owner', 'email', 'storage_key', 'rationale'}.intersection(payload)


def test_public_statistics_group_latest_twelve_calendar_months_and_zero_fill(
    client, owner, category, monkeypatch,
):
    monkeypatch.setattr('apps.api.views.timezone.localdate', lambda: date(2026, 1, 15))
    observation(owner, category, observed_at=observed_at(2025, 2))
    observation(owner, category, observed_at=observed_at(2025, 12))
    observation(owner, category, observed_at=observed_at(2026, 1))
    observation(owner, category, observed_at=observed_at(2025, 1))

    payload = client.get(public_url()).json()

    assert payload['by_month'] == [
        {'month': '2025-02', 'count': 1},
        *({'month': f'2025-{month:02d}', 'count': 0} for month in range(3, 12)),
        {'month': '2025-12', 'count': 1},
        {'month': '2026-01', 'count': 1},
    ]


def test_public_statistics_empty_database_has_stable_zero_results(client, monkeypatch):
    monkeypatch.setattr('apps.api.views.timezone.localdate', lambda: date(2026, 1, 15))

    payload = client.get(public_url()).json()

    assert payload['total_observations'] == 0
    assert payload['by_category'] == []
    assert payload['by_month'] == [
        {'month': '2025-02', 'count': 0},
        *({'month': f'2025-{month:02d}', 'count': 0} for month in range(3, 13)),
        {'month': '2026-01', 'count': 0},
    ]


def test_my_statistics_requires_login_and_is_strictly_owner_scoped(client, owner, expert, category):
    observation(owner, category, status=Observation.Status.DRAFT)
    observation(owner, category, status=Observation.Status.VERIFIED)
    observation(expert, category, status=Observation.Status.VERIFIED)
    Collection.objects.create(owner=owner, name='Mine')
    Collection.objects.create(owner=expert, name='Not mine')
    Notification.objects.create(
        recipient=owner,
        kind=Notification.Kind.OBSERVATION_VERIFIED,
        message='Unread',
        deduplication_key='owner-unread',
    )
    Notification.objects.create(
        recipient=expert,
        kind=Notification.Kind.OBSERVATION_VERIFIED,
        message='Foreign',
        deduplication_key='expert-unread',
    )
    Notification.objects.create(
        recipient=owner,
        kind=Notification.Kind.OBSERVATION_VERIFIED,
        message='Read',
        read_at=timezone.now(),
        deduplication_key='owner-read',
    )

    assert client.get(mine_url()).status_code == 403
    client.force_login(owner)
    payload = client.get(mine_url(), {'user': expert.pk}).json()

    assert payload == {
        'total_observations': 2,
        'by_status': [
            {'status': Observation.Status.DRAFT, 'count': 1},
            {'status': Observation.Status.SUBMITTED, 'count': 0},
            {'status': Observation.Status.UNDER_REVIEW, 'count': 0},
            {'status': Observation.Status.NEEDS_INFO, 'count': 0},
            {'status': Observation.Status.VERIFIED, 'count': 1},
            {'status': Observation.Status.REJECTED, 'count': 0},
            {'status': Observation.Status.ARCHIVED, 'count': 0},
        ],
        'private_collections': 1,
        'unread_notifications': 1,
    }


@pytest.mark.parametrize('path_factory', [public_url, mine_url])
@pytest.mark.parametrize('method', ['post', 'put', 'patch', 'delete'])
def test_statistics_endpoints_reject_mutations(client, owner, path_factory, method):
    if path_factory is mine_url:
        client.force_login(owner)

    assert getattr(client, method)(path_factory()).status_code == 405
