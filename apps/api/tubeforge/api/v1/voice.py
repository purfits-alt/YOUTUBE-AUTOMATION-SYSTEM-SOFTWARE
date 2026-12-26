"""Voiceover Studio (page 15) — Phase 8 step C.

- ``GET``/``PUT /channels/{id}/voice``: the channel's narration choice for its language: your own
  recordings, or a licensed TTS voice from the registry (with each voice's licence, whether it is
  installed, whether you accepted it after listening, and why it cannot be used if it cannot).
- ``POST /channels/{id}/voice/preview``: a short sample of a voice (job ``media.voice_preview``).
- ``POST /voices/{voice_id}/listening-check``: you listened and accept (or reject) a voice that
  needs it (the Urdu voices).
- ``GET /projects/{id}/narration``: every scene with its takes. ``POST …/scenes/{id}/recording``:
  your own take as a WAV body (cleaned by the job ``media.recording``). ``POST /narration/{id}/select``.

Making the voice-over again and **Use this narration** are the project commands ``retry-voice`` and
``finish-narration``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_agents import narration as nar
from tubeforge_media.audio import MAX_BYTES, AudioError
from tubeforge_media.tts import engines, registry

from tubeforge.api.deps import Db, Principal, require
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.channels import get_channel
from tubeforge.api.v1.pipeline import JobProgressOut, job_out
from tubeforge.api.v1.projects import Edit, QueuedOut, View, _audit, _project
from tubeforge.audit import record
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    Channel,
    JobProgress,
    MediaAsset,
    NarrationSegment,
    Scene,
    Storyboard,
    VideoProject,
    VoiceConfiguration,
    VoiceProfile,
)
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["voice"])
Approve = Annotated[Principal, Depends(require("content.approve"))]
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_EDITABLE / VOICE_BLOCKED"),
    413: problem_doc("TOO_LARGE: the recording is over 60 MB"),
    415: problem_doc("UNSUPPORTED_TYPE: send a 16-bit WAV"),
    422: problem_doc("VOICE_INVALID / VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}
Source = Literal["OWNER_RECORDING", "TTS", "OWNER_CLONE"]


class StyleOut(BaseModel):
    id: str
    label: str
    speed: float
    pause_s: float
    tip: str = Field(description="How to read it yourself in this style.")


class VoiceOut(BaseModel):
    id: str
    label: str
    language: str
    engine: str
    licence: str
    licence_url: str
    commercial_use: Literal["OK", "NO", "UNVERIFIED"]
    listening_check: bool = Field(description="You must listen to it and accept it before it narrates.")
    accepted: bool
    installed: bool
    blocked: str | None = Field(description="Why it cannot narrate on this channel (None = it can).")
    preview_url: str | None


class VoiceSettingsOut(BaseModel):
    channel_id: uuid.UUID
    language: str
    monetised: bool
    source: Source
    voice_id: str | None
    speaking_rate: float
    saved: bool = Field(description="False: TubeForge's default (you have not chosen yet).")
    blocked: str | None
    voices: list[VoiceOut]
    style: str = Field(description="The narration style preset (NONE = natural).")
    styles: list[StyleOut]
    voice_profile_id: uuid.UUID | None = Field(description="Your voice profile, when the clone narrates.")
    job: JobProgressOut | None


class VoiceSettingsIn(BaseModel):
    source: Source
    voice_id: Annotated[str, Field(max_length=80)] | None = Field(
        default=None, description="The TubeForge voice (for your clone: the voice it starts from)."
    )
    voice_profile_id: uuid.UUID | None = None
    speaking_rate: Annotated[float, Field(ge=0.8, le=1.2)] = 1.0
    style: Annotated[str, Field(max_length=40)] = "NONE"


class PreviewIn(BaseModel):
    voice_id: Annotated[str, Field(max_length=80)]
    text: Annotated[str, Field(max_length=300)] = ""


class ListeningCheckIn(BaseModel):
    accepted: bool


class TakeOut(BaseModel):
    id: uuid.UUID
    take: int
    source: str
    selected: bool
    duration_s: float | None
    audio_url: str
    voice: str | None = Field(description="The TTS voice's name (None for your own recording).")
    created_at: datetime


class SceneNarrationOut(BaseModel):
    scene_id: uuid.UUID
    position: int
    narration: str
    planned_s: float
    takes: list[TakeOut]


class VideoVoiceIn(BaseModel):
    use: Literal["CHANNEL", "OWNER_CLONE"] = Field(description="CHANNEL = the channel's voice settings.")
    voice_profile_id: uuid.UUID | None = None


class NarrationOut(BaseModel):
    project_id: uuid.UUID
    project_state: str
    working_title: str
    editable: bool
    video_voice: Literal["CHANNEL", "OWNER_CLONE"] = Field(
        default="CHANNEL", description="This video's own voice choice (owner 2026-12-26)."
    )
    voice: VoiceSettingsOut
    scenes: list[SceneNarrationOut]
    missing: int
    stale_takes: int = Field(
        default=0, description="Scenes TubeForge narrated in another voice than the one chosen now."
    )
    can_revoice: bool = Field(
        default=False, description="Past the voice-over: redo-voice sends it back to be narrated again."
    )
    total_s: float
    job: JobProgressOut | None


def _data_dir(request: Request) -> Path:
    path: Path = request.app.state.settings.resolved_data_dir
    return path


def revoice(db: Session, projects: list[VideoProject]) -> tuple[int, list[VideoProject]]:
    """After the voice changed (owner report 2026-12-26): a video still at Voice-over is narrated again
    at once; a video past it (preview to review) is listed, so the owner can press "Narrate again in
    the new voice". Your own recordings stay; videos already in the new voice are left alone."""
    queued, waiting = 0, []
    for project in projects:
        if project.state in nar.NARRATION_STATES and nar.stale_takes(db, project):
            args = {"project_id": str(project.id), "redo": True}
            defer_in_transaction(db, "content.narration", queue="heavy", args=args)
            queued += 1
        elif project.state in nar.REVOICE_STATES and nar.stale_takes(db, project):
            waiting.append(project)
    return queued, waiting


