"""Backup folders: a chosen main folder, a checked extra copy (e.g. an external drive), dumps found
in those folders, and a restore test from either copy (owner request 2026-12-26, ADR-0054)."""

from __future__ import annotations

import shutil
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tubeforge import backup
from tubeforge.db.models import Backup, Notification
from tubeforge.db.session import get_engine
from tubeforge.secrets import EnvStore, SecretBox

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("pg_dump") is None, reason="needs the PostgreSQL client tools"),
]


def _session(env: Env) -> Session:
    return Session(get_engine(env.db_url), expire_on_commit=False)


def _choose(env: Env, main: Path | None, copy: Path | None) -> None:
    with _session(env) as db:
        backup.save_folders(
            db, main=str(main) if main else None, copy=str(copy) if copy else None, settings=env.app_settings
        )
        db.commit()


def test_backup_goes_to_the_chosen_folder_with_a_checked_copy(env: Env, tmp_path: Path) -> None:
    main, usb = tmp_path / "internal", tmp_path / "usb" / "TubeForge backups"
    _choose(env, main, usb)
    box = SecretBox(EnvStore())
    with _session(env) as db:
        row = backup.run_backup(db, box, env.app_settings, label="MANUAL")
    assert row.status == "OK", row.error
    assert Path(row.path).parent == main and row.copy_error is None
    assert row.copy_path is not None and Path(row.copy_path).parent == usb
    assert backup.sha256_file(Path(row.copy_path)) == row.sha256

    # The extra copy restores just as well (the restore test says which file it used).
    report = backup.restore_test(
        env.app_settings, Path(row.copy_path), box.master_key(), expected_sha256=row.sha256
    )
    assert report.ok, report.checks
    assert str(usb) in report.checks[0].detail


def test_missing_copy_drive_keeps_the_backup_and_says_why(env: Env, tmp_path: Path) -> None:
    usb = tmp_path / "usb"
    _choose(env, None, usb)
    usb.rmdir()
    usb.write_text("not a folder")  # like a drive letter that is now something else
    with _session(env) as db:
        row = backup.run_backup(db, SecretBox(EnvStore()), env.app_settings, label="MANUAL")
    assert row.status == "OK" and row.copy_path is None
    assert row.copy_error and row.copy_error.startswith("Extra copy not made: TubeForge cannot write to")
    assert Path(row.path).parent == backup.default_dir(env.app_settings)


def test_folder_choices_are_checked(env: Env, tmp_path: Path) -> None:
    with _session(env) as db:
        with pytest.raises(backup.BackupError, match="not a full folder path"):
            backup.save_folders(db, main="TubeForge backups", copy=None, settings=env.app_settings)
        with pytest.raises(backup.BackupError, match="different folder"):
            backup.save_folders(
                db, main=str(tmp_path / "a"), copy=str(tmp_path / "a"), settings=env.app_settings
            )
        with pytest.raises(backup.BackupError, match="different folder"):
            backup.save_folders(
                db, main=None, copy=str(backup.default_dir(env.app_settings)), settings=env.app_settings
            )
        where = backup.save_folders(db, main=" ", copy="", settings=env.app_settings)
    assert where.main_is_default and where.copy is None


def test_pruning_also_removes_the_extra_copy(env: Env, tmp_path: Path) -> None:
    usb = tmp_path / "usb"
    usb.mkdir()
    now = datetime(2026, 12, 26, 22, tzinfo=UTC)
    with _session(env) as db:
        for day in [*range(14), 30, 30]:
            name = f"db-daily-{day}-{uuid.uuid4().hex[:6]}.dump"
            (backup.backups_dir(env.app_settings) / name).write_bytes(b"x")
            (usb / name).write_bytes(b"x")
            db.add(
                Backup(
                    id=uuid.uuid4(),
                    kind="DB",
                    path=str(backup.backups_dir(env.app_settings) / name),
                    copy_path=str(usb / name),
                    started_at=now - timedelta(days=day, minutes=len(name)),
                    status="OK",
                    label="DAILY",
                )
            )
        db.commit()
        assert backup.prune(db, now=now) == 1
        gone = db.scalars(select(Backup).where(Backup.status == "PRUNED")).one()
    assert gone.copy_path and not Path(gone.path).exists() and not Path(gone.copy_path).exists()
    assert len(list(usb.glob("*.dump"))) == 15


def test_found_dumps_can_be_added_and_tested(env: Env, tmp_path: Path) -> None:
    usb = tmp_path / "usb"
    _choose(env, None, usb)
    with _session(env) as db:
        row = backup.run_backup(db, SecretBox(EnvStore()), env.app_settings, label="MANUAL")
        assert row.copy_path
        shutil.copyfile(row.copy_path, usb / "db-manual-from-old-pc.dump")
        (usb / "notes.txt").write_text("not a backup")
        found = backup.found_dumps(db, env.app_settings)
        assert [(f.source, f.file_name) for f in found] == [("copy", "db-manual-from-old-pc.dump")]
        added = backup.add_found(db, env.app_settings, source="copy", file_name="db-manual-from-old-pc.dump")
        db.commit()
        assert added.label == "IMPORTED" and added.status == "OK" and added.sha256 is None
        assert backup.found_dumps(db, env.app_settings) == []
        with pytest.raises(backup.BackupError):
            backup.add_found(db, env.app_settings, source="copy", file_name="../db-manual-from-old-pc.dump")


