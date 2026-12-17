"""Explicitly opt-in, one-analysis OpenRouter smoke command."""
import os

from django.core.management.base import BaseCommand, CommandError

from apps.intelligence.tasks import build_intelligence_service


class Command(BaseCommand):
    help = 'Run one enabled intelligence analysis only with explicit live-smoke consent.'

    def add_arguments(self, parser):
        parser.add_argument('--observation-id', type=int, required=True)

    def handle(self, *args, **options):
        if os.environ.get('INTELLIGENCE_LIVE_SMOKE_ENABLED', '').lower() != 'true':
            raise CommandError('INTELLIGENCE_LIVE_SMOKE_ENABLED=true is required.')
        service = build_intelligence_service()
        if not service.configuration.enabled:
            raise CommandError('INTELLIGENCE_ENABLED=true is required.')
        result = service.start_idempotent(options['observation_id'])
        self.stdout.write(self.style.SUCCESS(
            f'status={result.status} workflow_id={result.workflow_id or "none"} diagnostic_code={result.diagnostic_code or "none"}'
        ))
