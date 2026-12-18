from urllib.parse import parse_qs, urlparse

import pytest
from django.conf import settings
from django.test import Client
from django.urls import resolve, reverse


pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(
        not settings.GOOGLE_OAUTH_ENABLED,
        reason='Google OAuth is disabled in this settings profile.',
    ),
]


def test_enabled_google_login_actions_are_visible_and_post_only(client):
    login_response = client.get(reverse('accounts:login'))
    registration_response = client.get(reverse('accounts:register'))

    assert login_response.status_code == 200
    assert registration_response.status_code == 200
    assert b'Sign in with Google' in login_response.content
    assert b'Sign up with Google' in registration_response.content
    assert reverse('google_login') in login_response.content.decode()
    assert reverse('google_login') in registration_response.content.decode()
    assert client.get(reverse('google_login')).status_code == 200
    assert client.post(reverse('google_login')).status_code == 302


def test_google_login_initiation_requires_csrf_when_enforced():
    csrf_client = Client(enforce_csrf_checks=True)

    assert csrf_client.post(reverse('google_login')).status_code == 403


def test_google_callback_rejects_missing_and_replayed_state(client):
    callback_url = reverse('google_callback')
    assert client.get(callback_url, {'code': 'dummy-code'}).status_code == 401

    initiation = client.post(reverse('google_login'))
    state = parse_qs(urlparse(initiation.url).query)['state'][0]
    first_callback = client.get(callback_url, {'state': state})
    replay_callback = client.get(callback_url, {'state': state})

    assert first_callback.status_code == 401
    assert replay_callback.status_code == 401


def test_enabled_google_routes_do_not_replace_standard_account_routes(client):
    assert resolve('/accounts/login/').view_name == 'accounts:login'
    assert resolve('/accounts/logout/').view_name == 'accounts:logout'
    assert resolve('/accounts/register/').view_name == 'accounts:register'
    assert resolve('/accounts/google/login/').view_name == 'google_login'
    assert resolve('/accounts/google/login/callback/').view_name == 'google_callback'
    assert resolve('/accounts/google/login/cancelled/').view_name == 'socialaccount_login_cancelled'
    assert client.get('/accounts/signup/').status_code == 404
    assert client.get('/accounts/password/change/').status_code == 404
