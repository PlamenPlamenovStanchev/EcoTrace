from datetime import UTC, datetime
from pathlib import Path

import pytest

from apps.core.backup import (
    BackupError,
    build_manifest,
    decrypt_file,
    encrypt_file,
    retention_candidates,
    validate_bundle,
    validate_manifest,
    validate_tar_archive,
)


KEY = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="  # 32 synthetic zero bytes
MEDIA_KEY = "observations/1/0123456789abcdef0123456789abcdef/original.jpg"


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
