import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.engagement.models import Collection, Comment, ContentReport
from apps.media_assets.models import MAX_IMAGE_SIZE_BYTES, ObservationImage, StorageCleanupTask
from apps.media_assets.storage import observation_image_keys
from apps.notifications.models import Notification
from apps.observations.models import Observation
from apps.verification.models import ObservationStatusHistory, VerificationReview


pytestmark = pytest.mark.django_db


def canonical_keys(observation, content_type='image/jpeg'):
    return observation_image_keys(observation.pk, content_type)


def test_observation_image_defaults_and_relationship(observation):
    image = ObservationImage.objects.create(
        observation=observation,
        original_key=canonical_keys(observation).original,
        content_type='image/jpeg',
        size=1,
    )

    assert image.processing_status == ObservationImage.ProcessingStatus.PENDING
    assert observation.images.get() == image


@pytest.mark.parametrize('content_type', ['image/jpeg', 'image/png', 'image/webp'])
def test_supported_image_content_types_validate(observation, content_type):
    image = ObservationImage(
        observation=observation,
        original_key=canonical_keys(observation, content_type).original,
        content_type=content_type,
        size=1,
    )

    image.full_clean()


def test_unsupported_image_content_type_fails_validation(observation):
    image = ObservationImage(
        observation=observation,
        original_key=canonical_keys(observation).original,
        content_type='image/gif',
        size=1,
    )

    with pytest.raises(ValidationError):
        image.full_clean()


@pytest.mark.parametrize('size', [0, MAX_IMAGE_SIZE_BYTES + 1])
def test_image_size_bounds_fail_validation(observation, size):
    image = ObservationImage(
        observation=observation,
        original_key=canonical_keys(observation).original,
        content_type='image/jpeg',
        size=size,
    )

    with pytest.raises(ValidationError):
        image.full_clean()


def test_image_size_constraint_rejects_database_bypass(observation):
    with pytest.raises(IntegrityError), transaction.atomic():
        ObservationImage.objects.bulk_create([
            ObservationImage(
                observation=observation,
                original_key=canonical_keys(observation).original,
                content_type='image/jpeg',
                size=MAX_IMAGE_SIZE_BYTES + 1,
            )
        ])


def test_multiple_null_derivative_keys_are_allowed(observation):
    first = ObservationImage.objects.create(
        observation=observation,
        original_key=canonical_keys(observation).original,
        content_type='image/jpeg',
        size=1,
    )
    second = ObservationImage.objects.create(
        observation=observation,
        original_key=canonical_keys(observation).original,
        content_type='image/jpeg',
        size=1,
    )

    assert first.optimized_key is None
    assert second.thumbnail_key is None


def test_empty_derivative_keys_normalize_to_null(observation):
    image = ObservationImage.objects.create(
        observation=observation,
        original_key=canonical_keys(observation).original,
        optimized_key='',
        thumbnail_key='   ',
        content_type='image/jpeg',
        size=1,
    )

    assert image.optimized_key is None
    assert image.thumbnail_key is None


def test_image_deletes_with_observation(observation):
    keys = observation_image_keys(observation.pk, 'image/jpeg')
    image = ObservationImage.objects.create(
        observation=observation,
        original_key=keys.original,
        optimized_key=keys.optimized,
        thumbnail_key=keys.thumbnail,
        content_type='image/jpeg',
        size=1,
    )
    image_pk = image.pk
    Observation.objects.filter(pk=observation.pk).delete()

    assert not ObservationImage.objects.filter(pk=image_pk).exists()
    assert set(StorageCleanupTask.objects.values_list('storage_key', flat=True)) == {
        keys.original,
        keys.optimized,
        keys.thumbnail,
    }


def test_review_rejects_self_review_and_blank_rationale(observation, owner):
    review = VerificationReview(
        observation=observation,
        expert=owner,
        decision=VerificationReview.Decision.VERIFIED,
        rationale='   ',
    )

    with pytest.raises(ValidationError):
        review.full_clean()


