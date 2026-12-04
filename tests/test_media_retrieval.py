from io import BytesIO

import pytest
from django.contrib.auth.models import Group
from django.core.files.base import ContentFile
from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.media_assets.models import ObservationImage
from apps.media_assets.storage import observation_image_keys, private_media_storage
from apps.observations.models import Observation


pytestmark = pytest.mark.django_db


def png_payload(color='green'):
    payload = BytesIO()
    Image.new('RGB', (12, 8), color).save(payload, format='PNG')
    return payload.getvalue()


def create_stored_image(observation, *, payload=None, status=None):
    payload = payload or png_payload()
    keys = observation_image_keys(observation.pk, 'image/png')
    saved_key = private_media_storage().save(keys.original, ContentFile(payload))
    return ObservationImage.objects.create(
        observation=observation,
        original_key=saved_key,
        content_type='image/png',
        size=len(payload),
        processing_status=status or ObservationImage.ProcessingStatus.PENDING,
    )


def original_url(observation, image):
    return reverse(
        'observations:image-original',
        kwargs={'pk': observation.pk, 'image_pk': image.pk},
    )


def consume_streaming_response(response):
    payload = b''.join(response.streaming_content)
    response.close()
    return payload


def test_anonymous_original_request_redirects_before_lookup(client, observation):
    image = create_stored_image(observation)
    url = original_url(observation, image)

    response = client.get(url)

    assert response.status_code == 302
    assert response.url == f'{reverse("accounts:login")}?next={url}'


def test_owner_can_stream_private_original_with_safe_headers(client, owner, observation):
    payload = png_payload('blue')
    image = create_stored_image(observation, payload=payload)
    client.force_login(owner)

    response = client.get(original_url(observation, image))

    assert response.status_code == 200
    assert consume_streaming_response(response) == payload
    assert response['Content-Type'] == 'image/png'
    assert response['Content-Disposition'] == (
        f'attachment; filename="observation-{observation.pk}-image-{image.pk}.png"'
    )
    assert response['Cache-Control'] == 'private, no-store'
    assert response['X-Content-Type-Options'] == 'nosniff'
    assert image.original_key not in str(response.items())
    assert '\\' not in response['Content-Disposition']


def test_owner_can_retrieve_original_across_observation_statuses(client, owner, observation):
    image = create_stored_image(observation)
    client.force_login(owner)

    for status, _ in Observation.Status.choices:
        observation.status = status
        observation.save(update_fields={'status'})
        response = client.get(original_url(observation, image))
        assert response.status_code == 200
        response.close()


@pytest.mark.parametrize('group_name', [None, 'Expert', 'Moderator'])
def test_foreign_users_cannot_retrieve_private_original(client, expert, observation, group_name):
    image = create_stored_image(observation)
    if group_name:
        group, _ = Group.objects.get_or_create(name=group_name)
        expert.groups.add(group)
    client.force_login(expert)

    assert client.get(original_url(observation, image)).status_code == 404


def test_foreign_superuser_cannot_use_owner_endpoint(client, expert, observation):
    image = create_stored_image(observation)
    expert.is_superuser = True
    expert.is_staff = True
    expert.save(update_fields={'is_superuser', 'is_staff'})
    client.force_login(expert)

    assert client.get(original_url(observation, image)).status_code == 404


def test_mismatched_parent_and_missing_records_return_404(client, owner, observation, category):
    image = create_stored_image(observation)
    other_observation = Observation.objects.create(
        owner=owner,
        category=category,
        title='Other private observation',
        description='A separate observation.',
        observed_at=timezone.now(),
    )
    client.force_login(owner)

    assert client.get(original_url(other_observation, image)).status_code == 404
    assert client.get(reverse('observations:image-original', kwargs={'pk': 999999, 'image_pk': image.pk})).status_code == 404
    assert client.get(reverse('observations:image-original', kwargs={'pk': observation.pk, 'image_pk': 999999})).status_code == 404


def test_query_string_cannot_select_another_storage_object(client, owner, observation, category):
    first_payload = png_payload('red')
    image = create_stored_image(observation, payload=first_payload)
    other = Observation.objects.create(
        owner=owner,
        category=category,
        title='Other observation',
        description='Separate evidence.',
        observed_at=timezone.now(),
    )
    foreign_image = create_stored_image(other, payload=png_payload('blue'))
    client.force_login(owner)

    response = client.get(f'{original_url(observation, image)}?key={foreign_image.original_key}')

    assert consume_streaming_response(response) == first_payload


def test_missing_storage_object_and_backend_failure_are_safe_and_non_mutating(
    client, owner, observation, monkeypatch
):
    image = create_stored_image(observation)
    private_media_storage().delete(image.original_key)
    client.force_login(owner)

    assert client.get(original_url(observation, image)).status_code == 404
    assert ObservationImage.objects.filter(pk=image.pk).exists()

    class UnavailableStorage:
        def open(self, key):
            raise ImproperlyConfigured('unavailable')

    monkeypatch.setattr('apps.observations.views.private_media_storage', lambda: UnavailableStorage())
    assert client.get(original_url(observation, image)).status_code == 404
    assert ObservationImage.objects.filter(pk=image.pk).exists()


def test_retrieval_methods_do_not_mutate_and_post_is_not_allowed(client, owner, observation):
    image = create_stored_image(observation)
    client.force_login(owner)
    before = ObservationImage.objects.get(pk=image.pk).updated_at

    head_response = client.head(original_url(observation, image))
    post_response = client.post(original_url(observation, image))

    image.refresh_from_db()
    assert head_response.status_code == 200
    head_response.close()
    assert post_response.status_code == 405
    assert image.updated_at == before


def test_private_gallery_uses_database_metadata_without_exposing_keys(client, owner, observation):
    pending = create_stored_image(observation, status=ObservationImage.ProcessingStatus.PENDING)
    processing = create_stored_image(observation, status=ObservationImage.ProcessingStatus.PROCESSING)
    ready = create_stored_image(observation, status=ObservationImage.ProcessingStatus.READY)
    failed = create_stored_image(observation, status=ObservationImage.ProcessingStatus.FAILED)
    client.force_login(owner)

    response = client.get(reverse('observations:detail', kwargs={'pk': observation.pk}))
    content = response.content.decode()

    assert response.status_code == 200
    assert '4 of 5 image slots used. 1 remaining.' in content
    for image in (pending, processing, ready, failed):
        assert image.get_processing_status_display() in content
        assert original_url(observation, image) in content
        assert image.original_key not in content
    assert 'safe preview will be available after processing' in content


def test_gallery_hides_upload_at_limit_and_for_non_draft(client, owner, observation):
    for _ in range(5):
        create_stored_image(observation)
    client.force_login(owner)

    response = client.get(reverse('observations:detail', kwargs={'pk': observation.pk}))
    assert 'Add image' not in response.content.decode()
    assert 'maximum of five images has been reached' in response.content.decode()

    observation.status = Observation.Status.SUBMITTED
    observation.save(update_fields={'status'})
    response = client.get(reverse('observations:detail', kwargs={'pk': observation.pk}))
    assert 'Add image' not in response.content.decode()


def test_public_detail_does_not_expose_private_media_links(client, owner, observation):
    image = create_stored_image(observation)
    observation.status = Observation.Status.VERIFIED
    observation.save(update_fields={'status'})

    content = client.get(reverse('observations:public-detail', kwargs={'pk': observation.pk})).content.decode()

    assert 'Download original' not in content
    assert image.original_key not in content
    assert 'image-original' not in content
