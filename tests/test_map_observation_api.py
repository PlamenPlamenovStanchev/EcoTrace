from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.observations.models import Category, Observation


pytestmark = pytest.mark.django_db


def map_url():
    return reverse('v1:map-observation-list')


def public_observation(owner, category, *, title, observed_at, **overrides):
    values = {
        'owner': owner,
        'category': category,
        'title': title,
        'description': f'{title} description.',
        'observed_at': observed_at,
        'status': Observation.Status.VERIFIED,
        'latitude': '42.700000',
        'longitude': '23.300000',
    }
    values.update(overrides)
    return Observation.objects.create(**values)


def feature_ids(payload):
    return [feature['properties']['observation_id'] for feature in payload['features']]


def test_map_is_anonymous_geojson_with_longitude_latitude_coordinates(client, owner, category):
    observation = public_observation(
        owner,
        category,
        title='Mapped river condition',
        observed_at=timezone.now(),
    )

    response = client.get(map_url())

    assert response.status_code == 200
    assert response['Content-Type'] == 'application/json'
    assert response.json() == {
        'type': 'FeatureCollection',
        'features': [
            {
                'type': 'Feature',
                'id': observation.pk,
                'geometry': {'type': 'Point', 'coordinates': [23.3, 42.7]},
                'properties': {
                    'observation_id': observation.pk,
                    'title': 'Mapped river condition',
                    'category': 'Water Pollution',
                    'observation_date': observation.observed_at.date().isoformat(),
                    'detail_url': reverse('observations:public-detail', kwargs={'pk': observation.pk}),
                },
            },
        ],
        'metadata': {'limit': 500, 'returned': 1, 'truncated': False},
    }


@pytest.mark.parametrize(
    'status,is_hidden',
    [
        (Observation.Status.DRAFT, False),
        (Observation.Status.ARCHIVED, False),
        (Observation.Status.VERIFIED, True),
    ],
)
def test_map_excludes_non_public_observations(client, owner, category, status, is_hidden):
    public_observation(
        owner,
        category,
        title='Excluded',
        observed_at=timezone.now(),
        status=status,
        is_hidden=is_hidden,
    )

    payload = client.get(map_url()).json()

    assert payload['features'] == []
    assert payload['metadata']['returned'] == 0


@pytest.mark.parametrize(
    'category_sensitive,override',
    [(True, False), (False, True)],
)
def test_map_never_exposes_concealed_sensitive_coordinates(
    client, owner, category_sensitive, override,
):
    category = Category.objects.create(
        name=f'Sensitive {category_sensitive}-{override}',
        slug=f'sensitive-{category_sensitive}-{override}'.lower(),
        sensitive_location=category_sensitive,
    )
    public_observation(
        owner,
        category,
        title='Protected place',
        observed_at=timezone.now(),
        sensitive_location_override=override,
    )

    assert client.get(map_url()).json()['features'] == []


def test_map_excludes_observations_without_a_coordinate_pair(client, owner, category):
    public_observation(
        owner,
        category,
        title='No location',
        observed_at=timezone.now(),
        latitude=None,
        longitude=None,
    )

    assert client.get(map_url()).json()['features'] == []


def test_map_filters_categories_and_orders_features_deterministically(client, owner, category):
    other_category = Category.objects.create(name='Air Pollution', slug='air-pollution')
    now = timezone.now()
    newest = public_observation(owner, category, title='Newest', observed_at=now)
    oldest = public_observation(
        owner,
        category,
        title='Oldest',
        observed_at=now - timedelta(minutes=1),
    )
    public_observation(
        owner,
        other_category,
        title='Other category',
        observed_at=now + timedelta(minutes=1),
    )

    payload = client.get(map_url(), {'category': category.slug}).json()

    assert feature_ids(payload) == [newest.pk, oldest.pk]


def test_map_truncates_to_documented_feature_limit(client, owner, category):
    now = timezone.now()
    observations = Observation.objects.bulk_create(
        [
            Observation(
                owner=owner,
                category=category,
                title=f'Mapped {index}',
                description='Public map observation.',
                observed_at=now - timedelta(seconds=index),
                status=Observation.Status.VERIFIED,
                latitude='42.700000',
                longitude='23.300000',
            )
            for index in range(501)
        ]
    )

    payload = client.get(map_url()).json()

    assert payload['metadata'] == {'limit': 500, 'returned': 500, 'truncated': True}
    assert feature_ids(payload) == [observation.pk for observation in observations[:500]]


@pytest.mark.parametrize('method', ['post', 'put', 'patch', 'delete'])
def test_map_does_not_leak_private_fields_or_allow_mutations(client, owner, category, method):
    observation = public_observation(
        owner,
        category,
        title='Public map observation',
        observed_at=timezone.now(),
    )

    payload = client.get(map_url()).json()

    assert feature_ids(payload) == [observation.pk]
    assert not {
        'owner', 'email', 'assigned_expert', 'storage_key', 'rationale', 'audit',
    }.intersection(payload['features'][0]['properties'])
    assert getattr(client, method)(map_url()).status_code == 405
