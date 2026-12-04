from io import BytesIO
from pathlib import Path
from copy import deepcopy
from uuid import UUID

import pytest
from django.conf import settings
from django.test import override_settings

from config.urls import urlpatterns
from apps.media_assets.storage import (
    PrivateMediaCollisionError,
    PrivateMediaKeyError,
    extension_for_content_type,
    observation_image_keys,
    private_media_storage,
    validate_private_media_key,
)


def test_private_storage_uses_isolated_test_root():
    storage = private_media_storage()

    assert storage.backend.location == str(settings.PRIVATE_MEDIA_ROOT)
    assert Path(storage.backend.location).is_relative_to(settings.MEDIA_ROOT)
    assert settings.PRIVATE_MEDIA_ROOT != settings.BASE_DIR / 'media' / 'private'


def test_private_storage_settings_override_replaces_cached_backend(tmp_path):
    first_storage = private_media_storage()
    key = observation_image_keys(42, 'image/png').original
    first_storage.save(key, BytesIO(b'first-test-root'))

    second_root = tmp_path / 'second-private-root'
    replacement_storages = deepcopy(settings.STORAGES)
    replacement_storages['private_media'] = {
        'BACKEND': 'apps.media_assets.storage.PrivateFileSystemStorage',
        'OPTIONS': {'location': second_root},
    }
    with override_settings(STORAGES=replacement_storages):
        second_storage = private_media_storage()
        assert Path(second_storage.backend.location) == second_root
        assert not second_storage.exists(key)


def test_key_generation_uses_distinct_namespaces_and_shared_identifier():
    keys = observation_image_keys(42, 'image/jpeg')

    assert UUID(keys.image_id)
    assert keys.original == f'observations/42/{keys.image_id}/original.jpg'
    assert keys.optimized == f'observations/42/{keys.image_id}/optimized.jpg'
    assert keys.thumbnail == f'observations/42/{keys.image_id}/thumbnail.jpg'
    assert len({keys.original, keys.optimized, keys.thumbnail}) == 3


@pytest.mark.parametrize(
    ('content_type', 'extension'),
    [
        ('image/jpeg', 'jpg'),
        ('image/png', 'png'),
        ('image/webp', 'webp'),
    ],
)
def test_content_type_extension_mapping(content_type, extension):
    assert extension_for_content_type(content_type) == extension


def test_unsupported_content_type_is_rejected():
    with pytest.raises(PrivateMediaKeyError):
        extension_for_content_type('image/gif')


def test_generated_keys_are_collision_resistant():
    first = observation_image_keys(42, 'image/png')
    second = observation_image_keys(42, 'image/png')

    assert first.image_id != second.image_id
    assert first.original != second.original


@pytest.mark.parametrize(
    'key',
    [
        '',
        '/observations/1/0123456789abcdef0123456789abcdef/original.jpg',
        '../observations/1/0123456789abcdef0123456789abcdef/original.jpg',
        'observations/1/0123456789abcdef0123456789abcdef/../original.jpg',
        'observations\\1\\0123456789abcdef0123456789abcdef\\original.jpg',
        'C:\\observations\\1\\0123456789abcdef0123456789abcdef\\original.jpg',
        'other/1/0123456789abcdef0123456789abcdef/original.jpg',
        'observations/1/0123456789abcdef0123456789abcdef/original.gif',
        'observations/1/0123456789abcdef0123456789abcdef/original.jpg\n',
        'observations/' + ('1' * 513) + '/0123456789abcdef0123456789abcdef/original.jpg',
    ],
)
def test_unsafe_keys_are_rejected(key):
    with pytest.raises(PrivateMediaKeyError):
        validate_private_media_key(key)


def test_storage_operations_preserve_saved_key_and_do_not_expose_url():
    storage = private_media_storage()
    keys = observation_image_keys(42, 'image/webp')
    unrelated = observation_image_keys(43, 'image/png')

    saved_key = storage.save(keys.original, BytesIO(b'synthetic payload'))
    storage.save(unrelated.original, BytesIO(b'unrelated payload'))

    assert saved_key == keys.original
    assert storage.exists(saved_key)
    assert storage.size(saved_key) == len(b'synthetic payload')
    with storage.open(saved_key) as stored_file:
        assert stored_file.read() == b'synthetic payload'
    with pytest.raises(ValueError, match='Private media'):
        storage.backend.url(saved_key)

    storage.delete(saved_key)
    storage.delete(saved_key)

    assert not storage.exists(saved_key)
    assert storage.exists(unrelated.original)


def test_existing_original_is_not_overwritten():
    storage = private_media_storage()
    key = observation_image_keys(44, 'image/jpeg').original
    storage.save(key, BytesIO(b'first'))

    with pytest.raises(PrivateMediaCollisionError):
        storage.save(key, BytesIO(b'second'))

    with storage.open(key) as stored_file:
        assert stored_file.read() == b'first'


def test_project_urlconf_does_not_publish_media_paths():
    assert all('media' not in str(pattern.pattern) for pattern in urlpatterns)
