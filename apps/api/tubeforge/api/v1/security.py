"""Audit & security endpoints (BACKEND_SPECIFICATION §4.18)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ValidationError
from sqlalchemy import select

from tubeforge.api.deps import Db, Principal, client_ip, request_id, require
from tubeforge.api.pagination import Cursor, Limit, Page, clamp_limit, decode_cursor, encode_cursor
from tubeforge.audit import record, verify_chain
from tubeforge.db.models import AgentRun, AuditLog, SecurityEvent
from tubeforge.queue import QUEUE_MAINTENANCE, defer_in_transaction

router = APIRouter(tags=["security"])
# Filter codes are identifiers ("auth.login", "LOGIN_FAILED"): a pattern keeps out NUL bytes and junk
# that PostgreSQL would reject with a server error (found by the contract test).
Code = Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_.:-]{1,64}$")]
SecurityView = Annotated[Principal, Depends(require("security.view"))]


class AuditLogOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_type: str
    actor_id: str
    action: str
    entity_type: str
    entity_id: str
    channel_id: uuid.UUID | None
    details: dict[str, Any]
    request_id: uuid.UUID | None
    row_hash: str


class ChainOut(BaseModel):
    ok: bool
    checked: int
    first_broken_id: int | None


class SecurityEventOut(BaseModel):
    id: int
    occurred_at: datetime
    kind: str
    severity: str
    user_id: uuid.UUID | None
    channel_id: uuid.UUID | None
    details: dict[str, Any]


@router.get("/audit-log", response_model=Page[AuditLogOut])
def audit_log(
    db: Db,
    _: SecurityView,
    limit: Limit = None,
    cursor: Cursor = None,
    action: Code = None,
    entity_type: Code = None,
) -> Page[AuditLogOut]:
    n = clamp_limit(limit)
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(n + 1)
    after = decode_cursor(cursor)
    if after is not None:
        stmt = stmt.where(AuditLog.id < after)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    rows = list(db.scalars(stmt))
    more = len(rows) > n
    rows = rows[:n]
    return Page[AuditLogOut](
        items=[AuditLogOut.model_validate(r, from_attributes=True) for r in rows],
        next_cursor=encode_cursor(rows[-1].id) if more and rows else None,
    )


@router.get("/audit-log/verify-chain", response_model=ChainOut)
def audit_verify(db: Db, _: SecurityView) -> ChainOut:
    result = verify_chain(db)
    return ChainOut(ok=result.ok, checked=result.checked, first_broken_id=result.first_broken_id)


@router.get("/security-events", response_model=Page[SecurityEventOut])
def security_events(
    db: Db,
    _: SecurityView,
    limit: Limit = None,
    cursor: Cursor = None,
    kind: Code = None,
    severity: Literal["INFO", "WARNING", "CRITICAL"] | None = None,
) -> Page[SecurityEventOut]:
    n = clamp_limit(limit)
    stmt = select(SecurityEvent).order_by(SecurityEvent.id.desc()).limit(n + 1)
    after = decode_cursor(cursor)
    if after is not None:
        stmt = stmt.where(SecurityEvent.id < after)
    if kind:
        stmt = stmt.where(SecurityEvent.kind == kind)
    if severity:
        stmt = stmt.where(SecurityEvent.severity == severity)
    rows = list(db.scalars(stmt))
    more = len(rows) > n
    rows = rows[:n]
    return Page[SecurityEventOut](
        items=[SecurityEventOut.model_validate(r, from_attributes=True) for r in rows],
        next_cursor=encode_cursor(rows[-1].id) if more and rows else None,
    )


# ---------------------------------------------------------------------------------------------
# Security posture (A30, daily) and system audit (A31, hourly) — Phase 11 step E.
# The API never imports the auditors (ADR-0040): it reads the reports they leave in agent_runs and
# starts them by job name.

A30 = "A30_SECURITY_AUDITOR"
A31 = "A31_SYSTEM_AUDITOR"


class PostureCheckOut(BaseModel):
    code: str
    status: Literal["OK", "WARN", "FAIL", "INFO"]
    title: str
    detail: str
    fix: str = ""


class PostureReportOut(BaseModel):
    generated_at: datetime
    worst: Literal["OK", "WARN", "FAIL"]
    checks: list[PostureCheckOut]


class AnomalyOut(BaseModel):
    code: str
    severity: Literal["WARNING", "CRITICAL"]
    subject: str
    detail: str


class SystemReportOut(BaseModel):
    generated_at: datetime
    agents_checked: int
    jobs_running: int
    chain_ok: bool
    chain_checked: int
    anomalies: list[AnomalyOut]


class PostureOut(BaseModel):
    security: PostureReportOut | None
    system: SystemReportOut | None


class PostureRunOut(BaseModel):
    queued: list[str]


def _latest[M: BaseModel](db: Db, code: str, model: type[M]) -> M | None:
    output = db.scalar(
        select(AgentRun.output)
        .where(AgentRun.agent_code == code, AgentRun.status == "SUCCEEDED")
        .order_by(AgentRun.started_at.desc())
        .limit(1)
    )
    if not output:
        return None
    try:
        return model.model_validate(output)
    except ValidationError:
        return None  # an older report shape: the next run replaces it


@router.get("/security/posture", response_model=PostureOut)
def security_posture(db: Db, _: SecurityView) -> PostureOut:
    """The latest A30 security posture and A31 system audit (None until each has run once)."""
    return PostureOut(security=_latest(db, A30, PostureReportOut), system=_latest(db, A31, SystemReportOut))


@router.post("/security/posture/run", response_model=PostureRunOut, status_code=202)
def run_security_posture(request: Request, db: Db, p: SecurityView) -> PostureRunOut:
    """Run both checks now. They only read and report; a waiting run is not queued twice."""
    stamp = int(datetime.now().timestamp())
    queued = []
    for job in ("a30.posture", "a31.system_scan"):
        if defer_in_transaction(
            db, job, queue=QUEUE_MAINTENANCE, args={"timestamp": stamp}, queueing_lock=f"posture:{job}"
        ):
            queued.append(job)
    record(
        db,
        actor=p.actor,
        action="security.posture_run",
        entity_type="security",
        entity_id="posture",
        request_id=request_id(request),
        ip=client_ip(request),
    )
    db.commit()
    return PostureRunOut(queued=queued)


# ------------------------------------------------------------------ weekly health report (Phase 16 B)
class HealthLineOut(BaseModel):
    key: str
    label: str
    value: str
    target: str
    status: Literal["OK", "WARN", "BAD", "NONE"]
    detail: str


class HealthReportOut(BaseModel):
    start: datetime
    end: datetime
    days: int
    lines: list[HealthLineOut]
    test_uploads: int


@router.get("/health-report", response_model=HealthReportOut)
def health_report(
    request: Request, db: Db, _: SecurityView, days: Annotated[int, Query(ge=1, le=90)] = 7
) -> HealthReportOut:
    """PRD §8's success numbers for the last ``days`` days (7 = the weekly report, 30 = the launch review).

    Worked out from stored data each time; test-channel uploads are counted on their own."""
    from tubeforge import health_report as hr

    report = hr.build(db, days=days, data_dir=request.app.state.settings.resolved_data_dir)
    return HealthReportOut(
        start=report.start,
        end=report.end,
        days=report.days,
        lines=[HealthLineOut(**vars(line)) for line in report.lines],
        test_uploads=report.test_uploads,
    )
