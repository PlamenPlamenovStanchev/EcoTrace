import pytest
from django.conf import settings
from django.urls import reverse


pytestmark = pytest.mark.django_db


def test_api_root_is_versioned_and_named(client):
    assert reverse('v1:root') == '/api/v1/'


def test_api_root_denies_anonymous_access(client):
    response = client.get(reverse('v1:root'))

    assert response.status_code == 403
    assert response['Content-Type'] == 'application/json'


def test_api_root_returns_non_sensitive_json_for_authenticated_user(client, owner):
    client.force_login(owner)

    response = client.get(reverse('v1:root'))

    assert response.status_code == 200
    assert response['Content-Type'] == 'application/json'
    assert response.json() == {'name': 'EcoTrace API', 'version': 'v1'}


def test_api_root_rejects_unsupported_mutation_methods(client, owner):
    client.force_login(owner)

    response = client.post(reverse('v1:root'), data={})

    assert response.status_code == 405
    assert response['Content-Type'] == 'application/json'


def test_api_root_does_not_leak_configuration(client, owner):
    client.force_login(owner)

    response = client.get(reverse('v1:root'))

    assert set(response.json()) == {'name', 'version'}
    assert 'settings' not in response.content.decode().lower()
    assert 'database' not in response.content.decode().lower()


def test_api_defaults_use_session_authentication_and_authenticated_access():
    assert settings.REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES'] == [
        'rest_framework.authentication.SessionAuthentication',
    ]
    assert settings.REST_FRAMEWORK['DEFAULT_PERMISSION_CLASSES'] == [
        'rest_framework.permissions.IsAuthenticated',
    ]
    assert settings.REST_FRAMEWORK['DEFAULT_RENDERER_CLASSES'] == [
        'rest_framework.renderers.JSONRenderer',
    ]
    assert settings.REST_FRAMEWORK['DEFAULT_PAGINATION_CLASS'] == (
        'rest_framework.pagination.PageNumberPagination'
    )
    assert settings.REST_FRAMEWORK['PAGE_SIZE'] == 25
