"""Transactional outbox scheduling for Django ORM image deletion paths."""

from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone

from .models import ObservationImage, StorageCleanupTask
from .storage import validate_private_media_key


@receiver(pre_delete, sender=ObservationImage)
def schedule_image_storage_cleanup(sender, instance, using, **kwargs):
    """Schedule keys within the caller's transaction; never touch storage here."""
    keys = []
    for key in (instance.original_key, instance.optimized_key, instance.thumbnail_key):
        if key and key not in keys:
            keys.append(key)
    for key in keys:
        # A malformed existing key is a data-integrity failure. Let it abort
        # the surrounding deletion transaction rather than deleting metadata
        # while silently losing the only durable cleanup record.
        storage_key = validate_private_media_key(key)
        StorageCleanupTask.objects.using(using).get_or_create(
            storage_key=storage_key,
            defaults={'next_attempt_at': timezone.now()},
        )
