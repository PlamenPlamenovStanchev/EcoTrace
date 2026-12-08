"""Small, transaction-safe notification helpers."""

import logging

from django.db import IntegrityError

from .models import Notification


logger = logging.getLogger(__name__)


REVIEW_NOTIFICATION_DETAILS = {
    'verified': (
        Notification.Kind.OBSERVATION_VERIFIED,
        'Your observation has been verified.',
    ),
    'rejected': (
        Notification.Kind.OBSERVATION_REJECTED,
        'Your observation has been rejected.',
    ),
    'needs_info': (
        Notification.Kind.NEEDS_INFO,
        'Your observation needs more information.',
    ),
}


def create_verification_decision_notification(*, review_id, recipient_id, observation_id, decision, using='default'):
    """Create one owner notification for a persisted verification review.

    The review primary key identifies one completed review event.  It therefore
    deduplicates repeated callback delivery without conflating later review
    cycles for the same observation.
    """
    kind, message = REVIEW_NOTIFICATION_DETAILS[decision]
    deduplication_key = f'verification-review:{review_id}'
    try:
        Notification.objects.using(using).get_or_create(
            recipient_id=recipient_id,
            deduplication_key=deduplication_key,
            defaults={
                'kind': kind,
                'message': message,
                'target_identifier': str(observation_id),
            },
        )
    except IntegrityError:
        # A concurrent duplicate may have won the recipient/key uniqueness race.
        if not Notification.objects.using(using).filter(
            recipient_id=recipient_id,
            deduplication_key=deduplication_key,
        ).exists():
            raise


def create_verification_decision_notification_safely(**kwargs):
    """Isolate best-effort post-commit delivery from the committed workflow."""
    try:
        create_verification_decision_notification(**kwargs)
    except Exception:
        # Do not log user content, rationale, coordinates, or storage details.
        logger.error('Verification notification delivery failed.')
