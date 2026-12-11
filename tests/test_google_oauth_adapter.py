from types import SimpleNamespace

import pytest
from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory

from apps.accounts.adapters import EcoTraceSocialAccountAdapter
from apps.accounts.models import User


pytestmark = pytest.mark.django_db


def social_login(email, *, verified=True, existing=False):
    return SimpleNamespace(
        email_addresses=[EmailAddress(email=email, verified=verified, primary=True)],
        is_existing=existing,
        user=User(),
    )


def request_with_messages():
    request = RequestFactory().get('/accounts/google/login/callback/')
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def test_new_google_user_is_normalized_unique_and_non_privileged():
    adapter = EcoTraceSocialAccountAdapter()
    request = request_with_messages()
    login = social_login(' New.Google@Example.COM ')

    user = adapter.populate_user(request, login, {'email': login.email_addresses[0].email})

    assert user.email == 'new.google@example.com'
    assert user.username
    assert user.is_staff is False
    assert user.is_superuser is False
    assert user.pk is None


@pytest.mark.parametrize('email,verified', [('', True), ('unverified@example.com', False)])
def test_missing_or_unverified_google_email_is_rejected(email, verified):
    adapter = EcoTraceSocialAccountAdapter()

    with pytest.raises(ImmediateHttpResponse) as response:
        adapter.pre_social_login(request_with_messages(), social_login(email, verified=verified))

    assert response.value.response.status_code == 302
    assert response.value.response.url == '/accounts/login/'


def test_existing_local_email_is_rejected_without_auto_linking():
    User.objects.create_user('local-owner', 'owner@example.com', 'correct-horse-battery-staple')
    adapter = EcoTraceSocialAccountAdapter()

    with pytest.raises(ImmediateHttpResponse) as response:
        adapter.pre_social_login(request_with_messages(), social_login('OWNER@example.com'))

    assert response.value.response.url == '/accounts/login/'


def test_authenticated_user_cannot_connect_a_new_google_identity(owner):
    adapter = EcoTraceSocialAccountAdapter()
    request = request_with_messages()
    request.user = owner

    with pytest.raises(ImmediateHttpResponse) as response:
        adapter.pre_social_login(request, social_login('new-google@example.com'))

    assert response.value.response.url == '/accounts/login/'


def test_existing_linked_identity_is_allowed_without_email_matching():
    adapter = EcoTraceSocialAccountAdapter()

    adapter.pre_social_login(
        request_with_messages(),
        social_login('owner@example.com', existing=True),
    )
