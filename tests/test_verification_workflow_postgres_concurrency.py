"""Opt-in PostgreSQL workflow locking checks."""
import os

if os.environ.get('ECOTRACE_RUN_POSTGRES_CONCURRENCY') == '1':
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    import pytest
    from django.contrib.auth.models import Permission
    from django.db import close_old_connections, connection
    from django.utils import timezone
    from apps.observations.models import Observation
    from apps.observations.services import claim_observation_review, decide_observation_review
    from apps.verification.models import ObservationStatusHistory, VerificationReview

    pytestmark = pytest.mark.django_db(transaction=True)

    @pytest.fixture(autouse=True)
    def disposable():
        assert connection.vendor == 'postgresql' and connection.settings_dict['NAME'].startswith('test_')

    def grant(user): user.user_permissions.add(*Permission.objects.filter(codename__in=['access_review_queue', 'claim_observation_review', 'decide_observation_verification']))
    def worker(fn, barrier):
        close_old_connections()
        try: barrier.wait(timeout=10); return fn()
        except Exception: return None
        finally: close_old_connections()

    def test_competing_claims_one_wins(owner, expert, category):
        other = type(expert).objects.create_user('other', 'other@example.com', 'password'); grant(expert); grant(other)
        observation = Observation.objects.create(owner=owner, category=category, title='Race', description='x', observed_at=timezone.now(), status='submitted')
        barrier = Barrier(2)
        with ThreadPoolExecutor(2) as pool: results = list(pool.map(lambda user: worker(lambda: claim_observation_review(observation_id=observation.pk, actor=user), barrier), [expert, other]))
        assert sum(result is not None for result in results) == 1

    def test_competing_decisions_one_wins(owner, expert, category):
        grant(expert); observation = Observation.objects.create(owner=owner, category=category, title='Race', description='x', observed_at=timezone.now(), status='under_review', assigned_expert=expert)
        barrier = Barrier(2)
        with ThreadPoolExecutor(2) as pool: results = list(pool.map(lambda decision: worker(lambda: decide_observation_review(observation_id=observation.pk, actor=expert, decision=decision, rationale='x'), barrier), ['verified', 'rejected']))
        assert sum(result is not None for result in results) == 1
        assert VerificationReview.objects.filter(observation=observation).count() == 1
        assert ObservationStatusHistory.objects.filter(observation=observation, from_status='under_review').count() == 1
