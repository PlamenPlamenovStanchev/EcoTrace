from .testing import *
from .oauth import configure_google_oauth


class _DummyGoogleOAuthEnvironment:
    values = {
        'GOOGLE_OAUTH_CLIENT_ID': 'test-client-id.apps.googleusercontent.com',
        'GOOGLE_OAUTH_CLIENT_SECRET': 'test-client-secret',
    }

    def bool(self, key, default=False):
        return key == 'GOOGLE_OAUTH_ENABLED'

    def str(self, key, default=''):
        return self.values.get(key, default)


configure_google_oauth(globals(), _DummyGoogleOAuthEnvironment())
