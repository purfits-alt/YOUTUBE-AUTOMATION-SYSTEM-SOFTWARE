"""External editors (ADR-0021, Phase 9 step E): edit a video in another app and bring it back.

- ``GET /external-editors``: the registry (Canva, CapCut, InShot, Filmora, DaVinci Resolve, …), all off
  until the owner enables them.
- ``PATCH /external-editors/{code}`` · ``POST /external-editors``: enable an editor, set its program
  path (a full path to an existing ``.exe``) or web address (https), or add your own. Settings
  permission and the password again, because a program path is something TubeForge will start.
- ``POST /projects/{id}/external-edit``: hand the video off (``EXTERNAL_EDITING``). A folder with the
  video, the scenes, the narration, the music and a README is prepared by a worker and opened.
- ``GET /external-edit-sessions?project_id=`` · ``GET /external-edit-sessions/{id}``: the session,
  its folder, whether it is ready, and the files found in its ``return`` folder.
- ``PUT /external-edit-sessions/{id}/upload?name=``: put the exported file into ``return`` from the
  browser (same as copying it there). ``PUT …/proof``: licence proof (PDF, PNG or JPEG).
- ``POST /external-edit-sessions/{id}/return``: the chosen file and the declaration. The file gets
  the same quality check as TubeForge's own render (the project goes to ``RENDERING``).
- ``POST /external-edit-sessions/{id}/cancel`` · ``…/open``: give up (the built-in cut is kept), or
  open the folder and the app again.
- ``POST /projects/{id}/use-built-in-final``: in packaging, use TubeForge's own final again.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_agents import external_edit as ext

from tubeforge.api.deps import Db, Principal, client_ip, request_id, require, require_recent_reauth
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.channels import rejected
from tubeforge.api.v1.projects import Edit, View, _audit, _project
from tubeforge.api.v1.renders import RenderOut, render_out
from tubeforge.audit import record
from tubeforge.db.models import ExternalEditor, ExternalEditSession, RenderJob
from tubeforge.orchestrator.engine import TransitionRejected

router = APIRouter(tags=["external editors"])
Manage = Annotated[Principal, Depends(require("settings.manage"))]
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_NOW / BLOCKED_LIBRARY_ITEM / INVALID_TRANSITION / EMERGENCY_STOP"),
    422: problem_doc("VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}
UPLOAD_MAX = 20 * 1024**3  # an exported video, up to 20 GB
PROOF_NAME = "licence-proof"


class EditorOut(BaseModel):
    code: str
    name: str
    kind: str = Field(description="DESKTOP, WEB or MOBILE.")
    supports_video: bool
    supports_thumbnail: bool
    launch_type: str = Field(
        description="EXE (a program on this PC), URL (a website) or MANUAL (a phone app)."
    )
    exe_path: str | None
    url: str | None
    enabled: bool
    licence_notes: str | None
    watermark_on_free_plan: bool | None
    custom: bool
    flagged_library: dict[str, str] = Field(
        description="Items from this app's library that are not cleared for monetised YouTube (kind → name)."
    )


class EditorPatch(BaseModel):
    enabled: bool | None = None
    exe_path: str | None = Field(default=None, max_length=500)
    url: str | None = Field(default=None, max_length=500)


class EditorIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    kind: Literal["DESKTOP", "WEB", "MOBILE"]
    supports_video: bool = True
    supports_thumbnail: bool = False
    launch_type: Literal["EXE", "URL", "MANUAL"]
    exe_path: str | None = Field(default=None, max_length=500)
    url: str | None = Field(default=None, max_length=500)


class ReturnedFileOut(BaseModel):
    name: str
    size_bytes: int
    modified_at: datetime
    stable: bool = Field(description="False while the file may still be being written.")


class EditSessionOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    subject: str
    state: str = Field(description="HANDED_OFF, RETURNED or CANCELLED.")
    editor: EditorOut
    handoff_path: str
    return_path: str
    ready: bool = Field(description="The hand-off folder is complete.")
    files: list[ReturnedFileOut]
    has_proof: bool
    declaration: dict[str, Any] | None
    render_id: uuid.UUID | None = Field(description="The quality check of the returned file.")
    started_at: datetime
    returned_at: datetime | None


class ExternalEditIn(BaseModel):
    editor_code: str = Field(min_length=1, max_length=80)


class ReturnIn(BaseModel):
    file_name: str = Field(min_length=1, max_length=255)
    declaration: ext.Declaration


class OpenedOut(BaseModel):
    opened: bool = Field(description="False when TubeForge is not running on Windows: open it yourself.")


# --------------------------------------------------------------------------------------- helpers
def editor_out(e: ExternalEditor) -> EditorOut:
    return EditorOut(
        code=e.code, name=e.name, kind=e.kind, supports_video=e.supports_video,
        supports_thumbnail=e.supports_thumbnail, launch_type=e.launch_type, exe_path=e.exe_path, url=e.url,
        enabled=e.enabled, licence_notes=e.licence_notes, watermark_on_free_plan=e.watermark_on_free_plan,
        custom=e.code.startswith("custom:"), flagged_library=ext.FLAGGED.get(e.code, {}),
    )  # fmt: skip


def _proof(session: ExternalEditSession) -> Path | None:
    folder = Path(session.handoff_path)
    for suffix in (".pdf", ".png", ".jpg"):
        if (folder / f"{PROOF_NAME}{suffix}").is_file():
            return folder / f"{PROOF_NAME}{suffix}"
    return None


def session_out(db: Session, s: ExternalEditSession) -> EditSessionOut:
    editor = db.get_one(ExternalEditor, s.editor_code)
    render_id = None
    if s.returned_asset_id:
        render_id = db.scalar(
            select(RenderJob.id).where(RenderJob.output_asset_id == s.returned_asset_id).limit(1)
        )
    files = ext.returned_files(s) if s.state == "HANDED_OFF" else []
    return EditSessionOut(
        id=s.id, project_id=s.project_id, subject=s.subject, state=s.state, editor=editor_out(editor),
        handoff_path=s.handoff_path, return_path=str(Path(s.handoff_path) / "return"),
        ready=ext.is_ready(s), files=[ReturnedFileOut(**f.__dict__) for f in files],
        has_proof=_proof(s) is not None, declaration=s.declaration, render_id=render_id,
        started_at=s.started_at, returned_at=s.returned_at,
    )  # fmt: skip


def _data_dir(request: Request) -> Path:
    path: Path = request.app.state.settings.resolved_data_dir
    return path


def _session(db: Session, session_id: uuid.UUID, *, lock: bool = False) -> ExternalEditSession:
    s = db.get(ExternalEditSession, session_id, with_for_update=lock)
    if s is None:
        raise not_found("No such external edit.")
    return s


def _not_now(exc: Exception) -> ProblemError:
    code = "BLOCKED_LIBRARY_ITEM" if isinstance(exc, ext.BlockedError) else "NOT_NOW"
    return ProblemError(409, code, "Not possible now", str(exc))


def _check_launch(launch_type: str, exe_path: str | None, url: str | None) -> None:
    if exe_path and (why := ext.check_exe(exe_path)):
        raise ProblemError(400, "VALIDATION_ERROR", "Program path", why)
    if url and (why := ext.check_url(url)):
        raise ProblemError(400, "VALIDATION_ERROR", "Web address", why)
    if launch_type == "URL" and not url:
        raise ProblemError(400, "VALIDATION_ERROR", "Web address", "A web app needs its https:// address.")


def _settings_audit(request: Request, db: Session, p: Principal, action: str, code: str, **d: Any) -> None:
    record(
        db, actor=p.actor, action=action, entity_type="external_editor", entity_id=code,
        details=d or None, request_id=request_id(request), ip=client_ip(request),
    )  # fmt: skip


# -------------------------------------------------------------------------------------- registry
@router.get("/external-editors", response_model=list[EditorOut])
def list_editors(db: Db, _: View) -> list[EditorOut]:
    rows = db.scalars(
        select(ExternalEditor).order_by(ExternalEditor.code.startswith("custom:"), ExternalEditor.name)
    )
    return [editor_out(e) for e in rows]


@router.patch(
    "/external-editors/{code}", response_model=EditorOut, responses={403: problem_doc("REAUTH_REQUIRED")}
)
def patch_editor(code: str, body: EditorPatch, request: Request, db: Db, p: Manage) -> EditorOut:
    """Enable or disable an editor, or set its program path or web address."""
    require_recent_reauth(p)
    e = db.get(ExternalEditor, code, with_for_update=True)
    if e is None:
        raise not_found("No such editor.")
    fields = body.model_dump(exclude_unset=True)
    exe_path = fields.get("exe_path", e.exe_path) or None
    url = fields.get("url", e.url) or None
    _check_launch(e.launch_type, exe_path if "exe_path" in fields else None, url if "url" in fields else None)
    if fields.get("enabled") and e.launch_type == "URL" and not url:
        raise ProblemError(400, "VALIDATION_ERROR", "Web address", "A web app needs its https:// address.")
    e.exe_path, e.url = exe_path, url
    if body.enabled is not None:
        e.enabled = body.enabled
    db.flush()
    _settings_audit(request, db, p, "external_editor.updated", code, **{k: str(v) for k, v in fields.items()})
    db.commit()
    return editor_out(e)


@router.post(
    "/external-editors",
    response_model=EditorOut,
    status_code=201,
    responses={403: problem_doc("REAUTH_REQUIRED"), 409: problem_doc("EXISTS")},
)
def add_editor(body: EditorIn, request: Request, db: Db, p: Manage) -> EditorOut:
    """Add your own editor (name and program path or web address). It starts enabled."""
    require_recent_reauth(p)
    slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")
    if not slug:
        raise ProblemError(400, "VALIDATION_ERROR", "Name", "Use letters or digits in the name.")
    code = f"custom:{slug}"[:80]
    if db.get(ExternalEditor, code) is not None:
        raise ProblemError(409, "EXISTS", "Already added", f"An editor called {body.name} exists.")
    _check_launch(body.launch_type, body.exe_path, body.url)
    if not (body.supports_video or body.supports_thumbnail):
        raise ProblemError(400, "VALIDATION_ERROR", "Use", "Choose videos, thumbnails or both.")
    e = ExternalEditor(
        code=code, name=body.name.strip(), kind=body.kind, supports_video=body.supports_video,
        supports_thumbnail=body.supports_thumbnail, launch_type=body.launch_type, exe_path=body.exe_path,
        url=body.url, enabled=True, licence_notes="Added by you: check its licence for music and templates.",
        watermark_on_free_plan=None,
    )  # fmt: skip
    db.add(e)
    db.flush()
    _settings_audit(request, db, p, "external_editor.added", code, name=e.name, launch_type=e.launch_type)
    db.commit()
    return editor_out(e)


# --------------------------------------------------------------------------------------- sessions
@router.post(
    "/projects/{project_id}/external-edit", response_model=EditSessionOut, status_code=202, responses=WRITE
)
def start_external_edit(
    project_id: uuid.UUID, body: ExternalEditIn, request: Request, db: Db, p: Edit
) -> Any:
    """Hand the video to another app. The folder is prepared and opened by a worker (``ready``)."""
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump()})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    editor = db.get(ExternalEditor, body.editor_code)
    try:
        session = ext.start(db, _data_dir(request), project, editor, actor=p.actor)
    except ext.NotAllowedError as exc:
        db.rollback()
        raise _not_now(exc) from exc
    except TransitionRejected as exc:
        db.rollback()
        raise rejected(exc) from exc
    _audit(
        request, db, p, "external_edit.started", project, session_id=str(session.id), editor=body.editor_code
    )
    out = session_out(db, session)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.get("/external-edit-sessions", response_model=list[EditSessionOut])
def list_sessions(db: Db, _: View, project_id: Annotated[uuid.UUID, Query()]) -> list[EditSessionOut]:
    rows = db.scalars(
        select(ExternalEditSession)
        .where(ExternalEditSession.project_id == project_id)
        .order_by(ExternalEditSession.started_at.desc(), ExternalEditSession.id.desc())
        .limit(20)
    )
    return [session_out(db, s) for s in rows]


@router.get("/external-edit-sessions/{session_id}", response_model=EditSessionOut)
def get_session(session_id: uuid.UUID, db: Db, _: View) -> EditSessionOut:
    return session_out(db, _session(db, session_id))


async def _receive(request: Request, dest: Path, limit: int) -> int:
    tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex}.part")
    size = 0
    try:
        with tmp.open("wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise ProblemError(413, "TOO_LARGE", "File too large", "The file is too large.")
                fh.write(chunk)
        if size == 0:
            raise ProblemError(400, "VALIDATION_ERROR", "Empty file", "The file is empty.")
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return size


@router.put(
    "/external-edit-sessions/{session_id}/upload",
    response_model=EditSessionOut,
    responses={**WRITE, 413: problem_doc("TOO_LARGE")},
    openapi_extra={
        "requestBody": {
            "required": True,
            "description": "The exported video (MP4, MOV or WebM), raw body, ≤ 20 GB.",
            "content": {
                m: {"schema": {"type": "string", "format": "binary"}}
                for m in sorted(set(ext.RETURN_TYPES.values()))
            },
        }
    },
)
async def upload_return(
    session_id: uuid.UUID, request: Request, db: Db, _: Edit, name: Annotated[str, Query(max_length=200)]
) -> EditSessionOut:
    """Put the exported video into the session's ``return`` folder from the browser."""
    s = _session(db, session_id)
    if s.state != "HANDED_OFF":
        raise ProblemError(409, "NOT_NOW", "Not now", "This edit was already brought back or cancelled.")
    clean = Path(name.replace("\\", "/")).name
    if not clean or clean.startswith(".") or Path(clean).suffix.lower() not in ext.RETURN_TYPES:
        raise ProblemError(400, "VALIDATION_ERROR", "File type", "Export an MP4, MOV or WebM video.")
    folder = Path(s.handoff_path) / "return"
    folder.mkdir(parents=True, exist_ok=True)
    await _receive(request, folder / clean, UPLOAD_MAX)
    return session_out(db, s)


