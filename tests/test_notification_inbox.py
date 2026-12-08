import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Notification
from apps.observations.models import Observation


pytestmark = pytest.mark.django_db


def inbox_url():
    return reverse('notifications:inbox')


def notification(owner, **overrides):
    values = {
        'recipient': owner,
        'kind': Notification.Kind.OBSERVATION_VERIFIED,
        'message': 'Your observation has been verified.',
        'deduplication_key': f'notification-{Notification.objects.count() + 1}',
    }
    values.update(overrides)
    return Notification.objects.create(**values)


def test_inbox_requires_authentication_and_is_recipient_scoped(client, owner, expert):
    mine = notification(owner, message='Owner-only notification')
    foreign = notification(expert, message='Foreign-only notification')
    assert client.get(inbox_url()).status_code == 302
    client.force_login(owner)
    response = client.get(inbox_url())
    assert response.status_code == 200
    content = response.content.decode()
    assert mine.message in content
    assert foreign.message not in content
    assert list(response.context['notifications']) == [mine]


def test_inbox_orders_deterministically_paginates_and_shows_unread_count(client, owner):
    first = notification(owner, message='First')
    second = notification(owner, message='Second')
    timestamp = timezone.now()
    Notification.objects.filter(pk__in=[first.pk, second.pk]).update(created_at=timestamp)
    for index in range(10):
        notification(owner, message=f'Extra {index}')
    client.force_login(owner)
    content = client.get(inbox_url()).content.decode()
    assert content.index('Extra 9') < content.index('Extra 0')
    assert 'Page 1 of 2' in content
    assert 'Notifications (12)' in content
    page_two = client.get(f'{inbox_url()}?page=2').content.decode()
    assert page_two.index('Second') < page_two.index('First')


def test_individual_and_bulk_read_are_idempotent(client, owner):
    first = notification(owner)
    second = notification(owner)
    client.force_login(owner)
    read_url = reverse('notifications:mark-read', kwargs={'pk': first.pk})
    assert client.post(read_url).status_code == 302
    first.refresh_from_db()
    first_read_at = first.read_at
    assert first_read_at is not None
    assert client.post(read_url).status_code == 302
    first.refresh_from_db()
    assert first.read_at == first_read_at
    assert client.post(reverse('notifications:mark-all-read')).status_code == 302
    first.refresh_from_db(); second.refresh_from_db()
    assert first.read_at == first_read_at and second.read_at is not None
    second_read_at = second.read_at
    assert client.post(reverse('notifications:mark-all-read')).status_code == 302
    second.refresh_from_db()
    assert second.read_at == second_read_at


def test_foreign_notification_is_404_without_mutation(client, owner, expert):
    foreign = notification(expert)
    client.force_login(owner)
    response = client.post(reverse('notifications:mark-read', kwargs={'pk': foreign.pk}))
    foreign.refresh_from_db()
    assert response.status_code == 404
    assert foreign.read_at is None


def test_read_mutations_are_post_only_and_csrf_protected(owner):
    item = notification(owner)
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)
    read_url = reverse('notifications:mark-read', kwargs={'pk': item.pk})
    all_url = reverse('notifications:mark-all-read')
    assert client.get(read_url).status_code == client.get(all_url).status_code == 405
    assert client.post(read_url).status_code == 403
    client.get(inbox_url())
    token = client.cookies['csrftoken'].value
    assert client.post(read_url, HTTP_X_CSRFTOKEN=token).status_code == 302
    assert client.post(all_url, HTTP_X_CSRFTOKEN=token).status_code == 302


def test_safe_rendering_hides_inaccessible_targets(client, owner, expert, category):
    foreign = Observation.objects.create(
        owner=expert, category=category, title='Foreign private observation',
        description='Details.', observed_at=timezone.now(),
    )
    notification(
        owner,
        message='<script>unsafe</script> Your observation was updated.',
        target_identifier=str(foreign.pk),
    )
    client.force_login(owner)
    content = client.get(inbox_url()).content.decode()
    assert '&lt;script&gt;unsafe&lt;/script&gt;' in content
    assert f'/observations/my/{foreign.pk}/' not in content
    assert 'View observation' not in content