def test_review_is_append_only(observation, expert):
    review = VerificationReview.objects.create(
        observation=observation,
        expert=expert,
        decision=VerificationReview.Decision.VERIFIED,
        rationale='Evidence is sufficient.',
    )
    review.rationale = 'Changed'

    with pytest.raises(ValidationError):
        review.save()
    with pytest.raises(ValidationError):
        review.delete()


def test_history_actor_is_nullable_and_set_null(observation):
    actor = User.objects.create_user('actor', 'actor@example.com', 'password')
    history = ObservationStatusHistory.objects.create(
        observation=observation,
        actor=actor,
        from_status=Observation.Status.DRAFT,
        to_status=Observation.Status.SUBMITTED,
    )
    actor.delete()
    history.refresh_from_db()

    assert history.actor is None


def test_history_is_append_only(observation):
    history = ObservationStatusHistory.objects.create(
        observation=observation,
        from_status=Observation.Status.DRAFT,
        to_status=Observation.Status.SUBMITTED,
    )

    with pytest.raises(ValidationError):
        history.delete()


def test_collection_name_is_owner_scoped_and_case_insensitive(owner, observation):
    Collection.objects.create(owner=owner, name='  My   Places  ')

    with pytest.raises(IntegrityError), transaction.atomic():
        Collection.objects.create(owner=owner, name='my places')

    other = User.objects.create_user('other', 'other@example.com', 'password')
    collection = Collection.objects.create(owner=other, name='my places')
    collection.observations.add(observation)

    assert collection.observations.get() == observation


def test_comment_requires_non_whitespace_body(observation, owner):
    comment = Comment(observation=observation, author=owner, body='   ')

    with pytest.raises(ValidationError):
        comment.full_clean()


def test_comment_defaults_to_unmoderated(observation, owner):
    comment = Comment.objects.create(observation=observation, author=owner, body='Useful note.')

    assert comment.is_moderated is False


def test_content_report_allows_new_report_after_close(observation, owner):
    report = ContentReport.objects.create(
        reporter=owner,
        observation=observation,
        reason=ContentReport.Reason.SPAM,
    )
    report.status = ContentReport.Status.RESOLVED
    report.save(update_fields={'status'})

    new_report = ContentReport.objects.create(
        reporter=owner,
        observation=observation,
        reason=ContentReport.Reason.OTHER,
    )

    assert new_report.status == ContentReport.Status.OPEN


def test_content_report_prevents_duplicate_open_report(observation, owner):
    ContentReport.objects.create(
        reporter=owner,
        observation=observation,
        reason=ContentReport.Reason.SPAM,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        ContentReport.objects.create(
            reporter=owner,
            observation=observation,
            reason=ContentReport.Reason.OTHER,
        )


def test_notification_deduplication_is_recipient_scoped(owner):
    Notification.objects.create(
        recipient=owner,
        kind=Notification.Kind.NEEDS_INFO,
        message='More information is needed.',
        deduplication_key='event-1',
    )
    other = User.objects.create_user('notify-other', 'notify-other@example.com', 'password')
    Notification.objects.create(
        recipient=other,
        kind=Notification.Kind.NEEDS_INFO,
        message='More information is needed.',
        deduplication_key='event-1',
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        Notification.objects.create(
            recipient=owner,
            kind=Notification.Kind.NEEDS_INFO,
            message='Duplicate.',
            deduplication_key='event-1',
        )


def test_notification_defaults_to_unread_and_rejects_blank_message(owner):
    notification = Notification.objects.create(
        recipient=owner,
        kind=Notification.Kind.OBSERVATION_SUBMITTED,
        message='Submitted.',
        deduplication_key='event-2',
    )
    invalid = Notification(
        recipient=owner,
        kind=Notification.Kind.OBSERVATION_SUBMITTED,
        message='   ',
        deduplication_key='event-3',
    )

    assert notification.read_at is None
    with pytest.raises(ValidationError):
        invalid.full_clean()
