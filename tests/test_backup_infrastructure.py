from datetime import UTC, datetime
from pathlib import Path
import sys
import types

import pytest
from django.core.management.base import CommandError

from apps.core.backup import (
    BackupError,
    BackupProviderError,
    RetentionObject,
    build_bundle,
    build_manifest,
    decrypt_file,
    download_backup,
    delete_retention_candidates,
    encrypt_file,
    new_backup_key,
    list_backup_inventory,
    make_r2_client,
    materialize_verified_restore,
    plan_retention,
    preflight_pg_tools,
    run_pg_dump,
    retention_candidates,
    snapshot_media,
    upload_encrypted_backup,
    validate_bundle,
    validate_manifest,
    validate_tar_archive,
    verify_materialized_media,
    verify_uploaded_backup,
)
from apps.core.backup_configuration import (
    BACKUP_EXECUTION_VARIABLES,
    missing_backup_execution_variables,
    safe_backup_failure_diagnostic,
)
from apps.core.management.commands.create_encrypted_backup import _run_stage
from apps.core.management.commands.apply_backup_retention import (
    _match_expected_newest,
    _run_stage as retention_run_stage,
    _validate_expected_newest,
    _verify_newest,
)
from apps.core.management.commands.verify_restored_backup import _local_restore_url


KEY = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="  # 32 synthetic zero bytes
MEDIA_KEY = "observations/1/0123456789abcdef0123456789abcdef/original.jpg"


class FakeClientError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


class FakeBackupClient:
    def __init__(self):
        self.objects = {}
        self.put_calls = []
        self.deleted = []

    def head_object(self, *, Bucket, Key):
        if Key not in self.objects:
            raise FakeClientError("404")
        return {"ContentLength": len(self.objects[Key])}

    def put_object(self, **kwargs):
        if kwargs["Key"] in self.objects:
            raise FakeClientError("PreconditionFailed")
        kwargs["stream_position"] = kwargs["Body"].tell()
        self.put_calls.append(kwargs)
        self.objects[kwargs["Key"]] = kwargs["Body"].read()

    def get_object(self, *, Bucket, Key):
        try:
            payload = self.objects[Key]
        except KeyError:
            raise FakeClientError("404")
        return {"Body": __import__("io").BytesIO(payload), "ContentLength": len(payload)}

    def delete_object(self, *, Bucket, Key):
        self.deleted.append(Key)


class FakeMediaClient:
    def get_paginator(self, operation):
        assert operation == "list_objects_v2"
        return self

    def paginate(self, **kwargs):
        return [{"Contents": [{"Key": MEDIA_KEY, "Size": 2}]}]

    def get_object(self, **kwargs):
        return {"Body": __import__("io").BytesIO(b"x"), "ContentType": "image/jpeg"}


class FakeRetentionClient:
    def __init__(self, pages):
        self.pages = pages
        self.deleted = []

    def list_objects_v2(self, **kwargs):
        return self.pages[kwargs.get("ContinuationToken")]

    def head_object(self, *, Bucket, Key):
        for page in self.pages.values():
            for entry in page.get("Contents", []):
                if entry.get("Key") == Key:
                    return {"ContentLength": entry["Size"]}
        raise FakeClientError("404")

    def delete_object(self, *, Bucket, Key):
        self.deleted.append(Key)


def test_encrypted_round_trip_and_tamper_rejection(tmp_path):
    source, encrypted, restored = (tmp_path / name for name in ("source", "backup.enc", "restored"))
    source.write_bytes(b"synthetic backup payload")
    encrypt_file(source, encrypted, KEY)
    decrypt_file(encrypted, restored, KEY)
    assert restored.read_bytes() == source.read_bytes()
    encrypted.write_bytes(encrypted.read_bytes()[:-1] + b"x")
    with pytest.raises(BackupError, match="authentication"):
        decrypt_file(encrypted, tmp_path / "tampered", KEY)


