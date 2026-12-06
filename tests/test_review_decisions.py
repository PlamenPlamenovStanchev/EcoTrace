import pytest
from django.contrib.auth.models import Permission
from django.db import IntegrityError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.observations.models import Observation
from apps.observations.services import ObservationDecisionError, decide_observation_review
from apps.verification.models import ObservationStatusHistory, VerificationReview

pytestmark = pytest.mark.django_db


def grant(user):
    user.user_permissions.add(*Permission.objects.filter(codename__in=['access_review_queue', 'decide_observation_verification']))


def review_observation(owner, expert, category):
    return Observation.objects.create(owner=owner, category=category, title='Review', description='Details.', observed_at=timezone.now(), status=Observation.Status.UNDER_REVIEW, assigned_expert=expert)


def url(observation): return reverse('observations:review-decision', kwargs={'pk': observation.pk})


@pytest.mark.parametrize('decision', [Observation.Status.VERIFIED, Observation.Status.REJECTED, Observation.Status.NEEDS_INFO])
def test_decisions_persist_review_and_history(client, owner, expert, category, decision):
    grant(expert); observation = review_observation(owner, expert, category); client.force_login(expert)
    assert client.post(url(observation), {'decision': decision, 'rationale': 'Evidence reviewed.'}).status_code == 302
    observation.refresh_from_db(); assert observation.status == decision and observation.assigned_expert == expert
    assert VerificationReview.objects.get(observation=observation).decision == decision
    assert ObservationStatusHistory.objects.get(observation=observation).to_status == decision


def test_decision_rejects_invalid_unauthorized_stale_and_duplicate(client, owner, expert, category):
    observation = review_observation(owner, expert, category); client.force_login(expert)
    assert client.post(url(observation), {'decision': Observation.Status.VERIFIED, 'rationale': ' '}).status_code == 403
    grant(expert)
    assert client.post(url(observation), {'decision': Observation.Status.VERIFIED, 'rationale': ' '}).status_code == 200
    assert client.post(url(observation), {'decision': Observation.Status.VERIFIED, 'rationale': 'Valid'}).status_code == 302
    assert client.post(url(observation), {'decision': Observation.Status.REJECTED, 'rationale': 'Again'}).status_code == 404


def test_decision_csrf_and_tampered_disabled_field(owner, expert, category):
    grant(expert); observation = review_observation(owner, expert, category); client = Client(enforce_csrf_checks=True); client.force_login(expert)
    assert client.get(url(observation)).status_code == 200
    assert client.post(url(observation), {'decision': Observation.Status.VERIFIED, 'rationale': 'Valid'}).status_code == 403
    token = client.cookies['csrftoken'].value
    assert client.post(url(observation), {'observation': 'forged', 'decision': Observation.Status.VERIFIED, 'rationale': 'Valid'}, HTTP_X_CSRFTOKEN=token).status_code == 302
    observation.refresh_from_db(); assert observation.status == Observation.Status.VERIFIED


def test_decision_rolls_back(owner, expert, category, monkeypatch):
    grant(expert); observation = review_observation(owner, expert, category)
    monkeypatch.setattr(ObservationStatusHistory, 'save', lambda *args, **kwargs: (_ for _ in ()).throw(IntegrityError('failed')))
    with pytest.raises(IntegrityError): decide_observation_review(observation_id=observation.pk, actor=expert, decision=Observation.Status.VERIFIED, rationale='Valid')
    observation.refresh_from_db(); assert observation.status == Observation.Status.UNDER_REVIEW
    assert not VerificationReview.objects.filter(observation=observation).exists()


def test_decision_service_rejects_unassigned_and_hidden(owner, expert, category):
    grant(expert)
    unassigned = Observation.objects.create(
        owner=owner,
        category=category,
        title='Unassigned review',
        description='Details.',
        observed_at=timezone.now(),
        status=Observation.Status.UNDER_REVIEW,
    )
    hidden = review_observation(owner, expert, category)
    hidden.is_hidden = True; hidden.save(update_fields=['is_hidden'])
    for observation in (unassigned, hidden):
        with pytest.raises(ObservationDecisionError):
            decide_observation_review(observation_id=observation.pk, actor=expert, decision=Observation.Status.VERIFIED, rationale='Valid')
