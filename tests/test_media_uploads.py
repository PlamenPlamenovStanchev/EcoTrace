from io import BytesIO

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.models import Group
from django.db import IntegrityError
from django.middleware.csrf import get_token
from django.test import Client
from django.urls import reverse
from PIL import Image

from apps.media_assets.forms import ObservationImageUploadForm
from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.storage import observation_image_keys, private_media_storage
from apps.media_assets import services
from apps.media_assets.services import (
    ObservationImageStorageFailure,
    create_observation_image,
)
from apps.media_assets.validators import validate_uploaded_image
from apps.observations.models import Observation


pytestmark = pytest.mark.django_db


def image_upload(image_format, *, content_type='application/octet-stream', **save_kwargs):
    payload = BytesIO()
    Image.new('RGB', (12, 8), 'green').save(payload, format=image_format, **save_kwargs)
    extension = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}[image_format]
    return SimpleUploadedFile(f'forged.{extension}', payload.getvalue(), content_type=content_type)


@pytest.mark.parametrize(
    ('image_format', 'content_type'),
    [('JPEG', 'image/jpeg'), ('PNG', 'image/png'), ('WEBP', 'image/webp')],
)
def test_validator_accepts_actual_supported_formats(image_format, content_type):
    uploaded_file = image_upload(image_format, content_type='text/plain')

    result = validate_uploaded_image(uploaded_file)

    assert result.content_type == content_type
    assert result.size == uploaded_file.size
    assert uploaded_file.tell() == 0


def test_validator_rejects_text_renamed_as_image():
    uploaded_file = SimpleUploadedFile('not-image.jpg', b'not an image', content_type='image/jpeg')

    form = ObservationImageUploadForm(files={'image': uploaded_file})

    assert not form.is_valid()
    assert 'image' in form.errors


def test_validator_rejects_empty_and_truncated_uploads():
    empty = SimpleUploadedFile('empty.png', b'', content_type='image/png')
    truncated = image_upload('PNG')
    truncated = SimpleUploadedFile('cut.png', truncated.read()[:12], content_type='image/png')

    assert not ObservationImageUploadForm(files={'image': empty}).is_valid()
    assert not ObservationImageUploadForm(files={'image': truncated}).is_valid()


def test_validator_rejects_oversized_and_dimension_limited_images(monkeypatch):
    from apps.media_assets import validators

    normal = image_upload('PNG')
    monkeypatch.setattr(validators, 'MAX_IMAGE_SIZE_BYTES', normal.size)
    assert validate_uploaded_image(normal).size == normal.size
    normal.seek(0)
    monkeypatch.setattr(validators, 'MAX_IMAGE_SIZE_BYTES', normal.size - 1)
    with pytest.raises(ValidationError):
        validate_uploaded_image(normal)

    monkeypatch.setattr(validators, 'MAX_IMAGE_DIMENSION', 10)
    with pytest.raises(ValidationError):
        validate_uploaded_image(image_upload('PNG'))

    monkeypatch.setattr(validators, 'MAX_IMAGE_DIMENSION', 100)
    monkeypatch.setattr(validators, 'MAX_IMAGE_PIXELS', 50)
    with pytest.raises(ValidationError):
        validate_uploaded_image(image_upload('PNG'))


def test_validator_rejects_animated_webp():
    payload = BytesIO()
    first = Image.new('RGB', (8, 8), 'red')
    second = Image.new('RGB', (8, 8), 'blue')
    first.save(payload, format='WEBP', save_all=True, append_images=[second])
    upload = SimpleUploadedFile('animated.webp', payload.getvalue(), content_type='image/webp')

    form = ObservationImageUploadForm(files={'image': upload})

    assert not form.is_valid()
    assert 'image' in form.errors


def upload_url(observation):
    return reverse('observations:image-upload', kwargs={'pk': observation.pk})


def test_anonymous_upload_routes_redirect_to_login(client, observation):
    url = upload_url(observation)

    assert client.get(url).status_code == 302
    assert client.post(url, {'image': image_upload('PNG')}).status_code == 302


def test_owner_draft_upload_form_renders_as_regular_form(client, owner, observation):
    client.force_login(owner)

    response = client.get(upload_url(observation))

    assert response.status_code == 200
    assert isinstance(response.context['form'], ObservationImageUploadForm)
    assert 'enctype="multipart/form-data"' in response.content.decode()


def test_owner_draft_upload_creates_private_pending_image_and_uses_prg(client, owner, observation):
    client.force_login(owner)
    upload = image_upload('JPEG', content_type='text/plain')
    expected_payload = upload.read()
    upload.seek(0)

    response = client.post(
        upload_url(observation),
        {
            'image': upload,
            'original_key': 'attacker-controlled.jpg',
            'content_type': 'image/gif',
            'size': 1,
            'processing_status': ObservationImage.ProcessingStatus.READY,
        },
    )

    assert response.status_code == 302
    assert response.url == reverse('observations:detail', kwargs={'pk': observation.pk})
    image = ObservationImage.objects.get(observation=observation)
    assert image.content_type == 'image/jpeg'
    assert image.size == upload.size
    assert image.processing_status == ObservationImage.ProcessingStatus.PENDING
    assert image.original_key.startswith(f'observations/{observation.pk}/')
    assert image.optimized_key is None
    assert image.thumbnail_key is None
    assert private_media_storage().exists(image.original_key)
    with private_media_storage().open(image.original_key) as stored_file:
        assert stored_file.read() == expected_payload


