from datetime import timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.observations.forms import (
    OBSERVATION_EDITABLE_FIELDS,
    ObservationCreateForm,
    ObservationUpdateForm,
)
from apps.observations.management.commands.bootstrap_categories import CATEGORY_INVENTORY
from apps.observations.models import Category, Observation, Tag


pytestmark = pytest.mark.django_db


def valid_data(category, **overrides):
    data = {
        'title': 'Riverbank litter',
        'description': 'Plastic waste is visible along the riverbank.',
        'category': category.pk,
        'observed_at': timezone.localtime(timezone.now() - timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M'),
        'latitude': '42.697700',
        'longitude': '23.321900',
        'region_label': 'Sofia',
    }
    data.update(overrides)
    return data


def test_creation_form_exposes_only_approved_fields():
    assert tuple(ObservationCreateForm().fields) == OBSERVATION_EDITABLE_FIELDS


def test_update_form_exposes_approved_fields_and_disabled_status(observation):
    form = ObservationUpdateForm(instance=observation)

    assert tuple(form.fields) == (*OBSERVATION_EDITABLE_FIELDS, 'status')
    assert form.fields['status'].disabled is True
    assert form.fields['status'].initial == Observation.Status.DRAFT


def test_update_form_ignores_forged_privileged_values(observation, expert):
    form = ObservationUpdateForm(
        valid_data(
            observation.category,
            status=Observation.Status.VERIFIED,
            owner=expert.pk,
            assigned_expert=expert.pk,
            is_hidden='on',
        ),
        instance=observation,
    )

    assert form.is_valid(), form.errors
    updated = form.save(commit=False)
    assert updated.status == Observation.Status.DRAFT
    assert updated.owner == observation.owner
    assert updated.assigned_expert is None
    assert updated.is_hidden is False


@pytest.mark.parametrize('field', ('title', 'description', 'category', 'observed_at'))
def test_creation_form_rejects_missing_and_whitespace_content(category, field):
    missing_value = '   ' if field in {'title', 'description'} else ''
    data = valid_data(category)
    data[field] = missing_value

    form = ObservationCreateForm(data)

    assert not form.is_valid()
    assert field in form.errors


def test_creation_form_accepts_valid_data_and_tags(category):
    tag = Tag.objects.create(name='River', slug='river')
    form = ObservationCreateForm(valid_data(category, tags=[tag.pk]))

    assert form.is_valid(), form.errors
    observation = form.save(commit=False)
    assert timezone.is_aware(observation.observed_at)
    observation.owner_id = 1
    assert list(form.cleaned_data['tags']) == [tag]


@pytest.mark.parametrize(
    ('latitude', 'longitude'),
    [('91', '0'), ('0', '181'), ('not-a-number', '0'), ('42.0', '')],
)
def test_creation_form_rejects_invalid_coordinates(category, latitude, longitude):
    form = ObservationCreateForm(valid_data(category, latitude=latitude, longitude=longitude))

    assert not form.is_valid()
    assert 'latitude' in form.errors or 'longitude' in form.errors


def test_creation_form_rejects_future_time(category):
    future = timezone.localtime(timezone.now() + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
    form = ObservationCreateForm(valid_data(category, observed_at=future))

    assert not form.is_valid()
    assert 'observed_at' in form.errors


def test_only_active_categories_are_selectable(category, observation):
    inactive = Category.objects.create(name='Inactive', slug='inactive', is_active=False)

    assert list(ObservationCreateForm().fields['category'].queryset) == [category]
    assert not ObservationCreateForm(valid_data(inactive)).is_valid()

    observation.category = inactive
    form = ObservationUpdateForm(valid_data(inactive), instance=observation)
    assert not form.is_valid()
    assert 'category' in form.errors


def test_creation_form_accepts_existing_tags_and_rejects_unknown_tag(category):
    tag = Tag.objects.create(name='Cleanup', slug='cleanup')

    assert ObservationCreateForm(valid_data(category, tags=[tag.pk])).is_valid()
    invalid = ObservationCreateForm(valid_data(category, tags=[tag.pk + 100]))
    assert not invalid.is_valid()
    assert 'tags' in invalid.errors


def test_bootstrap_categories_is_idempotent_and_uses_expected_inventory(capsys):
    call_command('bootstrap_categories')
    first_output = capsys.readouterr().out
    call_command('bootstrap_categories')
    second_output = capsys.readouterr().out

    assert Category.objects.count() == len(CATEGORY_INVENTORY)
    assert 'Created:' in first_output
    assert 'Existing:' in second_output
    assert set(Category.objects.values_list('slug', flat=True)) == {
        item['slug'] for item in CATEGORY_INVENTORY
    }


def test_bootstrap_categories_preserves_existing_administrative_settings(capsys):
    category = Category.objects.create(
        name='Water Pollution',
        slug='water-pollution',
        description='Administrator wording.',
        sensitive_location=True,
        is_active=False,
    )

    call_command('bootstrap_categories')
    capsys.readouterr()
    category.refresh_from_db()

    assert category.description == 'Administrator wording.'
    assert category.sensitive_location is True
    assert category.is_active is False


def test_bootstrap_categories_rejects_identity_conflicts():
    Category.objects.create(name='Water Pollution', slug='wrong-water-slug')

    with pytest.raises(CommandError, match='Incompatible existing category data'):
        call_command('bootstrap_categories')
