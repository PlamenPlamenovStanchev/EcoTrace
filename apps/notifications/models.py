from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Notification(models.Model):
    class Kind(models.TextChoices):
        OBSERVATION_SUBMITTED = 'observation_submitted', 'Observation submitted'
        REVIEW_ASSIGNED = 'review_assigned', 'Review assigned'
        NEEDS_INFO = 'needs_info', 'Needs information'
        OBSERVATION_VERIFIED = 'observation_verified', 'Observation verified'
        OBSERVATION_REJECTED = 'observation_rejected', 'Observation rejected'
        CONTENT_REPORTED = 'content_reported', 'Content reported'
        CONTENT_REPORT_RESOLVED = 'content_report_resolved', 'Content report resolved'

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    kind = models.CharField(max_length=30, choices=Kind.choices)
    message = models.CharField(max_length=500)
    target_identifier = models.CharField(max_length=255, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    deduplication_key = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = [
            models.UniqueConstraint(
                fields=('recipient', 'deduplication_key'),
                name='notification_recipient_dedup_unique',
            ),
            models.CheckConstraint(
                condition=Q(
                    kind__in=(
                        'observation_submitted',
                        'review_assigned',
                        'needs_info',
                        'observation_verified',
                        'observation_rejected',
                        'content_reported',
                        'content_report_resolved',
                    ),
                ),
                name='notification_kind_valid',
            ),
        ]
        indexes = [
            models.Index(
                fields=('recipient', 'read_at'),
                name='notif_recipient_read_idx',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if not self.message or not self.message.strip():
            errors['message'] = 'Notification message cannot be blank.'
        if not self.deduplication_key or not self.deduplication_key.strip():
            errors['deduplication_key'] = 'Deduplication key cannot be blank.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f'{self.get_kind_display()} for user {self.recipient_id}'
