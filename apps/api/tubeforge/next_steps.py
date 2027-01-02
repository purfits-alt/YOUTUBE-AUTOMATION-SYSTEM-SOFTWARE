"""What needs the owner now: a short, read-only list for ``tubeforge.ps1 status`` (owner request
2027-01-01, Phase 16). Each line says what, and where in the dashboard to act. Nothing is changed
and nothing leaves this PC; the same facts the dashboard already shows, gathered in one place."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.db.models import (
    ApprovalRequest,
    Backup,
    Channel,
    Invitation,
    SystemSettings,
    VideoProject,
)

Level = Literal["CRITICAL", "WARN", "TODO"]
BACKUP_STALE = timedelta(days=2)
RESTORE_TEST_STALE = timedelta(days=30)
INVITE_SOON = timedelta(days=3)
HEALTH_KEYS = ("money", "unintended_public", "duplicates", "blocked_audit_uploads", "disk")


@dataclass(frozen=True)
class Step:
    level: Level
    text: str


def _count(db: Session, stmt: object) -> int:
    return int(db.scalar(stmt) or 0)  # type: ignore[call-overload]


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _controls(db: Session) -> list[Step]:
    s = db.scalar(select(SystemSettings).limit(1))
    out: list[Step] = []
    if s is not None and s.emergency_stop:
        out.append(Step("CRITICAL", "Emergency Stop is ON: nothing runs. When it is safe: Emergency Stop › "
                                    "Clear Emergency Stop (runbook 6)."))  # fmt: skip
    if s is not None and s.publishing_kill_switch:
        out.append(Step("WARN", "Uploads are stopped. When you want them back: Upload Manager › "
                                "Let uploads run again."))  # fmt: skip
    return out


def _channels(db: Session) -> list[Step]:
    names = db.scalars(
        select(Channel.name).where(Channel.state == "NEEDS_REAUTH", Channel.deleted_at.is_(None))
    ).all()
    if not names:
        return []
    return [Step("CRITICAL", f"Channel needs you to sign in to Google again: {', '.join(names)}. "
                             "Channel Onboarding › Reconnect with Google (runbook 1).")]  # fmt: skip


def _videos(db: Session) -> list[Step]:
    out: list[Step] = []
    live = (VideoProject.deleted_at.is_(None),)
    pending = _count(
        db, select(func.count()).select_from(ApprovalRequest).where(ApprovalRequest.state == "PENDING")
    )
    if pending:
        out.append(Step("TODO", f"{_plural(pending, 'approval waits', 'approvals wait')} for you: "
                                "Owner Approval Center."))  # fmt: skip
    blocked = _count(
        db, select(func.count()).select_from(VideoProject).where(VideoProject.state == "BLOCKED", *live)
    )
    if blocked:
        what = _plural(blocked, "video", "videos")
        out.append(Step("WARN", f"A final check found a problem in {what}: YouTube SEO Studio shows the "
                                "list (Back to packaging to fix it)."))  # fmt: skip
    ready = _count(
        db,
        select(func.count())
        .select_from(VideoProject)
        .where(VideoProject.state == "PACKAGING", VideoProject.selected_thumbnail_id.is_not(None), *live),
    )
    if ready:
        what = _plural(ready, "video has", "videos have")
        out.append(Step("TODO", f"{what} a chosen thumbnail: finish the Packaging checklist on "
                                "YouTube SEO Studio and press Send to the final checks."))  # fmt: skip
    failed = _count(
        db, select(func.count()).select_from(VideoProject).where(VideoProject.state == "FAILED", *live)
    )
    if failed:
        out.append(Step("WARN", f"{_plural(failed, 'video', 'videos')} failed: Pipeline says why "
                                "(runbook 3 for uploads)."))  # fmt: skip
    return out


def _backups(db: Session, now: datetime) -> list[Step]:
    ok = select(Backup).where(Backup.kind == "DB", Backup.status == "OK")
    newest = db.scalar(ok.order_by(Backup.finished_at.desc().nulls_last()).limit(1))
    out: list[Step] = []
    if newest is None or newest.finished_at is None:
        out.append(Step("WARN", "No database backup yet: Settings & Integrations › Backups › Back up now."))
    elif now - newest.finished_at > BACKUP_STALE:
        days = (now - newest.finished_at).days
        out.append(Step("WARN", f"The last backup is {days} days old (it runs at 03:00 while the PC is on): "
                                "Settings & Integrations › Backups › Back up now."))  # fmt: skip
    tested = db.scalar(select(func.max(Backup.restore_tested_at)).where(Backup.kind == "DB"))
    if newest is not None and (tested is None or now - tested > RESTORE_TEST_STALE):
        out.append(Step("TODO", "No backup was test-restored in the last 30 days: "
                                "Settings & Integrations › Backups › Test restore."))  # fmt: skip
    return out


def _invitations(db: Session, now: datetime) -> list[Step]:
    rows = db.execute(
        select(Invitation.expires_at).where(
            Invitation.accepted_at.is_(None),
            Invitation.cancelled_at.is_(None),
            Invitation.expires_at > now,
            Invitation.expires_at < now + INVITE_SOON,
        )
    ).all()
    expired = _count(
        db,
        select(func.count())
        .select_from(Invitation)
        .where(
            Invitation.accepted_at.is_(None), Invitation.cancelled_at.is_(None), Invitation.expires_at <= now
        ),
    )
    out: list[Step] = []
    if rows:
        first = min(r[0] for r in rows).astimezone(UTC).strftime("%d %b %Y")
        what = _plural(len(rows), "invitation code runs", "invitation codes run")
        out.append(Step("TODO", f"{what} out soon (first on {first}): "
                                "Settings & Integrations › Invitations."))  # fmt: skip
    if expired:
        what = _plural(expired, "invitation code has", "invitation codes have")
        out.append(Step("TODO", f"{what} run out: Settings & Integrations › Invitations › Cancel, "
                                "then invite again."))  # fmt: skip
    return out


def _health(db: Session, data_dir: Path, now: datetime) -> list[Step]:
    from tubeforge import health_report

    report = health_report.build(db, days=7, data_dir=data_dir, now=now)
    return [
        Step("WARN", f"{line.label}: {line.value} (goal {line.target}). {line.detail}".strip())
        for line in report.lines
        if line.key in HEALTH_KEYS and line.status == "BAD"
    ]


def _voices(db: Session, data_dir: Path) -> list[Step]:
    """Videos whose narration waits (owner report 2027-01-02: the clone was chosen, two videos kept the
    old voice and did not move on): a voice that cannot be used now (often the clone tools are not
    installed), or takes in the old voice on a video past the voice-over."""
    from tubeforge_agents import narration as nar

    out: list[Step] = []
    rows = db.scalars(
        select(VideoProject).where(
            VideoProject.deleted_at.is_(None),
            VideoProject.state.in_(nar.NARRATION_STATES | nar.REVOICE_STATES),
        )
    )
    for project in rows:
        channel = db.get(Channel, project.channel_id)
        if channel is None:
            continue
        choice = nar.voice_choice(db, channel, data_dir, project)
        title = f"“{project.working_title}”"
        if project.state in nar.NARRATION_STATES and choice.blocked:
            out.append(Step("WARN", f"{title} waits at the voice-over: {choice.blocked}"))
        elif project.state in nar.REVOICE_STATES and nar.stale_takes(db, project, choice):
            if choice.blocked:
                out.append(Step("WARN", f"{title} is still in the old voice, and the new voice can't be "
                                        f"used yet: {choice.blocked}"))  # fmt: skip
            else:
                out.append(Step("TODO", f"{title} is still in the old voice: open it in the AI Video Studio "
                                        "and press Narrate again in my voice."))  # fmt: skip
    return out


def gather(db: Session, data_dir: Path, now: datetime | None = None) -> list[Step]:
    """Everything that needs the owner, most urgent first."""
    now = now or datetime.now(UTC)
    steps = [
        *_controls(db),
        *_channels(db),
        *_health(db, data_dir, now),
        *_videos(db),
        *_voices(db, data_dir),
        *_backups(db, now),
        *_invitations(db, now),
    ]
    order = {"CRITICAL": 0, "WARN": 1, "TODO": 2}
    return sorted(steps, key=lambda s: order[s.level])