@pytest.mark.parametrize(
    'status',
    [choice for choice, _ in Observation.Status.choices if choice != Observation.Status.DRAFT],
)
def test_foreign_owner_and_non_draft_uploads_are_hidden(client, owner, expert, observation, status):
    client.force_login(expert)
    assert client.get(upload_url(observation)).status_code == 404
    assert client.post(upload_url(observation), {'image': image_upload('PNG')}).status_code == 404

    observation.status = status
    observation.save(update_fields={'status'})
    client.force_login(owner)
    assert client.get(upload_url(observation)).status_code == 404
    assert client.post(upload_url(observation), {'image': image_upload('PNG')}).status_code == 404
    assert ObservationImage.objects.count() == 0


@pytest.mark.parametrize('group_name', ['Expert', 'Moderator'])
def test_group_membership_does_not_grant_foreign_upload_access(
    client, expert, observation, group_name
):
    group, _ = Group.objects.get_or_create(name=group_name)
    expert.groups.add(group)
    client.force_login(expert)

    assert client.get(upload_url(observation)).status_code == 404
    assert client.post(upload_url(observation), {'image': image_upload('PNG')}).status_code == 404


def test_invalid_upload_creates_no_database_record_or_object(client, owner, observation):
    client.force_login(owner)
    response = client.post(
        upload_url(observation),
        {'image': SimpleUploadedFile('fake.jpg', b'not-image', content_type='image/jpeg')},
    )

    assert response.status_code == 200
    assert ObservationImage.objects.count() == 0
    assert not private_media_storage().backend.exists('observations/1/0123456789abcdef0123456789abcdef/original.jpg')


def test_fifth_image_is_allowed_and_sixth_is_rejected(client, owner, observation):
    client.force_login(owner)
    for _ in range(5):
        assert client.post(upload_url(observation), {'image': image_upload('PNG')}).status_code == 302

    response = client.post(upload_url(observation), {'image': image_upload('PNG')})

    assert response.status_code == 200
    assert ObservationImage.objects.filter(observation=observation).count() == 5
    assert 'maximum of five images' in response.content.decode()


def test_failed_images_count_towards_upload_limit(client, owner, observation):
    client.force_login(owner)
    for index in range(5):
        keys = observation_image_keys(
            observation.pk,
            'image/png',
        )
        ObservationImage.objects.create(
            observation=observation,
            original_key=keys.original,
            content_type='image/png',
            size=1,
            processing_status=ObservationImage.ProcessingStatus.FAILED,
        )

    response = client.post(upload_url(observation), {'image': image_upload('PNG')})

    assert response.status_code == 200
    assert ObservationImage.objects.filter(observation=observation).count() == 5


def test_upload_requires_csrf_token(owner, observation):
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)
    url = upload_url(observation)
    assert client.post(url, {'image': image_upload('PNG')}).status_code == 403

    response = client.get(url)
    token = get_token(response.wsgi_request)
    assert client.post(url, {'image': image_upload('PNG'), 'csrfmiddlewaretoken': token}).status_code == 302


@pytest.mark.django_db(transaction=True)
def test_database_failure_compensates_only_the_newly_saved_object(monkeypatch, owner, observation):
    upload = image_upload('PNG')
    validated = validate_uploaded_image(upload)
    original_save = ObservationImage.save

    class RecordingStorage:
        saved_key = None

        def __init__(self, delegate):
            self.delegate = delegate

        def save(self, key, content):
            self.saved_key = self.delegate.save(key, content)
            return self.saved_key

        def size(self, key):
            return self.delegate.size(key)

        def delete(self, key):
            return self.delegate.delete(key)

        def exists(self, key):
            return self.delegate.exists(key)

    storage = RecordingStorage(private_media_storage())
    monkeypatch.setattr(services, 'private_media_storage', lambda: storage)

    def failed_save(self, *args, **kwargs):
        raise IntegrityError('simulated database failure')

    monkeypatch.setattr(ObservationImage, 'save', failed_save)
    with pytest.raises(ObservationImageStorageFailure):
        create_observation_image(
            observation_id=observation.pk,
            owner=owner,
            uploaded_file=upload,
            validated_image=validated,
        )

    monkeypatch.setattr(ObservationImage, 'save', original_save)
    assert ObservationImage.objects.count() == 0
    assert storage.saved_key is not None
    assert not storage.exists(storage.saved_key)


@pytest.mark.django_db(transaction=True)
def test_storage_failure_does_not_create_image_record(monkeypatch, owner, observation):
    class FailedStorage:
        def save(self, key, content):
            raise OSError('simulated storage failure')

    monkeypatch.setattr(services, 'private_media_storage', lambda: FailedStorage())
    upload = image_upload('PNG')

    with pytest.raises(ObservationImageStorageFailure):
        create_observation_image(
            observation_id=observation.pk,
            owner=owner,
            uploaded_file=upload,
            validated_image=validate_uploaded_image(upload),
        )

    assert ObservationImage.objects.count() == 0


@pytest.mark.django_db(transaction=True)
def test_upload_does_not_reuse_a_cleanup_reserved_key(monkeypatch, owner, observation):
    upload = image_upload('PNG')
    validated = validate_uploaded_image(upload)
    retired = observation_image_keys(
        observation.pk,
        'image/png',
        image_id='01234567-89ab-cdef-0123-456789abcdef',
    )
    fresh = observation_image_keys(
        observation.pk,
        'image/png',
        image_id='fedcba98-7654-3210-fedc-ba9876543210',
    )
    StorageCleanupTask.objects.create(storage_key=retired.original)
    generated = iter((retired, fresh))
    monkeypatch.setattr(services, 'observation_image_keys', lambda *args: next(generated))

    image = create_observation_image(
        observation_id=observation.pk,
        owner=owner,
        uploaded_file=upload,
        validated_image=validated,
    )

    assert image.original_key == fresh.original
    assert private_media_storage().exists(fresh.original)
    assert not private_media_storage().exists(retired.original)
