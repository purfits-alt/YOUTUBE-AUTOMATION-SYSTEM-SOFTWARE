"""Settings › Backups (BACKEND_SPECIFICATION §2 system, Phase 15 step A, ADR-0054).

The dump and the restore test run in the maintenance worker (heavy work stays out of the API).
The key file is made here, in memory, after the password was re-entered, and sent as a download;
TubeForge keeps no copy of it, only a row saying when it was made and which key it holds.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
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


class BackupsOut(BaseModel):
    items: list[BackupOut]
    folder: str
    last_ok_at: datetime | None
    next_daily_at: datetime
    key_fingerprint: str | None = Field(description="This PC's master key; a key file must show the same.")
    key_exported_at: datetime | None
    keeps: str


class BackupQueuedOut(BaseModel):
    queued: bool
    message: str


class KeyExportIn(BaseModel):
    passphrase: str = Field(min_length=1, max_length=1024)


def _out(row: Backup) -> BackupOut:
    checks = [RestoreCheckOut(**c) for c in (row.restore_test or [])]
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
    rows = list(db.scalars(select(Backup).order_by(Backup.started_at.desc().nulls_last()).limit(60)))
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
    return BackupsOut(
        items=[_out(r) for r in rows],
        folder=str(settings.resolved_data_dir / "backups"),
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


@router.post("/system/backups/{backup_id}/restore-test", response_model=BackupQueuedOut, status_code=202)
def restore_test(backup_id: uuid.UUID, request: Request, db: Db, p: Manage) -> BackupQueuedOut:
    row = db.get(Backup, backup_id)
    if row is None or row.kind != "DB" or row.status != "OK":
        raise ProblemError(
            404, "BACKUP_NOT_FOUND", "Backup not found", "Only a finished database backup can be tested."
        )
    job = defer_in_transaction(
        db,
        "mnt.backup_restore_test",
        queue=QUEUE_MAINTENANCE,
        args={"backup_id": str(row.id)},
        queueing_lock="backup:restore-test",
    )
    record(
        db,
        actor=p.actor,
        action="backup.restore_test_requested",
        entity_type="backup",
        entity_id=str(row.id),
        request_id=request_id(request),
        ip=client_ip(request),
    )
    db.commit()
    if job is None:
        return BackupQueuedOut(queued=False, message="A restore test is already running.")
    return BackupQueuedOut(
        queued=True, message="Restore test started. The result shows here in a few minutes."
    )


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