def channel_projects(db: Session, channel_id: uuid.UUID) -> list[VideoProject]:
    """The channel's videos at Voice-over or with a preview to review (a video with its own voice is
    never stale for a channel change: ``stale_takes`` compares with the video's own choice)."""
    return list(
        db.scalars(
            select(VideoProject).where(
                VideoProject.channel_id == channel_id,
                VideoProject.state.in_(nar.NARRATION_STATES | nar.REVOICE_STATES),
            )
        )
    )


def _recent_job(db: Session, where: Any, kinds: tuple[str, ...]) -> JobProgressOut | None:
    now = datetime.now(UTC)
    row = db.scalar(
        select(JobProgress)
        .where(where, JobProgress.kind.in_(kinds))
        .order_by(JobProgress.queued_at.desc())
        .limit(1)
    )
    if row is None or (row.finished_at is not None and now - row.finished_at > timedelta(minutes=10)):
        return None
    return job_out(db, row, now, {})


def _voice_out(
    db: Session, data_dir: Path, v: registry.Voice, *, language: str, monetised: bool, accepted: set[str]
) -> VoiceOut:
    preview = nar.preview_asset(db, v.id)
    ok = v.id in accepted
    return VoiceOut(
        id=v.id, label=v.label, language=v.language, engine=v.engine, licence=v.licence,
        licence_url=v.licence_url, commercial_use=v.commercial_use, listening_check=v.listening_check,
        accepted=ok, installed=engines.installed(data_dir, v),
        blocked=registry.blocked_reason(v, language=language, monetised=monetised, accepted=ok),
        preview_url=f"/api/v1/assets/{preview.id}/download" if preview else None,
    )  # fmt: skip


