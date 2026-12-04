from django.test import Client
from django.urls import reverse
from django.utils import timezone

import pytest

from apps.observations.models import Category, Observation


pytestmark = pytest.mark.django_db


def delete_url(observation):
    return reverse('observations:delete', kwargs={'pk': observation.pk})


def public_url(observation):
    return reverse('observations:public-detail', kwargs={'pk': observation.pk})


def test_draft_delete_requires_owner_post_and_preserves_get_and_head(client, owner, expert, observation):
    client.force_login(owner)
    assert client.get(delete_url(observation)).status_code == 200
    assert client.head(delete_url(observation)).status_code == 200
    assert Observation.objects.filter(pk=observation.pk).exists()

    client.force_login(expert)
    assert client.post(delete_url(observation)).status_code == 404
    assert Observation.objects.filter(pk=observation.pk).exists()

    client.force_login(owner)
    response = client.post(delete_url(observation))
    assert response.status_code == 302
    assert response.url == reverse('observations:my-list')
    assert not Observation.objects.filter(pk=observation.pk).exists()


@pytest.mark.parametrize('status', [choice for choice, _ in Observation.Status.choices if choice != Observation.Status.DRAFT])
def test_non_drafts_cannot_be_deleted(client, owner, observation, status):
    observation.status = status
    observation.save(update_fields={'status'})
    client.force_login(owner)

    assert client.get(delete_url(observation)).status_code == 404
    assert client.post(delete_url(observation)).status_code == 404
    assert Observation.objects.filter(pk=observation.pk).exists()


def test_delete_rejects_missing_csrf(owner, observation):
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)

    assert client.post(delete_url(observation)).status_code == 403
    assert Observation.objects.filter(pk=observation.pk).exists()


def test_delete_http_delete_is_not_an_alternative_to_post(client, owner, observation):
    client.force_login(owner)

    response = client.delete(delete_url(observation))

    assert response.status_code == 405
    assert Observation.objects.filter(pk=observation.pk).exists()


def test_public_visibility_and_sensitive_privacy(client, owner, category):
    safe = Observation.objects.create(owner=owner, category=category, title='Safe verified', description='Public text.', observed_at=timezone.now(), status=Observation.Status.VERIFIED, latitude='42.7', longitude='23.3', region_label='Safe region')
    hidden = Observation.objects.create(owner=owner, category=category, title='Hidden verified', description='Private.', observed_at=timezone.now(), status=Observation.Status.VERIFIED, is_hidden=True)
    draft = Observation.objects.create(owner=owner, category=category, title='Draft private', description='Private.', observed_at=timezone.now())
    sensitive_category = Category.objects.create(name='Wildlife Observation', slug='wildlife-observation', sensitive_location=True)
    sensitive = Observation.objects.create(owner=owner, category=sensitive_category, title='Sensitive verified', description='Observer text may mention a place.', observed_at=timezone.now(), status=Observation.Status.VERIFIED, latitude='42.123456', longitude='23.654321', region_label='Exact reserve')

    listing = client.get(reverse('observations:public-list'))
    content = listing.content.decode()
    assert listing.status_code == 200
    assert 'Safe verified' in content
    assert 'Hidden verified' not in content
    assert 'Draft private' not in content
    assert client.get(public_url(hidden)).status_code == 404
    assert client.get(public_url(draft)).status_code == 404

    sensitive_content = client.get(public_url(sensitive)).content.decode()
    assert '42.123456' not in sensitive_content
    assert '23.654321' not in sensitive_content
    assert 'Exact reserve' not in sensitive_content
    assert 'Location protected for privacy.' in sensitive_content
    sensitive_false_override = Observation.objects.create(owner=owner, category=sensitive_category, title='Sensitive false override', description='Private place.', observed_at=timezone.now(), status=Observation.Status.VERIFIED, latitude='42.345678', longitude='23.876543', region_label='Exact gorge', sensitive_location_override=False)
    false_override_content = client.get(public_url(sensitive_false_override)).content.decode()
    assert '42.345678' not in false_override_content
    assert 'Exact gorge' not in false_override_content
    override_sensitive = Observation.objects.create(owner=owner, category=category, title='Override sensitive', description='Private place.', observed_at=timezone.now(), status=Observation.Status.VERIFIED, latitude='42.234567', longitude='23.765432', region_label='Exact valley', sensitive_location_override=True)
    override_content = client.get(public_url(override_sensitive)).content.decode()
    assert '42.234567' not in override_content
    assert 'Exact valley' not in override_content
    safe_content = client.get(public_url(safe)).content.decode()
    assert owner.email not in safe_content
    assert 'assigned_expert' not in safe_content


@pytest.mark.parametrize(
    ('category_sensitive', 'override', 'location_visible'),
    [
        (False, None, True),
        (False, False, True),
        (False, True, False),
        (True, None, False),
        (True, False, False),
        (True, True, False),
    ],
)
def test_public_location_privacy_matrix_in_list_and_detail(
    client, owner, category_sensitive, override, location_visible,
):
    category = Category.objects.create(
        name=f'Privacy category {category_sensitive} {override}',
        slug=f'privacy-{category_sensitive}-{str(override).lower()}',
        sensitive_location=category_sensitive,
    )
    marker = f'Exact region {category_sensitive} {override}'
    observation = Observation.objects.create(
        owner=owner,
        category=category,
        title=f'Privacy observation {category_sensitive} {override}',
        description='A verified observation.',
        observed_at=timezone.now(),
        status=Observation.Status.VERIFIED,
        sensitive_location_override=override,
        latitude='42.123456',
        longitude='23.654321',
        region_label=marker,
    )

    listing = client.get(reverse('observations:public-list'))
    detail = client.get(public_url(observation))

    assert observation.title in listing.content.decode()
    assert detail.status_code == 200
    content = detail.content.decode()
    assert (marker in content) is location_visible
    assert ('42.123456' in content) is location_visible
    # The detail view deliberately removes the raw model object: only the
    # allowlisted public presentation is available to the template.
    assert not any('observation' in context for context in detail.context)
