import pytest
from django.core.exceptions import ImproperlyConfigured

from config.settings.oauth import GOOGLE_PROVIDER_APP, configure_google_oauth


class FakeEnvironment:
    def __init__(self, *, enabled=False, client_id='', client_secret=''):
        self.enabled = enabled
        self.values = {
            'GOOGLE_OAUTH_CLIENT_ID': client_id,
            'GOOGLE_OAUTH_CLIENT_SECRET': client_secret,
        }

    def bool(self, key, default=False):
        assert key == 'GOOGLE_OAUTH_ENABLED'
        return self.enabled

    def str(self, key, default=''):
        return self.values.get(key, default)


def test_google_oauth_is_disabled_without_environment_opt_in():
    settings = {'INSTALLED_APPS': ['allauth.socialaccount']}

    configure_google_oauth(settings, FakeEnvironment())

    assert settings == {
        'INSTALLED_APPS': ['allauth.socialaccount'],
        'GOOGLE_OAUTH_ENABLED': False,
    }


@pytest.mark.parametrize('client_id,client_secret', [('', 'secret'), ('client-id', '')])
def test_enabled_google_oauth_requires_both_credentials(client_id, client_secret):
    settings = {'INSTALLED_APPS': ['allauth.socialaccount']}

    with pytest.raises(ImproperlyConfigured, match='client ID or client secret is missing'):
        configure_google_oauth(
            settings,
            FakeEnvironment(enabled=True, client_id=client_id, client_secret=client_secret),
        )


def test_enabled_google_oauth_uses_one_settings_backed_app_with_safe_defaults():
    settings = {'INSTALLED_APPS': ['allauth.socialaccount']}

    configure_google_oauth(
        settings,
        FakeEnvironment(enabled=True, client_id='client-id', client_secret='client-secret'),
    )

    assert settings['GOOGLE_OAUTH_ENABLED'] is True
    assert settings['INSTALLED_APPS'][-1] == GOOGLE_PROVIDER_APP
    assert settings['SOCIALACCOUNT_AUTO_SIGNUP'] is True
    assert settings['SOCIALACCOUNT_PROVIDERS']['google'] == {
        'APP': {'client_id': 'client-id', 'secret': 'client-secret', 'key': ''},
        'SCOPE': ['openid', 'email', 'profile'],
        'AUTH_PARAMS': {'access_type': 'online'},
        'OAUTH_PKCE_ENABLED': True,
        'FETCH_USERINFO': False,
        'EMAIL_AUTHENTICATION': False,
    }