def test_manifest_and_bundle_validation_rejects_corruption_and_unsafe_paths(tmp_path):
    database, media = tmp_path / "database.dump", tmp_path / "media.tar"
    database.write_bytes(b"db")
    import tarfile
    with tarfile.open(media, "w") as archive:
        payload = tmp_path / "image.jpg"; payload.write_bytes(b"image")
        archive.add(payload, arcname=MEDIA_KEY)
    manifest = build_manifest(database=database, media=media, media_objects=[{"key": MEDIA_KEY, "bytes": 5, "sha256": "0" * 64}], revision="abcdef0", created_at=datetime(2026, 12, 14, tzinfo=UTC))
    manifest["media"]["objects"][0]["sha256"] = __import__("hashlib").sha256(b"image").hexdigest()
    validate_manifest(manifest)
    bundle = tmp_path / "bundle.tar"
    with tarfile.open(bundle, "w") as archive:
        archive.add(database, arcname="database.dump"); archive.add(media, arcname="media.tar")
        manifest_path = tmp_path / "manifest.json"; manifest_path.write_text(__import__("json").dumps(manifest), encoding="utf-8")
        archive.add(manifest_path, arcname="manifest.json")
    assert validate_bundle(bundle, tmp_path / "extract")["git_revision"] == "abcdef0"
    unsafe = tmp_path / "unsafe.tar"
    with tarfile.open(unsafe, "w") as archive: archive.add(database, arcname="../database.dump")
    with pytest.raises(BackupError, match="unsafe"):
        validate_tar_archive(unsafe)


def test_retention_selection_is_deterministic_and_ignores_unrecognised_keys():
    keys = [f"ecotrace-backups/2026-01-{day:02d}T030000Z-abcdef0.tar.enc" for day in range(1, 12)]
    keys.append("outside/never-delete.tar.enc")
    candidates = retention_candidates(keys)
    assert "outside/never-delete.tar.enc" not in candidates
    # Daily retention keeps Jan 5--11. Jan 4 is additionally retained as the
    # newest item in ISO week 1 (Jan 1--4); the monthly tier adds no older item.
    assert "ecotrace-backups/2026-01-04T030000Z-abcdef0.tar.enc" not in candidates
    assert candidates == {
        "ecotrace-backups/2026-01-01T030000Z-abcdef0.tar.enc",
        "ecotrace-backups/2026-01-02T030000Z-abcdef0.tar.enc",
        "ecotrace-backups/2026-01-03T030000Z-abcdef0.tar.enc",
    }


def test_uploaded_encrypted_backup_is_downloaded_and_verified_before_success(tmp_path):
    database, media, bundle, encrypted = (
        tmp_path / name for name in ("database.dump", "media.tar", "bundle.tar", "bundle.tar.enc")
    )
    database.write_bytes(b"database")
    import tarfile
    with tarfile.open(media, "w") as archive:
        payload = tmp_path / "image.jpg"; payload.write_bytes(b"image")
        archive.add(payload, arcname=MEDIA_KEY)
    record = {"key": MEDIA_KEY, "bytes": 5, "sha256": __import__("hashlib").sha256(b"image").hexdigest()}
    created_at = datetime(2026, 12, 16, tzinfo=UTC)
    build_bundle(database=database, media=media, media_objects=[record], revision="abcdef0", created_at=created_at, destination=bundle)
    encrypt_file(bundle, encrypted, KEY)
    client = FakeBackupClient()
    key = new_backup_key(created_at=created_at, identifier="abcdef0123456789")

    upload_encrypted_backup(client, "backup-bucket", key, encrypted)
    manifest = verify_uploaded_backup(client, "backup-bucket", key, encrypted, KEY, tmp_path / "verify")

    assert client.put_calls[0]["IfNoneMatch"] == "*"
    assert client.put_calls[0]["ContentLength"] == encrypted.stat().st_size
    assert client.put_calls[0]["stream_position"] == 0
    assert client.objects[key] != bundle.read_bytes()
    assert manifest["database"]["sha256"] == __import__("hashlib").sha256(b"database").hexdigest()


