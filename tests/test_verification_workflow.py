import pytest
from django.contrib.auth.models import Permission
from django.utils import timezone

from apps.media_assets.models import ObservationImage
from apps.observations.models import Observation
from apps.observations.selectors import public_observations
from apps.observations.services import claim_observation_review, decide_observation_review, submit_observation
from apps.verification.models import ObservationStatusHistory, VerificationReview

pytestmark = pytest.mark.django_db


def grant(expert):
    expert.user_permissions.add(*Permission.objects.filter(codename__in=['access_review_queue', 'claim_observation_review', 'decide_observation_verification']))


def ready(observation):
    ObservationImage.objects.create(observation=observation, original_key=f'observations/{observation.pk}/flow/original.png', content_type='image/png', size=1, processing_status=ObservationImage.ProcessingStatus.READY)


@pytest.mark.parametrize('decision', [Observation.Status.VERIFIED, Observation.Status.REJECTED])
def test_submission_claim_and_final_decision(owner, expert, observation, decision):
    grant(expert); ready(observation)
    submit_observation(observation_id=observation.pk, actor=owner)
    claim_observation_review(observation_id=observation.pk, actor=expert)
    decide_observation_review(observation_id=observation.pk, actor=expert, decision=decision, rationale='Reviewed evidence.')
    observation.refresh_from_db()
    assert observation.status == decision
    assert list(ObservationStatusHistory.objects.filter(observation=observation).order_by('timestamp', 'pk').values_list('actor_id', 'to_status')) == [(owner.pk, 'submitted'), (expert.pk, 'under_review'), (expert.pk, decision)]
    assert VerificationReview.objects.get(observation=observation).expert == expert
    assert (observation in public_observations()) is (decision == Observation.Status.VERIFIED)


def test_needs_info_correction_resubmits_and_reenters_review(owner, expert, observation):
    grant(expert); ready(observation); observation.status = Observation.Status.NEEDS_INFO; observation.assigned_expert = expert; observation.save(update_fields=['status', 'assigned_expert'])
    VerificationReview.objects.create(observation=observation, expert=expert, decision=Observation.Status.NEEDS_INFO, rationale='Add detail.')
    submit_observation(observation_id=observation.pk, actor=owner)
    observation.refresh_from_db(); assert observation.assigned_expert is None
    claim_observation_review(observation_id=observation.pk, actor=expert)
    observation.refresh_from_db(); assert observation.status == Observation.Status.UNDER_REVIEW and observation.assigned_expert == expert


def test_private_and_unauthorized_boundaries(owner, expert, observation):
    grant(expert); ready(observation); observation.is_hidden = True; observation.save(update_fields=['is_hidden'])
    with pytest.raises(Exception): submit_observation(observation_id=observation.pk, actor=owner)
    observation.is_hidden = False; observation.save(update_fields=['is_hidden']); submit_observation(observation_id=observation.pk, actor=owner)
    with pytest.raises(Exception): claim_observation_review(observation_id=observation.pk, actor=owner)
    assert not hasattr(observation, 'original_key')