def voice_settings_out(
    db: Session, request: Request, channel: Channel, project: VideoProject | None = None
) -> VoiceSettingsOut:
    language = nar.channel_language(channel)
    accepted = nar.accepted_voices(db)
    choice = nar.voice_choice(db, channel, _data_dir(request), project)
    monetised = bool(channel.is_monetised)
    voices = [
        _voice_out(db, _data_dir(request), v, language=language, monetised=monetised, accepted=accepted)
        for v in registry.voices().values()
    ]
    voices.sort(key=lambda v: (v.language != language, v.label))
    return VoiceSettingsOut(
        channel_id=channel.id,
        language=language,
        monetised=bool(channel.is_monetised),
        source=choice.source,  # TTS | OWNER_RECORDING | OWNER_CLONE
        voice_id=choice.voice.id if choice.voice else None,
        speaking_rate=choice.speed,
        saved=choice.saved,
        blocked=choice.blocked,
        voices=voices,
        style=choice.style.id,
        styles=[
            StyleOut(id=s.id, label=s.label, speed=s.speed, pause_s=s.pause_s, tip=s.tip)
            for s in registry.styles().values()
        ],
        voice_profile_id=choice.profile_id,
        job=_recent_job(db, JobProgress.entity_id == channel.id, ("media.voice_preview",)),
    )


@router.get("/channels/{channel_id}/voice", response_model=VoiceSettingsOut)
def get_voice(channel_id: uuid.UUID, request: Request, db: Db, p: View) -> VoiceSettingsOut:
    return voice_settings_out(db, request, get_channel(db, channel_id))


