from django.apps import AppConfig


class MediaAssetsConfig(AppConfig):
    name = 'apps.media_assets'
    label = 'media_assets'
    verbose_name = 'Media assets'

    def ready(self):
        from . import signals  # noqa: F401
