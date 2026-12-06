from datetime import timedelta

import pytest
from django.db import IntegrityError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.media_assets.models import ObservationImage
from apps.observations.models import Observation
from apps.observations.services import ObservationSubmissionInvalid, submit_observation
from apps.verification.models import ObservationStatusHistory


pytestmark = pytest.mark.django_db


def submit_url(observation):
    return reverse('observations:submit', kwargs={'pk': observation.pk})


def ready_image(observation):
    return ObservationImage.objects.create(
        observation=observation,
        original_key=f'observations/{observation.pk}/submission-test/original.png',
        content_type='image/png',
        size=1,
        processing_status=ObservationImage.ProcessingStatus.READY,
    )


def test_owner_submits_draft_and_persists_single_history_event(client, owner, observation):
    ready_image(observation)
    client.force_login(owner)

    response = client.post(submit_url(observation))

    assert response.status_code == 302
    assert response.url == reverse('observations:detail', kwargs={'pk': observation.pk})
    observation.refresh_from_db()
    assert observation.status == Observation.Status.SUBMITTED
    history = ObservationStatusHistory.objects.get(observation=observation)
    assert (history.actor, history.from_status, history.to_status) == (
        owner,
        Observation.Status.DRAFT,
        Observation.Status.SUBMITTED,
    )


def test_owner_resubmits_needs_information_observation(client, owner, observation):
    ready_image(observation)
    observation.status = Observation.Status.NEEDS_INFO
    observation.save(update_fields=('status',))
    client.force_login(owner)

    assert client.post(submit_url(observation)).status_code == 302
    observation.refresh_from_db()
    assert observation.status == Observation.Status.SUBMITTED
    assert ObservationStatusHistory.objects.get(observation=observation).from_status == Observation.Status.NEEDS_INFO


def test_submission_rejects_missing_ready_image_and_preserves_draft(client, owner, observation):
    image = ready_image(observation)
    image.processing_status = ObservationImage.ProcessingStatus.PENDING
    image.save(update_fields=('processing_status',))
    client.force_login(owner)

    response = client.post(submit_url(observation))

    assert response.status_code == 200
    assert 'fully processed image' in response.content.decode()
    observation.refresh_from_db()
    assert observation.status == Observation.Status.DRAFT
    assert not ObservationStatusHistory.objects.filter(observation=observation).exists()


def test_submission_owner_and_status_boundaries(client, owner, expert, observation):
    ready_image(observation)
    url = submit_url(observation)

    assert client.get(url).status_code == 302
    assert client.post(url).status_code == 302
    client.force_login(expert)
    assert client.get(url).status_code == 404
    assert client.post(url).status_code == 404

    client.force_login(owner)
    observation.status = Observation.Status.VERIFIED
    observation.save(update_fields=('status',))
    assert client.get(url).status_code == 404
    assert client.post(url).status_code == 404


def test_submission_get_is_safe_and_post_requires_csrf(owner, observation):
    ready_image(observation)
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)
    url = submit_url(observation)

    assert client.get(url).status_code == 200
    observation.refresh_from_db()
    assert observation.status == Observation.Status.DRAFT
    assert client.post(url).status_code == 403
    observation.refresh_from_db()
    assert observation.status == Observation.Status.DRAFT

    csrf_token = client.cookies['csrftoken'].value
    assert client.post(url, HTTP_X_CSRFTOKEN=csrf_token).status_code == 302


def test_duplicate_submission_creates_no_duplicate_history(client, owner, observation):
    ready_image(observation)
    client.force_login(owner)
    url = submit_url(observation)

    assert client.post(url).status_code == 302
    assert client.post(url).status_code == 404
    assert ObservationStatusHistory.objects.filter(observation=observation).count() == 1


def test_submission_rolls_back_status_when_history_persistence_fails(owner, observation, monkeypatch):
    ready_image(observation)

    def fail_history_save(*args, **kwargs):
        raise IntegrityError('history write failed')

    monkeypatch.setattr(ObservationStatusHistory, 'save', fail_history_save)

    with pytest.raises(IntegrityError, match='history write failed'):
        submit_observation(observation_id=observation.pk, actor=owner)

    observation.refresh_from_db()
    assert observation.status == Observation.Status.DRAFT
    assert not ObservationStatusHistory.objects.filter(observation=observation).exists()


def test_hidden_observation_is_rejected_by_service(owner, observation):
    ready_image(observation)
    observation.is_hidden = True
    observation.save(update_fields=('is_hidden',))

    with pytest.raises(ObservationSubmissionInvalid, match='Hidden observations'):
        submit_observation(observation_id=observation.pk, actor=owner)

    observation.refresh_from_db()
    assert observation.status == Observation.Status.DRAFT


def test_invalid_observation_data_is_rejected_by_service(owner, observation):
    ready_image(observation)
    Observation.objects.filter(pk=observation.pk).update(observed_at=timezone.now() + timedelta(days=1))

    with pytest.raises(ObservationSubmissionInvalid, match='Complete the observation details'):
        submit_observation(observation_id=observation.pk, actor=owner)

    observation.refresh_from_db()
    assert observation.status == Observation.Status.DRAFT
