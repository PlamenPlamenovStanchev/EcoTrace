import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.engagement.models import Collection
from apps.media_assets.models import ObservationImage
from apps.observations.models import Category, Observation


pytestmark = pytest.mark.django_db


def collection_url(name, collection=None):
    kwargs = {'pk': collection.pk} if collection else {}
    return reverse(f'engagement:collection-{name}', kwargs=kwargs)


def observation(owner, category, **overrides):
    values = {
        'owner': owner, 'category': category, 'title': 'Collection observation',
        'description': 'Collection observation details.', 'observed_at': timezone.now(),
    }
    values.update(overrides)
    return Observation.objects.create(**values)


def collection_payload(name='Field notes', description='Private notes.', observations=()):
    return {'name': name, 'description': description, 'observations': [item.pk for item in observations]}


def test_owner_complete_collection_crud_lifecycle(client, owner, category):
    mine = observation(owner, category)
    client.force_login(owner)

    created = client.post(collection_url('create'), collection_payload(observations=[mine]))
    collection = Collection.objects.get(owner=owner)
    assert created.status_code == 302
    assert created.url == collection_url('detail', collection)
    assert list(collection.observations.all()) == [mine]

    updated = client.post(collection_url('update', collection), collection_payload('Updated notes', 'Updated.', []))
    collection.refresh_from_db()
    assert updated.status_code == 302 and collection.name == 'Updated notes'
    assert not collection.observations.exists()

    deleted = client.post(collection_url('delete', collection))
    assert deleted.status_code == 302 and not Collection.objects.filter(pk=collection.pk).exists()


def test_collection_routes_require_authentication_and_owner_scope(client, owner, expert, category):
    collection = Collection.objects.create(owner=owner, name='Private')
    assert client.get(collection_url('list')).status_code == 302
    assert client.get(collection_url('detail', collection)).status_code == 302
    client.force_login(expert)
    for name in ('detail', 'update', 'delete'):
        assert client.get(collection_url(name, collection)).status_code == 404
    assert client.post(collection_url('delete', collection)).status_code == 404


def test_name_normalization_duplicate_validation_and_owner_scope(client, owner, category):
    client.force_login(owner)
    assert client.post(collection_url('create'), collection_payload('  My   Places  ')).status_code == 302
    collection = Collection.objects.get(owner=owner)
    assert collection.name == 'My Places'

    duplicate = client.post(collection_url('create'), collection_payload('my places'))
    assert duplicate.status_code == 200
    assert 'already have a collection' in duplicate.content.decode()

    other = User.objects.create_user('other', 'other@example.com', 'password')
    client.force_login(other)
    assert client.post(collection_url('create'), collection_payload('MY PLACES')).status_code == 302
    assert Collection.objects.filter(name__iexact='my places').count() == 2


def test_valid_owned_and_public_membership_and_membership_update(client, owner, expert, category):
    owned = observation(owner, category, title='Owned private')
    public = observation(expert, category, title='Public foreign', status=Observation.Status.VERIFIED)
    client.force_login(owner)
    assert client.post(collection_url('create'), collection_payload(observations=[owned, public])).status_code == 302
    collection = Collection.objects.get(owner=owner)
    assert set(collection.observations.values_list('pk', flat=True)) == {owned.pk, public.pk}

    assert client.post(collection_url('update', collection), collection_payload(observations=[public])).status_code == 302
    assert list(collection.observations.values_list('pk', flat=True)) == [public.pk]


def test_forged_owner_and_inaccessible_observation_ids_are_rejected(client, owner, expert, category):
    foreign_private = observation(expert, category, title='Foreign private')
    client.force_login(owner)
    payload = collection_payload(observations=[foreign_private])
    payload['owner'] = expert.pk

    response = client.post(collection_url('create'), payload)
    assert response.status_code == 200
    assert not Collection.objects.exists()
    assert 'Select a valid choice' in response.content.decode()


def test_visibility_changes_hide_existing_foreign_members_but_allow_removal(client, owner, expert, category):
    public = observation(expert, category, title='Initially public', status=Observation.Status.VERIFIED)
    collection = Collection.objects.create(owner=owner, name='Watch list')
    collection.observations.add(public)
    public.is_hidden = True
    public.save(update_fields=['is_hidden'])
    client.force_login(owner)

    detail = client.get(collection_url('detail', collection))
    assert 'Initially public' not in detail.content.decode()
    assert client.post(collection_url('update', collection), collection_payload('Watch list', observations=[])).status_code == 302
    assert not collection.observations.exists()


def test_collection_detail_never_exposes_sensitive_coordinates(client, owner, expert):
    category = Category.objects.create(name='Sensitive', slug='sensitive', sensitive_location=True)
    public = observation(
        expert, category, status=Observation.Status.VERIFIED, latitude='42.123456', longitude='23.654321',
        region_label='Exact reserve',
    )
    collection = Collection.objects.create(owner=owner, name='Sensitive list')
    collection.observations.add(public)
    client.force_login(owner)

    content = client.get(collection_url('detail', collection)).content.decode()
    assert public.title in content
    assert '42.123456' not in content and '23.654321' not in content and 'Exact reserve' not in content


def test_delete_get_is_safe_csrf_is_required_and_observations_media_survive(owner, category):
    observed = observation(owner, category)
    image = ObservationImage.objects.create(
        observation=observed, original_key=f'observations/{observed.pk}/original.png', content_type='image/png', size=1,
    )
    collection = Collection.objects.create(owner=owner, name='Delete me')
    collection.observations.add(observed)
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)

    assert client.get(collection_url('delete', collection)).status_code == 200
    assert Collection.objects.filter(pk=collection.pk).exists()
    assert client.post(collection_url('delete', collection)).status_code == 403
    token = client.cookies['csrftoken'].value
    assert client.post(collection_url('delete', collection), HTTP_X_CSRFTOKEN=token).status_code == 302
    assert Observation.objects.filter(pk=observed.pk).exists()
    assert ObservationImage.objects.filter(pk=image.pk).exists()
