import environ
from django.core.exceptions import ImproperlyConfigured

from .base import *


env = environ.Env()
environ.Env.read_env(BASE_DIR / '.env')
SECRET_KEY = env.str('SECRET_KEY')

if not SECRET_KEY.strip():
    raise ImproperlyConfigured('SECRET_KEY must not be empty.')

DEBUG = env.bool('DEBUG', default=False)

ALLOWED_HOSTS = env.list(
    'ALLOWED_HOSTS',
    default=['localhost', '127.0.0.1'],
)

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}

MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_URL = '/media/'