import pytest
from django.contrib.auth.models import Permission
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.engagement.models import Collection, Comment
from apps.media_assets.models import ObservationImage
from apps.media_assets.services import observation_image_keys
from apps.media_assets.storage import private_media_storage
from apps.observations.models import Category, Observation
from apps.observations.services import archive_observation, decide_observation_review
from apps.verification.models import ObservationStatusHistory


pytestmark = pytest.mark.django_db


def observation(owner, category, **overrides):
    values = {
        'owner': owner, 'category': category, 'title': 'Lifecycle observation',
        'description': 'Private lifecycle details.', 'observed_at': timezone.now(),
        'status': Observation.Status.VERIFIED,
    }
    values.update(overrides)
    return Observation.objects.create(**values)


def create_url(observation):
    return reverse('engagement:comment-create', kwargs={'observation_pk': observation.pk})


def test_review_completion_then_archive_revokes_all_public_and_expert_paths(client, owner, expert, category):
    expert.user_permissions.add(*Permission.objects.filter(codename__in=[
        'access_review_queue', 'decide_observation_verification',
    ]))
    observed = observation(owner, category, status=Observation.Status.UNDER_REVIEW, assigned_expert=expert)
    keys = observation_image_keys(observed.pk, 'image/png')
    storage = private_media_storage()
    image = ObservationImage.objects.create(
        observation=observed, original_key=storage.save(keys.original, ContentFile(b'original')),
        optimized_key=storage.save(keys.optimized, ContentFile(b'preview')),
        thumbnail_key=storage.save(keys.thumbnail, ContentFile(b'thumb')),
        content_type='image/png', size=8, processing_status=ObservationImage.ProcessingStatus.READY,
    )
    expert_original = reverse('observations:review-image-original', kwargs={'pk': observed.pk, 'image_pk': image.pk})
    client.force_login(expert)
    assert client.get(expert_original).status_code == 200

    decide_observation_review(
        observation_id=observed.pk, actor=expert, decision=Observation.Status.VERIFIED, rationale='Confirmed.',
    )
    assert client.get(expert_original).status_code == 404

    collector = User.objects.create_user('collector', 'collector@example.com', 'password')
    collection = Collection.objects.create(owner=collector, name='Tracked')
    collection.observations.add(observed)
    comment = Comment.objects.create(observation=observed, author=collector, body='Keep this.')
    archive_observation(observation_id=observed.pk, actor=owner)

    client.force_login(collector)
    assert client.get(reverse('observations:public-detail', kwargs={'pk': observed.pk})).status_code == 404
    assert observed.title not in client.get(reverse('engagement:collection-detail', kwargs={'pk': collection.pk})).content.decode()
    assert client.post(create_url(observed), {'body': 'Blocked.'}).status_code == 404
    assert client.post(reverse('engagement:comment-delete', kwargs={'pk': comment.pk})).status_code == 302
    assert not Comment.objects.filter(pk=comment.pk).exists()


def test_collection_and_comment_requests_preserve_observation_authority_state(client, owner, expert, category):
    observed = observation(expert, category)
    observer = User.objects.create_user('observer', 'observer@example.com', 'password')
    client.force_login(observer)
    create_collection = reverse('engagement:collection-create')
    assert client.post(create_collection, {
        'name': 'Public set', 'description': 'Notes', 'observations': [observed.pk],
        'owner': expert.pk, 'status': Observation.Status.ARCHIVED,
    }).status_code == 302
    collection = Collection.objects.get(owner=observer)
    assert client.post(create_url(observed), {
        'body': 'Public comment', 'author': expert.pk, 'observation': owner.pk, 'is_moderated': 'on',
    }).status_code == 302

    observed.refresh_from_db()
    comment = Comment.objects.get()
    assert collection.owner == observer and list(collection.observations.all()) == [observed]
    assert (observed.owner, observed.status, observed.assigned_expert) == (expert, Observation.Status.VERIFIED, None)
    assert (comment.author, comment.observation, comment.is_moderated) == (observer, observed, False)
    assert not ObservationStatusHistory.objects.filter(observation=observed).exists()


def test_hidden_parent_delete_confirmation_does_not_expose_private_parent_content(client, owner, expert, category):
    observed = observation(
        expert, category, is_hidden=True, description='Private detail secret@example.com',
        latitude='42.123456', longitude='23.654321', region_label='Exact private region',
    )
    comment = Comment.objects.create(observation=observed, author=owner, body='My removable comment')
    client.force_login(owner)

    content = client.get(reverse('engagement:comment-delete', kwargs={'pk': comment.pk})).content.decode()
    assert 'Private detail' not in content and 'secret@example.com' not in content
    assert '42.123456' not in content and '23.654321' not in content and 'Exact private region' not in content


def test_public_comment_pagination_has_no_private_email_or_storage_leak(client, owner, expert, category):
    observed = observation(expert, category)
    for index in range(11):
        Comment.objects.create(observation=observed, author=owner, body=f'Comment {index}')
    image = ObservationImage.objects.create(
        observation=observed, original_key=f'observations/{observed.pk}/private-original.png',
        content_type='image/png', size=1,
    )

    first = client.get(reverse('observations:public-detail', kwargs={'pk': observed.pk}))
    second = client.get(reverse('observations:public-detail', kwargs={'pk': observed.pk}), {'page': 2})
    assert 'Page 1 of 2' in first.content.decode()
    assert 'Comment 10' in second.content.decode()
    assert owner.email not in first.content.decode() and image.original_key not in first.content.decode()


def test_foreign_collection_route_and_hidden_public_route_remain_isolated(client, owner, expert, category):
    observed = observation(expert, category, is_hidden=True)
    collection = Collection.objects.create(owner=owner, name='Private collection')
    collection.observations.add(observed)
    client.force_login(expert)

    assert client.get(reverse('engagement:collection-detail', kwargs={'pk': collection.pk})).status_code == 404
    assert client.get(reverse('observations:public-detail', kwargs={'pk': observed.pk})).status_code == 404
