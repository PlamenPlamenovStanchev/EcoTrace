from copy import deepcopy

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.observations.models import Category, Observation


@pytest.fixture(autouse=True)
def isolated_private_media_storage(tmp_path, settings):
    """Give every test its own real private-media filesystem root.

    Assigning ``STORAGES`` through pytest-django's settings fixture emits
    Django's setting-changed signal, which clears the storage handler cache.
    The default and staticfiles aliases are retained unchanged.
    """
    storages = deepcopy(settings.STORAGES)
    media_root = tmp_path / 'media'
    private_root = media_root / 'private'
    storages['private_media'] = {
        'BACKEND': 'apps.media_assets.storage.PrivateFileSystemStorage',
        'OPTIONS': {'location': private_root},
    }
    settings.MEDIA_ROOT = media_root
    settings.PRIVATE_MEDIA_ROOT = private_root
    settings.STORAGES = storages
    yield private_root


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
