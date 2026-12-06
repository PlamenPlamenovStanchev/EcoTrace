import pytest
from django.urls import reverse
from django.utils import timezone

from apps.media_assets.models import ObservationImage
from apps.observations.models import Observation
from apps.verification.models import ObservationStatusHistory, VerificationReview

pytestmark = pytest.mark.django_db


def test_owner_corrects_needs_info_and_preserves_audit(client, owner, expert, observation):
    observation.status = Observation.Status.NEEDS_INFO; observation.assigned_expert = expert
    observation.save(update_fields=('status', 'assigned_expert'))
    review = VerificationReview.objects.create(observation=observation, expert=expert, decision=Observation.Status.NEEDS_INFO, rationale='<b>Add detail</b>')
    history = ObservationStatusHistory.objects.create(observation=observation, actor=expert, from_status=Observation.Status.UNDER_REVIEW, to_status=Observation.Status.NEEDS_INFO)
    client.force_login(owner)
    response = client.get(reverse('observations:detail', kwargs={'pk': observation.pk}))
    assert '&lt;b&gt;Add detail&lt;/b&gt;' in response.content.decode()
    payload = {'title': 'Corrected', 'description': 'Corrected details.', 'category': observation.category.pk, 'observed_at': timezone.localtime(observation.observed_at).strftime('%Y-%m-%dT%H:%M'), 'latitude': '', 'longitude': '', 'region_label': ''}
    assert client.post(reverse('observations:edit', kwargs={'pk': observation.pk}), payload).status_code == 302
    observation.refresh_from_db(); assert observation.status == Observation.Status.NEEDS_INFO and observation.assigned_expert == expert
    assert VerificationReview.objects.filter(pk=review.pk).exists() and ObservationStatusHistory.objects.filter(pk=history.pk).exists()


def test_needs_info_resubmission_clears_assignment_for_queue(client, owner, expert, observation):
    observation.status = Observation.Status.NEEDS_INFO; observation.assigned_expert = expert
    observation.save(update_fields=('status', 'assigned_expert'))
    ObservationImage.objects.create(observation=observation, original_key=f'observations/{observation.pk}/ready/original.png', content_type='image/png', size=1, processing_status=ObservationImage.ProcessingStatus.READY)
    client.force_login(owner)
    assert client.post(reverse('observations:submit', kwargs={'pk': observation.pk})).status_code == 302
    observation.refresh_from_db(); assert observation.status == Observation.Status.SUBMITTED and observation.assigned_expert is None
