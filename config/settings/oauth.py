from django.core.exceptions import ImproperlyConfigured


GOOGLE_PROVIDER_APP = 'allauth.socialaccount.providers.google'


def configure_google_oauth(settings, env):
    """Apply the optional Google provider configuration to one settings module."""
    enabled = env.bool('GOOGLE_OAUTH_ENABLED', default=False)
    settings['GOOGLE_OAUTH_ENABLED'] = enabled
    if not enabled:
        return

    client_id = env.str('GOOGLE_OAUTH_CLIENT_ID', default='').strip()
    client_secret = env.str('GOOGLE_OAUTH_CLIENT_SECRET', default='').strip()
    if not client_id or not client_secret:
        raise ImproperlyConfigured(
            'Google OAuth is enabled but its client ID or client secret is missing.'
        )

    settings['INSTALLED_APPS'].append(GOOGLE_PROVIDER_APP)
    settings['SOCIALACCOUNT_AUTO_SIGNUP'] = True
    settings['SOCIALACCOUNT_PROVIDERS'] = {
        'google': {
            'APP': {
                'client_id': client_id,
                'secret': client_secret,
                'key': '',
            },
            'SCOPE': ['openid', 'email', 'profile'],
            'AUTH_PARAMS': {'access_type': 'online'},
            'OAUTH_PKCE_ENABLED': True,
            'FETCH_USERINFO': False,
            'EMAIL_AUTHENTICATION': False,
        },
    }
