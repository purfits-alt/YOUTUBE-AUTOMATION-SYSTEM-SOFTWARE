"""External editors (ADR-0021, Phase 9 step E): a round trip out of TubeForge and back, with no API
and no automation of the other app.

1. **Hand-off** (:func:`start`, then the ``external_edit.handoff`` job, :func:`prepare_handoff`): a
   folder ``<data>/handoff/<project>/<session>/`` with the video to edit (the final video when the
   project is in packaging, else the preview of the cut), every scene's picture or clip, the
   narration and the music, a ``README.txt`` with the specs and an empty ``return`` folder. On
   Windows the folder opens in Explorer and a desktop app is started (argv list, no shell); a web
   app's address is opened by the dashboard; for a phone app the owner copies the files.
2. **Edit** in the other app. TubeForge does nothing meanwhile; the built-in cut is kept.
3. **Re-import** (:func:`reimport`): the exported file from ``return`` (or uploaded) and the
   owner's **declaration** (app and plan, items from the app's library with their licence, AI
   content). Library items that are not cleared for monetised YouTube (CapCut library music and
   effects, Canva Popular Music) need licence proof on a monetised channel (``BLOCKED_LIBRARY_ITEM``).
   The file becomes a new asset (``origin = EXTERNAL_EDIT``) with its rights record and becomes the
   project's final video **only after the same quality check as a built-in render** (A23, which also
   warns about a likely free-plan watermark).

The owner can cancel (back to the cut, or to packaging), and in packaging can switch back to the
built-in final at any time (:func:`restore_built_in`).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_media.render.profiles import preset_for

from tubeforge.assets import EXTENSIONS, Rights, add_asset, blob_path, usable, write_blob
from tubeforge.audit import Actor
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    Channel,
    ExternalEditor,
    ExternalEditSession,
    MediaAsset,
    RenderJob,
    TimelineVersion,
    VideoProject,
    WorkflowTransition,
)
from tubeforge.notifications import notify_owners
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.queue import defer_in_transaction
from tubeforge_agents import rendering

PROJECT = MACHINES["video_project"]
HANDOFF_JOB = "external_edit.handoff"
#: What the dashboard accepts back (the quality check wants H.264 + AAC in MP4; others get a warning).
RETURN_TYPES: dict[str, str] = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}
#: A file in ``return`` that changed in the last few seconds may still be being written.
STABLE_S = 5
README = "README.txt"
#: App libraries that are not cleared for monetised YouTube on the free plan (ADR-0021).
FLAGGED: dict[str, dict[str, str]] = {
    "capcut": {"MUSIC": "CapCut library music", "SOUND_EFFECT": "CapCut library sound effects",
               "EFFECT": "CapCut library effects"},
    "canva": {"MUSIC": "Canva Popular Music"},
}  # fmt: skip
PROOF_TYPES = {"application/pdf", "image/png", "image/jpeg"}
PROOF_MAX = 10 * 1024 * 1024


class NotAllowedError(Exception):
    """Not possible now (message for the owner)."""


class BlockedError(NotAllowedError):
    """``BLOCKED_LIBRARY_ITEM``: an uncleared library item on a monetised channel without proof."""


# ---------------------------------------------------------------------------------- the declaration
class LibraryItem(BaseModel):
    """Something from the editing app's own library that is now in the video."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal[
        "MUSIC", "SOUND_EFFECT", "EFFECT", "TEMPLATE", "STOCK", "FONT", "AI_VOICE", "AI_IMAGE", "OTHER"
    ]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    licence: Annotated[str, Field(max_length=300)] = ""


class Declaration(BaseModel):
    """The owner's statement about the edit (ADR-0021 step 3). Every field is required."""

    model_config = ConfigDict(extra="forbid")
    app: Annotated[str, Field(min_length=1, max_length=100)]
    plan: Literal["FREE", "PAID"]
    assets: Annotated[list[LibraryItem], Field(max_length=50)]
    ai_content: Literal["NONE", "NOT_REALISTIC", "REALISTIC"]
    ai_note: Annotated[str, Field(max_length=500)] = ""
    confirm: Literal[True]