def test_restore_test_says_exactly_how_to_allow_it(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    assert backup.may_create_databases(env.app_settings) is True  # the test login may
    with _session(env) as db:
        row = backup.run_backup(db, SecretBox(EnvStore()), env.app_settings, label="MANUAL")
    monkeypatch.setattr(backup, "may_create_databases", lambda settings: False)
    report = backup.restore_test(env.app_settings, Path(row.path), SecretBox(EnvStore()).master_key())
    failed = next(c for c in report.checks if not c.ok)
    assert failed.code == "SCRATCH_DB" and "tubeforge.ps1 allow-restore-test" in failed.detail
    assert "postgres" in failed.detail and "Your backups are fine" in failed.detail


def test_folders_api_and_restore_from_the_copy(env: Env, tmp_path: Path) -> None:
    usb = tmp_path / "usb"
    with env.client() as client:
        h = login(client)
        body = {"folder": None, "copy_folder": str(usb)}
        r = client.put("/api/v1/system/backups/folders", json=body, headers=h)
        assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
        assert (
            client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code
            == 204
        )
        bad = client.put("/api/v1/system/backups/folders", json={"copy_folder": "usb"}, headers=h)
        assert bad.status_code == 422 and bad.json()["code"] == "BACKUP_FOLDER"
        ok = client.put("/api/v1/system/backups/folders", json=body, headers=h)
        assert ok.status_code == 200 and str(usb) in ok.json()["message"]

        with _session(env) as db:
            row = backup.run_backup(db, SecretBox(EnvStore()), env.app_settings, label="MANUAL")
        listed = client.get("/api/v1/system/backups").json()
        assert listed["copy_folder"] == str(usb) and listed["copy_folder_connected"] is True
        assert listed["folder_is_default"] is True and listed["found"] == []
        item = listed["items"][0]
        assert item["copy_path"] == row.copy_path and item["copy_error"] is None
        assert item["restore_command"].endswith(f'restore -File "{row.path}"')
        assert item["copy_restore_command"].endswith(f'restore -File "{row.copy_path}"')

        r = client.post(f"/api/v1/system/backups/{row.id}/restore-test?source=copy", headers=h)
        assert r.status_code == 202
        args = env.sql("SELECT args FROM procrastinate_jobs WHERE task_name = 'tf:mnt.backup_restore_test'")
        assert args == [({"backup_id": str(row.id), "source": "copy"},)]

        shutil.copyfile(row.path, usb / "db-manual-old.dump")
        assert [f["file_name"] for f in client.get("/api/v1/system/backups").json()["found"]] == [
            "db-manual-old.dump"
        ]
        missing = client.post(
            "/api/v1/system/backups/found",
            json={"source": "main", "file_name": "db-manual-old.dump"},
            headers=h,
        )
        assert missing.status_code == 404
        added = client.post(
            "/api/v1/system/backups/found",
            json={"source": "copy", "file_name": "db-manual-old.dump"},
            headers=h,
        )
        assert added.status_code == 202
        assert env.sql("SELECT label FROM backups WHERE path = :p", p=str(usb / "db-manual-old.dump")) == [
            ("IMPORTED",)
        ]
        assert env.sql("SELECT count(*) FROM audit_log WHERE action = 'backup.folders_changed'") == [(1,)]


def test_worker_tests_the_copy_and_alerts_when_it_is_missing(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tubeforge.config import get_settings
    from tubeforge_workers import maintenance

    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", env.db_url)
    monkeypatch.setenv("TUBEFORGE_HOME", str(env.app_settings.home_dir))
    monkeypatch.setenv("TUBEFORGE_ENV", "test")
    get_settings.cache_clear()
    usb = tmp_path / "usb"
    _choose(env, None, usb)
    try:
        done = maintenance.backup_db("MANUAL")
        assert maintenance.backup_restore_test(done["id"], "copy") == {"ok": True}
        with _session(env) as db:
            row = db.get_one(Backup, uuid.UUID(done["id"]))
            assert row.restore_test and str(usb) in row.restore_test[0]["detail"]

        shutil.rmtree(usb)
        usb.write_text("not a folder")
        assert maintenance.backup_db("MANUAL")["status"] == "OK"
        with _session(env) as db:
            note = db.scalars(select(Notification).where(Notification.event_type == "backup.failed")).one()
            assert note.title == "Backup made, extra copy missing"
    finally:
        get_settings.cache_clear()
