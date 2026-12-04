from django.core.management.base import BaseCommand, CommandError

from apps.media_assets.services import process_storage_cleanup


class Command(BaseCommand):
    help = 'Process a bounded batch of durable private-media cleanup tasks.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=20)
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--execute', action='store_true')

    def handle(self, *args, **options):
        if options['limit'] < 1:
            raise CommandError('--limit must be positive.')
        if options['dry_run'] and options['execute']:
            raise CommandError('Choose either --dry-run or --execute.')
        if not options['dry_run'] and not options['execute']:
            raise CommandError('Pass --dry-run or --execute explicitly.')

        summary = process_storage_cleanup(
            limit=options['limit'],
            dry_run=options['dry_run'],
        )
        mode = 'dry run' if options['dry_run'] else 'execution'
        self.stdout.write(
            f'{mode}: completed={summary["completed"]} deferred={summary["deferred"]} '
            f'failed={summary["failed"]} blocked={summary["blocked"]}'
        )
