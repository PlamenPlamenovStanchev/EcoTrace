from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q

from apps.observations.models import Observation
from apps.observations.selectors import public_observations
from .models import Comment, ContentReport


class CollectionMembershipNotAllowed(ValidationError):
    pass


def collection_observation_queryset(owner):
    """Observations an owner may currently add to a private collection."""
    return Observation.objects.filter(
        Q(owner=owner) | Q(pk__in=public_observations().values('pk')),
    ).distinct()


def save_collection(*, collection, owner, observation_ids, using='default'):
    """Persist explicit collection fields and revalidate membership atomically."""
    requested_ids = {int(observation_id) for observation_id in observation_ids}
    with transaction.atomic(using=using):
        eligible = collection_observation_queryset(owner).using(using).filter(pk__in=requested_ids)
        if set(eligible.values_list('pk', flat=True)) != requested_ids:
            raise CollectionMembershipNotAllowed('One or more observations are not available for this collection.')
        collection.owner = owner
        collection.save(using=using)
        collection.observations.set(eligible)
    return collection


class CommentNotAllowed(Exception):
    pass


class CommentNotAvailable(CommentNotAllowed):
    pass


class ContentReportNotAllowed(Exception):
    pass


class ContentReportDuplicate(ContentReportNotAllowed):
    pass


class ContentReportDecisionError(Exception):
    pass


def visible_comments_for_observation(observation):
    return Comment.objects.filter(observation=observation, is_moderated=False).select_related('author')


def create_comment(*, observation_id, author, body, using='default'):
    if not getattr(author, 'is_authenticated', False):
        raise CommentNotAllowed()
    with transaction.atomic(using=using):
        observation = (
            Observation.objects.using(using).select_for_update()
            .filter(pk=observation_id, status=Observation.Status.VERIFIED, is_hidden=False)
            .first()
        )
        if observation is None:
            raise CommentNotAvailable()
        return Comment.objects.using(using).create(observation=observation, author=author, body=body)


def update_comment(*, comment_id, author, body, using='default'):
    if not getattr(author, 'is_authenticated', False):
        raise CommentNotAllowed()
    with transaction.atomic(using=using):
        observation = Observation.objects.using(using).select_for_update().filter(comments__pk=comment_id).first()
        if observation is None or observation.status != Observation.Status.VERIFIED or observation.is_hidden:
            raise CommentNotAvailable()
        comment = Comment.objects.using(using).select_for_update().filter(
            pk=comment_id, observation=observation, author=author, is_moderated=False,
        ).first()
        if comment is None:
            raise CommentNotAllowed()
        comment.body = body
        comment.save(using=using, update_fields=('body', 'updated_at'))
        return comment


def delete_comment(*, comment_id, author, using='default'):
    if not getattr(author, 'is_authenticated', False):
        raise CommentNotAllowed()
    with transaction.atomic(using=using):
        observation = Observation.objects.using(using).select_for_update().filter(comments__pk=comment_id).first()
        if observation is None:
            raise CommentNotAvailable()
        comment = Comment.objects.using(using).select_for_update().filter(
            pk=comment_id, observation=observation, author=author,
        ).first()
        if comment is None:
            raise CommentNotAllowed()
        comment.delete()


def create_content_report(*, observation_id, reporter, reason, details, using='default'):
    """Create one open report for a currently public observation."""
    if not getattr(reporter, 'is_authenticated', False):
        raise ContentReportNotAllowed()
    try:
        with transaction.atomic(using=using):
            observation = (
                Observation.objects.using(using).select_for_update()
                .filter(pk=observation_id, status=Observation.Status.VERIFIED, is_hidden=False)
                .first()
            )
            if observation is None:
                raise ContentReportNotAllowed()
            if ContentReport.objects.using(using).filter(
                reporter=reporter, observation=observation, status=ContentReport.Status.OPEN,
            ).exists():
                raise ContentReportDuplicate('You already have an open report for this observation.')
            report = ContentReport(
                reporter=reporter, observation=observation, reason=reason,
                details=details, status=ContentReport.Status.OPEN,
            )
            report.full_clean()
            report.save(using=using)
            return report
    except (IntegrityError, ValidationError) as error:
        if ContentReport.objects.using(using).filter(
            reporter=reporter, observation_id=observation_id, status=ContentReport.Status.OPEN,
        ).exists():
            raise ContentReportDuplicate('You already have an open report for this observation.') from error
        raise


def decide_content_report(*, report_id, actor, decision, hide_observation=False, using='default'):
    required = 'engagement.manage_content_reports'
    if not getattr(actor, 'is_authenticated', False) or not actor.has_perm(required):
        raise ContentReportDecisionError('This report is not available.')
    if decision not in {ContentReport.Status.RESOLVED, ContentReport.Status.DISMISSED}:
        raise ContentReportDecisionError('Choose a valid decision.')
    if decision == ContentReport.Status.DISMISSED and hide_observation:
        raise ContentReportDecisionError('Only resolved reports may hide an observation.')
    with transaction.atomic(using=using):
        report_reference = ContentReport.objects.using(using).filter(pk=report_id).values('observation_id').first()
        if report_reference is None:
            raise ContentReportDecisionError('This report is not available.')
        observation = Observation.objects.using(using).select_for_update().filter(pk=report_reference['observation_id']).first()
        report = ContentReport.objects.using(using).select_for_update().filter(pk=report_id).first()
        if observation is None or report is None or not actor.has_perm(required) or report.status != ContentReport.Status.OPEN:
            raise ContentReportDecisionError('This report is no longer available.')
        if hide_observation and not actor.has_perm('observations.moderate_observation_visibility'):
            raise ContentReportDecisionError('You cannot change observation visibility.')
        if hide_observation and not observation.is_hidden:
            observation.is_hidden = True
            observation.save(using=using, update_fields=('is_hidden', 'updated_at'))
        report.status = decision
        report.resolver = actor
        report.save(using=using, update_fields=('status', 'resolver', 'updated_at'))
        return report
