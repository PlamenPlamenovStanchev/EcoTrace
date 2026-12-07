import pytest
from django.contrib.auth.models import Permission
from django.db import IntegrityError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.media_assets.models import ObservationImage
from apps.observations.models import Observation
from apps.observations.services import (
    ObservationArchiveInvalid,
    ObservationArchiveNotAllowed,
    archive_observation,
)
from apps.verification.models import ObservationStatusHistory, VerificationReview


pytestmark = pytest.mark.django_db


def completed_observation(owner, category, status=Observation.Status.VERIFIED):
    return Observation.objects.create(
        owner=owner, category=category, title='Completed observation',
        description='Completed observation details.', observed_at=timezone.now(), status=status,
    )


def archive_url(observation):
    return reverse('observations:archive', kwargs={'pk': observation.pk})


@pytest.mark.parametrize('status', [Observation.Status.VERIFIED, Observation.Status.REJECTED])
def test_owner_archives_completed_observation_and_records_one_history(owner, category, status):
    observation = completed_observation(owner, category, status)

    archived = archive_observation(observation_id=observation.pk, actor=owner)

    observation.refresh_from_db()
    assert archived.pk == observation.pk and observation.status == Observation.Status.ARCHIVED
    history = ObservationStatusHistory.objects.filter(observation=observation)
    assert history.count() == 1
    assert (history.get().actor, history.get().from_status, history.get().to_status) == (
        owner, status, Observation.Status.ARCHIVED,
    )


def test_explicitly_authorized_moderator_can_archive(client, owner, expert, category):
    observation = completed_observation(owner, category)
    expert.user_permissions.add(Permission.objects.get(codename='moderate_observation_visibility'))
    client.force_login(expert)

    assert client.get(archive_url(observation)).status_code == 200
    assert client.post(archive_url(observation)).status_code == 302
    observation.refresh_from_db()
    assert observation.status == Observation.Status.ARCHIVED
    assert ObservationStatusHistory.objects.get(observation=observation).actor == expert


@pytest.mark.parametrize('actor_kind', ['anonymous', 'observer', 'expert'])
def test_unauthorized_actors_cannot_archive(client, owner, expert, category, actor_kind):
    observation = completed_observation(owner, category)
    if actor_kind == 'observer':
        client.force_login(User.objects.create_user('observer', 'observer@example.com', 'password'))
    elif actor_kind == 'expert':
        expert.user_permissions.add(Permission.objects.get(codename='access_review_queue'))
        client.force_login(expert)

    assert client.post(archive_url(observation)).status_code in {302, 404}
    observation.refresh_from_db()
    assert observation.status == Observation.Status.VERIFIED
    assert not ObservationStatusHistory.objects.filter(observation=observation).exists()


@pytest.mark.parametrize('status', [Observation.Status.DRAFT, Observation.Status.SUBMITTED, Observation.Status.UNDER_REVIEW, Observation.Status.NEEDS_INFO])
def test_invalid_or_duplicate_archive_attempts_do_not_mutate(owner, category, status):
    observation = completed_observation(owner, category, status)
    before = ObservationStatusHistory.objects.filter(observation=observation).count()

    with pytest.raises(ObservationArchiveInvalid):
        archive_observation(observation_id=observation.pk, actor=owner)

    observation.refresh_from_db()
    assert observation.status == status
    assert ObservationStatusHistory.objects.filter(observation=observation).count() == before


def test_duplicate_archive_attempt_is_rejected_without_extra_history(owner, category):
    observation = completed_observation(owner, category)
    archive_observation(observation_id=observation.pk, actor=owner)

    with pytest.raises(ObservationArchiveInvalid):
        archive_observation(observation_id=observation.pk, actor=owner)

    observation.refresh_from_db()
    assert observation.status == Observation.Status.ARCHIVED
    assert ObservationStatusHistory.objects.filter(observation=observation).count() == 1


def test_confirmation_get_is_read_only_and_post_requires_csrf(owner, category):
    observation = completed_observation(owner, category)
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)

    assert client.get(archive_url(observation)).status_code == 200
    observation.refresh_from_db()
    assert observation.status == Observation.Status.VERIFIED
    assert client.post(archive_url(observation)).status_code == 403
    observation.refresh_from_db()
    assert observation.status == Observation.Status.VERIFIED

    token = client.cookies['csrftoken'].value
    assert client.post(archive_url(observation), HTTP_X_CSRFTOKEN=token).status_code == 302


def test_archive_rolls_back_status_when_history_persistence_fails(owner, category, monkeypatch):
    observation = completed_observation(owner, category)

    def fail_history_save(*args, **kwargs):
        raise IntegrityError('history write failed')

    monkeypatch.setattr(ObservationStatusHistory, 'save', fail_history_save)
    with pytest.raises(IntegrityError, match='history write failed'):
        archive_observation(observation_id=observation.pk, actor=owner)

    observation.refresh_from_db()
    assert observation.status == Observation.Status.VERIFIED
    assert not ObservationStatusHistory.objects.filter(observation=observation).exists()


def test_archiving_preserves_images_reviews_and_existing_history(owner, expert, category):
    observation = completed_observation(owner, category)
    image = ObservationImage.objects.create(
        observation=observation, original_key=f'observations/{observation.pk}/original.png',
        content_type='image/png', size=1,
    )
    review = VerificationReview.objects.create(
        observation=observation, expert=expert, decision=Observation.Status.VERIFIED,
        rationale='Verified evidence.',
    )
    existing = ObservationStatusHistory.objects.create(
        observation=observation, actor=expert, from_status=Observation.Status.UNDER_REVIEW,
        to_status=Observation.Status.VERIFIED,
    )

    archive_observation(observation_id=observation.pk, actor=owner)

    assert ObservationImage.objects.filter(pk=image.pk).exists()
    assert VerificationReview.objects.filter(pk=review.pk).exists()
    assert ObservationStatusHistory.objects.filter(pk=existing.pk).exists()
    assert ObservationStatusHistory.objects.filter(observation=observation).count() == 2


def test_archived_observation_is_private_to_owner_and_removed_from_public(client, owner, category):
    observation = completed_observation(owner, category)
    client.force_login(owner)
    assert client.post(archive_url(observation)).status_code == 302

    assert client.get(reverse('observations:detail', kwargs={'pk': observation.pk})).status_code == 200
    assert client.get(reverse('observations:public-detail', kwargs={'pk': observation.pk})).status_code == 404
    assert observation.title not in client.get(reverse('observations:public-list')).content.decode()


def test_owner_detail_shows_archive_action_only_for_completed_observations(client, owner, category):
    completed = completed_observation(owner, category)
    incomplete = completed_observation(owner, category, Observation.Status.DRAFT)
    client.force_login(owner)

    assert 'Archive observation' in client.get(reverse('observations:detail', kwargs={'pk': completed.pk})).content.decode()
    assert 'Archive observation' not in client.get(reverse('observations:detail', kwargs={'pk': incomplete.pk})).content.decode()


def test_archive_service_rechecks_authorization(owner, expert, category):
    observation = completed_observation(owner, category)
    with pytest.raises(ObservationArchiveNotAllowed):
        archive_observation(observation_id=observation.pk, actor=expert)
