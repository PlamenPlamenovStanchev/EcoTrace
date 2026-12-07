import pytest
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.engagement.models import Comment
from apps.media_assets.models import ObservationImage
from apps.observations.models import Observation


pytestmark = pytest.mark.django_db


def public_observation(owner, category, **overrides):
    values = {
        'owner': owner, 'category': category, 'title': 'Public observation',
        'description': 'Public details.', 'observed_at': timezone.now(), 'status': Observation.Status.VERIFIED,
    }
    values.update(overrides)
    return Observation.objects.create(**values)


def create_url(observation):
    return reverse('engagement:comment-create', kwargs={'observation_pk': observation.pk})


def comment_url(name, comment):
    return reverse(f'engagement:comment-{name}', kwargs={'pk': comment.pk})


def test_authenticated_author_complete_comment_crud_lifecycle(client, owner, expert, category):
    observed = public_observation(expert, category)
    client.force_login(owner)

    created = client.post(create_url(observed), {'body': '  Useful   note.  '})
    comment = Comment.objects.get()
    assert created.status_code == 302
    assert (comment.author, comment.observation, comment.body, comment.is_moderated) == (
        owner, observed, 'Useful note.', False,
    )

    updated = client.post(comment_url('update', comment), {'body': 'Updated note.'})
    comment.refresh_from_db()
    assert updated.status_code == 302 and comment.body == 'Updated note.'

    deleted = client.post(comment_url('delete', comment))
    assert deleted.status_code == 302 and not Comment.objects.filter(pk=comment.pk).exists()


def test_anonymous_comment_creation_is_denied(client, owner, category):
    observed = public_observation(owner, category)
    assert client.post(create_url(observed), {'body': 'No session.'}).status_code == 302
    assert not Comment.objects.exists()


@pytest.mark.parametrize('actor_kind', ['observer', 'expert', 'moderator'])
def test_cross_author_edit_and_delete_are_denied(client, owner, expert, category, actor_kind):
    observed = public_observation(expert, category)
    comment = Comment.objects.create(observation=observed, author=owner, body='Owner comment')
    if actor_kind == 'observer':
        actor = User.objects.create_user('observer', 'observer@example.com', 'password')
    elif actor_kind == 'expert':
        actor = expert
    else:
        actor = User.objects.create_user('moderator', 'moderator@example.com', 'password')
        actor.groups.add(Group.objects.get_or_create(name='Moderator')[0])
    client.force_login(actor)

    assert client.get(comment_url('update', comment)).status_code == 404
    assert client.post(comment_url('delete', comment)).status_code == 404
    assert Comment.objects.filter(pk=comment.pk, body='Owner comment').exists()


def test_invalid_body_and_forged_server_controlled_fields_are_rejected(client, owner, expert, category):
    observed = public_observation(expert, category)
    client.force_login(owner)
    invalid = client.post(create_url(observed), {'body': '   '})
    oversized = client.post(create_url(observed), {'body': 'x' * 2001})
    forged = client.post(create_url(observed), {
        'body': 'Safe body', 'author': expert.pk, 'observation': 999999, 'is_moderated': 'on',
    })

    assert invalid.status_code == oversized.status_code == 200
    assert 'cannot be blank' in invalid.content.decode()
    comment = Comment.objects.get()
    assert (comment.author, comment.observation, comment.is_moderated) == (owner, observed, False)


@pytest.mark.parametrize('changes', [
    {'status': Observation.Status.SUBMITTED}, {'is_hidden': True}, {'status': Observation.Status.ARCHIVED},
])
def test_comment_creation_rejects_non_public_observations(client, owner, expert, category, changes):
    observed = public_observation(expert, category, **changes)
    client.force_login(owner)
    assert client.post(create_url(observed), {'body': 'No access.'}).status_code == 404
    assert not Comment.objects.exists()


def test_moderated_comments_are_hidden_and_cannot_be_edited(client, owner, expert, category):
    observed = public_observation(expert, category)
    moderated = Comment.objects.create(observation=observed, author=owner, body='Removed comment', is_moderated=True)
    visible = Comment.objects.create(observation=observed, author=owner, body='Visible comment')
    client.force_login(owner)

    content = client.get(reverse('observations:public-detail', kwargs={'pk': observed.pk})).content.decode()
    assert 'Removed comment' not in content and 'Visible comment' in content
    assert client.get(comment_url('update', moderated)).status_code == 404


def test_visibility_change_denies_edit_but_allows_author_deletion(client, owner, expert, category):
    observed = public_observation(expert, category)
    comment = Comment.objects.create(observation=observed, author=owner, body='Own comment')
    observed.is_hidden = True
    observed.save(update_fields=['is_hidden'])
    client.force_login(owner)

    assert client.get(comment_url('update', comment)).status_code == 404
    assert client.get(comment_url('delete', comment)).status_code == 200
    assert client.post(comment_url('delete', comment)).status_code == 302
    assert not Comment.objects.filter(pk=comment.pk).exists()


def test_delete_get_is_safe_and_csrf_is_required(owner, expert, category):
    observed = public_observation(expert, category)
    comment = Comment.objects.create(observation=observed, author=owner, body='Delete safely')
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)

    assert client.get(comment_url('delete', comment)).status_code == 200
    assert Comment.objects.filter(pk=comment.pk).exists()
    assert client.post(comment_url('delete', comment)).status_code == 403
    token = client.cookies['csrftoken'].value
    assert client.post(comment_url('delete', comment), HTTP_X_CSRFTOKEN=token).status_code == 302


def test_comment_html_is_escaped_in_public_detail(client, owner, expert, category):
    observed = public_observation(expert, category)
    Comment.objects.create(observation=observed, author=owner, body='<script>alert(1)</script>')

    content = client.get(reverse('observations:public-detail', kwargs={'pk': observed.pk})).content.decode()
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in content
    assert '<script>alert(1)</script>' not in content


def test_comment_deletion_preserves_observation_and_media(client, owner, expert, category):
    observed = public_observation(expert, category)
    image = ObservationImage.objects.create(
        observation=observed, original_key=f'observations/{observed.pk}/original.png', content_type='image/png', size=1,
    )
    comment = Comment.objects.create(observation=observed, author=owner, body='Delete only comment')
    client.force_login(owner)

    assert client.post(comment_url('delete', comment)).status_code == 302
    assert Observation.objects.filter(pk=observed.pk).exists()
    assert ObservationImage.objects.filter(pk=image.pk).exists()
