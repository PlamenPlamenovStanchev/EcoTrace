from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class Collection(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='collections',
    )
    name = models.CharField(max_length=100)
    description = models.TextField(max_length=1_000, blank=True)
    observations = models.ManyToManyField(
        'observations.Observation',
        blank=True,
        related_name='collections',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-updated_at', 'name')
        constraints = [
            models.UniqueConstraint(
                'owner',
                Lower('name'),
                name='collection_owner_name_ci_unique',
            ),
        ]
        indexes = [
            models.Index(
                fields=('owner', 'updated_at'),
                name='collection_owner_updated_idx',
            ),
        ]

    def clean(self):
        super().clean()
        self.name = ' '.join(self.name.split())
        if not self.name:
            raise ValidationError({'name': 'Collection name cannot be blank.'})

    def save(self, *args, **kwargs):
        self.name = ' '.join(self.name.split())
        if not self.name:
            raise ValidationError({'name': 'Collection name cannot be blank.'})
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Comment(models.Model):
    observation = models.ForeignKey(
        'observations.Observation',
        on_delete=models.CASCADE,
        related_name='comments',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='comments',
    )
    body = models.TextField(max_length=2_000)
    is_moderated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('created_at',)
        indexes = [
            models.Index(
                fields=('observation', 'created_at'),
                name='comment_observation_time_idx',
            ),
        ]

    def clean(self):
        super().clean()
        if not self.body or not self.body.strip():
            raise ValidationError({'body': 'Comment body cannot be blank.'})

    def __str__(self):
        return f'Comment by {self.author_id} on observation {self.observation_id}'


class ContentReport(models.Model):
    class Reason(models.TextChoices):
        SPAM = 'spam', 'Spam'
        ABUSE = 'abuse', 'Abusive content'
        MISINFORMATION = 'misinformation', 'Misleading information'
        OTHER = 'other', 'Other'

    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        RESOLVED = 'resolved', 'Resolved'
        DISMISSED = 'dismissed', 'Dismissed'

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='content_reports',
    )
    observation = models.ForeignKey(
        'observations.Observation',
        on_delete=models.PROTECT,
        related_name='content_reports',
    )
    reason = models.CharField(max_length=20, choices=Reason.choices)
    details = models.TextField(max_length=1_000, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    resolver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='resolved_content_reports',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        permissions = [
            ('manage_content_reports', 'Can manage content reports'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=('reporter', 'observation'),
                condition=Q(status='open'),
                name='content_report_unique_open',
            ),
            models.CheckConstraint(
                condition=Q(status__in=('open', 'resolved', 'dismissed')),
                name='content_report_status_valid',
            ),
            models.CheckConstraint(
                condition=Q(reason__in=('spam', 'abuse', 'misinformation', 'other')),
                name='content_report_reason_valid',
            ),
        ]
        indexes = [
            models.Index(
                fields=('status', 'created_at'),
                name='content_report_status_time_idx',
            ),
        ]

    def clean(self):
        super().clean()
        if self.details and not self.details.strip():
            self.details = ''

    def __str__(self):
        return f'{self.get_reason_display()} report for observation {self.observation_id}'
