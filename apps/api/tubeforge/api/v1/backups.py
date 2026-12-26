"""Settings › Backups (BACKEND_SPECIFICATION §2 system, Phase 15 step A, ADR-0054).

The dump and the restore test run in the maintenance worker (heavy work stays out of the API).
The key file is made here, in memory, after the password was re-entered, and sent as a download;
TubeForge keeps no copy of it, only a row saying when it was made and which key it holds.

Where backups go is the owner's choice: a main folder (TubeForge's own ``<data>/backups`` unless
another is picked) and an optional extra-copy folder, for example on an external drive. A restore
test can use either copy; dumps found in those folders that the list does not know can be added.
A full restore stops TubeForge, so it runs in PowerShell; each backup shows the exact command.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from tubeforge import backup
from tubeforge.api.deps import Db, Principal, client_ip, request_id, require, require_recent_reauth
from tubeforge.api.errors import ProblemError
from tubeforge.audit import record
from tubeforge.config import Settings
from tubeforge.db.models import Backup
from tubeforge.queue import QUEUE_MAINTENANCE, defer_in_transaction
from tubeforge.secrets import SecretBox

router = APIRouter(tags=["system"])
Manage = Annotated[Principal, Depends(require("settings.manage"))]
PKT = timedelta(hours=5)
DAILY_AT = time(3, 0)  # PKT


class RestoreCheckOut(BaseModel):
    code: str
    ok: bool
    detail: str


class BackupOut(BaseModel):
    id: uuid.UUID
    kind: Literal["DB", "SECRETS", "MEDIA"]
    label: str
    file_name: str
    status: str
    size_bytes: int | None
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    key_fingerprint: str | None
    restore_tested_at: datetime | None
    restore_ok: bool | None
    restore_checks: list[RestoreCheckOut]
    path: str
    copy_path: str | None
    copy_error: str | None
    restore_command: str | None = Field(
        description="PowerShell, in infra\\windows: restore from the main file."
    )
    copy_restore_command: str | None = Field(description="The same, from the extra copy.")


class FoundOut(BaseModel):
    source: Literal["main", "copy"]
    file_name: str
    path: str
    size_bytes: int
    modified_at: datetime


class BackupsOut(BaseModel):
    items: list[BackupOut]
    folder: str = Field(description="Where new backups are saved (the main folder).")
    folder_is_default: bool
    default_folder: str
    folder_connected: bool
    copy_folder: str | None = Field(
        description="The extra-copy folder, e.g. on an external drive (None = off)."
    )
    copy_folder_connected: bool | None
    found: list[FoundOut] = Field(description="Dumps in those folders that the list does not know.")
    keep: int | None = Field(description="Keep only the newest N backups (None = keep all).")
    keep_choices: list[int]
    last_ok_at: datetime | None
    next_daily_at: datetime
    key_fingerprint: str | None = Field(description="This PC's master key; a key file must show the same.")
    key_exported_at: datetime | None
    keeps: str


class BackupQueuedOut(BaseModel):
    queued: bool
    message: str


class FoldersIn(BaseModel):
    folder: str | None = Field(default=None, max_length=400, description="Blank = TubeForge's own folder.")
    copy_folder: str | None = Field(default=None, max_length=400, description="Blank = no extra copy.")


class KeepIn(BaseModel):
    keep: int | None = Field(default=None, description="One of keep_choices, or null to keep all.")


class FoundIn(BaseModel):
    source: Literal["main", "copy"]
    file_name: str = Field(min_length=1, max_length=210)


class KeyExportIn(BaseModel):
    passphrase: str = Field(min_length=1, max_length=1024)


def restore_command(path: str) -> str:
    return f'powershell -ExecutionPolicy Bypass -File .\\tubeforge.ps1 restore -File "{path}"'


def connected(folder: Path | None) -> bool | None:
    """Read-only: is the folder (or at least its drive) there right now?"""
    if folder is None:
        return None
    try:
        return folder.is_dir() or Path(folder.anchor).exists()
    except OSError:
        return False


def _out(row: Backup) -> BackupOut:
    checks = [RestoreCheckOut(**c) for c in (row.restore_test or [])]
    usable = row.kind == "DB" and row.status == "OK"
    return BackupOut(
        id=row.id,
        kind=row.kind,
        label=row.label,
        file_name=row.path.replace("\\", "/").rsplit("/", 1)[-1],
        status=row.status,
        size_bytes=row.size_bytes,
        started_at=row.started_at,
        finished_at=row.finished_at,
        error=row.error,
        key_fingerprint=row.key_fingerprint,
        restore_tested_at=row.restore_tested_at,
        restore_ok=all(c.ok for c in checks) if checks else None,
        restore_checks=checks,
        path=row.path,
        copy_path=row.copy_path,
        copy_error=row.copy_error,
        restore_command=restore_command(row.path) if usable else None,
        copy_restore_command=restore_command(row.copy_path) if usable and row.copy_path else None,
    )


def next_daily(now: datetime) -> datetime:
    local = now + PKT
    at = datetime.combine(local.date(), DAILY_AT, tzinfo=UTC)
    if at <= local:
        at += timedelta(days=1)
    return at - PKT


def _box(request: Request) -> SecretBox:
    box: SecretBox = request.app.state.secret_box
    return box


@router.get("/system/backups", response_model=BackupsOut)
def list_backups(request: Request, db: Db, _: Manage) -> BackupsOut:
    settings: Settings = request.app.state.settings
    if backup.register_own(db, settings):  # before-update copies made by tubeforge.ps1 update
        db.commit()
    rows = list(
        db.scalars(
            select(Backup)
            .where(Backup.status.not_in(("PRUNED", "DELETED")))
            .order_by(Backup.started_at.desc().nulls_last())
            .limit(60)
        )
    )
    last = backup.newest_ok(db)
    exported = db.scalars(
        select(Backup.started_at)
        .where(Backup.label == "KEY_EXPORT")
        .order_by(Backup.started_at.desc())
        .limit(1)
    ).first()
    try:
        current: str | None = backup.fingerprint(_box(request).master_key())
    except Exception:
        current = None
    where = backup.folders(db, settings)
    return BackupsOut(
        items=[_out(r) for r in rows],
        folder=str(where.main),
        folder_is_default=where.main_is_default,
        default_folder=str(backup.default_dir(settings)),
        folder_connected=bool(connected(where.main)),
        copy_folder=str(where.copy) if where.copy else None,
        copy_folder_connected=connected(where.copy),
        found=[
            FoundOut(
                source="main" if f.source == "main" else "copy",
                file_name=f.file_name,
                path=str(f.path),
                size_bytes=f.size_bytes,
                modified_at=f.modified_at,
            )
            for f in backup.found_dumps(db, settings)
        ],
        keep=backup.keep_count(db),
        keep_choices=list(backup.KEEP_CHOICES),
        last_ok_at=last.started_at if last else None,
        next_daily_at=next_daily(datetime.now(UTC)),
        key_fingerprint=current,
        key_exported_at=exported,
        keeps=f"{backup.DAILY_KEEP} daily + {backup.WEEKLY_KEEP} weekly; other copies are never removed",
    )


@router.post("/system/backups", response_model=BackupQueuedOut, status_code=202)
def back_up_now(request: Request, db: Db, p: Manage) -> BackupQueuedOut:
    job = defer_in_transaction(
        db, "mnt.backup_now", queue=QUEUE_MAINTENANCE, args={"label": "MANUAL"}, queueing_lock="backup:now"
    )
    record(
        db,
        actor=p.actor,
        action="backup.requested",
        entity_type="backup",
        entity_id="now",
        request_id=request_id(request),
        ip=client_ip(request),
    )
    db.commit()
    if job is None:
        return BackupQueuedOut(queued=False, message="A backup is already waiting to run.")
    return BackupQueuedOut(queued=True, message="Backup started. It appears in the list in a minute or two.")


@router.put("/system/backups/folders", response_model=BackupQueuedOut)
def set_folders(body: FoldersIn, request: Request, db: Db, p: Manage) -> BackupQueuedOut:
    """Choose the main folder and the extra-copy folder (password re-entry first: it moves the backups)."""
    require_recent_reauth(p)
    settings: Settings = request.app.state.settings
    try:
        where = backup.save_folders(db, main=body.folder, copy=body.copy_folder, settings=settings)
    except backup.BackupError as exc:
        raise ProblemError(422, "BACKUP_FOLDER", "That folder cannot be used", str(exc)) from exc
    record(
        db,
        actor=p.actor,
        action="backup.folders_changed",
        entity_type="backup",
        entity_id="folders",
        details={"folder": str(where.main), "copy_folder": str(where.copy) if where.copy else None},
        request_id=request_id(request),
        ip=client_ip(request),
    )
    db.commit()
    extra = f" An extra copy of each backup goes to {where.copy}." if where.copy else ""
    return BackupQueuedOut(
        queued=False, message=f"Saved. New backups go to {where.main}.{extra} Older ones stay where they are."
    )


@router.put("/system/backups/keep", response_model=BackupQueuedOut)
def set_keep(body: KeepIn, request: Request, db: Db, p: Manage) -> BackupQueuedOut:
    """Keep only the newest N backups; older ones (and their extra copies) are deleted now and after
    each new backup (password re-entry first: it deletes files)."""
    require_recent_reauth(p)
    settings: Settings = request.app.state.settings
    try:
        backup.save_keep(db, body.keep)
    except backup.BackupError as exc:
        raise ProblemError(422, "BACKUP_KEEP", "Choose how many to keep", str(exc)) from exc
    record(
        db,
        actor=p.actor,
        action="backup.keep_changed",
        entity_type="backup",
        entity_id="keep",
        details={"keep": body.keep},
        request_id=request_id(request),
        ip=client_ip(request),
    )
    db.commit()
    if body.keep is None:
        return BackupQueuedOut(
            queued=False, message="Saved. All backups are kept (only daily ones thin out)."
        )
    removed = backup.keep_newest(db, settings)
    return BackupQueuedOut(
        queued=False,
        message=f"Saved. TubeForge keeps the newest {body.keep} backups; {removed} older one(s) removed.",
    )


@router.delete("/system/backups/{backup_id:uuid}", response_model=BackupQueuedOut)
def delete_backup(backup_id: uuid.UUID, request: Request, db: Db, p: Manage) -> BackupQueuedOut:
    """Delete one backup file and its extra copy (password re-entry first). The last good one stays."""
    require_recent_reauth(p)
    row = db.get(Backup, backup_id)
    if row is None or row.kind != "DB" or row.status not in ("OK", "FAILED"):
        raise ProblemError(404, "BACKUP_NOT_FOUND", "Backup not found", "This backup is already gone.")
    if row.status == "OK":
        others = db.scalars(
            select(Backup.id).where(Backup.kind == "DB", Backup.status == "OK", Backup.id != row.id).limit(1)
        ).first()
        if others is None:
            raise ProblemError(
                409,
                "LAST_BACKUP",
                "This is your only backup",
                "Make a new backup first, then delete this one.",
            )
    name = row.path.replace("\\", "/").rsplit("/", 1)[-1]
    backup.remove(row, f"Deleted by you on {datetime.now(UTC):%Y-%m-%d}.")
    record(
        db,
        actor=p.actor,
        action="backup.deleted",
        entity_type="backup",
        entity_id=str(row.id),
        details={"file": name, "label": row.label},
        request_id=request_id(request),
        ip=client_ip(request),
    )
    db.commit()
    return BackupQueuedOut(queued=False, message=f"{name} deleted.")


def _defer_test(db: Db, row: Backup, source: str, request: Request, p: Principal) -> BackupQueuedOut:
    job = defer_in_transaction(
        db,
        "mnt.backup_restore_test",
        queue=QUEUE_MAINTENANCE,
        args={"backup_id": str(row.id), "source": source},
        queueing_lock="backup:restore-test",
    )
    record(
        db,
        actor=p.actor,
        action="backup.restore_test_requested",
        entity_type="backup",
        entity_id=str(row.id),
        details={"source": source},
        request_id=request_id(request),
        ip=client_ip(request),
    )
    db.commit()
    if job is None:
        return BackupQueuedOut(queued=False, message="A restore test is already running.")
    return BackupQueuedOut(
        queued=True, message="Restore test started. The result shows here in a few minutes."
    )


@router.post("/system/backups/{backup_id}/restore-test", response_model=BackupQueuedOut, status_code=202)
def restore_test(
    backup_id: uuid.UUID,
    request: Request,
    db: Db,
    p: Manage,
    source: Annotated[Literal["main", "copy"], Query()] = "main",
) -> BackupQueuedOut:
    """Test the backup's main file, or (source=copy) its extra copy."""
    row = db.get(Backup, backup_id)
    if row is None or row.kind != "DB" or row.status != "OK":
        raise ProblemError(
            404, "BACKUP_NOT_FOUND", "Backup not found", "Only a finished database backup can be tested."
        )
    if source == "copy" and not row.copy_path:
        raise ProblemError(404, "BACKUP_NOT_FOUND", "No extra copy", "This backup has no extra copy.")
    return _defer_test(db, row, source, request, p)


