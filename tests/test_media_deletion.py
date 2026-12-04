from io import BytesIO

import pytest
from django.contrib.auth.models import Group
from django.core.files.base import ContentFile
from django.db import transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.storage import (
    PrivateMediaKeyError,
    observation_image_keys,
    private_media_storage,
)
from apps.observations.models import Observation


pytestmark = pytest.mark.django_db


def png_payload():
    payload = BytesIO()
    Image.new('RGB', (12, 8), 'green').save(payload, format='PNG')
    return payload.getvalue()


def stored_image(observation, *, derivatives=False):
    keys = observation_image_keys(observation.pk, 'image/png')
    storage = private_media_storage()
    payload = png_payload()
    original_key = storage.save(keys.original, ContentFile(payload))
    optimized_key = storage.save(keys.optimized, ContentFile(payload)) if derivatives else None
    thumbnail_key = storage.save(keys.thumbnail, ContentFile(payload)) if derivatives else None
    return ObservationImage.objects.create(
        observation=observation,
        original_key=original_key,
        optimized_key=optimized_key,
        thumbnail_key=thumbnail_key,
        content_type='image/png',
        size=len(payload),
    )


def delete_url(observation, image):
    return reverse('observations:image-delete', kwargs={'pk': observation.pk, 'image_pk': image.pk})


def test_anonymous_deletion_redirects_and_owner_confirmation_is_safe(client, owner, observation):
    image = stored_image(observation)
    url = delete_url(observation, image)

    assert client.get(url).status_code == 302
    assert client.post(url).status_code == 302

    client.force_login(owner)
    assert client.get(url).status_code == 200
    assert client.head(url).status_code == 200
    assert ObservationImage.objects.filter(pk=image.pk).exists()


def test_invalid_legacy_key_aborts_orm_deletion_without_losing_cleanup_evidence(observation):
    keys = observation_image_keys(observation.pk, 'image/png')
    private_media_storage().save(keys.original, ContentFile(png_payload()))
    unrelated_key = observation_image_keys(observation.pk, 'image/png').original
    private_media_storage().save(unrelated_key, ContentFile(png_payload()))
    image = ObservationImage.objects.create(
        observation=observation,
        original_key=keys.original,
        optimized_key='unsafe/legacy-key.jpg',
        content_type='image/png',
        size=len(png_payload()),
    )
    image_pk = image.pk

    with pytest.raises(PrivateMediaKeyError):
        with transaction.atomic():
            image.delete()

    restored = ObservationImage.objects.get(pk=image_pk)
    assert restored.original_key == keys.original
    assert restored.optimized_key == 'unsafe/legacy-key.jpg'
    assert Observation.objects.filter(pk=observation.pk).exists()
    assert StorageCleanupTask.objects.count() == 0
    assert private_media_storage().exists(keys.original)
    assert private_media_storage().exists(unrelated_key)


def test_owner_post_deletes_metadata_schedules_keys_and_uses_prg(client, owner, observation):
    image = stored_image(observation, derivatives=True)
    keys = {image.original_key, image.optimized_key, image.thumbnail_key}
    client.force_login(owner)

    response = client.post(delete_url(observation, image))

    assert response.status_code == 302
    assert response.url == reverse('observations:detail', kwargs={'pk': observation.pk})
    assert not ObservationImage.objects.filter(pk=image.pk).exists()
    assert set(StorageCleanupTask.objects.values_list('storage_key', flat=True)) == keys
    assert all(private_media_storage().exists(key) for key in keys)
    assert client.get(reverse('observations:image-original', kwargs={'pk': observation.pk, 'image_pk': image.pk})).status_code == 404


@pytest.mark.parametrize('group_name', [None, 'Expert', 'Moderator'])
def test_foreign_users_cannot_delete(client, expert, observation, group_name):
    image = stored_image(observation)
    if group_name:
        group, _ = Group.objects.get_or_create(name=group_name)
        expert.groups.add(group)
    client.force_login(expert)

    assert client.get(delete_url(observation, image)).status_code == 404
    assert client.post(delete_url(observation, image)).status_code == 404
    assert ObservationImage.objects.filter(pk=image.pk).exists()


def test_foreign_superuser_and_mismatched_parent_are_denied(client, expert, observation, category, owner):
    image = stored_image(observation)
    other = Observation.objects.create(
        owner=owner, category=category, title='Other', description='Other observation.', observed_at=timezone.now(),
    )
    expert.is_superuser = True
    expert.is_staff = True
    expert.save(update_fields={'is_superuser', 'is_staff'})
    client.force_login(expert)
    assert client.post(delete_url(observation, image)).status_code == 404

    client.force_login(owner)
    assert client.post(delete_url(other, image)).status_code == 404


@pytest.mark.parametrize('status', [choice for choice, _ in Observation.Status.choices if choice != Observation.Status.DRAFT])
def test_non_draft_images_cannot_be_deleted(client, owner, observation, status):
    image = stored_image(observation)
    observation.status = status
    observation.save(update_fields={'status'})
    client.force_login(owner)

    assert client.get(delete_url(observation, image)).status_code == 404
    assert client.post(delete_url(observation, image)).status_code == 404
    assert ObservationImage.objects.filter(pk=image.pk).exists()


def test_delete_requires_csrf_and_disallows_http_delete(owner, observation):
    image = stored_image(observation)
    image_pk = image.pk
    original_key = image.original_key
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)

    assert client.post(delete_url(observation, image)).status_code == 403
    assert client.delete(delete_url(observation, image)).status_code == 403
    assert ObservationImage.objects.filter(pk=image_pk).exists()
    assert StorageCleanupTask.objects.count() == 0
    assert private_media_storage().exists(original_key)

    confirmation = client.get(delete_url(observation, image))
    csrf_token = client.cookies['csrftoken'].value
    assert confirmation.status_code == 200
    assert client.delete(
        delete_url(observation, image),
        HTTP_X_CSRFTOKEN=csrf_token,
    ).status_code == 405
    assert ObservationImage.objects.filter(pk=image_pk).exists()
    assert StorageCleanupTask.objects.count() == 0
    assert private_media_storage().exists(original_key)

    assert client.post(
        delete_url(observation, image),
        HTTP_X_CSRFTOKEN=csrf_token,
    ).status_code == 302


@pytest.mark.django_db(transaction=True)
def test_orm_cascade_and_rollback_schedule_cleanup_atomically(owner, category):
    observation = Observation.objects.create(
        owner=owner, category=category, title='Cascade', description='Cascade test.', observed_at=timezone.now(),
    )
    image = stored_image(observation, derivatives=True)
    image_pk = image.pk
    keys = {image.original_key, image.optimized_key, image.thumbnail_key}

    with pytest.raises(RuntimeError):
        with transaction.atomic():
            image.delete()
            raise RuntimeError('force rollback')

    restored_image = ObservationImage.objects.get(pk=image_pk)
    assert {
        restored_image.original_key,
        restored_image.optimized_key,
        restored_image.thumbnail_key,
    } == keys
    assert StorageCleanupTask.objects.count() == 0
    assert all(private_media_storage().exists(key) for key in keys)

    observation.delete()

    assert not ObservationImage.objects.filter(pk=image_pk).exists()
    assert set(StorageCleanupTask.objects.values_list('storage_key', flat=True)) == keys

