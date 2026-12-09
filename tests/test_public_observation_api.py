from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.observations.models import Category, Observation, Tag


pytestmark = pytest.mark.django_db


def list_url():
    return reverse('v1:observation-list')


def detail_url(observation):
    return reverse('v1:observation-detail', kwargs={'pk': observation.pk})


def public_observation(owner, category, *, title, observed_at, **overrides):
    values = {
        'owner': owner,
        'category': category,
        'title': title,
        'description': f'{title} description.',
        'observed_at': observed_at,
        'status': Observation.Status.VERIFIED,
    }
    values.update(overrides)
    return Observation.objects.create(**values)


@pytest.mark.parametrize('authenticated', [False, True])
def test_public_observation_reads_allow_anonymous_and_authenticated_clients(
    client, owner, category, authenticated,
):
    observation = public_observation(
        owner,
        category,
        title='Public river condition',
        observed_at=timezone.now(),
    )
    if authenticated:
        client.force_login(owner)

    listing = client.get(list_url())
    detail = client.get(detail_url(observation))

    assert listing.status_code == 200
    assert listing.json()['results'] == [detail.json()]
    assert detail.status_code == 200


@pytest.mark.parametrize(
    'status,is_hidden',
    [
        (Observation.Status.DRAFT, False),
        (Observation.Status.SUBMITTED, False),
        (Observation.Status.ARCHIVED, False),
        (Observation.Status.VERIFIED, True),
    ],
)
def test_public_list_and_detail_consistently_exclude_inaccessible_observations(
    client, owner, category, status, is_hidden,
):
    public = public_observation(
        owner,
        category,
        title='Public',
        observed_at=timezone.now(),
    )
    excluded = public_observation(
        owner,
        category,
        title='Excluded',
        observed_at=timezone.now(),
        status=status,
        is_hidden=is_hidden,
    )

    listing = client.get(list_url()).json()

    assert [item['id'] for item in listing['results']] == [public.pk]
    assert client.get(detail_url(excluded)).status_code == 404
    assert client.get(reverse('v1:observation-detail', kwargs={'pk': excluded.pk + 10_000})).status_code == 404


def test_public_observation_serializer_protects_sensitive_location_and_private_fields(
    client, owner,
):
    category = Category.objects.create(
        name='Sensitive wildlife',
        slug='sensitive-wildlife',
        sensitive_location=True,
    )
    observation = public_observation(
        owner,
        category,
        title='Protected nesting site',
        observed_at=timezone.now(),
        latitude='42.123456',
        longitude='23.654321',
        region_label='Exact reserve',
        sensitive_location_override=False,
    )
    tag = Tag.objects.create(name='Protected', slug='protected')
    observation.tags.add(tag)

    payload = client.get(detail_url(observation)).json()

    assert payload == {
        'id': observation.pk,
        'title': 'Protected nesting site',
        'description': 'Protected nesting site description.',
        'category_name': 'Sensitive wildlife',
        'tags': ['Protected'],
        'observed_at': observation.observed_at.isoformat().replace('+00:00', 'Z'),
        'region_label': None,
        'latitude': None,
        'longitude': None,
        'location_protected': True,
    }
    assert not {
        'owner', 'assigned_expert', 'status', 'is_hidden', 'sensitive_location_override',
        'created_at', 'updated_at', 'email', 'storage_key', 'rationale',
    }.intersection(payload)


def test_public_list_filters_orders_and_paginates_by_category(client, owner, category):
    other_category = Category.objects.create(name='Air Pollution', slug='air-pollution')
    now = timezone.now()
    observations = [
        public_observation(
            owner,
            category,
            title=f'Water {index}',
            observed_at=now - timedelta(minutes=index),
        )
        for index in range(26)
    ]
    public_observation(
        owner,
        other_category,
        title='Air observation',
        observed_at=now + timedelta(minutes=1),
    )

    first_page = client.get(list_url(), {'category': category.slug}).json()
    second_page = client.get(list_url(), {'category': category.slug, 'page': 2}).json()

    assert first_page['count'] == 26
    assert [item['id'] for item in first_page['results']] == [
        observation.pk for observation in observations[:25]
    ]
    assert second_page['count'] == 26
    assert [item['id'] for item in second_page['results']] == [observations[25].pk]


@pytest.mark.parametrize('method', ['post', 'put', 'patch', 'delete'])
def test_public_observation_endpoints_reject_mutations(client, owner, category, method):
    observation = public_observation(
        owner,
        category,
        title='Public',
        observed_at=timezone.now(),
    )

    assert getattr(client, method)(list_url()).status_code == 405
    assert getattr(client, method)(detail_url(observation)).status_code == 405