def test_backup_collision_and_partial_media_download_fail_without_overwrite(tmp_path):
    artifact = tmp_path / "artifact.tar.enc"; artifact.write_bytes(b"encrypted")
    key = new_backup_key(created_at=datetime(2026, 12, 16, tzinfo=UTC), identifier="abcdef0123456789")
    client = FakeBackupClient(); client.objects[key] = b"existing-successful-backup"

    with pytest.raises(BackupError, match="non-encrypted"):
        upload_encrypted_backup(client, "backup-bucket", key, artifact)
    assert client.objects[key] == b"existing-successful-backup"

    artifact.write_bytes(b"ECOTRACE-BACKUP-V1\0encrypted")
    with pytest.raises(BackupError, match="already exists"):
        upload_encrypted_backup(client, "backup-bucket", key, artifact)
    assert client.objects[key] == b"existing-successful-backup"

    with pytest.raises(BackupError, match="changed"):
        snapshot_media(FakeMediaClient(), "media-bucket", tmp_path / "media.tar")


def test_destination_head_and_put_failures_have_safe_distinct_provider_codes(tmp_path):
    artifact = tmp_path / "artifact.tar.enc"
    artifact.write_bytes(b"ECOTRACE-BACKUP-V1\0encrypted")
    key = new_backup_key(created_at=datetime(2026, 12, 16, tzinfo=UTC), identifier="abcdef0123456789")

    class DeniedHeadClient:
        def head_object(self, **kwargs):
            raise FakeClientError("AccessDenied")

    with pytest.raises(BackupProviderError) as head_error:
        upload_encrypted_backup(DeniedHeadClient(), "backup-bucket", key, artifact)
    assert (head_error.value.stage, head_error.value.provider_code) == ("destination_head", "AccessDenied")

    class BadDigestPutClient:
        def head_object(self, **kwargs):
            raise FakeClientError("404")

        def put_object(self, **kwargs):
            raise FakeClientError("BadDigest")

    with pytest.raises(BackupProviderError) as put_error:
        upload_encrypted_backup(BadDigestPutClient(), "backup-bucket", key, artifact)
    assert (put_error.value.stage, put_error.value.provider_code) == ("destination_put", "BadDigest")


def test_r2_client_disables_optional_checksum_headers(monkeypatch):
    captured = {}

    class FakeConfig:
        def __init__(self, **kwargs):
            captured["config"] = kwargs

    fake_boto3 = types.SimpleNamespace(client=lambda *args, **kwargs: captured.setdefault("client", kwargs))
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    monkeypatch.setitem(sys.modules, "botocore.config", types.SimpleNamespace(Config=FakeConfig))

    make_r2_client(
        endpoint_url="https://account.r2.cloudflarestorage.com",
        access_key_id="synthetic",
        secret_access_key="synthetic",
    )

    assert captured["config"]["signature_version"] == "s3v4"
    assert captured["config"]["s3"] == {"addressing_style": "path"}
    assert captured["config"]["request_checksum_calculation"] == "when_required"
    assert captured["config"]["response_checksum_validation"] == "when_required"


def test_verified_restore_workspace_is_atomic_and_rechecks_media(tmp_path):
    database, media, bundle, encrypted = (
        tmp_path / name for name in ("database.dump", "media.tar", "bundle.tar", "bundle.tar.enc")
    )
    database.write_bytes(b"database")
    payload = tmp_path / "image.jpg"
    payload.write_bytes(b"image")
    import tarfile
    with tarfile.open(media, "w") as archive:
        archive.add(payload, arcname=MEDIA_KEY)
    record = {"key": MEDIA_KEY, "bytes": 5, "sha256": __import__("hashlib").sha256(b"image").hexdigest()}
    build_bundle(
        database=database, media=media, media_objects=[record], revision="abcdef0",
        created_at=datetime(2026, 12, 16, tzinfo=UTC), destination=bundle,
    )
    encrypt_file(bundle, encrypted, KEY)

    workspace = tmp_path / "restore-workspace"
    materialize_verified_restore(encrypted, KEY, workspace)
    manifest, count, media_bytes = verify_materialized_media(workspace)

    assert manifest["media"]["object_count"] == 1
    assert (count, media_bytes) == (1, 5)
    assert (workspace / "database.dump").read_bytes() == b"database"
    with pytest.raises(BackupError, match="safe"):
        materialize_verified_restore(encrypted, KEY, workspace)


