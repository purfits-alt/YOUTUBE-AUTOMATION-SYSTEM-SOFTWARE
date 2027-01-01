"""The weekly health report (Phase 16 step B): PRD §8's success numbers over a window of days.

Everything is worked out from what TubeForge already stores; nothing new is recorded. Test uploads
(the test channel, ``is_test``) are counted on their own and left out of the launch numbers.

| Line | PRD §8 target | From |
|---|---|---|
| money | €0 spent, 0 paid calls | stock purchases confirmed, usage rows of Tier P providers |
| blocked_audit_uploads | 0 | completed uploads whose newest audit of a kind failed, not overridden |
| unintended_public | 0 | uploads made public although the approval did not choose public |
| reliability | ≥ 95 % of runs finish | videos that reached SCHEDULED / PRIVATE_DONE / PUBLISHED vs FAILED |
| duplicates | 0 | one video uploaded more than once |
| owner_wait | (owner time ≤ 3 h per video) | median time from an approval request to your decision |
| throughput | ≥ 2 long + 4 Shorts a week | finished videos by format, per week |
| value_add | ≥ 90 % | finished videos with a non-empty owner value-add record |
| growth | reviewed weekly | growth suggestions accepted / rejected / still new |
| disk | (keep ≥ 20 GB free) | free space on the drive that holds TubeForge's data |
"""

from __future__ import annotations

import shutil
import statistics
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.db.models import (
    ApprovalRequest,
    AuditOverride,
    AuditReport,
    GrowthSuggestion,
    OwnerValueAdd,
    ProviderRegistry,
    StockPurchase,
    UploadJob,
    UsageRecord,
    VideoProject,
    WorkflowTransition,
)

Status = Literal["OK", "WARN", "BAD", "NONE"]
FINISHED = ("SCHEDULED", "PRIVATE_DONE", "PUBLISHED")
DONE_UPLOAD = ("UPLOADED", "SETTING_THUMBNAIL", "SETTING_CAPTIONS", "SETTING_PLAYLIST", "POLLING_PROCESSING",
               "COMPLETED")  # fmt: skip
PAID_STOCK = ("CONFIRMED", "LICENSED", "DOWNLOADED")
MIN_FREE_GB = 20
RELIABILITY_TARGET = 95
VALUE_ADD_TARGET = 90
WEEKLY_LONG, WEEKLY_SHORT = 2, 4
OWNER_WAIT_TARGET_H = 3


@dataclass
class Line:
    key: str
    label: str
    value: str
    target: str
    status: Status
    detail: str = ""


@dataclass
class HealthReport:
    start: datetime
    end: datetime
    days: int
    lines: list[Line] = field(default_factory=list)
    test_uploads: int = 0

    @property
    def problems(self) -> list[Line]:
        return [line for line in self.lines if line.status == "BAD"]


def _window(days: int, now: datetime) -> tuple[datetime, datetime]:
    return now - timedelta(days=days), now


def _money(db: Session, start: datetime, end: datetime) -> Line:
    spent = db.scalar(
        select(func.coalesce(func.sum(StockPurchase.price_minor), 0)).where(
            StockPurchase.state.in_(PAID_STOCK),
            StockPurchase.confirmed_at >= start,
            StockPurchase.confirmed_at < end,
        )
    )
    paid_codes = select(ProviderRegistry.code).where(ProviderRegistry.tier == "P")
    calls = db.scalar(
        select(func.count())
        .select_from(UsageRecord)
        .where(
            UsageRecord.provider_code.in_(paid_codes),
            UsageRecord.kind == "RESERVE",
            UsageRecord.occurred_at >= start,
            UsageRecord.occurred_at < end,
        )
    )
    spent, calls = int(spent or 0), int(calls or 0)
    ok = spent == 0 and calls == 0
    return Line(
        "money", "Money spent", f"{spent / 100:.2f} · {calls} paid calls", "0 spent, 0 paid calls",
        "OK" if ok else "BAD",
        "" if ok else "Open Cost & Usage Manager: something was paid for.",
    )  # fmt: skip


def _uploads(db: Session, start: datetime, end: datetime, *, test: bool) -> list[UploadJob]:
    return list(
        db.scalars(
            select(UploadJob).where(
                UploadJob.is_test.is_(test), UploadJob.created_at >= start, UploadJob.created_at < end
            )
        )
    )


