from io import BytesIO

import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.media_assets.storage import (
    PrivateMediaCollisionError,
    PrivateMediaKeyError,
    PrivateMediaRemoteError,
    R2PrivateMediaStorage,
    observation_image_keys,
)


class FakeClientError(Exception):
    def __init__(self, code):
        self.response = {'Error': {'Code': code}}


class FakeStreamingBody(BytesIO):
    def __init__(self, payload):
        super().__init__(payload)
        self.closed_by_storage = False

    def close(self):
        self.closed_by_storage = True
        super().close()


class FakeR2Client:
    def __init__(self):
        self.objects = {}
        self.failures = {}
        self.calls = []
        self.last_body = None

    def _failure(self, operation):
        error = self.failures.get(operation)
        if error is not None:
            raise error

    def put_object(self, **kwargs):
        self._failure('put_object')
        self.calls.append(('put_object', kwargs))
        body = kwargs['Body']
        self.objects[kwargs['Key']] = body.read()

    def head_object(self, **kwargs):
        self._failure('head_object')
        self.calls.append(('head_object', kwargs))
        try:
            payload = self.objects[kwargs['Key']]
        except KeyError:
            raise FakeClientError('404')
        return {'ContentLength': len(payload), 'LastModified': 'synthetic-time'}

    def get_object(self, **kwargs):
        self._failure('get_object')
        self.calls.append(('get_object', kwargs))
        try:
            payload = self.objects[kwargs['Key']]
        except KeyError:
            raise FakeClientError('NoSuchKey')
        self.last_body = FakeStreamingBody(payload)
        return {'Body': self.last_body, 'ContentLength': len(payload)}

    def delete_object(self, **kwargs):
        self._failure('delete_object')
        self.calls.append(('delete_object', kwargs))
        self.objects.pop(kwargs['Key'], None)


@pytest.fixture
def client():
    return FakeR2Client()


@pytest.fixture
def storage(client):
    return R2PrivateMediaStorage(
        endpoint_url='https://account-id.r2.cloudflarestorage.com',
        bucket_name='ecotrace-private-media',
        access_key_id='synthetic-access-key',
        secret_access_key='synthetic-secret-key',
        region_name='auto',
        client=client,
    )


def test_r2_storage_uses_validated_individual_object_operations(storage, client):
    key = observation_image_keys(42, 'image/png').original

    assert storage.save(key, BytesIO(b'synthetic payload')) == key
    assert storage.exists(key) is True
    assert storage.size(key) == len(b'synthetic payload')
    assert storage.get_modified_time(key) == 'synthetic-time'
    put_call = next(kwargs for operation, kwargs in client.calls if operation == 'put_object')
    assert put_call['Bucket'] == 'ecotrace-private-media'
    assert put_call['ContentType'] == 'image/png'
    assert put_call['IfNoneMatch'] == '*'

    with storage.open(key) as stored_file:
        assert stored_file.read() == b'synthetic payload'
    assert client.last_body.closed_by_storage is True

    storage.delete(key)
    assert storage.exists(key) is False


def test_r2_storage_rejects_invalid_keys_and_disables_urls_and_inventory(storage):
    with pytest.raises(PrivateMediaKeyError):
        storage.exists('../not-a-private-key')
    with pytest.raises(ValueError, match='Private media'):
        storage.url(observation_image_keys(42, 'image/jpeg').original)
    with pytest.raises(NotImplementedError, match='does not support object inventory'):
        storage.listdir('observations')


def test_r2_storage_distinguishes_missing_objects_from_remote_failures(storage, client):
    key = observation_image_keys(42, 'image/jpeg').original

    assert storage.exists(key) is False
    with pytest.raises(FileNotFoundError):
        storage.open(key)
    with pytest.raises(FileNotFoundError):
        storage.size(key)

    client.failures['head_object'] = FakeClientError('AccessDenied')
    with pytest.raises(PrivateMediaRemoteError, match='request failed'):
        storage.exists(key)


def test_r2_storage_maps_permission_failures_for_mutating_and_read_operations(storage, client):
    key = observation_image_keys(42, 'image/jpeg').original
    new_key = observation_image_keys(43, 'image/jpeg').original
    client.objects[key] = b'synthetic payload'

    for operation, action in (
        ('put_object', lambda: storage.save(new_key, BytesIO(b'replacement'))),
        ('get_object', lambda: storage.open(key)),
        ('delete_object', lambda: storage.delete(key)),
    ):
        client.failures[operation] = FakeClientError('AccessDenied')
        with pytest.raises(PrivateMediaRemoteError, match='request failed'):
            action()
        client.failures.pop(operation)


def test_r2_storage_maps_conditional_write_conflicts_to_the_existing_collision_contract(storage, client):
    key = observation_image_keys(42, 'image/jpeg').original
    client.failures['put_object'] = FakeClientError('PreconditionFailed')

    with pytest.raises(PrivateMediaCollisionError, match='already exists'):
        storage.save(key, BytesIO(b'synthetic payload'))
    client.failures['head_object'] = TimeoutError('synthetic timeout')
    with pytest.raises(PrivateMediaRemoteError, match='request failed'):
        storage.exists(key)


def test_r2_storage_closes_oversized_stream_before_exposing_it(storage, client):
    key = observation_image_keys(42, 'image/webp').original
    client.objects[key] = b'x' * (10 * 1024 * 1024 + 1)

    with pytest.raises(PrivateMediaRemoteError, match='exceeds'):
        storage.open(key)
    assert client.last_body.closed_by_storage is True


def test_r2_storage_requires_complete_configuration(client):
    with pytest.raises(ImproperlyConfigured, match='complete configuration'):
        R2PrivateMediaStorage(
            endpoint_url='https://account-id.r2.cloudflarestorage.com',
            bucket_name='ecotrace-private-media',
            access_key_id='',
            secret_access_key='synthetic-secret-key',
            client=client,
        )