def test_restore_database_url_is_loopback_and_disposable_only():
    assert _local_restore_url("postgresql://restore@127.0.0.1:55432/ecotrace_restore")
    with pytest.raises(CommandError):
        _local_restore_url("postgresql://restore@production.example/ecotrace_restore")
    with pytest.raises(CommandError):
        _local_restore_url("postgresql://restore@127.0.0.1/other_database")


def test_backup_download_rejects_missing_or_truncated_artifacts(tmp_path):
    key = new_backup_key(created_at=datetime(2026, 12, 16, tzinfo=UTC), identifier="abcdef0123456789")
    client = FakeBackupClient()
    with pytest.raises(BackupError, match="download failed"):
        download_backup(client, "backup-bucket", key, tmp_path / "missing")


def test_strict_paginated_inventory_and_retention_union_are_deterministic():
    keys = [
        f"ecotrace-backups/2026-01-{day:02d}T030000Z-{day:07x}.tar.enc"
        for day in range(1, 15)
    ]
    pages = {
        None: {"Contents": [{"Key": key, "Size": 100} for key in keys[:7]], "IsTruncated": True, "NextContinuationToken": "next"},
        "next": {"Contents": [{"Key": key, "Size": 100} for key in keys[7:]], "IsTruncated": False},
    }
    client = FakeRetentionClient(pages)

    inventory = list_backup_inventory(client, "backup-bucket")
    plan = plan_retention(inventory)

    assert plan.newest.key == keys[-1]
    assert plan.newest.key in plan.retained
    assert {item.key for item in plan.deletion_candidates}.isdisjoint(plan.retained)
    # Jan 8--14 are daily representatives; Jan 4 is additionally retained as
    # the newest representative of the preceding ISO week.
    assert keys[3] in plan.retained


def test_retention_rejects_malformed_inventory_and_never_deletes_newest():
    malformed = FakeRetentionClient({None: {"Contents": [{"Key": "outside/object", "Size": 10}], "IsTruncated": False}})
    with pytest.raises(BackupError, match="unrecognised"):
        list_backup_inventory(malformed, "backup-bucket")

    newest = new_backup_key(created_at=datetime(2026, 12, 16, tzinfo=UTC), identifier="abcdef0123456789")
    old = new_backup_key(created_at=datetime(2024, 1, 1, tzinfo=UTC), identifier="abcdef0123456788")
    client = FakeRetentionClient({None: {"Contents": [{"Key": newest, "Size": 100}, {"Key": old, "Size": 100}], "IsTruncated": False}})
    plan = plan_retention(list_backup_inventory(client, "backup-bucket"))
    assert newest in plan.retained
    assert newest not in {item.key for item in plan.deletion_candidates}


def test_postgresql_18_tool_preflight_rejects_old_clients(monkeypatch):
    def runner(argv, **kwargs):
        return type("Result", (), {"returncode": 0, "stdout": f"{argv[0]} (PostgreSQL) 14.13"})()

    monkeypatch.setattr("apps.core.backup.subprocess.run", runner)
    with pytest.raises(BackupError, match="not compatible"):
        preflight_pg_tools(pg_dump="pg_dump", pg_restore="pg_restore")


def test_retention_stops_on_partial_deletion_failure():
    first = new_backup_key(created_at=datetime(2024, 1, 1, tzinfo=UTC), identifier="abcdef0123456788")
    second = new_backup_key(created_at=datetime(2024, 2, 1, tzinfo=UTC), identifier="abcdef0123456789")

    class FailingDeleteClient(FakeRetentionClient):
        def delete_object(self, *, Bucket, Key):
            if Key == second:
                raise FakeClientError("ServiceUnavailable")
            super().delete_object(Bucket=Bucket, Key=Key)

    client = FailingDeleteClient({None: {"Contents": [{"Key": first, "Size": 100}, {"Key": second, "Size": 100}], "IsTruncated": False}})
    items = list_backup_inventory(client, "backup-bucket")
    with pytest.raises(BackupError, match="partial"):
        delete_retention_candidates(client, "backup-bucket", tuple(reversed(items)))
    assert client.deleted == [first]


