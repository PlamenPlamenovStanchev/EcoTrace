from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    sensitive_location = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ('name',)
        permissions = [
            ('manage_categories', 'Can manage observation categories'),
        ]

    def clean(self):
        super().clean()
        self.name = ' '.join(self.name.split())
        if not self.name:
            raise ValidationError({'name': 'Category name cannot be blank.'})

    def save(self, *args, **kwargs):
        self.name = ' '.join(self.name.split())
        if not self.name:
            raise ValidationError({'name': 'Category name cannot be blank.'})
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Tag(models.Model):
    name = models.CharField(max_length=50, unique=True)
    slug = models.SlugField(unique=True)

    class Meta:
        ordering = ('name',)
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                name='observations_tag_name_ci_unique',
            ),
        ]

    def clean(self):
        super().clean()
        self.name = ' '.join(self.name.split())
        if not self.name:
            raise ValidationError({'name': 'Tag name cannot be blank.'})

    def save(self, *args, **kwargs):
        self.name = ' '.join(self.name.split())
        if not self.name:
            raise ValidationError({'name': 'Tag name cannot be blank.'})
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Observation(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        SUBMITTED = 'submitted', 'Submitted'
        UNDER_REVIEW = 'under_review', 'Under review'
        NEEDS_INFO = 'needs_info', 'Needs information'
        VERIFIED = 'verified', 'Verified'
        REJECTED = 'rejected', 'Rejected'
        ARCHIVED = 'archived', 'Archived'

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='observations',
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='observations',
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name='observations')
    title = models.CharField(max_length=200)
    description = models.TextField(max_length=2_000)
    observed_at = models.DateTimeField()
    latitude = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
    )
    region_label = models.CharField(max_length=100, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    assigned_expert = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='assigned_observations',
        null=True,
        blank=True,
    )
    is_hidden = models.BooleanField(default=False)
    sensitive_location_override = models.BooleanField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        permissions = [
            ('access_review_queue', 'Can access the expert review queue'),
            ('claim_observation_review', 'Can claim an observation for review'),
            ('decide_observation_verification', 'Can submit verification decisions'),
            ('moderate_observation_visibility', 'Can moderate observation visibility'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (Q(latitude__isnull=True) & Q(longitude__isnull=True))
                    | (
                        Q(latitude__isnull=False)
                        & Q(longitude__isnull=False)
                        & Q(latitude__gte=-90)
                        & Q(latitude__lte=90)
                        & Q(longitude__gte=-180)
                        & Q(longitude__lte=180)
                    )
                ),
                name='observations_coordinates_valid',
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=(
                        'draft',
                        'submitted',
                        'under_review',
                        'needs_info',
                        'verified',
                        'rejected',
                        'archived',
                    ),
                ),
                name='observations_status_valid',
            ),
            models.CheckConstraint(
                condition=Q(assigned_expert__isnull=True)
                | ~Q(owner=F('assigned_expert')),
                name='observations_expert_not_owner',
            ),
        ]
        indexes = [
            models.Index(fields=('status', 'observed_at'), name='obs_status_observed_idx'),
            models.Index(fields=('category', 'status'), name='obs_category_status_idx'),
            models.Index(fields=('owner', 'observed_at'), name='obs_owner_observed_idx'),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if (self.latitude is None) != (self.longitude is None):
            errors['latitude'] = 'Latitude and longitude must be provided together.'
            errors['longitude'] = 'Latitude and longitude must be provided together.'
        elif self.latitude is not None and not -90 <= self.latitude <= 90:
            errors['latitude'] = 'Latitude must be between -90 and 90.'
        elif self.longitude is not None and not -180 <= self.longitude <= 180:
            errors['longitude'] = 'Longitude must be between -180 and 180.'

        if self.observed_at and timezone.is_naive(self.observed_at):
            errors['observed_at'] = 'Observation time must include a timezone.'
        elif self.observed_at and self.observed_at > timezone.now():
            errors['observed_at'] = 'Observation time cannot be in the future.'

        if self.assigned_expert_id and self.assigned_expert_id == self.owner_id:
            errors['assigned_expert'] = (
                'An observation owner cannot be assigned as its expert.'
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.title
