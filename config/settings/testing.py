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
PRIVATE_MEDIA_ROOT = MEDIA_ROOT / 'private'

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    'private_media': {
        'BACKEND': 'apps.media_assets.storage.PrivateFileSystemStorage',
        'OPTIONS': {'location': PRIVATE_MEDIA_ROOT},
    },
}

# Unit tests execute locally and never contact Redis or another broker.
CELERY_BROKER_URL = 'memory://'
CELERY_RESULT_BACKEND = 'cache+memory://'
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