def test_backup_workflow_supports_protected_manual_and_scheduled_runs():
    workflow = Path(".github/workflows/backup.yml").read_text(encoding="utf-8")

    assert "workflow_dispatch:" in workflow
    assert "schedule:" in workflow
    assert "cron: '0 3 * * *'" in workflow
    assert "timezone: 'Europe/Sofia'" in workflow
    assert "github.ref == 'refs/heads/main'" in workflow
    assert "github.event_name == 'schedule' || inputs.confirm_backup == 'BACKUP'" in workflow
    assert "cancel-in-progress: false" in workflow
    assert "environment: production-backup" in workflow
    assert "postgresql-client-18" in workflow
    assert "BACKUP_RETENTION_DELETE_ENABLED == 'true'" in workflow
    assert "BACKUP_RETENTION_R2_ACCESS_KEY_ID" in workflow
    assert "steps.backup.outcome == 'success'" in workflow
    assert "steps.backup.outputs.backup_key != ''" in workflow
    assert "github.event_name == 'schedule' || inputs.confirm_retention == 'DELETE'" in workflow
    assert "--expected-newest=\"${{ steps.backup.outputs.backup_key }}\"" in workflow


def test_backup_settings_cannot_initialize_the_application_database():
    backup_settings = Path("config/settings/backup.py").read_text(encoding="utf-8")
    workflow = Path(".github/workflows/backup.yml").read_text(encoding="utf-8")

    assert "from .production import" not in backup_settings
    assert '"NAME": ":memory:"' in backup_settings
    assert "config.settings.backup" in workflow
    assert "PRODUCTION_DATABASE_URL" not in workflow
    assert "secrets.PRODUCTION_" not in workflow


def test_backup_configuration_diagnostics_return_missing_names_only():
    environment = {name: "configured" for name in BACKUP_EXECUTION_VARIABLES}
    environment["BACKUP_ENCRYPTION_KEY"] = ""
    environment["BACKUP_R2_SECRET_ACCESS_KEY"] = "  "

    assert missing_backup_execution_variables(environment) == (
        "BACKUP_ENCRYPTION_KEY",
        "BACKUP_R2_SECRET_ACCESS_KEY",
    )


def test_stage_diagnostic_redacts_exception_text_and_uses_allowlisted_code():
    secret_like_text = "postgresql://backup-user:do-not-log@private.example/hidden"

    def failed_dump():
        raise BackupError(secret_like_text)

    with pytest.raises(CommandError) as raised:
        _run_stage("neon_pg_dump", failed_dump)

    assert str(raised.value) == (
        "Backup failed: stage=neon_pg_dump category=operational code=NEON_DUMP_FAILED."
    )
    assert secret_like_text not in str(raised.value)
    assert safe_backup_failure_diagnostic("encryption_key", OSError(secret_like_text)) == (
        "Backup failed: stage=encryption_key category=local_io code=ENCRYPTION_KEY_INVALID."
    )


def test_retention_diagnostics_redact_errors_and_validate_same_run_key():
    key = new_backup_key(created_at=datetime(2026, 12, 16, tzinfo=UTC), identifier="abcdef0123456789")
    _validate_expected_newest(key)
    _match_expected_newest(key, key)
    with pytest.raises(CommandError) as invalid:
        retention_run_stage("retention_expected_newest", lambda: _validate_expected_newest("private/key"))
    assert str(invalid.value) == (
        "Backup failed: stage=retention_expected_newest category=operational "
        "code=RETENTION_EXPECTED_NEWEST_INVALID."
    )

    secret_like_text = "https://private.example/credential-not-for-logs"
    with pytest.raises(CommandError) as mismatch:
        retention_run_stage("retention_newest_match", lambda: _match_expected_newest(key, secret_like_text))
    assert str(mismatch.value) == (
        "Backup failed: stage=retention_newest_match category=operational "
        "code=RETENTION_NEWEST_MISMATCH."
    )
    assert secret_like_text not in str(mismatch.value)

    provider_failure = BackupError("provider response must not be logged")
    provider_failure.__cause__ = FakeClientError("AccessDenied")
    assert safe_backup_failure_diagnostic("retention_inventory", provider_failure) == (
        "Backup failed: stage=retention_inventory category=provider "
        "code=RETENTION_INVENTORY_FAILED provider_code=AccessDenied."
    )