@router.put("/channels/{channel_id}/voice", response_model=VoiceSettingsOut, responses=WRITE)
def put_voice(channel_id: uuid.UUID, body: VoiceSettingsIn, request: Request, db: Db, p: Edit) -> Any:
    """Save how this channel is narrated. A TTS voice must speak the channel's language and be allowed."""
    idem = Idempotency(db, request, p.user.id, body)
    if (replayed := idem.replay()) is not None:
        return replayed
    channel = get_channel(db, channel_id, lock=True)
    language = nar.channel_language(channel)
    voice = None
    if body.style not in registry.styles():
        raise ProblemError(422, "VOICE_INVALID", "Unknown style", "Choose one of the listed styles.")
    profile = None
    if body.source == "OWNER_CLONE":
        profile = db.get(VoiceProfile, body.voice_profile_id) if body.voice_profile_id else None
        if profile is None or profile.owner_user_id != p.user.id or profile.state != "READY":
            not_ready = "Your voice profile must be READY (samples and consent checked) first."
            raise ProblemError(409, "VOICE_BLOCKED", "Voice not ready", not_ready)
    if body.source in ("TTS", "OWNER_CLONE"):
        voice = registry.get(body.voice_id or "")
        if voice is None:
            raise ProblemError(422, "VOICE_INVALID", "Pick a voice", "Choose one of the listed voices.")
        why = registry.blocked_reason(
            voice,
            language=language,
            monetised=bool(channel.is_monetised),
            accepted=voice.id in nar.accepted_voices(db),
        )
        if why:
            raise ProblemError(409, "VOICE_BLOCKED", "Voice not allowed", why)
    row = db.scalar(
        select(VoiceConfiguration).where(
            VoiceConfiguration.channel_id == channel.id, VoiceConfiguration.language == language
        )
    )
    if row is None:
        row = VoiceConfiguration(id=uuid7(), channel_id=channel.id, language=language, source=body.source)
        db.add(row)
    row.source = body.source
    row.tts_voice_id = voice.id if voice else None
    row.tts_provider_code = voice.engine if voice else None
    row.voice_profile_id = profile.id if profile else None
    row.clone_mode = "CONVERTER" if profile else None
    row.speaking_rate = Decimal(str(round(body.speaking_rate, 2)))
    row.style = None if body.style == "NONE" else body.style
    db.flush()
    details = {"source": body.source, "voice_id": row.tts_voice_id, "speaking_rate": body.speaking_rate,
               "style": body.style, "voice_profile_id": str(profile.id) if profile else None}  # fmt: skip
    record(db, actor=p.actor, action="voice.config_saved", entity_type="channel", entity_id=str(channel.id),
           details=details)  # fmt: skip
    revoice(db, channel_projects(db, channel.id))
    out = voice_settings_out(db, request, channel)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post(
    "/channels/{channel_id}/voice/preview", response_model=QueuedOut, status_code=202, responses=WRITE
)
def preview_voice(channel_id: uuid.UUID, body: PreviewIn, request: Request, db: Db, p: Edit) -> Any:
    """Queue a short sample of a voice so you can listen to it (any voice, even one not yet allowed)."""
    idem = Idempotency(db, request, p.user.id, {"channel": str(channel_id), **body.model_dump()})
    if (replayed := idem.replay()) is not None:
        return replayed
    get_channel(db, channel_id)
    if registry.get(body.voice_id) is None:
        raise ProblemError(422, "VOICE_INVALID", "Unknown voice", "Choose one of the listed voices.")
    job = defer_in_transaction(
        db, "media.voice_preview", queue="heavy",
        args={"channel_id": str(channel_id), "voice_id": body.voice_id, "text": body.text},
    )  # fmt: skip
    out = QueuedOut(job_id=job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post("/voices/{voice_id}/listening-check", response_model=VoiceOut, responses=WRITE)
def listening_check(voice_id: str, body: ListeningCheckIn, request: Request, db: Db, p: Approve) -> VoiceOut:
    """You listened to the voice: accept it (it may then narrate where its licence allows) or reject it."""
    voice = registry.get(voice_id)
    if voice is None:
        raise not_found("No such voice.")
    nar.set_listening_check(db, voice.id, body.accepted, p.user.id, datetime.now(UTC))
    record(db, actor=p.actor, action="voice.listening_check", entity_type="voice", entity_id=voice.id,
           details={"accepted": body.accepted})  # fmt: skip
    db.commit()
    accepted = nar.accepted_voices(db)
    data_dir = _data_dir(request)
    return _voice_out(db, data_dir, voice, language=voice.language, monetised=False, accepted=accepted)


# ---------------------------------------------------------------------------------- narration
def _take_out(db: Session, t: NarrationSegment) -> TakeOut:
    asset = db.get_one(MediaAsset, t.audio_asset_id)
    rights = db.get(AssetRights, asset.id)
    voice = (
        registry.get(str((rights.lineage if rights else {}).get("voice_id", "")))
        if t.source == "TTS"
        else None
    )
    return TakeOut(
        id=t.id, take=t.take, source=t.source, selected=t.selected,
        duration_s=float(asset.duration_s) if asset.duration_s is not None else None,
        audio_url=f"/api/v1/assets/{asset.id}/download", voice=voice.label if voice else None,
        created_at=t.created_at,
    )  # fmt: skip


def narration_out(db: Session, request: Request, project_id: uuid.UUID) -> NarrationOut:
    project = _project(db, project_id)
    channel = db.get_one(Channel, project.channel_id)
    st = nar.status(db, project)
    scenes = [
        SceneNarrationOut(
            scene_id=s.id, position=s.position, narration=s.narration, planned_s=float(s.duration_s),
            takes=[_take_out(db, t) for t in nar.takes_for(db, project.id, nar.text_sha(s.narration))],
        )
        for s in st.scenes
    ]  # fmt: skip
    return NarrationOut(
        project_id=project.id,
        project_state=project.state,
        working_title=project.working_title,
        editable=project.state in nar.NARRATION_STATES and bool(st.scenes),
        video_voice="OWNER_CLONE" if (project.voice or {}).get("source") == "OWNER_CLONE" else "CHANNEL",
        voice=voice_settings_out(db, request, channel, project),
        scenes=scenes,
        missing=len(st.missing),
        stale_takes=(stale := nar.stale_takes(db, project)),
        can_revoice=project.state in nar.REVOICE_STATES and stale > 0,
        total_s=round(float(nar.total_seconds(db, project)), 1),
        job=_recent_job(db, JobProgress.project_id == project.id, ("content.narration", "media.recording")),
    )


@router.get("/projects/{project_id}/narration", response_model=NarrationOut)
def get_narration(project_id: uuid.UUID, request: Request, db: Db, p: View) -> NarrationOut:
    return narration_out(db, request, project_id)


@router.put("/projects/{project_id}/voice", response_model=NarrationOut, responses=WRITE)
def put_video_voice(
    project_id: uuid.UUID, body: VideoVoiceIn, request: Request, db: Db, p: Edit
) -> NarrationOut:
    """This video only: narrate it in your cloned voice, or go back to the channel's voice. Then press
    "Narrate again" (retry-voice) so TubeForge speaks the scenes again; your own recordings stay."""
    project = _project(db, project_id, lock=True)
    if body.use == "OWNER_CLONE":
        profile = db.get(VoiceProfile, body.voice_profile_id) if body.voice_profile_id else None
        if profile is None or profile.owner_user_id != p.user.id or profile.state != "READY":
            not_ready = "Your voice profile must be READY (samples and consent checked) first."
            raise ProblemError(409, "VOICE_BLOCKED", "Voice not ready", not_ready)
        project.voice = {"source": "OWNER_CLONE", "voice_profile_id": str(profile.id)}
    else:
        project.voice = None
    db.flush()
    revoice(db, [project])
    _audit(request, db, p, "narration.video_voice", project, use=body.use)
    db.commit()
    return narration_out(db, request, project.id)


@router.post(
    "/projects/{project_id}/scenes/{scene_id}/recording",
    response_model=QueuedOut,
    status_code=202,
    responses=WRITE,
    openapi_extra={
        "requestBody": {
            "required": True,
            "description": "Your own take of this scene as the raw body: 16-bit WAV, 16–48 kHz, ≤ 10 min.",
            "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload_recording(
    project_id: uuid.UUID, scene_id: uuid.UUID, request: Request, db: Db, p: Edit
) -> Any:
    """Your own recording of one scene; the job ``media.recording`` checks, cleans and selects it."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise ProblemError(413, "TOO_LARGE", "Too large", "A take must be 60 MB or smaller.")
    if bytes(data[:4]) != b"RIFF" or bytes(data[8:12]) != b"WAVE":
        raise ProblemError(415, "UNSUPPORTED_TYPE", "Not a WAV", "Send the take as a WAV file.")
    import hashlib

    idem = Idempotency(
        db, request, p.user.id, {"scene": str(scene_id), "sha256": hashlib.sha256(data).hexdigest()}
    )
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    scene = db.get(Scene, scene_id)
    board = db.get(Storyboard, scene.storyboard_id) if scene else None
    if scene is None or board is None or board.project_id != project.id:
        raise not_found("No such scene in this project.")
    if project.state not in nar.NARRATION_STATES:
        raise ProblemError(
            409, "NOT_EDITABLE", "Not now", f"Narration can be recorded at Voice-over, not {project.state}."
        )
    staging = _data_dir(request) / "uploads" / "recordings"
    staging.mkdir(parents=True, exist_ok=True)
    path = staging / f"{uuid.uuid4()}.wav"
    path.write_bytes(bytes(data))
    job = defer_in_transaction(
        db, "media.recording", queue="heavy",
        args={"scene_id": str(scene.id), "file": path.name, "user_id": str(p.user.id)},
    )  # fmt: skip
    _audit(request, db, p, "narration.recording_uploaded", project, scene=scene.position, bytes=len(data))
    out = QueuedOut(job_id=job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post("/narration/{take_id}/select", response_model=TakeOut, responses=WRITE)
def select_take(take_id: uuid.UUID, request: Request, db: Db, p: Edit) -> TakeOut:
    take = db.get(NarrationSegment, take_id)
    if take is None:
        raise not_found("No such take.")
    try:
        chosen = nar.select_take(db, take.id)
    except AudioError as exc:
        raise ProblemError(409, "NOT_EDITABLE", "Not now", str(exc)) from exc
    _audit(request, db, p, "narration.take_selected", _project(db, take.project_id), take=chosen.take)
    out = _take_out(db, chosen)
    db.commit()
    return out
