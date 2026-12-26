"""Old backups: "keep only the newest N", a Delete button, and the before-update copies in the list
(owner request 2026-12-26: "delete old backup files … keep last 5-10 … or place there delete button")."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tubeforge import backup
from tubeforge.db.models import Backup
from tubeforge.db.session import get_engine

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)


def _session(env: Env) -> Session:
    return Session(get_engine(env.db_url), expire_on_commit=False)


def _add(db: Session, env: Env, hours_ago: int, *, label: str = "MANUAL", copy: Path | None = None) -> Backup:
    folder = backup.backups_dir(env.app_settings)
    name = f"db-{label.lower()}-{hours_ago:03d}.dump"
    (folder / name).write_bytes(b"x")
    if copy is not None:
        copy.mkdir(exist_ok=True)
        (copy / name).write_bytes(b"x")
    row = Backup(
        id=uuid.uuid4(),
        kind="DB",
        path=str(folder / name),
        copy_path=str(copy / name) if copy else None,
        started_at=NOW - timedelta(hours=hours_ago),
        status="OK",
        label=label,
    )
    db.add(row)
    db.flush()
    return row


def test_keep_newest_removes_older_files_and_copies_but_keeps_the_last_good_test(
    env: Env, tmp_path: Path
) -> None:
    usb = tmp_path / "usb"
    with _session(env) as db:
        rows = [_add(db, env, h, copy=usb) for h in range(8)]  # rows[0] is the newest
        rows[6].restore_test = [{"code": "SECRETS", "ok": True, "detail": "ok"}]
        db.commit()
        assert backup.keep_newest(db, env.app_settings, now=NOW) == 0  # off by default
        backup.save_keep(db, 5)
        db.commit()
        assert backup.keep_newest(db, env.app_settings, now=NOW) == 2
        status = {r.id: r.status for r in db.scalars(select(Backup))}
    kept = [r for r in rows if status[r.id] == "OK"]
    assert kept == [*rows[:5], rows[6]]  # the newest 5, plus the newest one whose restore test passed
    for gone in (rows[5], rows[7]):
        assert status[gone.id] == "DELETED"
        assert not Path(gone.path).exists() and gone.copy_path and not Path(gone.copy_path).exists()
    assert all(Path(r.path).exists() for r in kept)
    with _session(env) as db, pytest.raises(backup.BackupError):
        backup.save_keep(db, 4)


def test_before_update_copies_join_the_list_and_count(env: Env) -> None:
    folder = backup.backups_dir(env.app_settings)
    made = folder / "db-before-update-20261226-085306.dump"
    made.write_bytes(b"x")
    os.utime(made, (NOW.timestamp(), NOW.timestamp()))
    (folder / "db-before-update-garbage.dump").write_bytes(b"x")  # not TubeForge's name: left alone
    with _session(env) as db:
        assert backup.register_own(db, env.app_settings) == 1
        assert backup.register_own(db, env.app_settings) == 0
        db.commit()
        row = db.scalars(select(Backup).where(Backup.label == "BEFORE_UPDATE")).one()
        assert row.status == "OK" and row.started_at == NOW and row.size_bytes == 1
        assert [f.file_name for f in backup.found_dumps(db, env.app_settings)] == [
            "db-before-update-garbage.dump"
        ]


def test_new_backup_applies_the_choice_but_not_before_a_restore(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(backup, "keep_newest", lambda db, settings, now=None: calls.append("keep") or 0)

    def fake_dump(argv: list[str], env_: dict[str, str]) -> object:
        Path(argv[argv.index("-f") + 1]).write_bytes(b"dump")
        return type("Done", (), {"returncode": 0, "stderr": ""})()

    monkeypatch.setattr(backup, "pg_tool", lambda name, major=None: "pg_dump")
    from tubeforge.secrets import EnvStore, SecretBox

    with _session(env) as db:
        assert backup.run_backup(db, SecretBox(EnvStore()), env.app_settings, runner=fake_dump).status == "OK"
        backup.run_backup(
            db, SecretBox(EnvStore()), env.app_settings, label="BEFORE_RESTORE", runner=fake_dump
        )
    assert calls == ["keep"]


def test_keep_and_delete_api(env: Env) -> None:
    with _session(env) as db:
        old, new = _add(db, env, 30), _add(db, env, 1)
        db.commit()
    with env.client() as client:
        h = login(client)
        listed = client.get("/api/v1/system/backups").json()
        assert listed["keep"] is None and listed["keep_choices"] == [5, 7, 10, 15, 20]

        r = client.delete(f"/api/v1/system/backups/{old.id}", headers=h)
        assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
        assert (
            client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code
            == 204
        )
        r = client.delete(f"/api/v1/system/backups/{old.id}", headers=h)
        assert r.status_code == 200 and r.json()["message"] == "db-manual-030.dump deleted."
        assert not Path(old.path).exists()
        ids = [i["id"] for i in client.get("/api/v1/system/backups").json()["items"]]
        assert ids == [str(new.id)]  # deleted ones leave the list
        assert client.delete(f"/api/v1/system/backups/{old.id}", headers=h).status_code == 404
        last = client.delete(f"/api/v1/system/backups/{new.id}", headers=h)
        assert last.status_code == 409 and last.json()["code"] == "LAST_BACKUP"

        bad = client.put("/api/v1/system/backups/keep", json={"keep": 3}, headers=h)
        assert bad.status_code == 422 and bad.json()["code"] == "BACKUP_KEEP"
        ok = client.put("/api/v1/system/backups/keep", json={"keep": 5}, headers=h)
        assert ok.status_code == 200 and "newest 5" in ok.json()["message"]
        assert client.get("/api/v1/system/backups").json()["keep"] == 5
        assert client.put("/api/v1/system/backups/keep", json={"keep": None}, headers=h).status_code == 200
        assert client.get("/api/v1/system/backups").json()["keep"] is None
        actions = env.sql("SELECT action FROM audit_log WHERE action LIKE 'backup.%' ORDER BY id")
        assert [a[0] for a in actions] == ["backup.deleted", "backup.keep_changed", "backup.keep_changed"]
