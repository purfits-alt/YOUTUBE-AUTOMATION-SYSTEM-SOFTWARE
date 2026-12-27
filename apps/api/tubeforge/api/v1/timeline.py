"""Video Studio timeline (Phase 9 step A): the rough cut as timeline JSON v1 (VIDEO_PRODUCTION_SPEC §3).

- ``GET /projects/{id}/timeline``: the latest version, its scenes in order, any problems, whether it
  can be edited, and the assemble/edit job that is running (if any).
- ``GET /projects/{id}/timeline/versions`` and ``…/versions/{n}``: every saved cut (never changed).
- ``POST /projects/{id}/timeline/edits``: the owner's edit operations on a given version → a new
  version (``412`` if the cut changed meanwhile, ``422`` if an edit is not possible).
- ``POST /projects/{id}/timeline/instruction``: a plain-language instruction for A17 (job
  ``content.edit``), which proposes the same edit operations; code checks them.

Assembling again uses the project command ``retry-assembly``. A cut being reviewed goes back to
assembly when it is edited, so the owner always approves exactly what will be rendered.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_agents.assembly import EDIT_STATES, apply_sounds, edit, scene_texts

from tubeforge.api.deps import Db
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.pipeline import JobProgressOut
from tubeforge.api.v1.projects import Edit, QueuedOut, View, _audit, _project
from tubeforge.api.v1.voice import _recent_job
from tubeforge.content import timeline as tlm
from tubeforge.db.models import Channel, JobProgress, TimelineVersion, VideoProject
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.engine import TransitionRejected
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["timeline"])
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_EDITABLE / NO_TIMELINE"),
    412: problem_doc("VERSION_CONFLICT: the cut changed meanwhile"),
    422: problem_doc("EDIT_INVALID / VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}
JOBS = ("content.assemble", "content.edit", "content.shots")


class TimelineProblemOut(BaseModel):
    code: str
    message: str
    clip_id: str | None


class TimelineSceneOut(BaseModel):
    clip_id: str
    position: int
    start_s: float
    duration_s: float
    kind: str = Field(description="picture (a still with a slow move) or video (a moving clip).")
    shots: int = Field(description="How many pictures or clips the scene shows in turn (gap G7).")
    transition: str
    motion: str
    narration_s: float
    narration_clip_id: str | None
    overlay_text: str
    narration: str


class TimelineVersionOut(BaseModel):
    version: int
    content_sha256: str
    created_by_type: str
    created_by_id: str
    created_at: datetime
    duration_s: float
    note: str


class TimelineOut(BaseModel):
    project_id: uuid.UUID
    project_state: str
    format: str
    editable: bool
    current: TimelineVersionOut | None = Field(description="None until the first cut is assembled.")
    timeline: dict[str, Any] | None = Field(description="Timeline JSON v1 of the current version.")
    scenes: list[TimelineSceneOut]
    problems: list[TimelineProblemOut]
    job: JobProgressOut | None


class TimelineEditsIn(BaseModel):
    base_version: Annotated[int, Field(ge=1)]
    ops: list[dict[str, Any]] = Field(min_length=1, max_length=50, description="Edit operations (see A17).")
    note: str = Field(default="", max_length=300)


class TimelineShotsIn(BaseModel):
    base_version: Annotated[int, Field(ge=1)]


class TimelineInstructionIn(BaseModel):
    base_version: Annotated[int, Field(ge=1)]
    instruction: Annotated[str, Field(min_length=3, max_length=1000)]


def _version_out(row: TimelineVersion) -> TimelineVersionOut:
    tl = row.timeline
    return TimelineVersionOut(
        version=row.version, content_sha256=row.content_sha256, created_by_type=row.created_by_type,
        created_by_id=row.created_by_id, created_at=row.created_at, duration_s=float(tl.get("duration_s", 0)),
        note=str((tl.get("meta") or {}).get("note", "")),
    )  # fmt: skip


def timeline_out(db: Session, project: VideoProject) -> TimelineOut:
    row = tlm.latest(db, project.id)
    tl = tlm.parse(row.timeline) if row else None
    problems = tlm.check(db, tl, db.get_one(Channel, project.channel_id)) if tl else []
    return TimelineOut(
        project_id=project.id, project_state=project.state, format=project.format,
        editable=row is not None and project.state in EDIT_STATES,
        current=_version_out(row) if row else None, timeline=row.timeline if row else None,
        scenes=[TimelineSceneOut(**s) for s in tlm.summary(tl, scene_texts(db, project))] if tl else [],
        problems=[TimelineProblemOut(code=p.code, message=p.message, clip_id=p.clip_id) for p in problems],
        job=_recent_job(db, JobProgress.entity_id == project.id, JOBS),
    )  # fmt: skip


@router.get("/projects/{project_id}/timeline", response_model=TimelineOut)
def get_timeline(project_id: uuid.UUID, db: Db, p: View) -> TimelineOut:
    return timeline_out(db, _project(db, project_id))


@router.get("/projects/{project_id}/timeline/versions", response_model=list[TimelineVersionOut])
def list_versions(project_id: uuid.UUID, db: Db, p: View) -> list[TimelineVersionOut]:
    _project(db, project_id)
    rows = db.scalars(
        select(TimelineVersion)
        .where(TimelineVersion.project_id == project_id)
        .order_by(TimelineVersion.version.desc())
        .limit(100)
    )
    return [_version_out(r) for r in rows]


@router.get("/projects/{project_id}/timeline/versions/{version}", response_model=dict[str, Any])
def get_version(project_id: uuid.UUID, version: int, db: Db, p: View) -> dict[str, Any]:
    _project(db, project_id)
    row = db.scalar(
        select(TimelineVersion).where(
            TimelineVersion.project_id == project_id, TimelineVersion.version == version
        )
    )
    if row is None:
        raise not_found("No such timeline version.")
    return row.timeline


def _ready(db: Session, project_id: uuid.UUID, base_version: int) -> VideoProject:
    project = _project(db, project_id)
    db.refresh(project, with_for_update=True)
    if project.state not in EDIT_STATES:
        raise ProblemError(
            409, "NOT_EDITABLE", "Not now", f"The cut cannot be edited while the project is {project.state}."
        )
    last = tlm.latest(db, project.id)
    if last is None:
        raise ProblemError(409, "NO_TIMELINE", "No cut yet", "Assemble the video first.")
    if last.version != base_version:
        raise ProblemError(
            412, "VERSION_CONFLICT", "Changed elsewhere",
            f"Version {last.version} is the latest; reload it first.", current_version=last.version,
        )  # fmt: skip
    return project


def _back_to_assembly(db: Session, project: VideoProject, request: Request, p: Any) -> None:
    """An edit during the rough-cut review sends the cut back to assembly (a new approval is needed)."""
    if project.state != "ROUGH_CUT_REVIEW":
        return
    try:
        engine.transition(
            db, MACHINES["video_project"], project.id, "request_changes", actor=p.actor, reason="cut edited"
        )
    except TransitionRejected as exc:
        raise ProblemError(409, "NOT_EDITABLE", "Not now", str(exc)) from exc
    db.refresh(project)


def sounds_changed(db: Session, project: VideoProject, request: Request, p: Any) -> int | None:
    """The music or the sound layers changed (Phase 15S step S3): put them on the current cut.

    A new cut version and preview; a cut being reviewed goes back to assembly first. Returns the new
    version, or None when there is no cut to change yet (the next assembly uses the choice).
    """
    if tlm.latest(db, project.id) is None or project.state not in EDIT_STATES:
        return None
    _back_to_assembly(db, project, request, p)
    try:
        saved = apply_sounds(db, project, by=("USER", str(p.user.id)))
    except tlm.EditError as exc:
        db.rollback()
        raise ProblemError(422, "EDIT_INVALID", "Sound not possible", str(exc)) from exc
    return saved.version if saved is not None else None


@router.post("/projects/{project_id}/timeline/edits", response_model=TimelineOut, responses=WRITE)
def post_edits(project_id: uuid.UUID, body: TimelineEditsIn, request: Request, db: Db, p: Edit) -> Any:
    """Owner edits (trim, pause, order, transition, motion, gain, music, on-screen text) → new version."""
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _ready(db, project_id, body.base_version)
    _back_to_assembly(db, project, request, p)
    try:
        row, created = edit(
            db, project, body.base_version, body.ops, by=("USER", str(p.user.id)), note=body.note
        )
    except tlm.EditError as exc:
        db.rollback()
        raise ProblemError(422, "EDIT_INVALID", "Edit not possible", str(exc)) from exc
    _audit(
        request, db, p, "timeline.edited", project, version=row.version, ops=len(body.ops), created=created
    )
    out = timeline_out(db, project)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post(
    "/projects/{project_id}/timeline/instruction", response_model=QueuedOut, status_code=202, responses=WRITE
)
def post_instruction(
    project_id: uuid.UUID, body: TimelineInstructionIn, request: Request, db: Db, p: Edit
) -> Any:
    """A17 turns the owner's instruction into edit operations (checked by code) — a job."""
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _ready(db, project_id, body.base_version)
    _back_to_assembly(db, project, request, p)
    job = defer_in_transaction(
        db, "content.edit", queue="agents",
        args={"project_id": str(project.id), "base_version": body.base_version,
              "instruction": body.instruction.strip(), "user_id": str(p.user.id)},
    )  # fmt: skip
    _audit(request, db, p, "timeline.instruction", project, version=body.base_version)
    out = QueuedOut(job_id=job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post(
    "/projects/{project_id}/timeline/shots", response_model=QueuedOut, status_code=202, responses=WRITE
)
def post_shots(project_id: uuid.UUID, body: TimelineShotsIn, request: Request, db: Db, p: Edit) -> Any:
    """More pictures for long scenes, and captions on the picture (gap G7) — a job: free stock
    pictures for the scenes that still need them, then a new version of the current cut."""
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _ready(db, project_id, body.base_version)
    _back_to_assembly(db, project, request, p)
    job = defer_in_transaction(
        db, "content.shots", queue="heavy", args={"project_id": str(project.id), "user_id": str(p.user.id)}
    )
    _audit(request, db, p, "timeline.shots", project, version=body.base_version)
    out = QueuedOut(job_id=job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out
