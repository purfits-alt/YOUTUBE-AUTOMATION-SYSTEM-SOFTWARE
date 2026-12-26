"""Backups, key file and restore against a real PostgreSQL (Phase 15 step A, ADR-0054).

Uses the test database's own pg_dump / pg_restore. The restore test makes and drops
``tubeforge_restore_test``; the full restore replaces the (throwaway) test database.
"""

from __future__ import annotations

import base64
import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tubeforge import backup
from tubeforge.db.models import Backup, NotificationTarget
from tubeforge.db.session import get_engine
from tubeforge.notify import targets
from tubeforge.secrets import EnvStore, SecretBox

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("pg_dump") is None, reason="needs the PostgreSQL client tools"),
]
PASS = "blue river 2026 lantern"


def _session(env: Env) -> Session:
    return Session(get_engine(env.db_url), expire_on_commit=False)


def _seal_target(env: Env, box: SecretBox) -> None:
    with _session(env) as db:
        targets.save(db, box, env.owner.id, "TELEGRAM", {"chat_id": "42"}, verified_at=None)
        db.commit()


def test_backup_then_restore_test_opens_the_secrets(env: Env) -> None:
    box = SecretBox(EnvStore())
    _seal_target(env, box)
    with _session(env) as db:
        row = backup.run_backup(db, box, env.app_settings, label="MANUAL")
    assert row.status == "OK", row.error
    dump = Path(row.path)
    assert dump.is_file() and dump.name.startswith("db-manual-") and row.size_bytes == dump.stat().st_size
    assert row.sha256 == backup.sha256_file(dump) and row.key_fingerprint == backup.fingerprint(
        box.master_key()
    )

    report = backup.restore_test(env.app_settings, dump, box.master_key(), expected_sha256=row.sha256)
    by = {c.code: c for c in report.checks}
    assert report.ok, report.checks
    assert by["SECRETS"].detail.startswith("1 secret") and by["OWNER"].ok and by["SCHEMA"].ok
    assert env.sql("SELECT 1 FROM pg_database WHERE datname = :n", n=backup.SCRATCH_DB) == []  # dropped

    wrong = backup.restore_test(env.app_settings, dump, os.urandom(32))
    assert not wrong.ok and {c.code for c in wrong.checks if not c.ok} == {"SECRETS"}

    dump.write_bytes(dump.read_bytes() + b"x")  # changed after the backup
    changed = backup.restore_test(env.app_settings, dump, box.master_key(), expected_sha256=row.sha256)
    assert not changed.ok and changed.checks[-1].code == "CHECKSUM"


