"""Key file, retention and helpers for backups (Phase 15 step A, ADR-0054)."""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from tubeforge import backup
from tubeforge.api.v1.backups import next_daily
from tubeforge.db.models import Backup

FAST = 2**14  # quick scrypt for tests; real key files use 2**17
PASS = "blue river 2026 lantern"


def test_key_file_round_trip_and_no_plain_key_inside() -> None:
    master = os.urandom(32)
    blob = backup.export_key(master, PASS, n=FAST)
    assert master.hex() not in blob.decode() and PASS not in blob.decode()
    assert backup.key_file_fingerprint(blob) == backup.fingerprint(master)
    assert backup.read_key_file(blob, PASS) == ("master-key-v1", master)


def test_wrong_passphrase_and_changed_file_are_refused() -> None:
    blob = backup.export_key(os.urandom(32), PASS, n=FAST)
    with pytest.raises(backup.BackupError, match="passphrase is wrong"):
        backup.read_key_file(blob, PASS + "x")
    doc = json.loads(blob)
    doc["key_id"] = "master-key-v2"  # the header is authenticated too
    with pytest.raises(backup.BackupError, match="passphrase is wrong"):
        backup.read_key_file(json.dumps(doc).encode(), PASS)
    with pytest.raises(backup.BackupError, match="not a TubeForge key file"):
        backup.read_key_file(b'{"format": "something-else"}', PASS)
    with pytest.raises(backup.BackupError, match="not a TubeForge key file"):
        backup.read_key_file(b"\x00\x01 not json", PASS)


def test_weak_passphrases_are_refused() -> None:
    for weak in ("short", "aaaaaaaaaaaaaaaa"):
        assert backup.passphrase_problem(weak)
        with pytest.raises(backup.BackupError):
            backup.export_key(os.urandom(32), weak, n=FAST)
    assert backup.passphrase_problem(PASS) is None


def test_fingerprint_is_short_and_stable() -> None:
    key = bytes(range(32))
    assert backup.fingerprint(key) == backup.fingerprint(key) and len(backup.fingerprint(key)) == 16
    assert backup.fingerprint(key) != backup.fingerprint(bytes(32))


def _daily(day: datetime) -> Backup:
    return Backup(id=uuid.uuid4(), kind="DB", label="DAILY", status="OK", path="x", started_at=day)


def test_keeps_14_daily_and_8_weekly() -> None:
    start = datetime(2026, 12, 25, 22, 0, tzinfo=UTC)
    rows = [_daily(start - timedelta(days=i)) for i in range(120)]
    keep = backup.to_keep(rows)
    kept = sorted((r.started_at for r in rows if r.id in keep), reverse=True)
    assert len(kept) == 14 + 8
    assert kept[:14] == [start - timedelta(days=i) for i in range(14)]
    weeks = {d.isocalendar()[:2] for d in kept[14:]}  # type: ignore[union-attr]
    assert len(weeks) == 8
    # Manual, failed and safety copies are never candidates.
    other = Backup(id=uuid.uuid4(), kind="DB", label="MANUAL", status="OK", path="m", started_at=start)
    assert other.id not in backup.to_keep([*rows, other])


def test_pgpass_lookup(tmp_path: Path) -> None:
    pgpass = tmp_path / "pgpass.conf"
    pgpass.write_text(
        "# comment\n127.0.0.1:5432:other:tubeforge:nope\n127.0.0.1:5432:tubeforge:tubeforge:p\\:ss\n",
        encoding="utf-8",
    )
    url = make_url("postgresql+psycopg://tubeforge@127.0.0.1:5432/tubeforge")
    assert backup.pgpass_password(url, pgpass) == "p:ss"
    assert backup.pgpass_password(url.set(database="nothere"), pgpass) is None
    assert backup.pgpass_password(url, tmp_path / "missing.conf") is None


def test_password_goes_in_the_environment_not_the_command_line() -> None:
    target = backup.PgTarget(url=make_url("postgresql+psycopg://tf@db:5433/x"), password="hidden-pw")
    assert "hidden-pw" not in " ".join(target.args()) and target.env()["PGPASSWORD"] == "hidden-pw"
    assert target.args() == ["-w", "-h", "db", "-p", "5433", "-U", "tf"]


def test_next_daily_backup_is_03_00_pkt() -> None:
    # 21:59 UTC = 02:59 PKT → today 03:00 PKT (22:00 UTC); 22:00 UTC → tomorrow.
    assert next_daily(datetime(2026, 12, 25, 21, 59, tzinfo=UTC)) == datetime(2026, 12, 25, 22, 0, tzinfo=UTC)
    assert next_daily(datetime(2026, 12, 25, 22, 0, tzinfo=UTC)) == datetime(2026, 12, 26, 22, 0, tzinfo=UTC)


def test_tools_newer_than_the_server_are_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # CI 2026-12-25: pg_dump 17+ against a PostgreSQL 16 server wrote "SET transaction_timeout",
    # which the 16 server refused during the restore. The server's own version is chosen instead.
    exe = "pg_restore.exe" if sys.platform == "win32" else "pg_restore"
    versions: dict[str, int] = {}

    def fake(folder: Path, major: int) -> Path:
        folder.mkdir(parents=True)
        tool = folder / exe
        tool.write_bytes(b"")
        versions[str(tool)] = major
        return tool

    monkeypatch.setattr(backup, "_tool_major", lambda path: versions.get(path))
    monkeypatch.setattr(backup, "LINUX_PG_ROOT", tmp_path / "none-linux")
    monkeypatch.setattr(backup, "WINDOWS_PG_ROOT", tmp_path / "none-windows")
    monkeypatch.setattr(backup.shutil, "which", lambda name: None)
    new = fake(tmp_path / "17", 17)
    monkeypatch.setenv("TUBEFORGE_PG_BIN", str(new.parent))
    with pytest.raises(backup.BackupError, match="newer than the database \\(PostgreSQL 16\\)"):
        backup.pg_tool("pg_restore", 16)
    assert backup.pg_tool("pg_restore", 17) == str(new)
    assert backup.pg_tool("pg_restore") == str(new)  # server unknown: no check
    old = fake(tmp_path / "16", 16)
    monkeypatch.setattr(backup.shutil, "which", lambda name: str(old))
    assert backup.pg_tool("pg_restore", 16) == str(old)
    root = tmp_path / "versions"
    monkeypatch.setattr(backup, "LINUX_PG_ROOT", root)
    monkeypatch.setattr(backup, "WINDOWS_PG_ROOT", root)
    matching = fake(root / "15" / "bin", 15)
    assert backup.pg_tool("pg_restore", 15) == str(matching)  # the server's own version folder