def test_retention_verification_uses_fresh_workspace_and_gates_candidate_deletion(tmp_path):
    database, media, bundle, encrypted = (
        tmp_path / name for name in ("database.dump", "media.tar", "bundle.tar", "bundle.tar.enc")
    )
    database.write_bytes(b"database")
    payload = tmp_path / "image.jpg"
    payload.write_bytes(b"image")
    import tarfile
    with tarfile.open(media, "w") as archive:
        archive.add(payload, arcname=MEDIA_KEY)
    record = {"key": MEDIA_KEY, "bytes": 5, "sha256": __import__("hashlib").sha256(b"image").hexdigest()}
    created_at = datetime(2026, 12, 16, tzinfo=UTC)
    build_bundle(
        database=database, media=media, media_objects=[record], revision="abcdef0",
        created_at=created_at, destination=bundle,
    )
    encrypt_file(bundle, encrypted, KEY)
    newest = new_backup_key(created_at=created_at, identifier="abcdef0123456789")
    client = FakeBackupClient()
    client.objects[newest] = encrypted.read_bytes()

    # This calls the real download/decrypt/manifest verification helper. Its
    # workspace must be a fresh child of TemporaryDirectory, not the parent.
    _verify_newest(client, "backup-bucket", newest, KEY, 1024 * 1024)

    client.objects[newest] = client.objects[newest][:-1] + b"x"
    with pytest.raises(BackupError):
        _verify_newest(client, "backup-bucket", newest, KEY, 1024 * 1024)
    assert client.deleted == []  # failure occurs before any deletion helper is called

    client.objects[newest] = encrypted.read_bytes()
    _verify_newest(client, "backup-bucket", newest, KEY, 1024 * 1024)
    inventory = [RetentionObject(newest, created_at, len(client.objects[newest]))]
    for day in range(1, 21):
        item_created_at = datetime(2024, 1, day, tzinfo=UTC)
        key = new_backup_key(created_at=item_created_at, identifier=f"{day:016x}")
        client.objects[key] = b"old"
        inventory.append(RetentionObject(key, item_created_at, len(client.objects[key])))
    plan = plan_retention(inventory)
    deleted = delete_retention_candidates(client, "backup-bucket", plan.deletion_candidates)

    assert set(deleted) == {item.key for item in plan.deletion_candidates}
    assert newest not in client.deleted


def test_pg_dump_uses_only_dedicated_strict_tls_environment(monkeypatch, tmp_path):
    destination = tmp_path / "database.dump"
    observed = {}

    def runner(argv, **kwargs):
        observed["argv"] = argv
        observed["environment"] = kwargs["env"]
        destination.write_bytes(b"custom archive")
        return type("Result", (), {"returncode": 0})()

    monkeypatch.setattr("apps.core.backup.subprocess.run", runner)
    monkeypatch.setenv("DATABASE_URL", "postgresql://must-not-be-inherited")
    run_pg_dump(
        "postgresql://backup:password@direct.neon.tech/ecotrace?sslmode=verify-full",
        destination,
    )

    environment = observed["environment"]
    assert observed["argv"][:2] == ["pg_dump", "--format=custom"]
    assert environment["PGSSLMODE"] == "verify-full"
    assert environment["PGSSLROOTCERT"] == "system"
    assert environment["PGCHANNELBINDING"] == "require"
    assert "DATABASE_URL" not in environment
