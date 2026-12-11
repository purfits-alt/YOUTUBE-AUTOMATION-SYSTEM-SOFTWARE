"""Thumbnails (page 16, Phase 10 step A, THUMBNAIL_SEO_SPEC §1).

- ``GET /projects/{id}/thumbnails``: every variant (newest batch first) with its checks, the chosen one
  and the job making them.
- ``POST /projects/{id}/thumbnails/generate``: make a new batch (A18 + the composer), optionally with
  a wish for this batch ("show the chart", "no numbers").
- ``POST /projects/{id}/thumbnails``: upload your own (JPEG or PNG, up to 50 MB), checked the same way.
- ``POST /thumbnails/{id}/edit``: the same picture with your text and layout (a new variant).
- ``POST /thumbnails/{id}/select``: choose it (``content.approve``). A failed check cannot be chosen.

The files are media assets: show them with ``GET /assets/{id}/download``.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from tubeforge_agents import thumbnails as th
from tubeforge_agents.discovery import PipelineError
from tubeforge_media.thumbnail.checks import MAX_BYTES

from tubeforge.api.deps import Db
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.pipeline import JobProgressOut
from tubeforge.api.v1.projects import Approve, Edit, QueuedOut, View, _audit, _project
from tubeforge.api.v1.voice import _recent_job
from tubeforge.db.models import JobProgress, MediaAsset, Thumbnail, VideoProject
from tubeforge.orchestrator import engine
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["thumbnails"])
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_NOW / NOT_ALLOWED / EMERGENCY_STOP"),
    413: problem_doc("TOO_LARGE"),
    415: problem_doc("UNSUPPORTED_TYPE"),
    422: problem_doc("VALIDATION_ERROR / CONFIRM_OWNERSHIP / IDEMPOTENCY_MISMATCH"),
}
Layout = Literal["LEFT_TEXT", "RIGHT_TEXT", "CENTER", "SPLIT"]
Status = Literal["PASS", "WARN", "FAIL", "INFO"]


class CheckOut(BaseModel):
    code: str = Field(description="DIMENSIONS, FILE, CONTRAST, SMALL_SIZE, WORDS, FAKE_UI, NUMBERS, ...")
    status: Status
    detail: str


class ThumbnailOut(BaseModel):
    id: uuid.UUID
    batch: int
    aspect: str
    concept: str
    overlay_text: str | None
    source: str = Field(description="AGENT (A18), CODE (from your promise), OWNER (your file), EDIT.")
    layout: str | None
    base: str | None = Field(description="FRAME (a still of your video), PROCEDURAL or OWNER_PHOTO.")
    frame_time_s: float | None
    honesty_check: str
    promise_change: bool = Field(description="A18 says this text changes the approved promise.")
    checks: list[CheckOut]
    passed_checks: bool = Field(description="No check failed: it can be chosen.")
    selected: bool
    image_url: str
    width: int | None
    height: int | None
    size_bytes: int
    can_edit: bool
    created_at: datetime


class ThumbnailsOut(BaseModel):
    project_id: uuid.UUID
    project_state: str
    format: str
    working_title: str
    thumbnail_text: str = Field(description="The approved promise's thumbnail text.")
    can_generate: bool
    why_not: str | None = Field(description="Why thumbnails cannot be made now.")
    selected_id: uuid.UUID | None
    thumbnails: list[ThumbnailOut]
    job: JobProgressOut | None


class GenerateIn(BaseModel):
    instruction: str = Field(default="", max_length=300, description="A wish for this batch.")


class EditIn(BaseModel):
    overlay_text: str = Field(default="", max_length=40)
    layout: Layout = "LEFT_TEXT"


def _why_not(project: VideoProject) -> str | None:
    if project.state in ("PACKAGING", "BLOCKED"):
        return None if project.final_render_job_id else "Render the final video first."
    return "Thumbnails are made once the final video has passed its quality check (packaging)."


def thumbnail_out(db: Session, row: Thumbnail, project: VideoProject) -> ThumbnailOut:
    asset = db.get_one(MediaAsset, row.asset_id)
    design = row.design or {}
    t = design.get("frame_time_s")
    return ThumbnailOut(
        id=row.id, batch=row.batch, aspect=row.aspect, concept=row.concept, overlay_text=row.overlay_text,
        source=str(design.get("source") or "AGENT"), layout=design.get("layout"), base=design.get("base"),
        frame_time_s=float(t) if isinstance(t, (int, float)) else None,
        honesty_check=str(design.get("honesty_check") or ""),
        promise_change=bool(design.get("promise_change")),
        checks=[
            CheckOut(code=str(c.get("code", "")), status=c.get("status", "INFO"),
                     detail=str(c.get("detail", "")))
            for c in row.checks
        ],
        passed_checks=row.passed_checks, selected=row.selected,
        image_url=f"/api/v1/assets/{row.asset_id}/download", width=asset.width, height=asset.height,
        size_bytes=asset.size_bytes,
        can_edit=design.get("source") != "OWNER" and project.state in ("PACKAGING", "BLOCKED"),
        created_at=row.created_at,
    )  # fmt: skip


def _view(db: Session, project: VideoProject) -> ThumbnailsOut:
    why = _why_not(project)
    promise = project.packaging_promise or {}
    return ThumbnailsOut(
        project_id=project.id, project_state=project.state, format=project.format,
        working_title=project.working_title,
        thumbnail_text=str(promise.get("thumbnail_text_idea") or ""),
        can_generate=why is None, why_not=why, selected_id=project.selected_thumbnail_id,
        thumbnails=[thumbnail_out(db, r, project) for r in th.thumbnails_of(db, project.id)],
        job=_recent_job(db, JobProgress.entity_id == project.id, (th.JOB,)),
    )  # fmt: skip


def _thumb(db: Session, thumb_id: uuid.UUID, *, lock: bool = False) -> Thumbnail:
    row = db.get(Thumbnail, thumb_id, with_for_update=lock)
    if row is None:
        raise not_found("No such thumbnail.")
    return row


def _not_allowed(exc: th.NotAllowedError) -> ProblemError:
    return ProblemError(409, "NOT_ALLOWED", "Not possible", str(exc))


@router.get("/projects/{project_id}/thumbnails", response_model=ThumbnailsOut)
def get_thumbnails(project_id: uuid.UUID, db: Db, p: View) -> ThumbnailsOut:
    return _view(db, _project(db, project_id))


@router.post(
    "/projects/{project_id}/thumbnails/generate", response_model=QueuedOut, status_code=202, responses=WRITE
)
def generate(project_id: uuid.UUID, body: GenerateIn, request: Request, db: Db, p: Edit) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    why = _why_not(project)
    if why:
        raise ProblemError(409, "NOT_NOW", "Not now", why)
    if engine.emergency_stop_active(db):
        raise ProblemError(409, "EMERGENCY_STOP", "Emergency Stop is on", "Clear Emergency Stop first.")
    args: dict[str, Any] = {"project_id": str(project.id)}
    if body.instruction.strip():
        args["instruction"] = body.instruction.strip()
    job = defer_in_transaction(db, th.JOB, queue="heavy", args=args)
    _audit(request, db, p, "thumbnails.requested", project, instruction=body.instruction.strip()[:300])
    out = QueuedOut(job_id=job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post(
    "/projects/{project_id}/thumbnails",
    response_model=ThumbnailOut,
    status_code=201,
    responses=WRITE,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                m: {"schema": {"type": "string", "format": "binary"}} for m in ("image/jpeg", "image/png")
            },
        }
    },
)
async def upload_own(
    project_id: uuid.UUID,
    request: Request,
    db: Db,
    p: Edit,
    confirm_owned: Annotated[
        bool, Query(description="You made this picture or have the rights; it shows no other creator's work.")
    ] = False,
    overlay_text: Annotated[str, Query(max_length=40, description="The words on it (for the checks).")] = "",
) -> Any:
    if not confirm_owned:
        raise ProblemError(
            422, "CONFIRM_OWNERSHIP", "Confirm the picture is yours",
            "Only a picture you made (or have the rights to) can be your thumbnail. Tick the box to confirm.",
        )  # fmt: skip
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise ProblemError(413, "TOO_LARGE", "File too large", "YouTube takes thumbnails up to 50 MB.")
    raw = bytes(data)
    mime = (
        "image/jpeg"
        if raw[:3] == b"\xff\xd8\xff"
        else "image/png"
        if raw[:8] == b"\x89PNG\r\n\x1a\n"
        else None
    )
    if mime is None:
        raise ProblemError(
            415, "UNSUPPORTED_TYPE", "Not a JPEG or PNG", "YouTube takes JPEG or PNG thumbnails."
        )
    idem = Idempotency(
        db, request, p.user.id, {"project": str(project_id), "sha256": hashlib.sha256(raw).hexdigest()}
    )
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    try:
        row = th.add_owner_thumbnail(
            db, request.app.state.settings.resolved_data_dir, project, raw, mime,
            user_id=p.user.id, overlay_text=overlay_text,
        )  # fmt: skip
    except th.NotAllowedError as exc:
        db.rollback()
        raise _not_allowed(exc) from exc
    _audit(request, db, p, "thumbnails.uploaded", project, thumbnail_id=str(row.id), bytes=len(raw))
    out = thumbnail_out(db, row, project)
    idem.store(201, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post("/thumbnails/{thumbnail_id}/edit", response_model=ThumbnailOut, status_code=201, responses=WRITE)
def edit(thumbnail_id: uuid.UUID, body: EditIn, request: Request, db: Db, p: Edit) -> Any:
    idem = Idempotency(
        db, request, p.user.id, {"thumbnail": str(thumbnail_id), **body.model_dump(mode="json")}
    )
    if (replayed := idem.replay()) is not None:
        return replayed
    thumb = _thumb(db, thumbnail_id)
    project = _project(db, thumb.project_id, lock=True)
    try:
        row = th.edit_thumbnail(
            db, request.app.state.settings.resolved_data_dir, thumb,
            overlay_text=body.overlay_text, layout=body.layout,
        )  # fmt: skip
    except (th.NotAllowedError, PipelineError) as exc:
        db.rollback()
        raise ProblemError(409, "NOT_ALLOWED", "Not possible", str(exc)) from exc
    _audit(request, db, p, "thumbnails.edited", project, thumbnail_id=str(row.id), edited_from=str(thumb.id))
    out = thumbnail_out(db, row, project)
    idem.store(201, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post("/thumbnails/{thumbnail_id}/select", response_model=ThumbnailOut, responses=WRITE)
def select_one(thumbnail_id: uuid.UUID, request: Request, db: Db, p: Approve) -> Any:
    thumb = _thumb(db, thumbnail_id, lock=True)
    project = _project(db, thumb.project_id, lock=True)
    try:
        th.select_thumbnail(db, project, thumb)
    except th.NotAllowedError as exc:
        db.rollback()
        raise _not_allowed(exc) from exc
    _audit(
        request, db, p, "thumbnails.selected", project, thumbnail_id=str(thumb.id),
        promise_change=bool((thumb.design or {}).get("promise_change")),
    )  # fmt: skip
    out = thumbnail_out(db, thumb, project)
    db.commit()
    return out
