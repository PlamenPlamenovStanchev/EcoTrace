from datetime import datetime, timedelta, timezone as datetime_timezone
from html.parser import HTMLParser

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.observations.forms import ObservationUpdateForm
from apps.observations.models import Observation, Tag


User = get_user_model()
pytestmark = pytest.mark.django_db


class InputValueParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        if tag == 'input':
            attributes = dict(attrs)
            if 'id' in attributes:
                self.values[attributes['id']] = attributes


def update_payload(observation, **overrides):
    data = {
        'title': 'Updated draft title',
        'description': 'Updated observation description.',
        'category': observation.category.pk,
        'observed_at': timezone.localtime(observation.observed_at).strftime('%Y-%m-%dT%H:%M'),
        'latitude': '42.700000',
        'longitude': '23.300000',
        'region_label': 'Updated region',
    }
    data.update(overrides)
    return data


def detail_url(observation):
    return reverse('observations:detail', kwargs={'pk': observation.pk})


def edit_url(observation):
    return reverse('observations:edit', kwargs={'pk': observation.pk})


def test_anonymous_detail_and_edit_routes_redirect_to_login(client, observation):
    for url in (detail_url(observation), edit_url(observation)):
        response = client.get(url)
        assert response.status_code == 302
        assert response.url == f'{reverse("accounts:login")}?next={url}'

    assert client.post(edit_url(observation), update_payload(observation)).status_code == 302
    observation.refresh_from_db()
    assert observation.title == 'River condition'


def test_owner_can_view_all_private_statuses_and_detail_data(client, owner, category):
    observations = [
        Observation.objects.create(
            owner=owner,
            category=category,
            title=f'Owned {status}',
            description='<strong>Safe text</strong>',
            observed_at=timezone.now(),
            status=status,
        )
        for status, _ in Observation.Status.choices
    ]
    client.force_login(owner)

    for observation in observations:
        response = client.get(detail_url(observation))
        assert response.status_code == 200
        assert observation.get_status_display() in response.content.decode()
        assert ('Edit draft' in response.content.decode()) is (
            observation.status == Observation.Status.DRAFT
        )

    content = client.get(detail_url(observations[0])).content.decode()
    assert '&lt;strong&gt;Safe text&lt;/strong&gt;' in content
    assert 'Edit draft' in content


def test_foreign_and_missing_private_observations_return_404(client, owner, expert, observation):
    client.force_login(expert)

    assert client.get(detail_url(observation)).status_code == 404
    assert client.get(edit_url(observation)).status_code == 404
    assert client.post(edit_url(observation), update_payload(observation)).status_code == 404

    client.force_login(owner)
    assert client.get(reverse('observations:detail', kwargs={'pk': 999999})).status_code == 404

    observation.refresh_from_db()
    assert observation.title == 'River condition'


@pytest.mark.parametrize('status', [choice for choice, _ in Observation.Status.choices if choice not in {Observation.Status.DRAFT, Observation.Status.NEEDS_INFO}])
def test_non_draft_observations_cannot_be_edited(client, owner, observation, status):
    observation.status = status
    observation.save(update_fields={'status'})
    client.force_login(owner)

    assert client.get(edit_url(observation)).status_code == 404
    assert client.post(edit_url(observation), update_payload(observation)).status_code == 404

    observation.refresh_from_db()
    assert observation.status == status
    assert observation.title == 'River condition'


def test_draft_edit_updates_only_allowed_fields_tags_and_uses_prg(client, owner, expert, observation):
    old_tag = Tag.objects.create(name='Old', slug='old')
    new_tag = Tag.objects.create(name='New', slug='new')
    observation.tags.add(old_tag)
    observation.assigned_expert = expert
    observation.is_hidden = True
    observation.sensitive_location_override = False
    observation.save(update_fields={'assigned_expert', 'is_hidden', 'sensitive_location_override'})
    client.force_login(owner)

    response = client.post(
        edit_url(observation),
        update_payload(
            observation,
            tags=[new_tag.pk],
            status=Observation.Status.VERIFIED,
            owner=expert.pk,
            assigned_expert=owner.pk,
            is_hidden='',
            sensitive_location_override='true',
        ),
    )

    assert response.status_code == 302
    assert response.url == detail_url(observation)
    observation.refresh_from_db()
    assert observation.title == 'Updated draft title'
    assert observation.status == Observation.Status.DRAFT
    assert observation.owner == owner
    assert observation.assigned_expert == expert
    assert observation.is_hidden is True
    assert observation.sensitive_location_override is False
    assert list(observation.tags.all()) == [new_tag]