def _blocked_audit(db: Session, uploads: list[UploadJob]) -> Line:
    bad = 0
    for job in uploads:
        if job.state not in DONE_UPLOAD:
            continue
        reports = db.scalars(
            select(AuditReport)
            .where(AuditReport.project_id == job.project_id, AuditReport.created_at <= job.created_at)
            .order_by(AuditReport.created_at.desc())
        ).all()
        newest: dict[str, AuditReport] = {}
        for report in reports:
            newest.setdefault(report.audit_type, report)
        for report in newest.values():
            overridden = db.scalar(
                select(AuditOverride.id).where(AuditOverride.audit_report_id == report.id).limit(1)
            )
            if report.result == "FAILED" and overridden is None:
                bad += 1
                break
    return Line(
        "blocked_audit_uploads", "Uploads that failed a blocking check", str(bad), "0",
        "OK" if bad == 0 else "BAD",
        "" if bad == 0 else "Open the Copyright & Policy Center and the Audit & Security Center.",
    )  # fmt: skip


def _unintended_public(db: Session, uploads: list[UploadJob]) -> Line:
    bad = 0
    for job in uploads:
        if job.privacy_status != "public":
            continue
        approval = db.get(ApprovalRequest, job.approval_request_id)
        chosen = ((approval.payload or {}).get("upload_choices") or {}) if approval else {}
        if chosen.get("privacy_status") != "public":
            bad += 1
    return Line(
        "unintended_public", "Videos made public without your choice", str(bad), "0",
        "OK" if bad == 0 else "BAD",
        "" if bad == 0 else "Press Emergency Stop and check the Upload Manager (runbook 6).",
    )  # fmt: skip


def _projects_reaching(db: Session, states: tuple[str, ...], start: datetime, end: datetime) -> set[str]:
    rows = db.execute(
        select(WorkflowTransition.entity_id)
        .join(VideoProject, VideoProject.id == WorkflowTransition.entity_id)
        .where(
            WorkflowTransition.entity_type == "video_project",
            WorkflowTransition.to_state.in_(states),
            WorkflowTransition.occurred_at >= start,
            WorkflowTransition.occurred_at < end,
            VideoProject.is_test.is_(False),
        )
    ).all()
    return {str(r[0]) for r in rows}


def _reliability(finished: set[str], failed: set[str]) -> Line:
    total = len(finished | failed)
    if total == 0:
        return Line("reliability", "Videos finished without failing", "no videos yet",
                    f"≥ {RELIABILITY_TARGET}%", "NONE")  # fmt: skip
    pct = round(len(finished - failed) * 100 / total)
    return Line(
        "reliability", "Videos finished without failing", f"{pct}% ({len(finished - failed)} of {total})",
        f"≥ {RELIABILITY_TARGET}%", "OK" if pct >= RELIABILITY_TARGET else "WARN",
        "" if pct >= RELIABILITY_TARGET else "Open Pipeline: the failed videos say why.",
    )  # fmt: skip


def _duplicates(uploads: list[UploadJob]) -> Line:
    """One video uploaded more than once (the database already refuses the same file twice)."""
    per_project: dict[str, int] = {}
    for job in uploads:
        if job.state in DONE_UPLOAD:
            per_project[str(job.project_id)] = per_project.get(str(job.project_id), 0) + 1
    dup = sum(n - 1 for n in per_project.values() if n > 1)
    return Line(
        "duplicates", "Videos uploaded twice", str(dup), "0", "OK" if dup == 0 else "BAD",
        "" if dup == 0 else "Open the Upload Manager and YouTube Studio; delete the extra copy there.",
    )  # fmt: skip


def _owner_wait(db: Session, start: datetime, end: datetime) -> Line:
    rows = db.execute(
        select(ApprovalRequest.requested_at, ApprovalRequest.decided_at).where(
            ApprovalRequest.decided_at >= start,
            ApprovalRequest.decided_at < end,
            ApprovalRequest.decided_by.is_not(None),
        )
    ).all()
    hours = [(d - r).total_seconds() / 3600 for r, d in rows if r and d and d >= r]
    if not hours:
        return Line("owner_wait", "Waiting for your decision (median)", "no decisions yet",
                    f"≤ {OWNER_WAIT_TARGET_H} h", "NONE")  # fmt: skip
    median = statistics.median(hours)
    shown = f"{median * 60:.0f} min" if median < 1 else f"{median:.1f} h"
    return Line(
        "owner_wait", "Waiting for your decision (median)", f"{shown} over {len(hours)} decisions",
        f"≤ {OWNER_WAIT_TARGET_H} h", "OK" if median <= OWNER_WAIT_TARGET_H else "WARN",
        "" if median <= OWNER_WAIT_TARGET_H else "Open the Owner Approval Center more often.",
    )  # fmt: skip


