"""Seed only deterministic synthetic data for Playwright E2E analytics scenarios."""

import os
import sys
from datetime import timedelta
from pathlib import Path


if os.environ.get('DJANGO_SETTINGS_MODULE') != 'config.settings.e2e':
    sys.exit('E2E fixture seeding requires config.settings.e2e.')

repository_root = Path(__file__).resolve().parents[2]
if not (
    (repository_root / 'manage.py').is_file()
    and (repository_root / 'config').is_dir()
    and (repository_root / 'frontend').is_dir()
):
    sys.exit('Unable to resolve the EcoTrace repository root for E2E fixture seeding.')

repository_root_string = str(repository_root)
if repository_root_string not in sys.path:
    sys.path.insert(0, repository_root_string)

import django

django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.engagement.models import Collection
from apps.notifications.models import Notification
from apps.observations.models import Category, Observation


expected_root = (settings.BASE_DIR / '.e2e').resolve()
if settings.E2E_ROOT != expected_root or Path(settings.DATABASES['default']['NAME']).resolve().parent != expected_root:
    sys.exit('Refusing to seed outside the validated E2E runtime directory.')

User = get_user_model()
password = 'E2e-observer-password-2026!'
now = timezone.now() - timedelta(days=1)
water = Category.objects.get(slug='water-pollution')
wildlife = Category.objects.get(slug='wildlife-observation')

public_owner = User.objects.create_user(
    username='e2e_public_fixture_owner',
    email='e2e.public.fixture@example.test',
    password=password,
)
analytics_user = User.objects.create_user(
    username='e2e_analytics_observer',
    email='e2e.analytics@example.test',
    password=password,
)
other_user = User.objects.create_user(
    username='e2e_other_analytics_observer',
    email='e2e.other.analytics@example.test',
    password=password,
)

Observation.objects.create(
    owner=public_owner,
    category=water,
    title='E2E mappable verified observation',
    description='Synthetic public map fixture.',
    observed_at=now,
    latitude='42.697700',
    longitude='23.321900',
    region_label='Synthetic map region',
    status=Observation.Status.VERIFIED,
)
Observation.objects.create(
    owner=public_owner,
    category=wildlife,
    title='E2E sensitive verified observation',
    description='Synthetic sensitive public statistics fixture.',
    observed_at=now,
    latitude='42.700000',
    longitude='23.300000',
    region_label='Synthetic protected region',
    status=Observation.Status.VERIFIED,
)
for title, status in (
    ('E2E analytics draft', Observation.Status.DRAFT),
    ('E2E analytics submitted', Observation.Status.SUBMITTED),
):
    Observation.objects.create(
        owner=analytics_user,
        category=water,
        title=title,
        description='Synthetic account-scoped analytics fixture.',
        observed_at=now,
        status=status,
    )
Observation.objects.create(
    owner=other_user,
    category=water,
    title='E2E other user private observation',
    description='Synthetic exclusion fixture.',
    observed_at=now,
    status=Observation.Status.DRAFT,
)
Collection.objects.create(owner=analytics_user, name='E2E analytics collection')
Notification.objects.create(
    recipient=analytics_user,
    kind=Notification.Kind.OBSERVATION_SUBMITTED,
    message='Synthetic unread E2E notification.',
    deduplication_key='e2e-analytics-unread-notification',
)