@router.put(
    "/external-edit-sessions/{session_id}/proof",
    response_model=EditSessionOut,
    responses={**WRITE, 413: problem_doc("TOO_LARGE")},
    openapi_extra={
        "requestBody": {
            "required": True,
            "description": "Licence proof for library items (receipt, licence PDF or screenshot), ≤ 10 MB.",
            "content": {
                m: {"schema": {"type": "string", "format": "binary"}}
                for m in ("application/pdf", "image/png", "image/jpeg")
            },
        }
    },
)
async def upload_proof(session_id: uuid.UUID, request: Request, db: Db, _: Edit) -> EditSessionOut:
    """Licence proof for items from the app's library (for example your Pro plan receipt)."""
    s = _session(db, session_id)
    if s.state != "HANDED_OFF":
        raise ProblemError(409, "NOT_NOW", "Not now", "This edit was already brought back or cancelled.")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > ext.PROOF_MAX:
            raise ProblemError(413, "TOO_LARGE", "File too large", "The proof must be 10 MB or smaller.")
    _save_proof(s, bytes(data))
    return session_out(db, s)


def _save_proof(s: ExternalEditSession, data: bytes) -> None:
    kind = ext.proof_type(data)
    if kind is None:
        raise ProblemError(415, "UNSUPPORTED_TYPE", "Not a PDF or picture", "Send a PDF, PNG or JPEG.")
    old = _proof(s)
    if old is not None:
        old.unlink()
    folder = Path(s.handoff_path)
    folder.mkdir(parents=True, exist_ok=True)
    suffix = {"application/pdf": "pdf", "image/png": "png"}.get(kind, "jpg")
    (folder / f"{PROOF_NAME}.{suffix}").write_bytes(data)