def test_invalid_draft_edit_preserves_database_state_and_bound_values(client, owner, observation):
    client.force_login(owner)
    payload = update_payload(observation, latitude='42.700000', longitude='')

    response = client.post(edit_url(observation), payload)

    assert response.status_code == 200
    assert 'longitude' in response.context['form'].errors
    assert response.context['form']['title'].value() == payload['title']
    assert response.context['form']['observed_at'].value() == payload['observed_at']
    observation.refresh_from_db()
    assert observation.title == 'River condition'


def test_edit_get_renders_server_disabled_status_and_datetime_local_value(client, owner, observation):
    client.force_login(owner)

    response = client.get(edit_url(observation))

    form = response.context['form']
    assert response.status_code == 200
    assert form.fields['status'].disabled is True
    assert form.fields['status'].initial == Observation.Status.DRAFT
    parser = InputValueParser()
    parser.feed(response.content.decode())
    datetime_input = parser.values['id_observed_at']
    assert datetime_input['type'] == 'datetime-local'
    assert datetime_input['value'] == form.fields['observed_at'].widget.format_value(
        form.initial['observed_at'],
    )
    assert 'disabled' in response.content.decode()


def test_edit_datetime_local_rendering_uses_active_non_utc_timezone(client, owner, observation):
    client.force_login(owner)
    with timezone.override('Europe/Sofia'):
        response = client.get(edit_url(observation))
        parser = InputValueParser()
        parser.feed(response.content.decode())
        expected = timezone.localtime(observation.observed_at).strftime('%Y-%m-%dT%H:%M')
        assert parser.values['id_observed_at']['value'] == expected


@pytest.mark.parametrize(
    ('observed_at', 'expected'),
    [
        (datetime(2026, 1, 15, 10, 30, tzinfo=datetime_timezone.utc), '2026-01-15T12:30'),
        (datetime(2026, 7, 15, 10, 30, tzinfo=datetime_timezone.utc), '2026-07-15T13:30'),
    ],
)
def test_edit_datetime_rendering_handles_sofia_winter_and_summer_time(
    client, owner, observation, observed_at, expected,
):
    observation.observed_at = observed_at
    observation.save(update_fields={'observed_at'})
    client.force_login(owner)

    with timezone.override('Europe/Sofia'):
        response = client.get(edit_url(observation))
    parser = InputValueParser()
    parser.feed(response.content.decode())
    assert parser.values['id_observed_at']['value'] == expected


def test_edit_preserves_concurrent_workflow_values_not_in_the_allowlist(client, owner, expert, observation, monkeypatch):
    original_clean = ObservationUpdateForm.clean

    def change_workflow_values_after_validation(form):
        cleaned_data = original_clean(form)
        Observation.objects.filter(pk=observation.pk).update(
            assigned_expert=expert,
            is_hidden=True,
            sensitive_location_override=False,
        )
        return cleaned_data

    monkeypatch.setattr(ObservationUpdateForm, 'clean', change_workflow_values_after_validation)
    client.force_login(owner)

    response = client.post(edit_url(observation), update_payload(observation))

    assert response.status_code == 302
    observation.refresh_from_db()
    assert observation.assigned_expert == expert
    assert observation.is_hidden is True
    assert observation.sensitive_location_override is False


def test_edit_rejects_status_change_between_validation_and_mutation(client, owner, observation, monkeypatch):
    original_clean = ObservationUpdateForm.clean

    def submit_after_transition(form):
        cleaned_data = original_clean(form)
        Observation.objects.filter(pk=observation.pk).update(status=Observation.Status.SUBMITTED)
        return cleaned_data

    monkeypatch.setattr(ObservationUpdateForm, 'clean', submit_after_transition)
    client.force_login(owner)

    response = client.post(edit_url(observation), update_payload(observation))

    assert response.status_code == 404
    observation.refresh_from_db()
    assert observation.status == Observation.Status.SUBMITTED
    assert observation.title == 'River condition'
