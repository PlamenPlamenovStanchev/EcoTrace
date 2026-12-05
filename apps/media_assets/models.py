from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from uuid import UUID
from django.utils import timezone
from uuid import uuid4


MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024
SUPPORTED_IMAGE_CONTENT_TYPES = ('image/jpeg', 'image/png', 'image/webp')


def validate_image_content_type(value):
    if value not in SUPPORTED_IMAGE_CONTENT_TYPES:
        raise ValidationError('Unsupported image content type.')


class ObservationImage(models.Model):
    class ProcessingStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PROCESSING = 'processing', 'Processing'
        READY = 'ready', 'Ready'
        FAILED = 'failed', 'Failed'

    observation = models.ForeignKey(
        'observations.Observation',
        on_delete=models.CASCADE,
        related_name='images',
    )
    original_key = models.CharField(max_length=512, unique=True)
    optimized_key = models.CharField(max_length=512, unique=True, null=True, blank=True)
    thumbnail_key = models.CharField(max_length=512, unique=True, null=True, blank=True)
    content_type = models.CharField(max_length=100, validators=[validate_image_content_type])
    size = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(MAX_IMAGE_SIZE_BYTES)],
    )
    processing_status = models.CharField(
        max_length=20,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.PENDING,
    )
    safe_error = models.TextField(max_length=500, blank=True)
    processing_token = models.UUIDField(null=True, blank=True, editable=False)
    processing_lease_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('created_at',)
        constraints = [
            models.CheckConstraint(
                condition=~Q(original_key=''),
                name='media_image_original_key_not_empty',
            ),
            models.CheckConstraint(
                condition=Q(size__gte=1) & Q(size__lte=MAX_IMAGE_SIZE_BYTES),
                name='media_image_size_valid',
            ),
            models.CheckConstraint(
                condition=Q(processing_status__in=('pending', 'processing', 'ready', 'failed')),
                name='media_image_status_valid',
            ),
        ]
        indexes = [
            models.Index(
                fields=('processing_status', 'created_at'),
                name='image_status_created_idx',
            ),
            models.Index(
                fields=('processing_status', 'processing_lease_expires_at'),
                name='image_status_lease_idx',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if not self.original_key or not self.original_key.strip():
            errors['original_key'] = 'Original storage key cannot be blank.'
        for field_name in ('optimized_key', 'thumbnail_key'):
            value = getattr(self, field_name)
            if value is not None and not value.strip():
                setattr(self, field_name, None)
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.original_key or not self.original_key.strip():
            raise ValidationError({'original_key': 'Original storage key cannot be blank.'})
        for field_name in ('optimized_key', 'thumbnail_key'):
            value = getattr(self, field_name)
            if value is not None and not value.strip():
                setattr(self, field_name, None)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'Image for observation {self.observation_id}'


class StorageCleanupTask(models.Model):
    """Durable, private-object cleanup work retained after image deletion."""

    class Status(models.TextChoices):
        RESERVED = 'reserved', 'Reserved'
        PENDING = 'pending', 'Pending'
        PROCESSING = 'processing', 'Processing'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'
        BLOCKED = 'blocked', 'Blocked'

    storage_key = models.CharField(max_length=512, unique=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    attempt_count = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    claimed_at = models.DateTimeField(null=True, blank=True)
    safe_error = models.CharField(max_length=200, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    reservation_token = models.UUIDField(null=True, blank=True)
    reservation_expires_at = models.DateTimeField(null=True, blank=True)
    reservation_image_id = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('next_attempt_at', 'pk')
        indexes = [
            models.Index(
                fields=('status', 'next_attempt_at'),
                name='cleanup_status_attempt_idx',
            ),
            models.Index(fields=('status', 'reservation_expires_at'), name='cleanup_status_reserve_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(attempt_count__gte=0),
                name='cleanup_attempt_count_valid',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status='reserved', reservation_token__isnull=False, reservation_expires_at__isnull=False, reservation_image_id__isnull=False)
                    | (~Q(status='reserved') & Q(reservation_token__isnull=True, reservation_expires_at__isnull=True, reservation_image_id__isnull=True))
                ),
                name='cleanup_reservation_metadata_valid',
            ),
        ]

    def __str__(self):
        return f'Cleanup task {self.pk} ({self.status})'

    def clean(self):
        super().clean()
        from .storage import PrivateMediaKeyError, validate_private_media_key

        try:
            validate_private_media_key(self.storage_key)
        except PrivateMediaKeyError as error:
            raise ValidationError({'storage_key': 'Storage cleanup key is invalid.'}) from error
        metadata = (self.reservation_token, self.reservation_expires_at, self.reservation_image_id)
        if self.status == self.Status.RESERVED and any(value is None for value in metadata):
            raise ValidationError('Reserved cleanup tasks require complete reservation metadata.')
        if self.status != self.Status.RESERVED and any(value is not None for value in metadata):
            raise ValidationError('Ordinary cleanup tasks cannot carry reservation metadata.')

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)
