from io import BytesIO

import pytest
from django.contrib.auth.models import Group, Permission
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.models import User
from apps.media_assets.models import ObservationImage
from apps.media_assets.services import observation_image_keys
from apps.media_assets.storage import private_media_storage
from apps.observations.models import Observation


pytestmark = pytest.mark.django_db


def grant_review_permissions(user):
    user.user_permissions.add(*Permission.objects.filter(codename__in=[
        'access_review_queue', 'decide_observation_verification',
    ]))


def review_observation(owner, expert, category, **overrides):
    values = {
        'owner': owner, 'assigned_expert': expert, 'category': category,
        'title': 'Private review evidence', 'description': 'Evidence details for expert review.',
        'observed_at': timezone.now(), 'status': Observation.Status.UNDER_REVIEW,
    }
    values.update(overrides)
    return Observation.objects.create(**values)


def png_payload():
    payload = BytesIO()
    Image.new('RGB', (12, 8), 'blue').save(payload, format='PNG')
    return payload.getvalue()


def stored_ready_image(observation):
    payload = png_payload()
    keys = observation_image_keys(observation.pk, 'image/png')
    storage = private_media_storage()
    return ObservationImage.objects.create(
        observation=observation, original_key=storage.save(keys.original, ContentFile(payload)),
        optimized_key=storage.save(keys.optimized, ContentFile(payload)),
        thumbnail_key=storage.save(keys.thumbnail, ContentFile(payload)), content_type='image/png',
        size=len(payload), processing_status=ObservationImage.ProcessingStatus.READY,
    )


def detail_url(observation):
    return reverse('observations:review-detail', kwargs={'pk': observation.pk})


def original_url(observation, image):
    return reverse('observations:review-image-original', kwargs={'pk': observation.pk, 'image_pk': image.pk})


def preview_url(observation, image):
    return reverse('observations:review-image-derivative', kwargs={'pk': observation.pk, 'image_pk': image.pk, 'variant': 'optimized'})


def test_assigned_expert_can_inspect_content_and_private_evidence(client, owner, expert, category):
    grant_review_permissions(expert)
    observation = review_observation(owner, expert, category)
    image = stored_ready_image(observation)
    client.force_login(expert)

    detail = client.get(detail_url(observation))
    original = client.get(original_url(observation, image))
    preview = client.get(preview_url(observation, image))

    assert detail.status_code == original.status_code == preview.status_code == 200
    assert observation.description in detail.content.decode()
    assert observation.latitude is None and observation.longitude is None
    assert image.original_key not in detail.content.decode()
    assert original['Cache-Control'] == preview['Cache-Control'] == 'private, no-store'
    assert original['X-Content-Type-Options'] == preview['X-Content-Type-Options'] == 'nosniff'
    assert image.original_key not in str(original.items())
    original.close(); preview.close()


@pytest.mark.parametrize('actor_kind', ['anonymous', 'observer', 'moderator', 'unrelated_expert'])
def test_non_assigned_requesters_are_denied(client, owner, expert, category, actor_kind):
    observation = review_observation(owner, expert, category)
    image = stored_ready_image(observation)
    if actor_kind == 'observer':
        client.force_login(User.objects.create_user('observer', 'observer@example.com', 'password'))
    elif actor_kind == 'moderator':
        moderator = User.objects.create_user('moderator', 'moderator@example.com', 'password')
        moderator.groups.add(Group.objects.get_or_create(name='Moderator')[0]); client.force_login(moderator)
    elif actor_kind == 'unrelated_expert':
        other = User.objects.create_user('other', 'other@example.com', 'password')
        grant_review_permissions(other); client.force_login(other)

    assert client.get(detail_url(observation)).status_code in {302, 403, 404}
    assert client.get(original_url(observation, image)).status_code in {302, 403, 404}
    assert client.get(preview_url(observation, image)).status_code in {302, 403, 404}


@pytest.mark.parametrize('changes', [
    {'is_hidden': True}, {'assigned_expert': None}, {'status': Observation.Status.NEEDS_INFO},
])
def test_ineligible_observation_denies_expert_on_every_route(client, owner, expert, category, changes):
    grant_review_permissions(expert)
    observation = review_observation(owner, expert, category, **changes)
    image = stored_ready_image(observation)
    client.force_login(expert)

    assert client.get(detail_url(observation)).status_code == 404
    assert client.get(original_url(observation, image)).status_code == 404
    assert client.get(preview_url(observation, image)).status_code == 404


def test_permission_revocation_and_reassignment_recheck_access(client, owner, expert, category):
    grant_review_permissions(expert)
    observation = review_observation(owner, expert, category)
    image = stored_ready_image(observation)
    client.force_login(expert)
    assert client.get(original_url(observation, image)).status_code == 200

    expert.user_permissions.remove(Permission.objects.get(codename='decide_observation_verification'))
    assert client.get(original_url(observation, image)).status_code == 403
    grant_review_permissions(expert)
    other = User.objects.create_user('replacement', 'replacement@example.com', 'password')
    observation.assigned_expert = other; observation.save(update_fields=['assigned_expert'])
    assert client.get(original_url(observation, image)).status_code == 404


def test_tampered_image_and_observation_ids_are_denied(client, owner, expert, category):
    grant_review_permissions(expert)
    observation = review_observation(owner, expert, category)
    image = stored_ready_image(observation)
    other = review_observation(owner, expert, category, title='Other review')
    other_image = stored_ready_image(other)
    client.force_login(expert)

    assert client.get(original_url(other, image)).status_code == 404
    assert client.get(original_url(observation, other_image)).status_code == 404


def test_existing_owner_access_remains_intact(client, owner, expert, category):
    observation = review_observation(owner, expert, category)
    image = stored_ready_image(observation)
    client.force_login(owner)

    response = client.get(reverse('observations:image-original', kwargs={'pk': observation.pk, 'image_pk': image.pk}))
    assert response.status_code == 200
    response.close()


def test_review_detail_does_not_leak_sensitive_location_or_storage_metadata(client, owner, expert, category):
    grant_review_permissions(expert)
    observation = review_observation(owner, expert, category, latitude='42.6977', longitude='23.3219')
    image = stored_ready_image(observation)
    client.force_login(expert)

    content = client.get(detail_url(observation)).content.decode()
    assert '42.6977' not in content and '23.3219' not in content
    assert image.original_key not in content and image.optimized_key not in content


def test_public_detail_still_does_not_expose_expert_evidence_routes(client, owner, expert, category):
    observation = review_observation(
        owner, expert, category, status=Observation.Status.VERIFIED, assigned_expert=None,
    )
    image = stored_ready_image(observation)

    content = client.get(reverse('observations:public-detail', kwargs={'pk': observation.pk})).content.decode()
    assert image.original_key not in content
    assert 'review-image-original' not in content
    assert f'/reviews/{observation.pk}/images/' not in content
