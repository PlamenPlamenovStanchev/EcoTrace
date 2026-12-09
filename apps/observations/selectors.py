from django.db.models import Q

from .models import Observation


def public_observations():
    """Return only observations approved for public visibility."""
    return Observation.objects.filter(
        status=Observation.Status.VERIFIED,
        is_hidden=False,
    )


def public_presentation(observation):
    """Allowlist fields safe for a public observation page."""
    sensitive = public_location_is_protected(observation)
    return {
        'title': observation.title,
        'description': observation.description,
        'category_name': observation.category.name,
        'tags': tuple(tag.name for tag in observation.tags.all()),
        'observed_at': observation.observed_at,
        'region_label': None if sensitive else observation.region_label,
        'latitude': None if sensitive else observation.latitude,
        'longitude': None if sensitive else observation.longitude,
        'location_protected': sensitive,
    }


def public_location_is_protected(observation):
    """Whether an observation's public presentation must conceal its location."""
    return (
        observation.category.sensitive_location
        or observation.sensitive_location_override is True
    )


def public_mappable_observations():
    """Return public observations whose coordinates are eligible for map presentation."""
    return public_observations().filter(
        latitude__isnull=False,
        longitude__isnull=False,
        category__sensitive_location=False,
    ).filter(
        Q(sensitive_location_override__isnull=True)
        | Q(sensitive_location_override=False)
    )
