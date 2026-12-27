"""``tubeforge-admin backup | export-key | restore-test | restore`` (Phase 15 step A, ADR-0054).

tubeforge.ps1 runs these as ``backup``, ``export-key``, ``restore-test`` and ``restore``. The passphrase
is typed twice, hidden (CI: ``TUBEFORGE_KEY_PASSPHRASE``); it is never printed or saved.
"""

from __future__ import annotations

import getpass
import os
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge import backup
from tubeforge.audit import SYSTEM, record
from tubeforge.config import get_settings
from tubeforge.db.models import Backup, TeamAdminKey
from tubeforge.db.session import get_engine
from tubeforge.secrets import SecretBox, default_store

ENV_PASSPHRASE = "TUBEFORGE_KEY_PASSPHRASE"  # noqa: S105 - a variable name


def _passphrase(*, confirm: bool) -> str:
    env = os.environ.get(ENV_PASSPHRASE)
    if env:
        return env
    first = getpass.getpass("Key file passphrase: ")
    if confirm:
        problem = backup.passphrase_problem(first)
        if problem:
            raise SystemExit(problem)
        if getpass.getpass("Type it again: ") != first:
            raise SystemExit("The two passphrases are different. Nothing was saved.")
    return first


def _print_report(report: backup.Report) -> None:
    for c in report.checks:
        print(f"  [{'OK' if c.ok else 'FAIL':4}] {c.code:<10} {c.detail}")


def run_backup(label: str) -> int:
    settings = get_settings()
    box = SecretBox(default_store(settings.env))
    with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
        row = backup.run_backup(db, box, settings, label=label)
    if row.status != "OK":
        print(f"Backup FAILED: {row.error}")
        return 1
    print(f"Backup OK: {row.path} ({(row.size_bytes or 0) / 1_048_576:.1f} MB)")
    return 0


def export_key(out: str) -> int:
    settings = get_settings()
    box = SecretBox(default_store(settings.env))
    now = datetime.now(UTC)
    path = (
        Path(out)
        if out
        else backup.backups_dir(settings) / f"tubeforge-key-{now:%Y%m%d}{backup.KEY_FILE_SUFFIX}"
    )
    if path.exists():
        raise SystemExit(f"{path} already exists. Choose another --out file; nothing was overwritten.")
    blob = backup.export_key(box.master_key(), _passphrase(confirm=True), key_id=box.key_id, now=now)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
        row = backup.record_key_export(db, box, str(path), now=now)
        record(db, actor=SYSTEM, action="backup.key_exported", entity_type="backup", entity_id=str(row.id))
        db.commit()
    print(f"Key file saved: {path}")
    print("Copy it to a USB stick and keep the passphrase somewhere safe (not on this PC).")
    print("Without both, no backup can be opened on another PC.")
    return 0


def _key(key_file: str, box: SecretBox) -> tuple[str, bytes, str]:
    """(key_id, master key, passphrase) from a key file, or this PC's key with an empty passphrase."""
    if key_file:
        passphrase = _passphrase(confirm=False)
        key_id, master = backup.read_key_file(Path(key_file).read_bytes(), passphrase)
        return key_id, master, passphrase
    return box.key_id, box.master_key(), ""


def _pick(db: Session, file: str) -> tuple[Path, Backup | None]:
    if file:
        path = Path(file)
        row = db.scalars(select(Backup).where(Backup.path == str(path))).first()
        return path, row
    row = backup.newest_ok(db)
    if row is None:
        raise SystemExit("No backup yet. Run tubeforge.ps1 backup first.")
    return Path(row.path), row