def _throughput(db: Session, finished: set[str], days: int) -> Line:
    formats = [
        f for (f,) in db.execute(
            select(VideoProject.format).where(VideoProject.id.in_([*finished]))
        ).all()
    ] if finished else []  # fmt: skip
    weeks = max(1.0, days / 7)
    long_w, short_w = formats.count("LONG") / weeks, formats.count("SHORT") / weeks
    met = long_w >= WEEKLY_LONG and short_w >= WEEKLY_SHORT
    status: Status = "NONE" if not formats else "OK" if met else "WARN"
    return Line(
        "throughput", "Videos finished per week", f"{long_w:.1f} long · {short_w:.1f} Shorts",
        f"≥ {WEEKLY_LONG} long · {WEEKLY_SHORT} Shorts", status,
    )  # fmt: skip


def _value_add(db: Session, finished: set[str]) -> Line:
    if not finished:
        return Line("value_add", "Finished videos with your own value-add", "no videos yet",
                    f"≥ {VALUE_ADD_TARGET}%", "NONE")  # fmt: skip
    with_own = 0
    for row in db.scalars(select(OwnerValueAdd).where(OwnerValueAdd.project_id.in_([*finished]))):
        texts = [row.own_opinion, row.own_experience, row.own_data, row.own_examples]
        if (
            any((t or "").strip() for t in texts)
            or row.owner_voice != "NONE"
            or row.owner_footage
            or (row.owner_photos)
        ):
            with_own += 1
    pct = round(with_own * 100 / len(finished))
    return Line(
        "value_add", "Finished videos with your own value-add", f"{pct}% ({with_own} of {len(finished)})",
        f"≥ {VALUE_ADD_TARGET}%", "OK" if pct >= VALUE_ADD_TARGET else "WARN",
        "" if pct >= VALUE_ADD_TARGET else "Add your opinion, experience or voice in Script Studio.",
    )  # fmt: skip


def _growth(db: Session, start: datetime, end: datetime) -> Line:
    decided = dict(
        db.execute(
            select(GrowthSuggestion.state, func.count())
            .where(GrowthSuggestion.decided_at >= start, GrowthSuggestion.decided_at < end)
            .group_by(GrowthSuggestion.state)
        ).all()
    )
    new = int(db.scalar(select(func.count()).where(GrowthSuggestion.state == "NEW")) or 0)
    accepted = int(decided.get("ACCEPTED", 0)) + int(decided.get("APPLIED", 0))
    rejected = int(decided.get("REJECTED", 0))
    status: Status = (
        "NONE"
        if not (accepted or rejected or new)
        else "WARN"
        if new and not (accepted or rejected)
        else "OK"
    )
    return Line(
        "growth", "Growth suggestions reviewed", f"{accepted} accepted · {rejected} rejected · {new} new",
        "reviewed every week", status,
        "Open the Growth & Optimization Center." if status == "WARN" else "",
    )  # fmt: skip


def _disk(data_dir: Path) -> Line:
    try:
        free_gb = shutil.disk_usage(data_dir if data_dir.exists() else data_dir.anchor or ".").free / 1e9
    except OSError:
        return Line("disk", "Free space for TubeForge's data", "unknown", f"≥ {MIN_FREE_GB} GB", "NONE")
    return Line(
        "disk", "Free space for TubeForge's data", f"{free_gb:.0f} GB", f"≥ {MIN_FREE_GB} GB",
        "OK" if free_gb >= MIN_FREE_GB else "BAD",
        "" if free_gb >= MIN_FREE_GB else "Free some space (runbook 5).",
    )  # fmt: skip


def build(db: Session, *, days: int, data_dir: Path, now: datetime | None = None) -> HealthReport:
    """The report for the ``days`` before ``now``."""
    now = now or datetime.now(UTC)
    start, end = _window(days, now)
    uploads = _uploads(db, start, end, test=False)
    finished = _projects_reaching(db, FINISHED, start, end)
    failed = _projects_reaching(db, ("FAILED",), start, end)
    report = HealthReport(start=start, end=end, days=days)
    report.lines = [
        _money(db, start, end),
        _blocked_audit(db, uploads),
        _unintended_public(db, uploads),
        _reliability(finished, failed),
        _duplicates(uploads),
        _owner_wait(db, start, end),
        _throughput(db, finished, days),
        _value_add(db, finished),
        _growth(db, start, end),
        _disk(data_dir),
    ]
    report.test_uploads = len(_uploads(db, start, end, test=True))
    return report


def summary_text(report: HealthReport) -> tuple[str, str]:
    """A short title and body for the Monday notification."""
    problems = report.problems
    warns = [line for line in report.lines if line.status == "WARN"]
    title = (
        f"Weekly health: {len(problems)} to fix" if problems
        else f"Weekly health: {len(warns)} to look at" if warns
        else "Weekly health: all good"
    )  # fmt: skip
    shown = problems + warns or report.lines[:4]
    body = " · ".join(f"{line.label}: {line.value}" for line in shown[:6])
    return title, body
