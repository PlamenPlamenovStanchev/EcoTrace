from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management.utils import get_random_secret_key

from .base import *

SECRET_KEY = get_random_secret_key()

DEBUG = False

ALLOWED_HOSTS = ['testserver', 'localhost']

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    },
}

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.locmem.EmailBackend',
    },
}


CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'ecotrace-tests',
    },
}

_test_media_directory = TemporaryDirectory(prefix='ecotrace-tests-')
MEDIA_ROOT = Path(_test_media_directory.name)
MEDIA_URL = '/media/'