@router.post(
    "/external-edit-sessions/{session_id}/return", response_model=RenderOut, status_code=202, responses=WRITE
)
def return_edit(session_id: uuid.UUID, body: ReturnIn, request: Request, db: Db, p: Edit) -> Any:
    """Bring the edited video back with the declaration; the quality check runs on it."""
    idem = Idempotency(db, request, p.user.id, {"session": str(session_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    s = _session(db, session_id, lock=True)
    project = _project(db, s.project_id)
    try:
        path = ext.returned_path(s, body.file_name)
        proof = _proof(s)
        job = ext.reimport(
            db, _data_dir(request), s, file=path, declaration=body.declaration,
            proof=proof.read_bytes() if proof else None, actor=p.actor, user_id=p.user.id,
        )  # fmt: skip
    except ext.NotAllowedError as exc:
        db.rollback()
        raise _not_now(exc) from exc
    except TransitionRejected as exc:
        db.rollback()
        raise rejected(exc) from exc
    _audit(
        request, db, p, "external_edit.returned", project, session_id=str(s.id), render_id=str(job.id),
        asset_id=str(job.output_asset_id), plan=body.declaration.plan, ai_content=body.declaration.ai_content,
        library_items=len(body.declaration.assets),
    )  # fmt: skip
    out = render_out(db, job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post("/external-edit-sessions/{session_id}/cancel", response_model=EditSessionOut, responses=WRITE)
def cancel_edit(session_id: uuid.UUID, request: Request, db: Db, p: Edit) -> EditSessionOut:
    """Give up the external edit: the project goes back to the cut review (or packaging)."""
    s = _session(db, session_id, lock=True)
    project = _project(db, s.project_id)
    try:
        state = ext.cancel(db, s, actor=p.actor)
    except ext.NotAllowedError as exc:
        db.rollback()
        raise _not_now(exc) from exc
    except TransitionRejected as exc:
        db.rollback()
        raise rejected(exc) from exc
    _audit(request, db, p, "external_edit.cancelled", project, session_id=str(s.id), back_to=state)
    db.commit()
    return session_out(db, s)


@router.post("/external-edit-sessions/{session_id}/open", response_model=OpenedOut, responses=WRITE)
def open_again(session_id: uuid.UUID, db: Db, _: Edit) -> OpenedOut:
    """Open the hand-off folder and start the app again (Windows)."""
    s = _session(db, session_id)
    if s.state != "HANDED_OFF" or not ext.is_ready(s):
        raise ProblemError(409, "NOT_NOW", "Not now", "The folder is not ready, or the edit is closed.")
    return OpenedOut(opened=ext.launch(db.get_one(ExternalEditor, s.editor_code), Path(s.handoff_path)))


@router.post("/projects/{project_id}/use-built-in-final", response_model=RenderOut, responses=WRITE)
def use_built_in(project_id: uuid.UUID, request: Request, db: Db, p: Edit) -> RenderOut:
    """In packaging: make TubeForge's own final the project's video again (ADR-0021: always kept)."""
    project = _project(db, project_id, lock=True)
    try:
        job = ext.restore_built_in(db, project)
    except ext.NotAllowedError as exc:
        db.rollback()
        raise _not_now(exc) from exc
    db.flush()
    _audit(request, db, p, "external_edit.built_in_restored", project, render_id=str(job.id))
    out = render_out(db, job)
    db.commit()
    return out
