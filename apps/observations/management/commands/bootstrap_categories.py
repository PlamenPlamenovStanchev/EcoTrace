from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.observations.models import Category


CATEGORY_INVENTORY = (
    {
        'name': 'Water Pollution',
        'slug': 'water-pollution',
        'description': 'Reports of pollution affecting rivers, lakes, wetlands, and other water bodies.',
        'sensitive_location': False,
    },
    {
        'name': 'Illegal Dumping',
        'slug': 'illegal-dumping',
        'description': 'Reports of waste disposed of outside authorised collection or treatment sites.',
        'sensitive_location': False,
    },
    {
        'name': 'Air Pollution',
        'slug': 'air-pollution',
        'description': 'Reports of visible, odorous, or otherwise observable air pollution.',
        'sensitive_location': False,
    },
    {
        'name': 'Deforestation',
        'slug': 'deforestation',
        'description': 'Reports of suspected forest loss, clearing, or damage to tree cover.',
        'sensitive_location': False,
    },
    {
        'name': 'Wildlife Observation',
        'slug': 'wildlife-observation',
        'description': 'Observations of wild animals and evidence relevant to their protection.',
        'sensitive_location': True,
    },
    {
        'name': 'Biodiversity',
        'slug': 'biodiversity',
        'description': 'Observations of species, ecosystems, and biodiversity conditions.',
        'sensitive_location': True,
    },
    {
        'name': 'Habitat Damage',
        'slug': 'habitat-damage',
        'description': 'Reports of damage or disturbance to habitats and ecological corridors.',
        'sensitive_location': True,
    },
    {
        'name': 'Environmental Recovery',
        'slug': 'environmental-recovery',
        'description': 'Observations of restoration, cleanup, and environmental recovery work.',
        'sensitive_location': False,
    },
)


class Command(BaseCommand):
    help = 'Create the approved EcoTrace category inventory without overwriting administrator decisions.'

    @transaction.atomic
    def handle(self, *args, **options):
        existing = list(Category.objects.select_for_update().all())
        by_slug = {category.slug: category for category in existing}
        by_name = {category.name: category for category in existing}
        conflicts = []

        for item in CATEGORY_INVENTORY:
            slug_match = by_slug.get(item['slug'])
            name_match = by_name.get(item['name'])
            if slug_match and slug_match.name != item['name']:
                conflicts.append(
                    f"slug '{item['slug']}' belongs to category '{slug_match.name}', not '{item['name']}'"
                )
            if name_match and name_match.slug != item['slug']:
                conflicts.append(
                    f"category '{item['name']}' uses slug '{name_match.slug}', not '{item['slug']}'"
                )

        if conflicts:
            raise CommandError('Incompatible existing category data: ' + '; '.join(conflicts))

        for item in CATEGORY_INVENTORY:
            category = by_slug.get(item['slug'])
            if category:
                self.stdout.write(
                    f"Existing: {category.name} ({category.slug}); administrator settings preserved."
                )
                continue

            Category.objects.create(**item)
            self.stdout.write(self.style.SUCCESS(f"Created: {item['name']} ({item['slug']})."))
