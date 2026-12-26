"""A30 checks that need no database: keyring, backups, Windows (Phase 11 step E)."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tubeforge_auditors import a30_security as a30

NOW = datetime(2026, 12, 13, 2, 10, tzinfo=UTC)


def _touch(path: Path, at: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    os.utime(path, (at.timestamp(), at.timestamp()))


def test_keyring_ok_fail_and_error() -> None:
    assert a30.check_keyring(lambda: True).status == "OK"
    assert a30.check_keyring(lambda: False).status == "FAIL"

    def broken() -> bool:
        raise RuntimeError("no keyring backend")

    failed = a30.check_keyring(broken)
    assert failed.status == "FAIL" and failed.fix


def test_no_backup_is_a_warning(tmp_path: Path) -> None:
    # Phase 15 step A: the backup exists now, so having none is a warning with a fix.
    [only] = a30.check_backups(tmp_path, NOW)
    assert (only.code, only.status) == ("BACKUPS", "WARN") and "Back up now" in only.fix


def test_backups_age_and_restore_test(tmp_path: Path) -> None:
    _touch(tmp_path / "backups" / "db-daily-1.dump", NOW - timedelta(hours=12))
    _touch(tmp_path / "backups" / "tubeforge-key-1.tfkey", NOW)  # a key file is not a backup
    backup, restore = a30.check_backups(tmp_path, NOW)
    assert backup.status == "OK" and restore.status == "WARN"

    _touch(tmp_path / "backups" / "restore-test-1.txt", NOW - timedelta(days=3))
    _touch(tmp_path / "backups" / "db-daily-1.dump", NOW - timedelta(hours=72))
    backup, restore = a30.check_backups(tmp_path, NOW)
    assert backup.status == "WARN" and "3 day" in backup.detail
    assert restore.status == "OK"


def test_windows_10_needs_esu() -> None:
    assert a30.check_windows("Windows", "10").status == "WARN"
    assert a30.check_windows("Windows", "11").status == "OK"
    assert a30.check_windows("Linux", "6.1").status == "INFO"


def test_worst_status() -> None:
    report = a30.PostureReport("t", [a30.Check("A", "OK", "", ""), a30.Check("B", "INFO", "", "")])
    assert report.worst == "OK"
    report.checks.append(a30.Check("C", "WARN", "", ""))
    assert report.worst == "WARN"
    report.checks.append(a30.Check("D", "FAIL", "", ""))
    assert report.worst == "FAIL"


def test_backups_in_the_chosen_folder_count(tmp_path: Path) -> None:
    chosen = tmp_path / "elsewhere"
    chosen.mkdir()
    (chosen / "db-manual-1.dump").write_bytes(b"x")
    backup, _ = a30.check_backups(tmp_path, datetime.now(UTC), chosen)
    assert backup.status == "OK"
    assert a30.check_backups(tmp_path, NOW, tmp_path / "unplugged")[0].status == "WARN"


class _Db:
    """A stand-in session answering only ``SHOW listen_addresses``."""

    def __init__(self, value: str | Exception) -> None:
        self.value = value

    def execute(self, _stmt: object) -> _Db:
        if isinstance(self.value, Exception):
            raise self.value
        return self

    def scalar_one(self) -> str:
        assert isinstance(self.value, str)
        return self.value

    def rollback(self) -> None:
        pass


def test_database_reach_wants_this_pc_only() -> None:
    # Phase 15 step B (OAUTH_SECURITY §6): the EDB installer's default '*' is reported with the fix.
    for local in ("localhost", "127.0.0.1", "localhost, ::1"):
        assert a30.check_database_reach(_Db(local)).status == "OK"  # type: ignore[arg-type]
    wide = a30.check_database_reach(_Db("*"))  # type: ignore[arg-type]
    assert wide.status == "WARN" and "tubeforge.ps1 db-local-only" in wide.fix
    assert a30.check_database_reach(_Db("localhost,192.168.1.5")).status == "WARN"  # type: ignore[arg-type]
    assert a30.check_database_reach(_Db(RuntimeError("no"))).status == "INFO"  # type: ignore[arg-type]
