from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from apps.observations.models import Category, Observation, Tag


pytestmark = pytest.mark.django_db


def test_category_name_normalization_and_representation():
    category = Category(name='  Air   Pollution  ', slug='air-pollution')
    category.full_clean()

    assert category.name == 'Air Pollution'
    assert str(category) == 'Air Pollution'


def test_tag_name_normalization_and_representation():
    tag = Tag(name='  river   waste ', slug='river-waste')
    tag.full_clean()

    assert tag.name == 'river waste'
    assert str(tag) == 'river waste'


def test_tag_case_insensitive_name_constraint():
    Tag.objects.create(name='Habitat', slug='habitat')

    with pytest.raises(IntegrityError), transaction.atomic():
        Tag.objects.bulk_create([Tag(name='habitat', slug='habitat-2')])


def test_category_slug_is_unique(category):
    with pytest.raises(IntegrityError), transaction.atomic():
        Category.objects.bulk_create([Category(name='Duplicate', slug=category.slug)])


def test_observation_defaults_to_draft(observation):
    assert observation.status == Observation.Status.DRAFT
    assert str(observation) == observation.title


def test_observation_owner_category_and_tag_relationships(observation):
    tag = Tag.objects.create(name='River', slug='river')
    observation.tags.add(tag)

    assert observation.owner.observations.get() == observation
    assert observation.category.observations.get() == observation
    assert observation.tags.get() == tag


@pytest.mark.parametrize(
    ('latitude', 'longitude'),
    [(-90, -180), (-90, 180), (90, -180), (90, 180)],
)
def test_coordinate_boundaries_are_valid(owner, category, latitude, longitude):
    observation = Observation(
        owner=owner,
        category=category,
        title='Boundary',
        description='Boundary coordinates.',
        observed_at=timezone.now(),
        latitude=latitude,
        longitude=longitude,
    )

    observation.full_clean()


@pytest.mark.parametrize(('latitude', 'longitude'), [(91, 0), (-91, 0), (0, 181), (0, -181)])
def test_invalid_coordinate_boundaries_fail_model_validation(owner, category, latitude, longitude):
    observation = Observation(
        owner=owner,
        category=category,
        title='Invalid',
        description='Invalid coordinates.',
        observed_at=timezone.now(),
        latitude=latitude,
        longitude=longitude,
    )

    with pytest.raises(ValidationError):
        observation.full_clean()


@pytest.mark.parametrize(('latitude', 'longitude'), [(1, None), (None, 1)])
def test_partial_coordinates_fail_model_validation(owner, category, latitude, longitude):
    observation = Observation(
        owner=owner,
        category=category,
        title='Partial',
        description='Partial coordinates.',
        observed_at=timezone.now(),
        latitude=latitude,
        longitude=longitude,
    )

    with pytest.raises(ValidationError):
        observation.full_clean()


def test_coordinates_can_both_be_absent(observation):
    observation.full_clean()


def test_coordinate_database_constraint_rejects_partial_pair(owner, category):
    with pytest.raises(IntegrityError), transaction.atomic():
        Observation.objects.bulk_create([
            Observation(
                owner=owner,
                category=category,
                title='Database partial',
                description='Constraint coverage.',
                observed_at=timezone.now(),
                latitude=1,
            )
        ])


def test_future_observation_time_is_rejected(owner, category):
    observation = Observation(
        owner=owner,
        category=category,
        title='Future',
        description='Future time.',
        observed_at=timezone.now() + timedelta(minutes=1),
    )

    with pytest.raises(ValidationError):
        observation.full_clean()


def test_naive_observation_time_is_rejected(owner, category):
    observation = Observation(
        owner=owner,
        category=category,
        title='Naive',
        description='Naive time.',
        observed_at=timezone.make_naive(timezone.now()),
    )

    with pytest.raises(ValidationError):
        observation.full_clean()


def test_owner_cannot_be_assigned_as_expert(owner, category):
    observation = Observation(
        owner=owner,
        category=category,
        title='Self assigned',
        description='Invalid assignment.',
        observed_at=timezone.now(),
        assigned_expert=owner,
    )

    with pytest.raises(ValidationError):
        observation.full_clean()


def test_owner_expert_constraint_rejects_database_bypass(owner, category):
    with pytest.raises(IntegrityError), transaction.atomic():
        Observation.objects.bulk_create([
            Observation(
                owner=owner,
                category=category,
                title='Constraint self assignment',
                description='Constraint coverage.',
                observed_at=timezone.now(),
                assigned_expert=owner,
            )
        ])


def test_owner_and_category_deletion_are_protected(observation):
    with pytest.raises(ProtectedError):
        observation.owner.delete()
    with pytest.raises(ProtectedError):
        observation.category.delete()
