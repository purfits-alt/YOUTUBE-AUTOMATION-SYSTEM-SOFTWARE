"""Caption & Subtitle Manager (page 18, Phase 10 step C, A20).

- ``GET /projects/{id}/captions``: the tracks (one per language) with their cues, the rule check and
  the sync check against the voice.
- ``POST /projects/{id}/captions/generate``: make the captions again from the script (A20).
- ``PUT /captions/{id}``: the owner's edited cues, checked the same way: a broken rule answers 422 with
  the caption number and the reason; otherwise a new version, marked as read by the owner.
- ``POST /captions/{id}/review``: the owner has read the captions as they are (required for Urdu).
- ``GET /captions/{id}/file?format=srt|vtt``: download.

Only the channel's own language is made; translations are not built. Nothing is sent to YouTube until
the upload (Phase 12).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from tubeforge_agents import captions as jobs
from tubeforge_agents.storyboard import _language

from tubeforge.api.deps import Db
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.pipeline import JobProgressOut
from tubeforge.api.v1.projects import Edit, QueuedOut, View, _audit, _project
from tubeforge.api.v1.thumbnails import _why_not
from tubeforge.api.v1.voice import _recent_job
from tubeforge.content import captions as cap
from tubeforge.db.models import CaptionTrack, Channel, JobProgress, VideoProject
from tubeforge.orchestrator import engine
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["captions"])
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_NOW / NOT_ALLOWED / EMERGENCY_STOP"),
    422: problem_doc("CAPTION_RULES (errors[] names each caption) / VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}


class CueIO(BaseModel):
    start_s: Annotated[float, Field(ge=0, le=86_400)]
    end_s: Annotated[float, Field(ge=0, le=86_400)]
    text: Annotated[str, Field(max_length=500)]


class CaptionIssueOut(BaseModel):
    cue: int = Field(description="Caption number (1-based); 0 means the whole track.")
    level: Literal["ERROR", "WARN"]
    code: str
    message: str


class SyncFailOut(BaseModel):
    cue: int
    scene: int | None
    code: str = Field(description="OFFSET (too far from the voice), SILENCE (nobody speaks), MISSING.")
    offset_ms: int | None
    message: str


class SyncOut(BaseModel):
    status: Literal["PASS", "FAIL", "NOT_MEASURED"]
    tolerance_ms: int
    max_offset_ms: int
    checked: int
    failed: list[SyncFailOut]


class CaptionTrackOut(BaseModel):
    id: uuid.UUID
    language: str
    rtl: bool
    format: Literal["SRT", "VTT"]
    method: Literal["SCRIPT_ALIGNED", "TRANSCRIBED", "OWNER_EDITED"]
    version: int
    owner_reviewed: bool
    needs_review: bool = Field(description="The owner must read this language before upload (Urdu).")
    stale: bool = Field(description="Timed on an earlier final video; make them again.")
    sync: SyncOut | None
    issues: list[CaptionIssueOut]
    cues: list[CueIO]
    srt_url: str
    vtt_url: str
    updated_at: datetime


class CaptionLimitsOut(BaseModel):
    line_max: int = cap.LINE_MAX
    lines_max: int = cap.LINES_MAX
    cue_min_s: float = cap.CUE_MIN_S
    cue_max_s: float = cap.CUE_MAX_S
    chars_per_s_max: float = cap.CPS_MAX
    sync_tolerance_ms: int = round(cap.SYNC_TOLERANCE_S * 1000)


class CaptionsOut(BaseModel):
    project_id: uuid.UUID
    project_state: str
    format: str
    working_title: str
    language: str = Field(description="The channel's content language: the captions' language.")
    duration_s: float | None
    can_generate: bool
    why_not: str | None
    editable: bool
    tracks: list[CaptionTrackOut]
    limits: CaptionLimitsOut
    job: JobProgressOut | None


class CaptionsGenerateIn(BaseModel):
    languages: Annotated[list[str], Field(max_length=1)] = Field(
        default=[], description="Empty or the channel's language; translations are not made yet."
    )


class CaptionsIn(BaseModel):
    base_version: int = Field(ge=1, description="The version you edited; a newer one answers 409.")
    cues: Annotated[list[CueIO], Field(max_length=cap.CUES_MAX)]


class ReviewIn(BaseModel):
    base_version: int = Field(ge=1)


def track_out(db: Session, row: CaptionTrack, project: VideoProject, data_dir: Any) -> CaptionTrackOut:
    cues = jobs.cues_of(data_dir, db, row)
    sync = row.sync_check or None
    return CaptionTrackOut(
        id=row.id, language=row.language, rtl=row.language in cap.RTL_LANGUAGES,
        format=row.format,
        method=row.method,
        version=row.version, owner_reviewed=row.owner_reviewed, needs_review=jobs.needs_review(row.language),
        stale=bool(project.final_render_job_id and row.render_job_id != project.final_render_job_id),
        sync=SyncOut(
            status=sync.get("status", "NOT_MEASURED"), tolerance_ms=int(sync.get("tolerance_ms") or 200),
            max_offset_ms=int(sync.get("max_offset_ms") or 0), checked=int(sync.get("checked") or 0),
            failed=[SyncFailOut(**f) for f in sync.get("failed") or []],
        ) if sync else None,
        issues=[CaptionIssueOut(**i) for i in jobs.view_issues(row)],
        cues=[CueIO(start_s=c.start_s, end_s=c.end_s, text=c.text) for c in cues],
        srt_url=f"/api/v1/captions/{row.id}/file?format=srt",
        vtt_url=f"/api/v1/captions/{row.id}/file?format=vtt",
        updated_at=row.updated_at,
    )  # fmt: skip


def _view(db: Session, request: Request, project: VideoProject) -> CaptionsOut:
    why = _why_not(project)
    channel = db.get_one(Channel, project.channel_id)
    rows = jobs.tracks_of(db, project.id)
    data_dir = request.app.state.settings.resolved_data_dir
    duration = next((float((r.notes or {}).get("duration_s") or 0) for r in rows), 0.0)
    return CaptionsOut(
        project_id=project.id, project_state=project.state, format=project.format,
        working_title=project.working_title, language=_language(channel), duration_s=duration or None,
        can_generate=why is None, why_not=why.replace("Thumbnails are", "Captions are") if why else None,
        editable=bool(rows) and project.state in ("PACKAGING", "BLOCKED"),
        tracks=[track_out(db, r, project, data_dir) for r in rows], limits=CaptionLimitsOut(),
        job=_recent_job(db, JobProgress.entity_id == project.id, (jobs.JOB,)),
    )  # fmt: skip


def _track(db: Session, caption_id: uuid.UUID) -> tuple[CaptionTrack, VideoProject]:
    row = db.get(CaptionTrack, caption_id)
    if row is None:
        raise not_found("caption track")
    return row, _project(db, row.project_id, lock=True)


@router.get("/projects/{project_id}/captions", response_model=CaptionsOut)
def get_captions(project_id: uuid.UUID, request: Request, db: Db, p: View) -> CaptionsOut:
    return _view(db, request, _project(db, project_id))


@router.post(
    "/projects/{project_id}/captions/generate", response_model=QueuedOut, status_code=202, responses=WRITE
)
def generate(project_id: uuid.UUID, body: CaptionsGenerateIn, request: Request, db: Db, p: Edit) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    why = _why_not(project)
    if why:
        raise ProblemError(409, "NOT_NOW", "Not now", why.replace("Thumbnails are", "Captions are"))
    language = _language(db.get_one(Channel, project.channel_id))
    if any(x != language for x in body.languages):
        raise ProblemError(
            409,
            "NOT_NOW",
            "Not yet",
            f"Captions are made in the channel's language ({language}) only for now.",
        )
    if engine.emergency_stop_active(db):
        raise ProblemError(409, "EMERGENCY_STOP", "Emergency Stop is on", "Clear Emergency Stop first.")
    job = defer_in_transaction(db, jobs.JOB, queue="heavy", args={"project_id": str(project.id)})
    _audit(request, db, p, "captions.requested", project, language=language)
    out = QueuedOut(job_id=job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.put("/captions/{caption_id}", response_model=CaptionsOut, status_code=201, responses=WRITE)
def save(caption_id: uuid.UUID, body: CaptionsIn, request: Request, db: Db, p: Edit) -> Any:
    idem = Idempotency(db, request, p.user.id, {"caption": str(caption_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    row, project = _track(db, caption_id)
    try:
        result = jobs.save_track(
            db, request.app.state.settings.resolved_data_dir, project, row, base_version=body.base_version,
            cues=[cap.Cue(c.start_s, c.end_s, c.text) for c in body.cues], user_id=p.user.id,
        )  # fmt: skip
    except jobs.InvalidTrackError as exc:
        db.rollback()
        errors = [i for i in exc.issues if i.level == "ERROR"]
        raise ProblemError(
            422, "CAPTION_RULES", "Fix these first", errors[0].message if len(errors) == 1 else
            f"{len(errors)} captions break a rule; each is marked.",
            errors=[
                {"field": f"cue.{i.cue}", "cue": i.cue, "code": i.code, "message": i.message} for i in errors
            ],
        ) from exc  # fmt: skip
    except jobs.NotAllowedError as exc:
        db.rollback()
        raise ProblemError(409, "NOT_ALLOWED", "Not possible", str(exc)) from exc
    _audit(
        request, db, p, "captions.saved", project, language=row.language, version=result.track.version,
        cues=len(result.cues), sync=result.sync.status,
    )  # fmt: skip
    out = _view(db, request, project)
    idem.store(201, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post("/captions/{caption_id}/review", response_model=CaptionsOut, responses=WRITE)
def review(caption_id: uuid.UUID, body: ReviewIn, request: Request, db: Db, p: Edit) -> Any:
    idem = Idempotency(db, request, p.user.id, {"caption": str(caption_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    row, project = _track(db, caption_id)
    try:
        jobs.mark_reviewed(db, project, row, base_version=body.base_version)
    except jobs.NotAllowedError as exc:
        db.rollback()
        raise ProblemError(409, "NOT_ALLOWED", "Not possible", str(exc)) from exc
    _audit(request, db, p, "captions.reviewed", project, language=row.language, version=row.version)
    out = _view(db, request, project)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


@router.get(
    "/captions/{caption_id}/file",
    response_class=Response,
    responses={200: {"content": {"application/x-subrip": {}, "text/vtt": {}}}},
)
def download(
    caption_id: uuid.UUID,
    request: Request,
    db: Db,
    p: View,
    format: Annotated[Literal["srt", "vtt"], Query()] = "srt",
) -> Response:
    row = db.get(CaptionTrack, caption_id)
    if row is None:
        raise not_found("caption track")
    project = _project(db, row.project_id)
    cues = jobs.cues_of(request.app.state.settings.resolved_data_dir, db, row)
    text = cap.to_vtt(cues) if format == "vtt" else cap.to_srt(cues)
    name = f"captions-{project.id}-{row.language}-v{row.version}.{format}"
    return Response(
        content=text.encode("utf-8"),
        media_type="text/vtt; charset=utf-8" if format == "vtt" else "application/x-subrip; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
