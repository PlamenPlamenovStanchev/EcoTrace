from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone

from apps.observations.forms import ObservationCreateForm
from apps.observations.models import Category, Observation, Tag


User = get_user_model()
pytestmark = pytest.mark.django_db


def observation_payload(category, **overrides):
    payload = {
        'title': 'Riverside waste',
        'description': 'Waste is visible beside the river.',
        'category': category.pk,
        'observed_at': timezone.localtime(timezone.now() - timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M'),
        'latitude': '42.697700',
        'longitude': '23.321900',
        'region_label': 'Sofia',
    }
    payload.update(overrides)
    return payload


def test_observation_creation_and_personal_list_require_login(client):
    create_url = reverse('observations:create')
    list_url = reverse('observations:my-list')

    assert client.get(create_url).url == f'{reverse("accounts:login")}?next={create_url}'
    assert client.get(list_url).url == f'{reverse("accounts:login")}?next={list_url}'


def test_authenticated_user_can_view_creation_form(client, owner):
    client.force_login(owner)

    response = client.get(reverse('observations:create'))

    assert response.status_code == 200
    assert isinstance(response.context['form'], ObservationCreateForm)
    assert 'datetime-local' in response.content.decode()


def test_creation_assigns_server_values_persists_tags_and_uses_prg(client, owner, expert, category):
    tag = Tag.objects.create(name='River', slug='river')
    client.force_login(owner)

    response = client.post(
        reverse('observations:create'),
        observation_payload(
            category,
            tags=[tag.pk],
            owner=expert.pk,
            status=Observation.Status.VERIFIED,
            assigned_expert=expert.pk,
            is_hidden='on',
            sensitive_location_override='true',
        ),
    )

    assert response.status_code == 302
    observation = Observation.objects.get(title='Riverside waste')
    assert response.url == reverse('observations:detail', kwargs={'pk': observation.pk})
    assert observation.owner == owner
    assert observation.status == Observation.Status.DRAFT
    assert observation.assigned_expert is None
    assert observation.is_hidden is False
    assert observation.sensitive_location_override is None
    assert list(observation.tags.all()) == [tag]


def test_invalid_creation_redisplays_values_without_persisting(client, owner, category):
    client.force_login(owner)
    payload = observation_payload(category, latitude='42.697700', longitude='')

    response = client.post(reverse('observations:create'), payload)

    assert response.status_code == 200
    assert Observation.objects.count() == 0
    assert 'longitude' in response.context['form'].errors
    assert response.context['form']['title'].value() == payload['title']
    assert response.context['form']['observed_at'].value() == payload['observed_at']


def test_creation_rolls_back_when_tag_persistence_fails(client, owner, category, monkeypatch):
    def failed_save_m2m(form):
        raise IntegrityError('simulated persistence failure')

    monkeypatch.setattr(ObservationCreateForm, '_save_m2m', failed_save_m2m)
    client.force_login(owner)

    response = client.post(reverse('observations:create'), observation_payload(category))

    assert response.status_code == 200
    assert Observation.objects.count() == 0
    assert response.context['form'].non_field_errors()


def test_creation_rechecks_category_activity_before_saving(client, owner, category, monkeypatch):
    original_clean = ObservationCreateForm.clean

    def deactivate_after_validation(form):
        cleaned_data = original_clean(form)
        Category.objects.filter(pk=category.pk).update(is_active=False)
        return cleaned_data

    monkeypatch.setattr(ObservationCreateForm, 'clean', deactivate_after_validation)
    client.force_login(owner)

    response = client.post(reverse('observations:create'), observation_payload(category))

    assert response.status_code == 200
    assert Observation.objects.count() == 0
    assert 'category' in response.context['form'].errors


def test_personal_list_only_shows_current_owner_and_all_statuses(client, owner, expert, category):
    statuses = [choice for choice, _ in Observation.Status.choices]
    own_observations = [
        Observation.objects.create(
            owner=owner,
            category=category,
            title=f'Owned {status}',
            description='Private observation.',
            observed_at=timezone.now(),
            status=status,
        )
        for status in statuses
    ]
    Observation.objects.create(
        owner=expert,
        category=category,
        title='Other user private observation',
        description='Not visible to the owner.',
        observed_at=timezone.now(),
    )
    client.force_login(owner)

    response = client.get(reverse('observations:my-list'))
    content = response.content.decode()

    assert response.status_code == 200
    assert set(response.context['observations']) == set(own_observations)
    assert 'Other user private observation' not in content
    for observation in own_observations:
        assert observation.get_status_display() in content


def test_personal_list_filters_and_pagination_remain_owner_scoped(client, owner, expert, category):
    other_category = Category.objects.create(name='Air Pollution', slug='air-pollution')
    for index in range(11):
        Observation.objects.create(
            owner=owner,
            category=category,
            title=f'Owned draft {index}',
            description='Private observation.',
            observed_at=timezone.now() - timedelta(minutes=index),
        )
    Observation.objects.create(
        owner=owner,
        category=other_category,
        title='Different category',
        description='Private observation.',
        observed_at=timezone.now(),
        status=Observation.Status.VERIFIED,
    )
    Observation.objects.create(
        owner=expert,
        category=category,
        title='Foreign draft',
        description='Private observation.',
        observed_at=timezone.now(),
    )
    client.force_login(owner)

    response = client.get(
        reverse('observations:my-list'),
        {'category': category.slug, 'status': Observation.Status.DRAFT, 'page': 2},
    )

    assert response.status_code == 200
    assert response.context['page_obj'].number == 2
    assert response.context['paginator'].count == 11
    assert all(item.owner == owner for item in response.context['observations'])
    assert 'Foreign draft' not in response.content.decode()
    assert f'category={category.slug}' in response.content.decode()
    assert 'status=draft' in response.content.decode()


def test_personal_list_handles_malformed_filters_and_empty_state(client, owner):
    client.force_login(owner)

    response = client.get(reverse('observations:my-list'), {'category': 'unknown', 'status': 'unknown'})

    assert response.status_code == 200
    assert 'No observations yet' in response.content.decode()
    assert response.context['selected_category'] == ''
    assert response.context['selected_status'] == ''


def test_dashboard_analytics_uses_only_authenticated_users_observation_count(
    client, owner, expert, category,
):
    Observation.objects.create(
        owner=owner,
        category=category,
        title='Owned observation',
        description='Private observation.',
        observed_at=timezone.now(),
    )
    Observation.objects.create(
        owner=expert,
        category=category,
        title='Expert observation',
        description='Private observation.',
        observed_at=timezone.now(),
    )
    client.force_login(owner)

    dashboard_response = client.get(reverse('accounts:dashboard'))
    statistics_response = client.get(reverse('v1:my-statistics'), {'user': expert.pk})

    assert dashboard_response.status_code == 200
    assert 'data-react-island="personal-analytics"' in dashboard_response.content.decode()
    assert 'Personal analytics are unavailable right now.' in dashboard_response.content.decode()
    assert statistics_response.status_code == 200
    assert statistics_response.json()['total_observations'] == 1