def flagged_items(editor_code: str, decl: Declaration) -> list[str]:
    """The declared items from a library that is not cleared for monetised YouTube."""
    flagged = FLAGGED.get(editor_code, {})
    return [f"{flagged[i.kind]}: {i.name}" for i in decl.assets if i.kind in flagged]


# ------------------------------------------------------------------------------------ the registry
def check_exe(path: str) -> str | None:
    """Why ``path`` cannot be started, or None. Only a full path to an existing ``.exe`` file."""
    p = Path(path)
    if not p.is_absolute():
        return "Give the full path to the program, for example C:\\Program Files\\App\\app.exe."
    if p.suffix.lower() != ".exe":
        return "The program must be an .exe file."
    if not p.is_file():
        return "No program was found at this path."
    return None


def check_url(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return "Give an https:// web address without a user name or password."
    return None


def editor_problem(editor: ExternalEditor | None, subject: str = "VIDEO") -> str | None:
    if editor is None:
        return "No such editor."
    if not editor.enabled:
        return f"{editor.name} is not enabled. Enable it in Settings › External editors first."
    if subject == "VIDEO" and not editor.supports_video:
        return f"{editor.name} is not used for videos."
    if subject == "THUMBNAIL":
        return "Editing thumbnails in another app comes with the Thumbnail Creator (Phase 10)."
    return None


# --------------------------------------------------------------------------------------- the master
def passed(job: RenderJob) -> bool:
    """A final that may be published: it passed the quality check, or the owner accepted its warnings."""
    return job.kind == "FINAL" and (
        job.state == "SUCCEEDED"
        or (job.state == "QC_FAILED" and bool((job.qc_report or {}).get("override_id")))
    )


def is_external(job: RenderJob) -> bool:
    return bool(job.preset.get("external"))


def master(db: Session, project: VideoProject) -> RenderJob | None:
    """The project's final video: the one chosen last (``final_render_job_id``), else the newest passed."""
    if project.final_render_job_id:
        job = db.get(RenderJob, project.final_render_job_id)
        if job is not None and passed(job):
            return job
    finals = db.scalars(
        select(RenderJob)
        .where(RenderJob.project_id == project.id, RenderJob.kind == "FINAL")
        .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
    )
    return next((j for j in finals if passed(j)), None)


def built_in_final(db: Session, project: VideoProject) -> RenderJob | None:
    """The newest final rendered by TubeForge itself that passed (the built-in cut, ADR-0021)."""
    finals = db.scalars(
        select(RenderJob)
        .where(RenderJob.project_id == project.id, RenderJob.kind == "FINAL")
        .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
    )
    return next((j for j in finals if passed(j) and not is_external(j)), None)


def restore_built_in(db: Session, project: VideoProject) -> RenderJob:
    """In packaging: use TubeForge's own final again instead of an externally edited one."""
    if project.state != "PACKAGING":
        raise NotAllowedError("The built-in final can be chosen again while the video is in packaging.")
    job = built_in_final(db, project)
    if job is None:
        raise NotAllowedError(
            "There is no built-in final video yet. Go back to the cut and approve it to render one."
        )
    project.final_render_job_id = job.id
    return job


# ------------------------------------------------------------------------------------- the hand-off
def handoff_dir(data_dir: Path, project_id: uuid.UUID, session_id: uuid.UUID) -> Path:
    return data_dir / "handoff" / str(project_id) / str(session_id)


def _latest_proxy(db: Session, project: VideoProject) -> RenderJob | None:
    version = tlm.latest(db, project.id)
    if version is None:
        return None
    return db.scalars(
        select(RenderJob)
        .where(
            RenderJob.project_id == project.id,
            RenderJob.kind == "PROXY",
            RenderJob.state == "SUCCEEDED",
            RenderJob.timeline_version_id == version.id,
        )
        .order_by(RenderJob.created_at.desc())
    ).first()


def _video_source(db: Session, project: VideoProject) -> tuple[RenderJob, str]:
    if project.state == "PACKAGING":
        job = master(db, project)
        if job is not None and job.output_asset_id:
            return job, "FINAL"
        raise NotAllowedError("The final video is missing.")
    if project.state == "ROUGH_CUT_REVIEW":
        job = _latest_proxy(db, project)
        if job is not None and job.output_asset_id:
            return job, "PROXY"
        raise NotAllowedError("Wait until the preview of the cut is ready.")
    raise NotAllowedError("A video can be edited in another app while you review the cut, or in packaging.")


def start(
    db: Session, data_dir: Path, project: VideoProject, editor: ExternalEditor | None, *, actor: Actor
) -> ExternalEditSession:
    """The owner picked "Edit with …": record the session, move the project to ``EXTERNAL_EDITING``
    and queue the hand-off folder (flushed, not committed)."""
    problem = editor_problem(editor)
    if problem:
        raise NotAllowedError(problem)
    assert editor is not None
    job, source = _video_source(db, project)
    session = ExternalEditSession(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        subject="VIDEO",
        editor_code=editor.code,
        handoff_path="",
        source_asset_ids=[job.output_asset_id],
        state="HANDED_OFF",
        declaration=None,
    )
    session.handoff_path = str(handoff_dir(data_dir, project.id, session.id))
    db.add(session)
    engine.transition(
        db, PROJECT, project.id, "edit_externally", actor=actor,
        reason=f"edit with {editor.name} ({source.lower()})", idempotency_key=f"external:{session.id}",
    )  # fmt: skip
    db.flush()
    defer_in_transaction(
        db, HANDOFF_JOB, queue="maintenance",
        args={"session_id": str(session.id), "render_id": str(job.id)},
        queueing_lock=f"handoff:{session.id}",
    )  # fmt: skip
    return session


Launcher = Callable[[ExternalEditor, Path], bool]


def launch(editor: ExternalEditor, folder: Path) -> bool:
    """Open the hand-off folder and start a desktop editor, on the owner's Windows PC only.

    No shell and no arguments from anywhere but the registry: Explorer gets the folder, the editor
    is started on its own (most editors cannot open a folder as a project). Returns whether
    anything was started."""
    if sys.platform != "win32":
        return False
    started = False
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    explorer = windir / "explorer.exe"
    if explorer.is_file():
        subprocess.Popen([str(explorer), str(folder)])  # noqa: S603 - fixed program, argv list
        started = True
    if editor.launch_type == "EXE" and editor.exe_path and check_exe(editor.exe_path) is None:
        subprocess.Popen([editor.exe_path], cwd=str(folder))  # noqa: S603 - registry path, checked
        started = True
    return started


@dataclass(frozen=True)
class _File:
    asset_id: uuid.UUID


def _copy(data_dir: Path, asset: MediaAsset, dest: Path) -> None:
    src = blob_path(data_dir, asset.sha256, asset.mime_type)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def _ext(asset: MediaAsset) -> str:
    return EXTENSIONS.get(asset.mime_type, "bin")


@dataclass(frozen=True)
class Outcome:
    state: str
    message: str


def prepare_handoff(
    db: Session, data_dir: Path, session_id: uuid.UUID, render_id: uuid.UUID, *, launcher: Launcher = launch
) -> Outcome:
    """The ``external_edit.handoff`` job: copy the files into the hand-off folder (the README last, so
    its presence means "ready"), then open it. Commits."""
    session = db.get(ExternalEditSession, session_id, with_for_update=True)
    if session is None or session.state != "HANDED_OFF":
        return Outcome(session.state if session else "MISSING", "Nothing to prepare.")
    project = db.get_one(VideoProject, session.project_id)
    editor = db.get_one(ExternalEditor, session.editor_code)
    job = db.get_one(RenderJob, render_id)
    folder = Path(session.handoff_path)
    (folder / "return").mkdir(parents=True, exist_ok=True)
    copied: list[uuid.UUID] = []
    video = db.get(MediaAsset, job.output_asset_id) if job.output_asset_id else None
    what = "final" if job.kind == "FINAL" else "preview-540p"
    if video is not None and usable(db, video) is not None:
        _copy(data_dir, video, folder / f"01-video-{what}.{_ext(video)}")
        copied.append(video.id)
    version = db.get(TimelineVersion, job.timeline_version_id) or tlm.latest(db, project.id)
    if version is not None:
        tl = tlm.parse(version.timeline)
        lanes: list[tuple[str, str, list[Any]]] = [
            ("scenes", "scene", [_File(a) for _clip, a in tlm.video_files(tl)]),  # with extra shots
            ("narration", "narration", list(tl.narration.clips)),
            ("music", "music", list(tl.music.clips)),
        ]
        for sub, stem, clips in lanes:
            seen: set[uuid.UUID] = set()
            for n, clip in enumerate(clips, 1):
                asset = db.get(MediaAsset, clip.asset_id)
                if asset is None or asset.id in seen or usable(db, asset) is None:
                    continue
                seen.add(asset.id)
                _copy(data_dir, asset, folder / sub / f"{stem}-{n:02d}.{_ext(asset)}")
                copied.append(asset.id)
    session.source_asset_ids = list(dict.fromkeys([*session.source_asset_ids, *copied]))
    (folder / README).write_text(readme(project, editor, what), encoding="utf-8")
    db.commit()
    started = launcher(editor, folder)
    return Outcome("HANDED_OFF", f"{len(copied)} files ready in {folder}" + (" (opened)" if started else ""))


def readme(project: VideoProject, editor: ExternalEditor, what: str) -> str:
    p = preset_for("FINAL", project.render_profile, project.format)
    short = project.format == "SHORT"
    lines = [
        f"TubeForge hand-off: {project.working_title}",
        f"Edit with: {editor.name}",
        "",
        "What is here",
        f"- 01-video-{what}: the video to edit"
        + (
            " (a small preview: for the best quality, rebuild it from the files below)."
            if what != "final"
            else "."
        ),
        "- scenes\\: every scene's picture or clip, in order.",
        "- narration\\: the narration of each scene.",
        "- music\\: the background music (if any).",
        "",
        "Export",
        f"- MP4, H.264 video with AAC sound, {p.width}x{p.height} at {p.fps} fps.",
        "- Loudness about -14 LUFS, peaks below -1 dBTP.",
        *(["- A Short must be at most 180 seconds and upright (9:16)."] if short else []),
        "- Save the exported file in the 'return' folder next to this file.",
        "",
        "Then, in TubeForge's Video Studio, choose the file and fill in the declaration:",
        "which app and plan you used, anything you added from the app's own library (music,",
        "templates, effects, fonts, stock, AI voices or pictures) with its licence, and any",
        "realistic AI content. The file then gets the same quality check as TubeForge's own render.",
        "",
        *([f"Licence note for {editor.name}: {editor.licence_notes}", ""] if editor.licence_notes else []),
        "Your built-in cut is kept: you can cancel and go back to it at any time.",
    ]
    return "\r\n".join(lines) + "\r\n"


def is_ready(session: ExternalEditSession) -> bool:
    return (Path(session.handoff_path) / README).is_file()


@dataclass(frozen=True)
class ReturnedFile:
    name: str
    size_bytes: int
    modified_at: datetime
    stable: bool


def returned_files(session: ExternalEditSession, now: datetime | None = None) -> list[ReturnedFile]:
    """Video files in the session's ``return`` folder, newest first."""
    now = now or datetime.now(UTC)
    folder = Path(session.handoff_path) / "return"
    if not folder.is_dir():
        return []
    out = []
    for f in folder.iterdir():
        if not f.is_file() or f.suffix.lower() not in RETURN_TYPES:
            continue
        st = f.stat()
        modified = datetime.fromtimestamp(st.st_mtime, UTC)
        out.append(ReturnedFile(f.name, st.st_size, modified, now - modified > timedelta(seconds=STABLE_S)))
    return sorted(out, key=lambda r: r.modified_at, reverse=True)


def returned_path(session: ExternalEditSession, name: str) -> Path:
    """The file ``name`` in ``return`` (a plain file name: no folders, so nothing outside it)."""
    folder = (Path(session.handoff_path) / "return").resolve()
    if not name or Path(name).name != name or name in (".", ".."):
        raise NotAllowedError("Choose one of the files in the return folder.")
    path = (folder / name).resolve()
    if path.parent != folder or not path.is_file():
        raise NotAllowedError("That file is not in the return folder.")
    if path.suffix.lower() not in RETURN_TYPES:
        raise NotAllowedError("Export an MP4, MOV or WebM video.")
    return path


# --------------------------------------------------------------------------------------- re-import
def proof_type(data: bytes) -> str | None:
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    return None


def reimport(
    db: Session,
    data_dir: Path,
    session: ExternalEditSession,
    *,
    file: Path,
    declaration: Declaration,
    proof: bytes | None,
    actor: Actor,
    user_id: uuid.UUID,
) -> RenderJob:
    """Bring the edited video back: a new asset with its rights record, the project back to
    ``RENDERING`` and the same quality check as a built-in final (flushed, not committed).

    ``file`` is copied, never moved: the owner's export stays where it is."""
    if session.state != "HANDED_OFF":
        raise NotAllowedError("This edit was already brought back or cancelled.")
    project = db.get_one(VideoProject, session.project_id, with_for_update=True, populate_existing=True)
    if project.state != "EXTERNAL_EDITING":
        raise NotAllowedError("The project is not waiting for an external edit.")
    editor = db.get_one(ExternalEditor, session.editor_code)
    mime = RETURN_TYPES.get(file.suffix.lower())
    if mime is None:
        raise NotAllowedError("Export an MP4, MOV or WebM video.")
    if not file.is_file() or file.stat().st_size == 0:
        raise NotAllowedError("The exported file is empty or missing.")
    channel = db.get_one(Channel, project.channel_id)
    flagged = flagged_items(editor.code, declaration)
    proof_asset: MediaAsset | None = None
    if proof is not None:
        kind = proof_type(proof)
        if kind is None or len(proof) > PROOF_MAX:
            raise NotAllowedError("The proof must be a PDF, PNG or JPEG of 10 MB or less.")
        sha, _ = write_blob(data_dir, proof, kind)
        proof_asset = MediaAsset(
            id=uuid7(), channel_id=project.channel_id, project_id=project.id, kind="LICENCE_PROOF",
            mime_type=kind, size_bytes=len(proof), sha256=sha, origin="OWNER_UPLOAD",
            retention_class="MASTER", created_by_type="USER", created_by_id=str(user_id),
        )  # fmt: skip
        db.add(proof_asset)
        db.flush()
    if flagged and proof_asset is None and channel.is_monetised:
        raise BlockedError(
            "Not cleared for a monetised channel without proof: " + "; ".join(flagged)
            + ". Export again without it, or attach the licence proof (for example your Pro plan receipt)."
        )  # fmt: skip
    tmp = data_dir / "tmp" / f"external-{uuid.uuid4().hex}{file.suffix.lower()}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(file, tmp)
    decl = declaration.model_dump(mode="json")
    rights = Rights(
        basis="OWNER_CREATED",
        licence_name=f"Your own edit in {editor.name} ({declaration.plan.lower()} plan)",
        commercial_use_allowed=not flagged or proof_asset is not None,
        source_provider=f"external:{editor.code}",
        lineage={
            "external_edit_session_id": str(session.id),
            "editor": editor.code,
            "source_asset_ids": [str(a) for a in session.source_asset_ids],
            "declaration": decl,
            "flagged_items": flagged,
        },
    )
    try:
        asset = add_asset(
            db, data_dir, tmp, mime_type=mime, kind="RENDER_FINAL", origin="EXTERNAL_EDIT", rights=rights,
            created_by=("USER", str(user_id)), channel_id=project.channel_id, project_id=project.id,
        )  # fmt: skip
    finally:
        tmp.unlink(missing_ok=True)
    if proof_asset is not None:
        row = db.get_one(AssetRights, asset.id)
        row.proof_asset_id = proof_asset.id
        row.verified_by, row.verified_at = user_id, datetime.now(UTC)
    now = datetime.now(UTC)
    session.state, session.returned_asset_id = "RETURNED", asset.id
    session.declaration, session.returned_at = decl, now
    engine.transition(
        db, PROJECT, project.id, "reimport", actor=actor, payload={"declaration": decl},
        reason=f"edited in {editor.name}", idempotency_key=f"reimport:{session.id}",
    )  # fmt: skip
    for old in db.scalars(
        select(RenderJob).where(
            RenderJob.project_id == project.id,
            RenderJob.kind == "FINAL",
            RenderJob.state.in_(rendering.ACTIVE),
        )
    ):
        rendering._cancel(db, old, "an external edit replaced it", actor)
    version = tlm.latest(db, project.id)
    if version is None:
        raise NotAllowedError("The project has no cut.")
    preset = preset_for(
        "FINAL", project.render_profile, project.format, tlm.parse(version.timeline).canvas.fps
    )
    watermark = bool(editor.watermark_on_free_plan) and declaration.plan == "FREE"
    job = RenderJob(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        timeline_version_id=version.id,
        kind="FINAL",
        state="QC_CHECK",
        preset={
            **preset.dump(),
            "start_now": True,
            "external": {
                "session_id": str(session.id),
                "editor_code": editor.code,
                "editor_name": editor.name,
                "plan": declaration.plan,
                "watermark_risk": watermark,
            },
        },
        segments_total=1,
        segments_done=1,
        attempt=1,
        output_asset_id=asset.id,
        started_at=now,
        idempotency_key=f"{project.id}:external:{session.id}",
    )
    db.add(job)
    db.flush()
    defer_in_transaction(
        db, rendering.QC_JOB, queue="heavy",
        args={"render_id": str(job.id), "project_id": str(project.id)}, queueing_lock=f"qc:{job.id}",
    )  # fmt: skip
    return job


def cancel(db: Session, session: ExternalEditSession, *, actor: Actor) -> str:
    """Close the session; the project goes back to where it was (the cut review, or packaging)."""
    if session.state != "HANDED_OFF":
        raise NotAllowedError("This edit was already brought back or cancelled.")
    project = db.get_one(VideoProject, session.project_id, with_for_update=True, populate_existing=True)
    session.state = "CANCELLED"
    if project.state != "EXTERNAL_EDITING":
        return project.state
    came_from = db.scalar(
        select(WorkflowTransition.from_state)
        .where(
            WorkflowTransition.entity_type == "video_project",
            WorkflowTransition.entity_id == project.id,
            WorkflowTransition.to_state == "EXTERNAL_EDITING",
        )
        .order_by(WorkflowTransition.id.desc())
        .limit(1)
    )
    event = "back_to_packaging" if came_from == "PACKAGING" else "cancel_external_edit"
    engine.transition(db, PROJECT, project.id, event, actor=actor, reason="external edit cancelled")
    return "PACKAGING" if event == "back_to_packaging" else "ROUGH_CUT_REVIEW"


# --------------------------------------------------------------------------------------- the watcher
def watch_returns(db: Session, now: datetime | None = None) -> int:
    """The ``mnt.external_edit_watch`` job: tell the owner when an exported file lands in ``return``.

    Runs every minute; the Video Studio also looks on every visit. Returns how many were announced."""
    now = now or datetime.now(UTC)
    sent = 0
    for session in db.scalars(select(ExternalEditSession).where(ExternalEditSession.state == "HANDED_OFF")):
        for f in returned_files(session, now):
            if not f.stable:
                continue
            sent += notify_owners(
                db,
                event_type="external_edit.returned",
                severity="INFO",
                title="Your edited video is back",
                body=f"{f.name} is in the return folder. Open the Video Studio to fill in the declaration.",
                dedup_key=f"external:{session.id}:{f.name}:{f.size_bytes}",
                dedup_window=timedelta(days=30),
                link=f"/projects/{session.project_id}/studio",
                channel_id=session.channel_id,
                entity_type="external_edit_session",
                entity_id=session.id,
                now=now,
            )
    db.commit()
    return sent
