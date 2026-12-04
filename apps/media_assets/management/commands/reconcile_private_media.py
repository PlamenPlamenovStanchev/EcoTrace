from django.core.management.base import BaseCommand, CommandError

from apps.media_assets.services import reconcile_private_media


class Command(BaseCommand):
    help = 'Read-only bounded reconciliation of private storage and image metadata.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, *args, **options):
        if options['limit'] < 1:
            raise CommandError('--limit must be positive.')
        summary = reconcile_private_media(limit=options['limit'])
        self.stdout.write(
            'read-only reconciliation: '
            f'stored={summary["stored"]} referenced={summary["referenced"]} '
            f'unreferenced={summary["unreferenced"]} scheduled={summary["scheduled"]} '
            f'malformed={summary["malformed"]} '
            f'missing_references={summary["missing_references"]} '
            f'unavailable={summary["unavailable"]}'
        )
