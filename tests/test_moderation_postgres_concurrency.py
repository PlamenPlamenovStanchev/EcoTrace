"""Opt-in PostgreSQL checks for Day 09 report locks."""
import os

if os.environ.get('ECOTRACE_RUN_POSTGRES_CONCURRENCY') == '1':
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    import pytest
    from django.contrib.auth.models import Permission
    from django.db import close_old_connections, connection
    from django.utils import timezone
    from apps.engagement.models import ContentReport
    from apps.engagement.services import create_content_report, decide_content_report
    from apps.observations.models import Observation

    pytestmark = pytest.mark.django_db(transaction=True)

    @pytest.fixture(autouse=True)
    def disposable(): assert connection.vendor == 'postgresql' and connection.settings_dict['NAME'].startswith('test_')

    def worker(fn, barrier):
        close_old_connections()
        try: barrier.wait(timeout=10); return fn()
        except Exception: return None
        finally: close_old_connections()

    def test_competing_reports_create_one_open(owner, expert, category):
        observation = Observation.objects.create(owner=expert, category=category, title='Race', description='x', observed_at=timezone.now(), status='verified')
        barrier = Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: worker(lambda: create_content_report(observation_id=observation.pk, reporter=type(owner).objects.get(pk=owner.pk), reason='spam', details='x'), barrier), range(2)))
        assert sum(result is not None for result in results) == 1
        assert ContentReport.objects.filter(reporter=owner, observation=observation, status='open').count() == 1

    def test_competing_decisions_have_one_winner(owner, expert, category):
        observation = Observation.objects.create(owner=expert, category=category, title='Race', description='x', observed_at=timezone.now(), status='verified')
        report = ContentReport.objects.create(reporter=expert, observation=observation, reason='spam')
        owner.user_permissions.add(*Permission.objects.filter(codename__in=['manage_content_reports', 'moderate_observation_visibility']))
        barrier = Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda decision: worker(lambda: decide_content_report(report_id=report.pk, actor=type(owner).objects.get(pk=owner.pk), decision=decision, hide_observation=True), barrier), ['resolved', 'dismissed']))
        assert sum(result is not None for result in results) == 1
        report.refresh_from_db(); observation.refresh_from_db()
        assert report.status in {'resolved', 'dismissed'} and report.resolver_id == owner.pk and observation.is_hidden
