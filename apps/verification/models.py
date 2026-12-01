from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.observations.models import Observation


class VerificationReview(models.Model):
    class Decision(models.TextChoices):
        VERIFIED = Observation.Status.VERIFIED, 'Verified'
        REJECTED = Observation.Status.REJECTED, 'Rejected'
        NEEDS_INFO = Observation.Status.NEEDS_INFO, 'Needs information'

    observation = models.ForeignKey(
        Observation,
        on_delete=models.PROTECT,
        related_name='verification_reviews',
    )
    expert = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='verification_reviews',
    )
    decision = models.CharField(max_length=20, choices=Decision.choices)
    rationale = models.TextField(max_length=2_000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = [
            models.CheckConstraint(
                condition=Q(decision__in=('verified', 'rejected', 'needs_info')),
                name='verification_review_decision_valid',
            ),
        ]
        indexes = [
            models.Index(
                fields=('observation', 'created_at'),
                name='review_observation_created_idx',
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.rationale and not self.rationale.strip():
            errors['rationale'] = 'Rationale cannot be blank.'
        if (
            self.observation_id
            and self.expert_id
            and self.observation.owner_id == self.expert_id
        ):
            errors['expert'] = 'An observation owner cannot review their own observation.'
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError('Verification reviews are append-only.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Verification reviews are append-only.')

    def __str__(self):
        return f'{self.get_decision_display()} review for observation {self.observation_id}'


class ObservationStatusHistory(models.Model):
    observation = models.ForeignKey(
        Observation,
        on_delete=models.PROTECT,
        related_name='status_history',
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='observation_status_events',
        null=True,
        blank=True,
    )
    from_status = models.CharField(max_length=20, choices=Observation.Status.choices)
    to_status = models.CharField(max_length=20, choices=Observation.Status.choices)
    reason = models.TextField(max_length=2_000, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-timestamp',)
        constraints = [
            models.CheckConstraint(
                condition=Q(from_status__in=Observation.Status.values),
                name='status_history_from_valid',
            ),
            models.CheckConstraint(
                condition=Q(to_status__in=Observation.Status.values),
                name='status_history_to_valid',
            ),
        ]
        indexes = [
            models.Index(
                fields=('observation', 'timestamp'),
                name='history_observation_time_idx',
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError('Status history records are append-only.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Status history records are append-only.')

    def __str__(self):
        return f'{self.from_status} to {self.to_status} for observation {self.observation_id}'