@router.post("/system/backups/found", response_model=BackupQueuedOut, status_code=202)
def add_found(body: FoundIn, request: Request, db: Db, p: Manage) -> BackupQueuedOut:
    """Add a dump found in a backup folder to the list, and test it straight away."""
    settings: Settings = request.app.state.settings
    try:
        row = backup.add_found(db, settings, source=body.source, file_name=body.file_name)
    except backup.BackupError as exc:
        raise ProblemError(404, "BACKUP_NOT_FOUND", "File not found", str(exc)) from exc
    record(
        db,
        actor=p.actor,
        action="backup.found_added",
        entity_type="backup",
        entity_id=str(row.id),
        details={"source": body.source, "file": body.file_name},
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return _defer_test(db, row, "main", request, p)


@router.post(
    "/system/backups/key-export",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The key file"}},
)
def key_export(body: KeyExportIn, request: Request, db: Db, p: Manage) -> Response:
    """The master key, locked with the passphrase (password re-entry first, OAUTH_SECURITY §3)."""
    require_recent_reauth(p)
    problem = backup.passphrase_problem(body.passphrase)
    if problem:
        raise ProblemError(422, "WEAK_PASSPHRASE", "Choose a longer passphrase", problem)
    box = _box(request)
    now = datetime.now(UTC)
    blob = backup.export_key(box.master_key(), body.passphrase, key_id=box.key_id, now=now)
    name = f"tubeforge-key-{now:%Y%m%d}{backup.KEY_FILE_SUFFIX}"
    row = backup.record_key_export(db, box, f"(downloaded) {name}", now=now)
    record(
        db,
        actor=p.actor,
        action="backup.key_exported",
        entity_type="backup",
        entity_id=str(row.id),
        request_id=request_id(request),
        ip=client_ip(request),
    )
    db.commit()
    return Response(
        content=blob,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )
