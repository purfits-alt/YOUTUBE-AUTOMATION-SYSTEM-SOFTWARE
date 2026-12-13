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


def test_backups_info_until_phase_15(tmp_path: Path) -> None:
    [only] = a30.check_backups(tmp_path, NOW)
    assert (only.code, only.status) == ("BACKUPS", "INFO")


def test_backups_age_and_restore_test(tmp_path: Path) -> None:
    _touch(tmp_path / "backups" / "tf-1.zip", NOW - timedelta(hours=12))
    backup, restore = a30.check_backups(tmp_path, NOW)
    assert backup.status == "OK" and restore.status == "WARN"

    _touch(tmp_path / "backups" / "restore-test-1.txt", NOW - timedelta(days=3))
    _touch(tmp_path / "backups" / "tf-1.zip", NOW - timedelta(hours=72))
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