def restore_test(file: str, key_file: str) -> int:
    settings = get_settings()
    box = SecretBox(default_store(settings.env))
    try:
        key_id, master, _ = _key(key_file, box)
    except backup.BackupError as exc:
        raise SystemExit(str(exc)) from exc
    with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
        dump, row = _pick(db, file)
        print(f"Testing {dump.name} with {'the key file' if key_file else "this PC's key"} …")
        report = backup.restore_test(
            settings, dump, master, key_id=key_id, expected_sha256=row.sha256 if row else None
        )
        if row is not None:
            backup.remember_test(db, row, report)
        record(
            db,
            actor=SYSTEM,
            action="backup.restore_tested",
            entity_type="backup",
            entity_id=str(row.id) if row else dump.name,
            details={"ok": report.ok},
        )
        db.commit()
    _print_report(report)
    saved = backup.write_report(settings, dump, report)
    print(("Restore test PASSED." if report.ok else "Restore test FAILED.") + f" Report: {saved}")
    return 0 if report.ok else 1


def restore(file: str, key_file: str, yes: bool) -> int:
    """Stop TubeForge first (tubeforge.ps1 restore does). The current database is backed up first."""
    settings = get_settings()
    if settings.edition == "team":  # owner, 2026-12-27: an Admin backup never goes on a team member PC
        raise SystemExit(
            "This is a team member PC: it is set up fresh and opens with its licence. Backups are "
            "restored only on the owner's Admin PC."
        )
    box = SecretBox(default_store(settings.env))
    dump = Path(file)
    if not dump.is_file():
        raise SystemExit(f"{dump} not found.")
    try:
        key_id, master, passphrase = _key(key_file, box) if key_file else (box.key_id, box.master_key(), "")
    except backup.BackupError as exc:
        raise SystemExit(str(exc)) from exc
    if not yes:
        # The question ends with a new line: tubeforge.ps1 shows output line by line.
        print(f"Replace the TubeForge database with {dump.name}? Type YES and press Enter:")
    if not yes and input().strip() != "YES":
        print("Nothing was changed.")
        return 1
    engine = get_engine(settings.database_url)
    with Session(engine, expire_on_commit=False) as db:
        admin_key = db.get(TeamAdminKey, 1)  # kept if the backup is older than the Admin key (T2)
        if admin_key is not None:
            db.expunge(admin_key)
            old_master = box.master_key()
        before = backup.run_backup(db, box, settings, label="BEFORE_RESTORE")
    if before.status != "OK":
        print(f"The current database could not be backed up, so nothing was changed: {before.error}")
        return 1
    print(f"Current database saved first: {before.path}")
    report = backup.restore(settings, dump)
    if report.ok:
        # An older backup has an older table layout: bring it up to date before writing to it.
        from alembic import command

        from tubeforge.cli import alembic_config

        engine.dispose()
        try:
            command.upgrade(alembic_config(), "head")
            report.add("UPGRADE", True, "The restored database was brought up to this version.")
        except Exception as exc:
            report.add("UPGRADE", False, f"Upgrading the restored database failed: {type(exc).__name__}")
    if report.ok and key_file:
        print(backup.install_key(box, key_id, master, passphrase or "", settings))
    with Session(engine, expire_on_commit=False) as db:
        if report.ok:
            db.merge(before)  # the restored database did not know about the safety copy
            if admin_key is not None and master == old_master and db.get(TeamAdminKey, 1) is None:
                db.merge(admin_key)  # an older backup: this PC's own Admin key stays
                db.flush()
            backup.check_database(db, report)
            backup.check_secrets(db, box, report)
            record(
                db,
                actor=SYSTEM,
                action="backup.restored",
                entity_type="backup",
                entity_id=dump.name,
                details={"ok": report.ok, "safety_copy": Path(before.path).name},
            )
            db.commit()
    _print_report(report)
    if not report.ok:
        print(f"Restore FAILED. Your previous database is in {before.path}.")
        return 1
    from tubeforge.team import pc

    with Session(engine) as db:
        found = pc.state(db, get_settings())
    if not found.licensed:  # e.g. a new Admin PC (C3) moved here: it needs an Admin licence for this PC
        print(f"Restore OK, but this PC stays locked: {found.message}")
        return 0
    print("Restore OK. Run tubeforge.ps1 start (restore runs the database upgrade for you).")
    return 0


MOVE_README = """TubeForge - everything needed to move to another PC
=====================================================

Made on {made} by "tubeforge.ps1 move-out".

  {dump}   the database backup (tested: restore test passed)
  {key}   your key file (locked with the passphrase you typed; it is NOT in this folder)
  media\\   your videos, pictures and sounds ({files} files)

On the new PC, run the TubeForge installer and choose "Move from my old PC".
When it asks for the folder, give this folder:

  {folder}

You need the key file's PASSPHRASE too. Keep this folder (a USB stick or external drive) safe:
the backup holds your channel names, scripts and settings in readable form; passwords and
sign-ins in it stay encrypted and only the key file plus its passphrase opens them.
"""


def move_out(out: str) -> int:
    """Owner request 2026-12-26 ("easy shifting to another PC"): one step on the old PC puts a fresh,
    tested backup, the key file and the media folder into one folder (a USB stick), with a note."""
    import shutil

    settings = get_settings()
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    box = SecretBox(default_store(settings.env))
    with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
        row = backup.run_backup(db, box, settings, label="MANUAL")
    if row.status != "OK" or not row.path:
        print(f"Backup FAILED: {row.error}. Nothing was copied.")
        return 1
    source = Path(row.path)
    print(f"1/4 Backup made: {source.name}")
    if restore_test(str(source), "") != 0:
        print("The restore test of the new backup failed, so nothing was copied. Send the lines above.")
        return 1
    print("2/4 Restore test passed.")
    dump = folder / source.name
    shutil.copy2(source, dump)
    now = datetime.now(UTC)
    key = folder / f"tubeforge-key-{now:%Y%m%d-%H%M%S}{backup.KEY_FILE_SUFFIX}"
    if export_key(str(key)) != 0:
        return 1
    print(f"3/4 Backup and key file copied to {folder}")
    media = settings.resolved_data_dir / "media"
    files = 0
    if media.is_dir():
        shutil.copytree(media, folder / "media", dirs_exist_ok=True)
        files = sum(1 for p in (folder / "media").rglob("*") if p.is_file())
    print(f"4/4 Media copied: {files} files")
    (folder / "README - how to restore.txt").write_text(
        MOVE_README.format(
            made=f"{now:%Y-%m-%d %H:%M} UTC", dump=dump.name, key=key.name, files=files, folder=folder
        ),
        encoding="utf-8",
    )
    print(f"Done. Take {folder} to the new PC (and the passphrase, written on paper).")
    return 0
