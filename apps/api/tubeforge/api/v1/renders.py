"""Renders (Phase 9 step B): the preview (proxy) of a cut and the final video.

- ``GET /projects/{id}/renders``: this project's renders, newest first.
- ``POST /projects/{id}/renders``: render a preview of the latest cut again (``PROXY``), or the
  final video while the project is ``RENDERING`` (``FINAL``; normally queued by *Approve the cut*).
- ``GET /renders``: every render (the Render Manager), optionally only the active ones.
- ``GET /renders/{id}``: one render with its quality report (A23 findings) and any override.
- ``POST /renders/{id}/commands/{cancel|retry|start-now}``: stop a render, render it again, or start
  a final render now instead of in the night window.
- ``DELETE /renders/{id}`` (owner request 2026-12-27): delete an old render; its video file leaves the
  disk. The project's final video, the preview waiting for review and a running render are kept.
- ``POST /renders/{id}/override`` (step D): the owner accepts the WARNING findings of a failed quality
  check with a reason (≥ 20 characters, password again); the project moves on to packaging. Critical
  findings (a broken file, no sound, a Short too long or the wrong shape) can never be accepted.

The finished file is a media asset (``output_asset_id``): play or download it with
``GET /assets/{id}/download``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_agents import rendering
from tubeforge_agents.assembly import EDIT_STATES

from tubeforge.api.deps import Db, require_recent_reauth
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.channels import rejected
from tubeforge.api.v1.projects import Approve, Edit, View, _audit, _project
from tubeforge.content import timeline as tlm
from tubeforge.db.models import AuditReport, RenderJob, TimelineVersion, VideoProject
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.engine import TransitionRejected

router = APIRouter(tags=["renders"])
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_NOW / NO_TIMELINE / INVALID_TRANSITION / EMERGENCY_STOP"),
    422: problem_doc("VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}
RenderCommand = Literal["cancel", "retry", "start-now"]


class FindingOut(BaseModel):
    code: str
    severity: str = Field(description="INFO, WARNING (can be accepted with a reason) or CRITICAL (never).")
    message: str
    evidence: str
    remediation: str
    auto_fixable: bool
    overridable: bool


class OverrideOut(BaseModel):
    id: uuid.UUID
    reason: str
    created_at: datetime


class QualityOut(BaseModel):
    report_id: uuid.UUID
    result: str = Field(description="PASSED, WARNING or FAILED (A23).")
    score: float
    critical: bool
    findings: list[FindingOut]
    overrides: list[OverrideOut]
    can_override: bool
    override_blocked: str | None = Field(description="Why the findings cannot be accepted now.")
    created_at: datetime


class RenderOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    kind: str = Field(description="PROXY (the preview for your review) or FINAL (the video to publish).")
    state: str
    timeline_version: int | None
    width: int
    height: int
    segments_total: int
    segments_done: int
    attempt: int
    start_now: bool
    output_asset_id: uuid.UUID | None
    qc_report: dict[str, Any] | None
    quality: QualityOut | None = Field(description="A23's report (final videos only).")
    project_title: str
    video_url: str | None = Field(description="Play or download the rendered file.")
    error_detail: str | None = Field(description="Why it failed, or what it is waiting for.")
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    allowed_commands: list[RenderCommand]
    editor_name: str | None = Field(
        default=None, description="Edited in this external app (ADR-0021); None: rendered by TubeForge."
    )
    is_master: bool = Field(default=False, description="The project's final video right now.")
    can_delete: bool = Field(default=False, description="The owner may delete this old render.")
    delete_blocked: str | None = Field(default=None, description="Why this render is kept.")


class RenderIn(BaseModel):
    kind: Literal["PROXY", "FINAL"] = "PROXY"
    start_now: bool = False


class OverrideIn(BaseModel):
    reason: str = Field(min_length=20, max_length=1000, description="Why the video is fine as it is.")


class RenderQueuedOut(BaseModel):
    render: RenderOut
    job_id: int | None


def _commands(job: RenderJob) -> list[RenderCommand]:
    out: list[RenderCommand] = []
    if job.state in rendering.ACTIVE:
        out.append("cancel")
    external = bool(job.preset.get("external"))  # an external edit is never re-rendered here
    if not external and (job.state in rendering.REDO or job.state in ("QUEUED", "WAITING_RESOURCES")):
        out.append("retry")
    if (
        job.kind == "FINAL"
        and job.state in ("QUEUED", "WAITING_RESOURCES")
        and not job.preset.get("start_now")
    ):
        out.append("start-now")
    return out


def _quality(db: Session, job: RenderJob, project: VideoProject) -> QualityOut | None:
    report: AuditReport | None = rendering.quality_report(db, job)
    if report is None:
        return None
    blocked = rendering.override_problem(db, job, project)
    return QualityOut(
        report_id=report.id, result=report.result, score=float(report.score), critical=report.critical,
        findings=[
            FindingOut(
                code=str(f.get("code", "")), severity=str(f.get("severity", "INFO")),
                message=str(f.get("message", "")), evidence=str(f.get("evidence", "")),
                remediation=str(f.get("remediation", "")), auto_fixable=bool(f.get("auto_fixable")),
                overridable=bool(f.get("overridable")),
            )
            for f in report.findings
        ],
        overrides=[
            OverrideOut(id=o.id, reason=o.reason, created_at=o.created_at)
            for o in rendering.overrides(db, report)
        ],
        can_override=blocked is None, override_blocked=blocked, created_at=report.created_at,
    )  # fmt: skip


def render_out(db: Session, job: RenderJob) -> RenderOut:
    version = db.get(TimelineVersion, job.timeline_version_id)
    project = db.get_one(VideoProject, job.project_id)
    preset = job.preset or {}
    blocked = rendering.delete_problem(db, job, project)
    return RenderOut(
        id=job.id, project_id=job.project_id, kind=job.kind, state=job.state,
        timeline_version=version.version if version else None, width=int(preset.get("width", 0)),
        height=int(preset.get("height", 0)), segments_total=job.segments_total,
        segments_done=job.segments_done,
        attempt=job.attempt, start_now=bool(preset.get("start_now")), output_asset_id=job.output_asset_id,
        qc_report=job.qc_report, quality=_quality(db, job, project), project_title=project.working_title,
        video_url=f"/api/v1/assets/{job.output_asset_id}/download" if job.output_asset_id else None,
        error_detail=job.error_detail, created_at=job.created_at,
        started_at=job.started_at, finished_at=job.finished_at, allowed_commands=_commands(job),
        editor_name=(preset.get("external") or {}).get("editor_name"),
        is_master=job.kind == "FINAL" and project.final_render_job_id == job.id,
        can_delete=blocked is None, delete_blocked=blocked,
    )  # fmt: skip


def _job(db: Session, render_id: uuid.UUID, *, lock: bool = False) -> RenderJob:
    job = db.get(RenderJob, render_id, with_for_update=lock)
    if job is None:
        raise not_found("No such render.")
    return job


@router.get("/projects/{project_id}/renders", response_model=list[RenderOut])
def project_renders(project_id: uuid.UUID, db: Db, p: View) -> list[RenderOut]:
    _project(db, project_id)
    rows = db.scalars(
        select(RenderJob)
        .where(RenderJob.project_id == project_id, RenderJob.deleted_at.is_(None))
        .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
        .limit(50)
    )
    return [render_out(db, r) for r in rows]


@router.get("/renders", response_model=list[RenderOut])
def list_renders(
    db: Db,
    p: View,
    active: Annotated[bool, Query(description="Only renders still running or waiting.")] = False,
    channel_id: Annotated[
        uuid.UUID | None, Query(description="Only this channel's renders (picked in the top bar).")
    ] = None,
) -> list[RenderOut]:
    stmt = (
        select(RenderJob)
        .where(RenderJob.deleted_at.is_(None))
        .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
        .limit(100)
    )
    if active:
        stmt = stmt.where(RenderJob.state.in_(rendering.ACTIVE))
    if channel_id is not None:
        stmt = stmt.where(RenderJob.channel_id == channel_id)
    return [render_out(db, r) for r in db.scalars(stmt)]


@router.get("/renders/{render_id}", response_model=RenderOut)
def get_render(render_id: uuid.UUID, db: Db, p: View) -> RenderOut:
    return render_out(db, _job(db, render_id))


@router.post(
    "/projects/{project_id}/renders", response_model=RenderQueuedOut, status_code=202, responses=WRITE
)
def post_render(
    project_id: uuid.UUID, body: RenderIn, request: Request, response: Response, db: Db, p: Edit
) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project: VideoProject = _project(db, project_id, lock=True)
    if body.kind == "PROXY" and project.state not in EDIT_STATES:
        raise ProblemError(
            409, "NOT_NOW", "Not now", "A preview is made while the cut is being assembled or reviewed."
        )
    if body.kind == "FINAL" and project.state != "RENDERING":
        raise ProblemError(
            409, "NOT_NOW", "Not now", "Approve the cut first; the final video is rendered after that."
        )
    if tlm.latest(db, project.id) is None:
        raise ProblemError(409, "NO_TIMELINE", "No cut yet", "Assemble the video first.")
    if engine.emergency_stop_active(db):
        raise ProblemError(409, "EMERGENCY_STOP", "Emergency Stop is on", "Clear Emergency Stop first.")
    job, queued = rendering.request_render(db, project, body.kind, start_now=body.start_now)
    _audit(request, db, p, "render.requested", project, render_id=str(job.id), kind=body.kind)
    out = RenderQueuedOut(render=render_out(db, job), job_id=queued)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post("/renders/{render_id}/commands/{cmd}", response_model=RenderQueuedOut, responses=WRITE)
def render_command(render_id: uuid.UUID, cmd: RenderCommand, request: Request, db: Db, p: Edit) -> Any:
    idem = Idempotency(db, request, p.user.id, {"render": str(render_id), "cmd": cmd})
    if (replayed := idem.replay()) is not None:
        return replayed
    job = _job(db, render_id, lock=True)
    project = _project(db, job.project_id)
    if cmd not in _commands(job):
        raise ProblemError(409, "NOT_NOW", "Not now", f"This render is {job.state}; {cmd} is not possible.")
    queued: int | None = None
    if cmd == "cancel":
        try:
            engine.transition(db, rendering.RENDER, job.id, "cancel", actor=p.actor, reason="owner cancelled")
        except TransitionRejected as exc:
            db.rollback()
            raise rejected(exc) from exc
    elif cmd == "start-now":
        if engine.emergency_stop_active(db):
            raise ProblemError(409, "EMERGENCY_STOP", "Emergency Stop is on", "Clear Emergency Stop first.")
        queued = rendering.start_now(db, job)
    else:
        if engine.emergency_stop_active(db):
            raise ProblemError(409, "EMERGENCY_STOP", "Emergency Stop is on", "Clear Emergency Stop first.")
        if job.kind == "FINAL" and project.state != "RENDERING":
            raise ProblemError(
                409,
                "NOT_NOW",
                "Not now",
                "Resume the project (Retry on the project) to render the final video.",
            )
        job, queued = rendering.retry(db, job)
    db.flush()
    _audit(request, db, p, f"render.{cmd}", project, render_id=str(job.id))
    out = RenderQueuedOut(render=render_out(db, job), job_id=queued)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


class DeletedOut(BaseModel):
    id: uuid.UUID
    freed_bytes: int = Field(description="Disk space given back.")


@router.delete(
    "/renders/{render_id}", response_model=DeletedOut, responses={409: problem_doc("NOT_DELETABLE")}
)
def delete_render(render_id: uuid.UUID, request: Request, db: Db, p: Edit) -> DeletedOut:
    """Delete an old render you no longer need (its video file is removed from the disk)."""
    job = _job(db, render_id, lock=True)
    project = _project(db, job.project_id, lock=True)
    data_dir: Path = request.app.state.settings.resolved_data_dir
    try:
        freed = rendering.delete_render(db, data_dir, job, project, datetime.now(UTC))
    except rendering.NotAllowedError as exc:
        db.rollback()
        raise ProblemError(409, "NOT_DELETABLE", "Kept", str(exc)) from exc
    _audit(request, db, p, "render.deleted", project, render_id=str(job.id), kind=job.kind,
           freed_bytes=freed)  # fmt: skip
    db.commit()
    return DeletedOut(id=job.id, freed_bytes=freed)


@router.post(
    "/renders/{render_id}/override",
    response_model=RenderOut,
    responses={**WRITE, 403: problem_doc("REAUTH_REQUIRED")},
)
def override_render(render_id: uuid.UUID, body: OverrideIn, request: Request, db: Db, p: Approve) -> Any:
    """Accept the WARNING findings of a failed quality check; the project goes on to packaging."""
    require_recent_reauth(p)
    idem = Idempotency(db, request, p.user.id, {"render": str(render_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    job = _job(db, render_id, lock=True)
    project = _project(db, job.project_id)
    try:
        row = rendering.override_quality(db, job, user_id=p.user.id, actor=p.actor, reason=body.reason)
    except rendering.NotAllowedError as exc:
        db.rollback()
        raise ProblemError(409, "NOT_OVERRIDABLE", "Cannot accept", str(exc)) from exc
    except TransitionRejected as exc:
        db.rollback()
        raise rejected(exc) from exc
    db.flush()
    _audit(request, db, p, "render.quality_override", project, render_id=str(job.id), override_id=str(row.id))
    out = render_out(db, job)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out