def test_failed_pg_dump_is_recorded_not_raised(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUBEFORGE_PG_BIN", "/nonexistent")
    broken = env.app_settings.model_copy(
        update={"database_url": env.db_url.rsplit("/", 1)[0] + "/no_such_database"}
    )
    box = SecretBox(EnvStore())
    with _session(env) as db:
        row = backup.run_backup(db, box, broken)
    assert row.status == "FAILED" and row.error and row.error.startswith("pg_dump failed")
    assert "PGPASSWORD" not in row.error


def test_daily_pruning_removes_only_old_daily_files(env: Env) -> None:
    box = SecretBox(EnvStore())
    folder = backup.backups_dir(env.app_settings)
    now = datetime(2026, 12, 25, 22, 0, tzinfo=UTC)
    with _session(env) as db:
        for i in range(30):
            path = folder / f"db-daily-{i:02}.dump"
            path.write_bytes(b"x")
            db.add(
                Backup(
                    kind="DB",
                    label="DAILY",
                    status="OK",
                    path=str(path),
                    started_at=now - timedelta(days=i),
                    id=__import__("uuid").uuid4(),
                )
            )
        safety = folder / "db-before-update-1.dump"
        safety.write_bytes(b"x")
        db.add(
            Backup(
                kind="DB",
                label="BEFORE_RESTORE",
                status="OK",
                path=str(safety),
                started_at=now - timedelta(days=400),
                id=__import__("uuid").uuid4(),
            )
        )
        db.commit()
        removed = backup.prune(db, now=now)
        kept = db.scalar(select(func.count()).where(Backup.label == "DAILY", Backup.status == "OK"))
    assert removed == 30 - kept and kept is not None and 14 <= kept <= 22
    assert safety.is_file() and len(list(folder.glob("db-daily-*.dump"))) == kept
    assert box.master_key()  # nothing about the key changed


def test_full_restore_brings_back_data_and_keeps_a_safety_copy(
    env: Env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tubeforge import backup_cli

    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", env.db_url)
    monkeypatch.setenv("TUBEFORGE_HOME", str(env.app_settings.home_dir))
    monkeypatch.setenv("TUBEFORGE_ENV", "test")
    from tubeforge.config import get_settings

    get_settings.cache_clear()
    box = SecretBox(EnvStore())
    _seal_target(env, box)
    with _session(env) as db:
        row = backup.run_backup(db, box, get_settings(), label="MANUAL")
    assert row.status == "OK", row.error
    env.sql("DELETE FROM notification_targets")
    assert env.sql("SELECT count(*) FROM notification_targets") == [(0,)]

    key_file = env.app_settings.home_dir / "usb" / "tubeforge.tfkey"
    key_file.parent.mkdir()
    key_file.write_bytes(backup.export_key(box.master_key(), PASS, n=2**14))
    monkeypatch.setenv(backup_cli.ENV_PASSPHRASE, PASS)
    get_engine.cache_clear()
    assert backup_cli.restore(row.path, str(key_file), yes=True) == 0
    assert "[OK  ] UPGRADE" in capsys.readouterr().out  # an older backup is brought up to date first
    get_engine.cache_clear()
    assert env.sql("SELECT count(*) FROM notification_targets") == [(1,)]
    with _session(env) as db:
        target = db.scalars(select(NotificationTarget)).one()
        assert targets.load(box, target) == {"chat_id": "42"}
        labels = set(db.scalars(select(Backup.label)))
        assert {"MANUAL", "BEFORE_RESTORE"} <= labels  # the safety copy is listed after the restore
        assert (
            db.execute(text("SELECT count(*) FROM audit_log WHERE action = 'backup.restored'")).scalar() == 1
        )
    get_settings.cache_clear()


def test_backups_api(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    box = SecretBox(EnvStore())
    with _session(env) as db:
        row = backup.run_backup(db, box, env.app_settings, label="MANUAL")
    with env.client() as client:
        h = login(client)
        listed = client.get("/api/v1/system/backups").json()
        assert (
            listed["items"][0]["file_name"] == Path(row.path).name
            and listed["items"][0]["restore_ok"] is None
        )
        assert (
            listed["key_fingerprint"] == backup.fingerprint(box.master_key())
            and listed["key_exported_at"] is None
        )
        assert "14 daily" in listed["keeps"]

        assert client.post("/api/v1/system/backups", headers=h).json()["queued"] is True
        assert client.post("/api/v1/system/backups", headers=h).json()["queued"] is False  # one at a time
        r = client.post(f"/api/v1/system/backups/{row.id}/restore-test", headers=h)
        assert r.status_code == 202 and r.json()["queued"] is True
        jobs = env.sql("SELECT task_name FROM procrastinate_jobs ORDER BY id")
        assert [j[0] for j in jobs] == ["tf:mnt.backup_now", "tf:mnt.backup_restore_test"]

        weak = client.post("/api/v1/system/backups/key-export", json={"passphrase": "short"}, headers=h)
        assert weak.status_code == 403 and weak.json()["code"] == "REAUTH_REQUIRED"
        assert (
            client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code
            == 204
        )
        weak = client.post("/api/v1/system/backups/key-export", json={"passphrase": "short"}, headers=h)
        assert weak.status_code == 422 and weak.json()["code"] == "WEAK_PASSPHRASE"
        got = client.post("/api/v1/system/backups/key-export", json={"passphrase": PASS}, headers=h)
        assert got.status_code == 200 and "attachment" in got.headers["content-disposition"]
        assert got.headers["cache-control"] == "no-store"
        assert backup.read_key_file(got.content, PASS)[1] == box.master_key()
        assert base64.b64encode(box.master_key()).decode() not in got.text
        listed = client.get("/api/v1/system/backups").json()
        assert listed["key_exported_at"] is not None
        assert env.sql("SELECT count(*) FROM audit_log WHERE action = 'backup.key_exported'") == [(1,)]


def test_worker_jobs_back_up_test_and_alert_on_failure(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from tubeforge.config import get_settings
    from tubeforge.db.models import Notification
    from tubeforge_workers import maintenance

    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", env.db_url)
    monkeypatch.setenv("TUBEFORGE_HOME", str(env.app_settings.home_dir))
    monkeypatch.setenv("TUBEFORGE_ENV", "test")
    get_settings.cache_clear()
    try:
        done = maintenance.daily_backup(0)
        assert done["status"] == "OK"
        assert maintenance.backup_restore_test(done["id"]) == {"ok": True}
        with _session(env) as db:
            row = db.get(Backup, __import__("uuid").UUID(done["id"]))
            assert row is not None and row.label == "DAILY" and row.restore_tested_at is not None
            assert row.restore_test and all(c["ok"] for c in row.restore_test)
        folder = backup.backups_dir(get_settings())
        assert len(list(folder.glob("restore-test-*.json"))) == 1  # A30 reads its date

        monkeypatch.setattr(backup, "pg_tool", lambda name, major=None: "/bin/false")
        assert maintenance.backup_db("MANUAL")["status"] == "FAILED"
        with _session(env) as db:
            note = db.scalars(select(Notification).where(Notification.event_type == "backup.failed")).one()
            assert note.title == "Backup failed" and note.link == "/settings#backups"
    finally:
        get_settings.cache_clear()


def test_move_out_puts_a_tested_backup_key_file_and_media_in_one_folder(
    env: Env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Owner request 2026-12-26: moving to a new PC in one step on the old PC.
    from tubeforge import backup_cli
    from tubeforge.config import get_settings

    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", env.db_url)
    monkeypatch.setenv("TUBEFORGE_HOME", str(env.app_settings.home_dir))
    monkeypatch.setenv("TUBEFORGE_ENV", "test")
    monkeypatch.setenv(backup_cli.ENV_PASSPHRASE, PASS)
    get_settings.cache_clear()
    media = get_settings().resolved_data_dir / "media" / "blobs" / "sha256" / "ab"
    media.mkdir(parents=True, exist_ok=True)
    (media / "abc123").write_bytes(b"a picture")
    usb = env.app_settings.home_dir / "usb-stick" / "TubeForge move"

    assert backup_cli.move_out(str(usb)) == 0
    out = capsys.readouterr().out
    assert "Restore test PASSED" in out and "4/4 Media copied: 1 files" in out
    assert len(list(usb.glob("db-manual-*.dump"))) == 1
    keys = list(usb.glob(f"tubeforge-key-*{backup.KEY_FILE_SUFFIX}"))
    assert len(keys) == 1 and backup.read_key_file(keys[0].read_bytes(), PASS)  # opens with the passphrase
    assert (usb / "media" / "blobs" / "sha256" / "ab" / "abc123").read_bytes() == b"a picture"
    readme = (usb / "README - how to restore.txt").read_text(encoding="utf-8")
    assert "Move from my old PC" in readme and "PASSPHRASE" in readme
    get_settings.cache_clear()
