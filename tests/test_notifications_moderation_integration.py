import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import timezone

from apps.engagement.models import Collection, Comment, ContentReport
from apps.engagement.services import CommentNotAvailable, create_comment, decide_content_report, update_comment
from apps.notifications.models import Notification
from apps.observations.models import Observation
from apps.observations.services import decide_observation_review
from apps.verification.models import ObservationStatusHistory, VerificationReview


pytestmark = pytest.mark.django_db


def grant(user, *codes):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codes))
    return user.__class__.objects.get(pk=user.pk)


def test_decision_notification_inbox_and_read(client, owner, expert, category, django_capture_on_commit_callbacks):
    expert = grant(expert, 'access_review_queue', 'decide_observation_verification')
    observation = Observation.objects.create(owner=owner, category=category, title='Decision', description='Details.', observed_at=timezone.now(), status='under_review', assigned_expert=expert)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        decide_observation_review(observation_id=observation.pk, actor=expert, decision='verified', rationale='Private rationale.')
    callbacks[0]()
    notification = Notification.objects.get(recipient=owner)
    assert Notification.objects.filter(recipient=owner).count() == 1
    client.force_login(owner)
    assert notification.message in client.get(reverse('notifications:inbox')).content.decode()
    assert client.post(reverse('notifications:mark-read', kwargs={'pk': notification.pk})).status_code == 302
    notification.refresh_from_db(); assert notification.read_at is not None
    client.force_login(expert)
    assert notification.message not in client.get(reverse('notifications:inbox')).content.decode()


def test_hiding_reported_public_content_preserves_records_and_revokes_boundaries(client, owner, expert, category):
    observation = Observation.objects.create(owner=expert, category=category, title='Reported public', description='Details.', observed_at=timezone.now(), status='verified')
    review = VerificationReview.objects.create(observation=observation, expert=owner, decision='verified', rationale='Reviewed.')
    history = ObservationStatusHistory.objects.create(observation=observation, actor=owner, from_status='under_review', to_status='verified')
    comment = create_comment(observation_id=observation.pk, author=owner, body='Visible comment')
    collection = Collection.objects.create(owner=owner, name='Watch'); collection.observations.add(observation)
    report = ContentReport.objects.create(reporter=owner, observation=observation, reason='spam', details='Private report')
    moderator = grant(owner, 'manage_content_reports', 'moderate_observation_visibility')
    decide_content_report(report_id=report.pk, actor=moderator, decision='resolved', hide_observation=True)
    observation.refresh_from_db(); report.refresh_from_db()
    assert observation.status == 'verified' and observation.is_hidden and report.resolver_id == moderator.pk
    assert VerificationReview.objects.filter(pk=review.pk).exists() and ObservationStatusHistory.objects.filter(pk=history.pk).exists()
    assert client.get(reverse('observations:public-detail', kwargs={'pk': observation.pk})).status_code == 404
    client.force_login(owner)
    assert observation.title not in client.get(reverse('engagement:collection-detail', kwargs={'pk': collection.pk})).content.decode()
    with pytest.raises(CommentNotAvailable):
        update_comment(comment_id=comment.pk, author=owner, body='Blocked')
    client.post(reverse('engagement:comment-delete', kwargs={'pk': comment.pk}))
    assert not Comment.objects.filter(pk=comment.pk).exists()
