import pytest
from django.contrib.auth.models import Permission
from django.db import transaction
from django.utils import timezone

from apps.notifications.models import Notification
from apps.observations.models import Observation
from apps.observations.services import ObservationDecisionError, decide_observation_review
from apps.verification.models import VerificationReview


pytestmark = pytest.mark.django_db


def grant(expert):
    expert.user_permissions.add(*Permission.objects.filter(codename__in=['access_review_queue', 'decide_observation_verification']))


def review_observation(owner, expert, category):
    return Observation.objects.create(
        owner=owner, category=category, title='Review', description='Details.',
        observed_at=timezone.now(), status=Observation.Status.UNDER_REVIEW,
        assigned_expert=expert,
    )


@pytest.mark.parametrize('decision,kind,message', [
    (Observation.Status.VERIFIED, Notification.Kind.OBSERVATION_VERIFIED, 'verified'),
    (Observation.Status.REJECTED, Notification.Kind.OBSERVATION_REJECTED, 'rejected'),
    (Observation.Status.NEEDS_INFO, Notification.Kind.NEEDS_INFO, 'more information'),
])
def test_expert_decision_notifies_owner(owner, expert, category, decision, kind, message, django_capture_on_commit_callbacks):
    grant(expert)
    observation = review_observation(owner, expert, category)
    with django_capture_on_commit_callbacks(execute=True):
        decide_observation_review(observation_id=observation.pk, actor=expert, decision=decision, rationale='Internal rationale.')
    notification = Notification.objects.get()
    assert notification.recipient_id == owner.pk
    assert notification.kind == kind
    assert message in notification.message
    assert notification.target_identifier == str(observation.pk)
    assert 'Internal rationale.' not in notification.message


def test_repeated_delivery_is_deduplicated_and_later_review_is_distinct(owner, expert, category, django_capture_on_commit_callbacks):
    grant(expert)
    observation = review_observation(owner, expert, category)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        decide_observation_review(observation_id=observation.pk, actor=expert, decision=Observation.Status.NEEDS_INFO, rationale='Private rationale.')
    callbacks[0]()
    assert Notification.objects.count() == 1
    observation.status = Observation.Status.UNDER_REVIEW
    observation.save(update_fields=['status', 'updated_at'])
    with django_capture_on_commit_callbacks(execute=True):
        decide_observation_review(observation_id=observation.pk, actor=expert, decision=Observation.Status.VERIFIED, rationale='Second private rationale.')
    assert Notification.objects.count() == 2
    assert VerificationReview.objects.filter(observation=observation).count() == 2


def test_rollback_and_unauthorized_transition_do_not_notify(owner, expert, category, django_capture_on_commit_callbacks):
    observation = review_observation(owner, expert, category)
    with pytest.raises(ObservationDecisionError):
        decide_observation_review(observation_id=observation.pk, actor=expert, decision=Observation.Status.VERIFIED, rationale='No permission.')
    grant(expert)
    expert = expert.__class__.objects.get(pk=expert.pk)
    with pytest.raises(RuntimeError), django_capture_on_commit_callbacks(execute=True), transaction.atomic():
        decide_observation_review(observation_id=observation.pk, actor=expert, decision=Observation.Status.VERIFIED, rationale='Rollback.')
        raise RuntimeError('rollback')
    assert Notification.objects.count() == 0


def test_delivery_failure_does_not_rollback_decision(owner, expert, category, monkeypatch, django_capture_on_commit_callbacks):
    grant(expert)
    observation = review_observation(owner, expert, category)

    def failing_notification(*, review_id, recipient_id, observation_id, decision, using='default'):
        raise RuntimeError('delivery failure')

    monkeypatch.setattr(
        'apps.notifications.services.create_verification_decision_notification',
        failing_notification,
    )
    with django_capture_on_commit_callbacks(execute=True):
        decide_observation_review(observation_id=observation.pk, actor=expert, decision=Observation.Status.VERIFIED, rationale='Private rationale.')
    observation.refresh_from_db()
    assert observation.status == Observation.Status.VERIFIED
    assert VerificationReview.objects.filter(observation=observation).exists()
