from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.observations.models import Observation
from apps.observations.selectors import public_observations
from .models import Comment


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
