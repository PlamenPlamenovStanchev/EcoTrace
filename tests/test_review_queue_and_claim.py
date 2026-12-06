import pytest
from django.contrib.auth.models import Group, Permission
from django.db import IntegrityError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.observations.models import Observation
from apps.observations.services import ObservationClaimInvalid, claim_observation_review
from apps.verification.models import ObservationStatusHistory


pytestmark = pytest.mark.django_db


def grant_review_permissions(user):
    user.user_permissions.add(
        Permission.objects.get(codename='access_review_queue'),
        Permission.objects.get(codename='claim_observation_review'),
    )


def submitted_observation(owner, category, **overrides):
    defaults = {
        'owner': owner,
        'category': category,
        'title': 'Submitted river report',
        'description': 'A report awaiting expert review.',
        'observed_at': timezone.now(),
        'status': Observation.Status.SUBMITTED,
    }
    defaults.update(overrides)
    return Observation.objects.create(**defaults)


def queue_url():
    return reverse('observations:review-queue')


def workspace_url():
    return reverse('observations:review-workspace')


def claim_url(observation):
    return reverse('observations:review-claim', kwargs={'pk': observation.pk})


def test_review_queue_only_lists_eligible_observations(client, owner, expert, category):
    grant_review_permissions(expert)
    eligible = submitted_observation(owner, category, title='Eligible')
    submitted_observation(expert, category, title='Own')
    submitted_observation(owner, category, title='Hidden', is_hidden=True)
    submitted_observation(owner, category, title='Assigned', assigned_expert=expert)
    submitted_observation(owner, category, title='Draft', status=Observation.Status.DRAFT)
    client.force_login(expert)

    response = client.get(queue_url())

    assert response.status_code == 200
    assert list(response.context['observations']) == [eligible]
    content = response.content.decode()
    assert 'Eligible' in content
    assert 'Coordinates' not in content
    assert 'original_key' not in content


def test_review_routes_require_queue_permission(client, owner, expert):
    assert client.get(queue_url()).status_code == 302
    assert client.get(workspace_url()).status_code == 302

    client.force_login(owner)
    assert client.get(queue_url()).status_code == 403
    assert client.get(workspace_url()).status_code == 403

    moderator = User.objects.create_user('moderator', 'moderator@example.com', 'password')
    moderator.groups.add(Group.objects.get_or_create(name='Moderator')[0])
    client.force_login(moderator)
    assert client.get(queue_url()).status_code == 403


def test_expert_claims_observation_assigns_and_records_history(client, owner, expert, category):
    grant_review_permissions(expert)
    observation = submitted_observation(owner, category)
    client.force_login(expert)

    response = client.post(claim_url(observation))

    assert response.status_code == 302
    assert response.url == workspace_url()
    observation.refresh_from_db()
    assert observation.status == Observation.Status.UNDER_REVIEW
    assert observation.assigned_expert == expert
    history = ObservationStatusHistory.objects.get(observation=observation)
    assert (history.actor, history.from_status, history.to_status) == (
        expert,
        Observation.Status.SUBMITTED,
        Observation.Status.UNDER_REVIEW,
    )


def test_expert_cannot_claim_own_observation(client, expert, category):
    grant_review_permissions(expert)
    observation = submitted_observation(expert, category)
    client.force_login(expert)

    assert client.post(claim_url(observation)).status_code == 302
    observation.refresh_from_db()
    assert observation.status == Observation.Status.SUBMITTED
    assert observation.assigned_expert is None
    assert not ObservationStatusHistory.objects.filter(observation=observation).exists()


def test_duplicate_and_ineligible_claims_do_not_overwrite_assignment(client, owner, expert, category):
    grant_review_permissions(expert)
    observation = submitted_observation(owner, category)
    client.force_login(expert)

    assert client.post(claim_url(observation)).status_code == 302
    assert client.post(claim_url(observation)).status_code == 302
    assert client.post(claim_url(submitted_observation(owner, category, is_hidden=True))).status_code == 302
    assert client.post(claim_url(submitted_observation(owner, category, status=Observation.Status.DRAFT))).status_code == 302
    observation.refresh_from_db()
    assert observation.assigned_expert == expert
    assert ObservationStatusHistory.objects.filter(observation=observation).count() == 1


def test_claim_is_post_only_and_csrf_protected(owner, expert, category):
    grant_review_permissions(expert)
    observation = submitted_observation(owner, category)
    client = Client(enforce_csrf_checks=True)
    client.force_login(expert)

    assert client.get(claim_url(observation)).status_code == 405
    assert client.post(claim_url(observation)).status_code == 403
    observation.refresh_from_db()
    assert observation.status == Observation.Status.SUBMITTED

    client.get(queue_url())
    csrf_token = client.cookies['csrftoken'].value
    assert client.post(claim_url(observation), HTTP_X_CSRFTOKEN=csrf_token).status_code == 302


def test_claim_rolls_back_when_history_persistence_fails(owner, expert, category, monkeypatch):
    grant_review_permissions(expert)
    observation = submitted_observation(owner, category)

    def fail_history_save(*args, **kwargs):
        raise IntegrityError('history write failed')

    monkeypatch.setattr(ObservationStatusHistory, 'save', fail_history_save)

    with pytest.raises(IntegrityError, match='history write failed'):
        claim_observation_review(observation_id=observation.pk, actor=expert)

    observation.refresh_from_db()
    assert observation.status == Observation.Status.SUBMITTED
    assert observation.assigned_expert is None
    assert not ObservationStatusHistory.objects.filter(observation=observation).exists()


def test_workspace_shows_only_current_experts_under_review_observations(client, owner, expert, category):
    grant_review_permissions(expert)
    other_expert = User.objects.create_user('other-expert', 'other@example.com', 'password')
    mine = submitted_observation(
        owner,
        category,
        title='Mine',
        status=Observation.Status.UNDER_REVIEW,
        assigned_expert=expert,
    )
    submitted_observation(
        owner,
        category,
        title='Theirs',
        status=Observation.Status.UNDER_REVIEW,
        assigned_expert=other_expert,
    )
    submitted_observation(owner, category, title='Wrong status', assigned_expert=expert)
    client.force_login(expert)

    response = client.get(workspace_url())

    assert response.status_code == 200
    assert list(response.context['observations']) == [mine]


def test_claim_service_rejects_stale_status(owner, expert, category):
    grant_review_permissions(expert)
    observation = submitted_observation(owner, category, status=Observation.Status.NEEDS_INFO)

    with pytest.raises(ObservationClaimInvalid, match='no longer available'):
        claim_observation_review(observation_id=observation.pk, actor=expert)

    observation.refresh_from_db()
    assert observation.assigned_expert is None
