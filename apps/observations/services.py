"""Transactional owner transitions for observations."""

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.media_assets.models import ObservationImage
from apps.notifications.services import create_verification_decision_notification_safely
from apps.verification.models import ObservationStatusHistory, VerificationReview

from .models import Observation


class ObservationSubmissionError(Exception):
    """Safe base error for an observation that cannot be submitted."""


class ObservationSubmissionNotAllowed(ObservationSubmissionError):
    pass


class ObservationSubmissionInvalid(ObservationSubmissionError):
    pass


class ObservationClaimError(Exception):
    """Safe base error for an observation that cannot be claimed."""


class ObservationClaimNotAllowed(ObservationClaimError):
    pass


class ObservationClaimInvalid(ObservationClaimError):
    pass


class ObservationDecisionError(Exception):
    pass


class ObservationArchiveError(Exception):
    """Safe base error for an observation that cannot be archived."""


class ObservationArchiveNotAllowed(ObservationArchiveError):
    pass


class ObservationArchiveInvalid(ObservationArchiveError):
    pass


def can_archive_observation(*, observation, actor):
    return (
        getattr(actor, 'is_authenticated', False)
        and (
            observation.owner_id == actor.pk
            or actor.has_perm('observations.moderate_observation_visibility')
        )
    )


def archive_observation(*, observation_id, actor, using='default'):
    """Archive a completed observation while preserving its audit records and media."""
    if not getattr(actor, 'is_authenticated', False):
        raise ObservationArchiveNotAllowed()
    with transaction.atomic(using=using):
        observation = Observation.objects.using(using).select_for_update().filter(pk=observation_id).first()
        if observation is None or not can_archive_observation(observation=observation, actor=actor):
            raise ObservationArchiveNotAllowed()
        if observation.status not in {Observation.Status.VERIFIED, Observation.Status.REJECTED}:
            raise ObservationArchiveInvalid('This observation is no longer available for archiving.')
        from_status = observation.status
        observation.status = Observation.Status.ARCHIVED
        observation.save(using=using, update_fields=('status', 'updated_at'))
        ObservationStatusHistory.objects.using(using).create(
            observation=observation, actor=actor, from_status=from_status,
            to_status=Observation.Status.ARCHIVED,
        )
        return observation


def submit_observation(*, observation_id, actor, using='default'):
    """Submit an owner Draft or Needs-information observation atomically.

    The observation row is locked before its images, matching the existing
    media deletion service's parent-first locking boundary.
    """
    if not getattr(actor, 'is_authenticated', False):
        raise ObservationSubmissionNotAllowed()

    with transaction.atomic(using=using):
        observation = (
            Observation.objects.using(using)
            .select_for_update()
            .filter(pk=observation_id, owner=actor)
            .first()
        )
        if observation is None:
            raise ObservationSubmissionNotAllowed()
        if observation.status not in {
            Observation.Status.DRAFT,
            Observation.Status.NEEDS_INFO,
        }:
            raise ObservationSubmissionInvalid('This observation is no longer available for submission.')
        if observation.is_hidden:
            raise ObservationSubmissionInvalid('Hidden observations cannot be submitted.')

        try:
            observation.full_clean()
        except ValidationError as error:
            raise ObservationSubmissionInvalid('Complete the observation details before submitting.') from error

        images = list(
            ObservationImage.objects.using(using)
            .select_for_update()
            .filter(observation_id=observation.pk)
            .order_by('pk')
        )
        if not any(
            image.processing_status == ObservationImage.ProcessingStatus.READY
            for image in images
        ):
            raise ObservationSubmissionInvalid(
                'Add at least one fully processed image before submitting.'
            )

        from_status = observation.status
        observation.status = Observation.Status.SUBMITTED
        # A retained NEEDS_INFO assignment identifies the prior reviewer but
        # must not strand the corrected observation outside the unassigned queue.
        if from_status == Observation.Status.NEEDS_INFO:
            observation.assigned_expert = None
            observation.save(using=using, update_fields=('status', 'assigned_expert', 'updated_at'))
        else:
            observation.save(using=using, update_fields=('status', 'updated_at'))
        ObservationStatusHistory.objects.using(using).create(
            observation=observation,
            actor=actor,
            from_status=from_status,
            to_status=Observation.Status.SUBMITTED,
        )
        return observation


def claim_observation_review(*, observation_id, actor, using='default'):
    """Atomically assign one eligible submitted observation to an expert."""
    required_permissions = (
        'observations.access_review_queue',
        'observations.claim_observation_review',
    )
    if not getattr(actor, 'is_authenticated', False) or not actor.has_perms(required_permissions):
        raise ObservationClaimNotAllowed()

    with transaction.atomic(using=using):
        # Locking the parent observation first is the established workflow order.
        observation = (
            Observation.objects.using(using)
            .select_for_update()
            .filter(pk=observation_id)
            .first()
        )
        if observation is None or not actor.has_perms(required_permissions):
            raise ObservationClaimNotAllowed()
        if observation.owner_id == actor.pk:
            raise ObservationClaimInvalid('You cannot review your own observation.')
        if observation.is_hidden:
            raise ObservationClaimInvalid('This observation is not available for review.')
        if observation.status != Observation.Status.SUBMITTED or observation.assigned_expert_id:
            raise ObservationClaimInvalid('This observation is no longer available for claim.')

        observation.status = Observation.Status.UNDER_REVIEW
        observation.assigned_expert = actor
        observation.save(using=using, update_fields=('status', 'assigned_expert', 'updated_at'))
        ObservationStatusHistory.objects.using(using).create(
            observation=observation,
            actor=actor,
            from_status=Observation.Status.SUBMITTED,
            to_status=Observation.Status.UNDER_REVIEW,
        )
        return observation


def decide_observation_review(*, observation_id, actor, decision, rationale, using='default'):
    allowed = set(VerificationReview.Decision.values)
    required = ('observations.access_review_queue', 'observations.decide_observation_verification')
    if not getattr(actor, 'is_authenticated', False) or not actor.has_perms(required):
        raise ObservationDecisionError('This observation is not available for review.')
    rationale = rationale.strip()
    if decision not in allowed or not rationale:
        raise ObservationDecisionError('Provide a valid decision and rationale.')
    with transaction.atomic(using=using):
        observation = Observation.objects.using(using).select_for_update().filter(pk=observation_id).first()
        if (
            observation is None or not actor.has_perms(required)
            or observation.owner_id == actor.pk or observation.assigned_expert_id != actor.pk
            or observation.is_hidden or observation.status != Observation.Status.UNDER_REVIEW
        ):
            raise ObservationDecisionError('This observation is no longer available for review.')
        review = VerificationReview(observation=observation, expert=actor, decision=decision, rationale=rationale)
        review.full_clean()
        observation.status = decision
        observation.save(using=using, update_fields=('status', 'updated_at'))
        review.save(using=using)
        ObservationStatusHistory.objects.using(using).create(
            observation=observation, actor=actor, from_status=Observation.Status.UNDER_REVIEW,
            to_status=decision, reason=rationale,
        )
        transaction.on_commit(
            lambda: create_verification_decision_notification_safely(
                review_id=review.pk,
                recipient_id=observation.owner_id,
                observation_id=observation.pk,
                decision=decision,
                using=using,
            ),
            using=using,
        )
        return observation
