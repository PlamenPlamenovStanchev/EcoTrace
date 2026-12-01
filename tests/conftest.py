import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.observations.models import Category, Observation


@pytest.fixture
def owner(db):
    return User.objects.create_user(
        username='owner',
        email='owner@example.com',
        password='correct-horse-battery-staple',
    )


@pytest.fixture
def expert(db):
    return User.objects.create_user(
        username='expert',
        email='expert@example.com',
        password='correct-horse-battery-staple',
    )


@pytest.fixture
def category(db):
    return Category.objects.create(name='Water Pollution', slug='water-pollution')


@pytest.fixture
def observation(db, owner, category):
    return Observation.objects.create(
        owner=owner,
        category=category,
        title='River condition',
        description='Observed surface pollution.',
        observed_at=timezone.now(),
    )
