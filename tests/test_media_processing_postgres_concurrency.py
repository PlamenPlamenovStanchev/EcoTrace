"""Opt-in PostgreSQL locking checks; not collected in ordinary SQLite runs."""

import os


if os.environ.get('ECOTRACE_RUN_POSTGRES_CONCURRENCY') == '1':
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta
    from threading import Barrier

    import pytest
    from django.core.files.base import ContentFile
    from django.db import close_old_connections, connection
    from django.utils import timezone

    from apps.media_assets.claims import (
        claim_image_processing_reservations,
        publish_image_processing_reservations,
    )
    from apps.media_assets.models import ObservationImage, StorageCleanupTask
    from apps.media_assets.services import process_storage_cleanup
    from apps.media_assets.storage import observation_image_keys, private_media_storage


    pytestmark = pytest.mark.django_db(transaction=True)


    @pytest.fixture(autouse=True)
    def require_disposable_postgres_database():
        assert connection.vendor == 'postgresql'
        assert connection.settings_dict['NAME'].startswith('test_')


    def make_image(observation):
        keys = observation_image_keys(observation.pk, 'image/png')
        return ObservationImage.objects.create(
            observation=observation,
            original_key=keys.original,
            content_type='image/png',
            size=1,
        )


    def concurrent_claim(image_id, barrier):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return claim_image_processing_reservations(image_id)
        finally:
            close_old_connections()


    def claim_from_separate_connection(image_id):
        close_old_connections()
        try:
            return claim_image_processing_reservations(image_id)
        finally:
            close_old_connections()


    def publish_from_separate_connection(image_id, claim):
        close_old_connections()
        try:
            return publish_image_processing_reservations(
                image_id,
                token=claim.token,
                optimized_key=claim.optimized_key,
                thumbnail_key=claim.thumbnail_key,
            )
        finally:
            close_old_connections()


    def cleanup_from_separate_connection(barrier):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return process_storage_cleanup(limit=1)
        finally:
            close_old_connections()


    def test_postgres_concurrent_claim_has_one_owner_and_two_reservations(observation):
        image = make_image(observation)
        barrier = Barrier(2, timeout=10)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: concurrent_claim(image.pk, barrier), range(2)))

        claims = [claim for claim in results if claim is not None]
        assert len(claims) == 1
        claim = claims[0]
        image.refresh_from_db()
        reservations = list(
            StorageCleanupTask.objects.filter(reservation_token=claim.token).order_by('storage_key')
        )
        assert image.processing_token == claim.token
        assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
        assert len(reservations) == 2
        assert {task.storage_key for task in reservations} == {
            claim.optimized_key,
            claim.thumbnail_key,
        }


    def test_postgres_stale_token_cannot_publish_after_reclaim(observation):
        image = make_image(observation)
        old_claim = claim_image_processing_reservations(image.pk)
        assert old_claim is not None
        expired = timezone.now() - timedelta(seconds=1)
        ObservationImage.objects.filter(pk=image.pk).update(processing_lease_expires_at=expired)
        StorageCleanupTask.objects.filter(reservation_token=old_claim.token).update(
            reservation_expires_at=expired
        )

        with ThreadPoolExecutor(max_workers=1) as executor:
            new_claim = executor.submit(claim_from_separate_connection, image.pk).result(timeout=10)
        assert new_claim is not None
        assert new_claim.token != old_claim.token

        with ThreadPoolExecutor(max_workers=1) as executor:
            stale_result = executor.submit(
                publish_from_separate_connection, image.pk, old_claim
            ).result(timeout=10)
        assert stale_result is None

        image.refresh_from_db()
        assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
        assert image.processing_token == new_claim.token
        assert StorageCleanupTask.objects.filter(reservation_token=old_claim.token).count() == 2
        assert StorageCleanupTask.objects.filter(reservation_token=new_claim.token).count() == 2


    def test_postgres_concurrent_cleanup_claim_deletes_orphan_once(observation):
        key = observation_image_keys(observation.pk, 'image/png').original
        private_media_storage().save(key, ContentFile(b'orphan'))
        task = StorageCleanupTask.objects.create(storage_key=key)
        barrier = Barrier(2, timeout=10)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: cleanup_from_separate_connection(barrier), range(2)))

        task.refresh_from_db()
        assert sum(result['completed'] for result in results) == 1
        assert task.status == StorageCleanupTask.Status.COMPLETED
        assert not private_media_storage().exists(key)
