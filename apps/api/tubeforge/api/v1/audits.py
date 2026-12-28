"""Audit reports and overrides (BACKEND_SPECIFICATION §4.12, AUDIT_AND_POLICY_SPEC §4) — Phase 11 step C.

- ``GET /audits``: every pre-upload report, newest first, with filters and the Copyright & Policy Center's
  summary (blocked videos, warnings and overrides in the last 30 days).
- ``GET /audit-reports/{id}``: one report with its findings (evidence, fix, responsible agent) and who
  accepted it.
- ``GET /projects/{id}/audits``: the newest report of each kind and the history.
- ``POST /audit-reports/{id}/override``: the owner accepts a failed report with a reason (≥ 20 characters)
  after re-entering the password; refused for what must be fixed (``tubeforge.content.overrides``).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.api.deps import Db, Principal, require, require_recent_reauth
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.pagination import Limit, clamp_limit
from tubeforge.api.v1.packaging import AuditOut, audit_out
from tubeforge.api.v1.projects import _audit, _project
from tubeforge.content import overrides
from tubeforge.db.models import AuditOverride, AuditReport, Channel, User, VideoProject

router = APIRouter(tags=["audits"])
AuditView = Annotated[Principal, Depends(require("audit.view"))]
AuditOverrideP = Annotated[Principal, Depends(require("audit.override"))]
Kind = Literal["CONTENT", "COPYRIGHT", "POLICY", "QUALITY", "THUMBNAIL"]
Result = Literal["PASSED", "WARNING", "FAILED"]
#: uuid7 ids as integers have up to 39 digits.
ReportCursor = Annotated[str | None, Query(pattern=r"^c[0-9]{1,40}$", description="Pass back next_cursor.")]
WRITE: dict[int | str, dict[str, Any]] = {
    403: problem_doc("REAUTH_REQUIRED"),
    409: problem_doc("NOT_ALLOWED"),
    422: problem_doc("VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}


class AuditRowOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID | None
    project_title: str
    project_state: str
    channel_id: uuid.UUID | None
    channel_name: str
    audit_type: Kind
    result: Result
    score: float
    critical: bool
    overridden: bool
    created_at: str


class AuditSummaryOut(BaseModel):
    blocked: int = Field(description="Videos blocked by the final checks now.")
    warnings_30d: int = Field(description="Reports with advice (WARNING) in the last 30 days.")
    overrides_30d: int = Field(description="Checks the owner accepted with a reason in the last 30 days.")


class AuditPageOut(BaseModel):
    items: list[AuditRowOut]
    next_cursor: str | None
    summary: AuditSummaryOut


class OverrideRecordOut(BaseModel):
    reason: str
    by: str
    created_at: str
    carried: bool = Field(description="Accepted on an earlier identical report of the same subject.")


class AuditDetailOut(BaseModel):
    project_id: uuid.UUID | None
    project_title: str
    project_state: str
    channel_name: str
    auditor_agent: str
    report: AuditOut
    accepted: OverrideRecordOut | None
    min_reason: int = overrides.MIN_REASON


class ProjectAuditsOut(BaseModel):
    project_id: uuid.UUID
    project_state: str
    latest: list[AuditOut]
    history: list[AuditRowOut]


class OverrideIn(BaseModel):
    reason: str = Field(min_length=overrides.MIN_REASON, max_length=500, description="Why it is fine (≥ 20).")

    @field_validator("reason")
    @classmethod
    def _long_enough(cls, value: str) -> str:
        if len(value.strip()) < overrides.MIN_REASON:
            raise ValueError(f"Write at least {overrides.MIN_REASON} characters.")
        return value.strip()


def _row(db: Session, r: AuditReport, project: VideoProject | None, channel: Channel | None) -> AuditRowOut:
    return AuditRowOut(
        id=r.id, project_id=r.project_id, project_title=project.working_title if project else "",
        project_state=project.state if project else "", channel_id=r.channel_id,
        channel_name=channel.name if channel else "", audit_type=r.audit_type,
        result=r.result, score=float(r.score), critical=r.critical,
        overridden=overrides.is_overridden(db, r), created_at=r.created_at.isoformat(),
    )  # fmt: skip


def _summary(db: Session, now: datetime, channel_id: uuid.UUID | None = None) -> AuditSummaryOut:
    """The three tiles; for one channel when the page follows the channel picker (owner, 2026-12-28)."""
    since = now - timedelta(days=30)
    blocked = select(func.count()).where(VideoProject.state == "BLOCKED", VideoProject.deleted_at.is_(None))
    warnings = select(func.count()).where(AuditReport.result == "WARNING", AuditReport.created_at >= since)
    overridden = select(func.count()).where(AuditOverride.created_at >= since)
    if channel_id:
        blocked = blocked.where(VideoProject.channel_id == channel_id)
        warnings = warnings.where(AuditReport.channel_id == channel_id)
        overridden = overridden.where(
            AuditOverride.audit_report_id.in_(
                select(AuditReport.id).where(AuditReport.channel_id == channel_id)
            )
        )
    return AuditSummaryOut(
        blocked=db.scalar(blocked) or 0,
        warnings_30d=db.scalar(warnings) or 0,
        overrides_30d=db.scalar(overridden) or 0,
    )


@router.get("/audits", response_model=AuditPageOut)
def list_audits(
    db: Db,
    _: AuditView,
    limit: Limit = None,
    cursor: ReportCursor = None,
    result: Result | None = None,
    audit_type: Kind | None = None,
    channel_id: uuid.UUID | None = None,
    critical: bool | None = None,
) -> AuditPageOut:
    n = clamp_limit(limit)
    stmt = (
        select(AuditReport, VideoProject, Channel)
        .outerjoin(VideoProject, VideoProject.id == AuditReport.project_id)
        .outerjoin(Channel, Channel.id == AuditReport.channel_id)
        .where(AuditReport.audit_type.in_(overrides.KINDS))
        .order_by(AuditReport.id.desc())
    )
    if result:
        stmt = stmt.where(AuditReport.result == result)
    if audit_type:
        stmt = stmt.where(AuditReport.audit_type == audit_type)
    if channel_id:
        stmt = stmt.where(AuditReport.channel_id == channel_id)
    if critical is not None:
        stmt = stmt.where(AuditReport.critical.is_(critical))
    if cursor:
        stmt = stmt.where(AuditReport.id < uuid.UUID(int=int(cursor[1:])))
    rows = db.execute(stmt.limit(n + 1)).all()
    more = len(rows) > n
    rows = rows[:n]
    return AuditPageOut(
        items=[_row(db, r, p, c) for r, p, c in rows],
        next_cursor=f"c{rows[-1][0].id.int}" if more and rows else None,
        summary=_summary(db, datetime.now(UTC), channel_id),
    )


def _report(db: Session, report_id: uuid.UUID) -> AuditReport:
    row = db.get(AuditReport, report_id)
    if row is None or row.project_id is None or row.audit_type not in overrides.KINDS:
        raise not_found("No such audit report.")
    return row


def _detail(db: Session, row: AuditReport) -> AuditDetailOut:
    project = db.get_one(VideoProject, row.project_id)
    channel = db.get(Channel, row.channel_id) if row.channel_id else None
    accepted = overrides.acceptance(db, row)
    who = db.get(User, accepted.override.overridden_by) if accepted else None
    return AuditDetailOut(
        project_id=row.project_id, project_title=project.working_title, project_state=project.state,
        channel_name=channel.name if channel else "", auditor_agent=row.auditor_agent,
        report=audit_out(db, row, project),
        accepted=OverrideRecordOut(
            reason=accepted.override.reason, by=who.display_name if who else "the owner",
            created_at=accepted.override.created_at.isoformat(), carried=accepted.carried,
        ) if accepted else None,
    )  # fmt: skip


@router.get("/audit-reports/{report_id}", response_model=AuditDetailOut)
def get_report(report_id: uuid.UUID, db: Db, _: AuditView) -> AuditDetailOut:
    return _detail(db, _report(db, report_id))


@router.get("/projects/{project_id}/audits", response_model=ProjectAuditsOut)
def project_audits(project_id: uuid.UUID, db: Db, _: AuditView) -> ProjectAuditsOut:
    project = _project(db, project_id)
    channel = db.get(Channel, project.channel_id)
    history = db.scalars(
        select(AuditReport)
        .where(AuditReport.project_id == project.id, AuditReport.audit_type.in_(overrides.KINDS))
        .order_by(AuditReport.id.desc())
        .limit(100)
    ).all()
    return ProjectAuditsOut(
        project_id=project.id,
        project_state=project.state,
        latest=[audit_out(db, r, project) for r in overrides.latest(db, project).values()],
        history=[_row(db, r, project, channel) for r in history],
    )


@router.post("/audit-reports/{report_id}/override", response_model=AuditDetailOut, responses=WRITE)
def override(report_id: uuid.UUID, body: OverrideIn, request: Request, db: Db, p: AuditOverrideP) -> Any:
    require_recent_reauth(p)
    idem = Idempotency(db, request, p.user.id, {"report": str(report_id), "reason": body.reason})
    if (replayed := idem.replay()) is not None:
        return replayed
    report = _report(db, report_id)
    try:
        row, project = overrides.override(db, report.id, user_id=p.user.id, actor=p.actor, reason=body.reason)
    except overrides.OverrideRefused as exc:
        db.rollback()
        raise ProblemError(409, "NOT_ALLOWED", "Not possible", str(exc)) from exc
    _audit(
        request, db, p, "audit.overridden", project,
        report_id=str(report.id), audit_type=report.audit_type, reason=row.reason,
        codes=sorted({str(f.get("code")) for f in report.findings or []}),
    )  # fmt: skip
    db.flush()
    db.refresh(project)
    out = _detail(db, report)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out
