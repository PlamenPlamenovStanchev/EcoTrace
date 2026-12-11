import pytest
from django.conf import settings
from django.urls import NoReverseMatch, resolve, reverse


def test_allauth_foundation_is_registered_without_a_google_provider():
    assert 'allauth' in settings.INSTALLED_APPS
    assert 'allauth.account' in settings.INSTALLED_APPS
    assert 'allauth.socialaccount' in settings.INSTALLED_APPS
    assert 'allauth.socialaccount.providers.google' not in settings.INSTALLED_APPS
    assert settings.ACCOUNT_SIGNUP_ENABLED is False
    assert settings.SOCIALACCOUNT_AUTO_SIGNUP is False
    assert settings.SOCIALACCOUNT_EMAIL_AUTHENTICATION is False
    assert settings.SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT is False
    assert settings.SOCIALACCOUNT_LOGIN_ON_GET is False
    assert settings.SOCIALACCOUNT_STORE_TOKENS is False
    with pytest.raises(NoReverseMatch):
        reverse('google_login')
    with pytest.raises(NoReverseMatch):
        reverse('account_login')


def test_existing_password_routes_take_precedence_over_allauth_defaults():
    assert settings.AUTHENTICATION_BACKENDS == [
        'django.contrib.auth.backends.ModelBackend',
        'allauth.account.auth_backends.AuthenticationBackend',
    ]
    assert reverse('accounts:login') == '/accounts/login/'
    assert reverse('accounts:logout') == '/accounts/logout/'
    assert reverse('accounts:register') == '/accounts/register/'
    assert resolve('/accounts/login/').view_name == 'accounts:login'
    assert resolve('/accounts/logout/').view_name == 'accounts:logout'
    assert resolve('/accounts/register/').view_name == 'accounts:register'
