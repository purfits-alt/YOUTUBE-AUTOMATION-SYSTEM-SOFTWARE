"""My voice (Voiceover Studio, Phase 8 step D, ADR-0019): the owner's own voice profile and clone.

Owner only (``voice.profile``). Audio is accepted only with a single-use recording token from the
live recorder (no file upload) and encrypted at once. Consent is checked by the job ``voice.verify``
(spoken one-time code + same speaker).

Owner request 2026-12-26 (ADR-0019 amendment): the owner can listen to their own recordings (only the
owner, decrypted on request, never cached, audited), remove a sample, hear a sentence in the cloned
voice, and apply the clone to channels in one step. A check that cannot run returns the profile to
consent with the reason instead of leaving it "Checking…".
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_agents import voice_profiles as vp
from tubeforge_media.audio import MAX_BYTES, AudioError
from tubeforge_media.tts import clone

from tubeforge.api.deps import Db, Principal, require, require_recent_reauth
from tubeforge.api.errors import ProblemError, problem_doc
from tubeforge.api.v1.pipeline import JobProgressOut
from tubeforge.api.v1.projects import QueuedOut
from tubeforge.api.v1.voice import _recent_job, channel_projects, revoice
from tubeforge.audit import record
from tubeforge.db.models import (
    Channel,
    JobProgress,
    MediaAsset,
    User,
    VoiceConfiguration,
    VoiceConsent,
    VoiceProfile,
    WorkflowTransition,
)
from tubeforge.orchestrator.engine import TransitionRejected
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["voice-profiles"])
Owner = Annotated[Principal, Depends(require("voice.profile"))]
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_NOW / GUARD_FAILED / INVALID_TRANSITION"),
    413: problem_doc("TOO_LARGE"),
    415: problem_doc("UNSUPPORTED_TYPE: send the live recording as WAV"),
    422: problem_doc("RECORDING_INVALID / VALIDATION_ERROR"),
}
RAW_WAV = {
    "requestBody": {
        "required": True,
        "description": "The live recording as the raw body (16-bit WAV). Needs the X-Recording-Token header.",
        "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
    }
}
Command = Literal["samples-done", "disable", "enable", "delete", "record-consent-again"]


class VoiceConsentOut(BaseModel):
    result: str
    code_matched: bool
    speaker_similarity: float
    threshold: float
    recorded_at: datetime
    code_shown: str = ""  # the one-time code of that recording (already used, never valid again)
    code_heard: str = ""  # the digits the local speech-to-text heard, in order


class RecordingOut(BaseModel):
    id: uuid.UUID
    kind: Literal["SAMPLE", "CONSENT", "PREVIEW"]
    seconds: float
    recorded_at: datetime
    audio_url: str = Field(description="Owner only; decrypted on request, never cached.")


class ClonedChannelOut(BaseModel):
    channel_id: uuid.UUID
    title: str


class VoiceProfileOut(BaseModel):
    id: uuid.UUID
    label: str
    state: str
    samples: int
    sample_seconds: float
    need_seconds: float
    consent: VoiceConsentOut | None
    clone_installed: bool
    job: JobProgressOut | None
    problem: str | None = Field(default=None, description="Why the last check could not run, if it did not.")
    recordings: list[RecordingOut] = []
    channels: list[ClonedChannelOut] = Field(default=[], description="Channels narrated in this voice.")
    install_command: str = "tubeforge.ps1 install-voice-clone"


class VoiceProfileIn(BaseModel):
    label: Annotated[str, Field(min_length=1, max_length=40)] = "My voice"


class RecordingSessionIn(BaseModel):
    purpose: Literal["SAMPLE", "CONSENT"]


class RecordingSessionOut(BaseModel):
    token: str = Field(description="Send it back as X-Recording-Token with this one recording (10 minutes).")
    prompt_text: str = Field(description="What to read aloud.")
    one_time_code: str | None
    expires_at: datetime


def _data_dir(request: Request) -> Path:
    path: Path = request.app.state.settings.resolved_data_dir
    return path


def _need(db: Session) -> float:
    from tubeforge.db.models import SystemSettings

    row = db.get(SystemSettings, 1)
    return float(((row.settings if row else None) or {}).get("voice_min_sample_seconds", 180))


def _recordings(db: Session, p: VoiceProfile) -> list[RecordingOut]:
    kinds: list[tuple[uuid.UUID, Literal["SAMPLE", "CONSENT", "PREVIEW"]]] = [
        *((a, "SAMPLE") for a in p.sample_asset_ids or []),
        *((a, "CONSENT") for a in vp.consent_asset_ids(db, p)[:1]),
    ]
    if p.preview_asset_id is not None:
        kinds.append((p.preview_asset_id, "PREVIEW"))
    out = []
    for asset_id, kind in kinds:
        asset = db.get(MediaAsset, asset_id)
        if asset is None or asset.deleted_at is not None:
            continue
        out.append(RecordingOut(
            id=asset.id, kind=kind, seconds=float(asset.duration_s or 0), recorded_at=asset.created_at,
            audio_url=f"/api/v1/voice-profiles/{p.id}/recordings/{asset.id}/audio",
        ))  # fmt: skip
    return out


def _problem(db: Session, p: VoiceProfile) -> str | None:
    if p.state != "CONSENT_PENDING":
        return None
    last = db.scalar(
        select(WorkflowTransition)
        .where(WorkflowTransition.entity_type == "voice_profile", WorkflowTransition.entity_id == p.id)
        .order_by(WorkflowTransition.id.desc())
    )
    if last is None or last.event != "check_failed":
        return None
    job = _recent_job(db, JobProgress.entity_id == p.id, ("voice.verify",))
    return (
        job.message if job and job.message else None
    ) or "The check could not run. Record the consent again."


def _channels(db: Session, p: VoiceProfile) -> list[ClonedChannelOut]:
    rows = db.execute(
        select(Channel.id, Channel.name)
        .join(VoiceConfiguration, VoiceConfiguration.channel_id == Channel.id)
        .where(VoiceConfiguration.voice_profile_id == p.id, VoiceConfiguration.source == "OWNER_CLONE")
        .where(Channel.deleted_at.is_(None))
        .order_by(Channel.name)
    )
    return [ClonedChannelOut(channel_id=cid, title=title or "") for cid, title in rows]


def profile_out(db: Session, request: Request, p: VoiceProfile) -> VoiceProfileOut:
    consent = db.scalar(
        select(VoiceConsent)
        .where(VoiceConsent.voice_profile_id == p.id)
        .order_by(VoiceConsent.recorded_at.desc())
    )
    return VoiceProfileOut(
        id=p.id, label=p.label, state=p.state, samples=len(p.sample_asset_ids or []),
        sample_seconds=float(p.sample_seconds or 0), need_seconds=_need(db),
        consent=VoiceConsentOut(
            result=consent.result, code_matched=consent.code_matched,
            speaker_similarity=float(consent.speaker_similarity), threshold=float(consent.threshold),
            recorded_at=consent.recorded_at, code_shown=consent.one_time_code,
            code_heard=clone.spoken_digits(consent.stt_transcript or "")[:40],
        ) if consent else None,
        clone_installed=clone.installed(_data_dir(request)),
        job=_recent_job(db, JobProgress.entity_id == p.id, ("voice.verify", "voice.clone_preview")),
        problem=_problem(db, p), recordings=_recordings(db, p), channels=_channels(db, p),
    )  # fmt: skip


def _mine(db: Session, profile_id: uuid.UUID, user: User, *, lock: bool = False) -> VoiceProfile:
    try:
        profile = vp.owned(db, profile_id, user.id)
    except vp.VoiceError as exc:
        raise ProblemError(404, "NOT_FOUND", "Not found", str(exc)) from exc
    if lock:
        db.refresh(profile, with_for_update=True)
    return profile


@router.get("/voice-profiles", response_model=list[VoiceProfileOut])
def list_profiles(request: Request, db: Db, p: Owner) -> list[VoiceProfileOut]:
    rows = db.scalars(
        select(VoiceProfile)
        .where(VoiceProfile.owner_user_id == p.user.id, VoiceProfile.state != "DELETED")
        .order_by(VoiceProfile.created_at)
    )
    return [profile_out(db, request, r) for r in rows]


@router.post("/voice-profiles", response_model=VoiceProfileOut, status_code=201, responses=WRITE)
def create_profile(body: VoiceProfileIn, request: Request, db: Db, p: Owner) -> VoiceProfileOut:
    profile = vp.create_profile(db, p.user, body.label)
    record(
        db,
        actor=p.actor,
        action="voice_profile.created",
        entity_type="voice_profile",
        entity_id=str(profile.id),
    )
    db.commit()
    return profile_out(db, request, profile)


@router.post(
    "/voice-profiles/{profile_id}/recording-session", response_model=RecordingSessionOut, responses=WRITE
)
def recording_session(
    profile_id: uuid.UUID, body: RecordingSessionIn, request: Request, db: Db, p: Owner
) -> RecordingSessionOut:
    """Start one live recording: a single-use token and the text to read (with a code for consent)."""
    profile = _mine(db, profile_id, p.user, lock=True)
    if body.purpose == "CONSENT" and not clone.installed(request.app.state.settings.resolved_data_dir):
        raise ProblemError(
            409, "CLONE_NOT_INSTALLED", "Install the voice clone first",
            "Your consent is checked by the voice-clone tools, which are not installed on this PC yet. "
            "Run tubeforge.ps1 install-voice-clone (about 1.5 GB), then record the consent.",
        )  # fmt: skip
    try:
        token, row = vp.issue_token(
            db, profile, body.purpose, p.user.display_name or "the owner", datetime.now(UTC)
        )
    except vp.VoiceError as exc:
        raise ProblemError(409, "NOT_NOW", "Not now", str(exc)) from exc
    db.commit()
    return RecordingSessionOut(
        token=token, prompt_text=row.prompt_text, one_time_code=row.one_time_code, expires_at=row.expires_at
    )


async def _body(request: Request) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise ProblemError(413, "TOO_LARGE", "Too large", "A recording must be 60 MB or smaller.")
    if bytes(data[:4]) != b"RIFF" or bytes(data[8:12]) != b"WAVE":
        raise ProblemError(415, "UNSUPPORTED_TYPE", "Not a WAV", "Send the live recording as WAV.")
    return bytes(data)


@router.post(
    "/voice-profiles/{profile_id}/samples",
    response_model=VoiceProfileOut,
    responses=WRITE,
    openapi_extra=RAW_WAV,
)
async def add_sample(
    profile_id: uuid.UUID,
    request: Request,
    db: Db,
    p: Owner,
    x_recording_token: Annotated[str, Header(max_length=100)] = "",
) -> VoiceProfileOut:
    """One live sample (read the shown passage). Encrypted at once; never served back."""
    data = await _body(request)
    profile = _mine(db, profile_id, p.user, lock=True)
    try:
        vp.add_sample(
            db,
            request.app.state.secret_box,
            _data_dir(request),
            profile,
            data,
            x_recording_token,
            datetime.now(UTC),
        )
    except (vp.VoiceError, AudioError) as exc:
        db.rollback()
        raise ProblemError(422, "RECORDING_INVALID", "Not saved", str(exc)) from exc
    record(db, actor=p.actor, action="voice_profile.sample_added", entity_type="voice_profile",
           entity_id=str(profile.id), details={"seconds": float(profile.sample_seconds)})  # fmt: skip
    db.commit()
    return profile_out(db, request, profile)


@router.post(
    "/voice-profiles/{profile_id}/consent", response_model=QueuedOut, status_code=202, responses=WRITE,
    openapi_extra=RAW_WAV,
)  # fmt: skip
async def add_consent(
    profile_id: uuid.UUID,
    request: Request,
    db: Db,
    p: Owner,
    x_recording_token: Annotated[str, Header(max_length=100)] = "",
) -> QueuedOut:
    """The live consent recording; the job ``voice.verify`` checks the code and the speaker."""
    data = await _body(request)
    profile = _mine(db, profile_id, p.user, lock=True)
    try:
        asset, token_row = vp.add_consent(
            db,
            request.app.state.secret_box,
            _data_dir(request),
            profile,
            data,
            x_recording_token,
            datetime.now(UTC),
        )
    except (vp.VoiceError, AudioError) as exc:
        db.rollback()
        raise ProblemError(422, "RECORDING_INVALID", "Not saved", str(exc)) from exc
    except TransitionRejected as exc:
        db.rollback()
        raise ProblemError(409, "GUARD_FAILED", "Not yet", str(exc)) from exc
    args = {"profile_id": str(profile.id), "consent_asset_id": str(asset.id), "token_id": str(token_row.id)}
    job = defer_in_transaction(db, "voice.verify", queue="heavy", args=args)
    record(
        db,
        actor=p.actor,
        action="voice_profile.consent_recorded",
        entity_type="voice_profile",
        entity_id=str(profile.id),
    )
    db.commit()
    return QueuedOut(job_id=job)


@router.post("/voice-profiles/{profile_id}/commands/{cmd}", response_model=VoiceProfileOut, responses=WRITE)
def profile_command(
    profile_id: uuid.UUID, cmd: Command, request: Request, db: Db, p: Owner
) -> VoiceProfileOut:
    """Samples done (≥ 3 minutes), disable, enable, or delete (samples, consent audio, embedding and
    every clone take are wiped)."""
    from tubeforge.orchestrator import engine
    from tubeforge.orchestrator.machines import MACHINES

    if cmd == "delete":
        require_recent_reauth(p)  # OAUTH_SECURITY §2: deleting a voice profile is a sensitive action
    profile = _mine(db, profile_id, p.user, lock=True)
    now = datetime.now(UTC)
    try:
        if cmd == "samples-done":
            vp.samples_done(db, profile, now)
        elif cmd == "record-consent-again":
            if profile.state == "VERIFYING" and _recent_running(db, profile):
                raise ProblemError(
                    409, "NOT_NOW", "Still checking", "The check is still running; wait for it."
                )
            vp.record_consent_again(db, profile, now)
        elif cmd == "delete":
            vp.delete_profile(db, _data_dir(request), profile, now)
        else:
            engine.transition(db, MACHINES["voice_profile"], profile.id, cmd, actor=p.actor, now=now)
    except TransitionRejected as exc:
        db.rollback()
        raise ProblemError(409, "GUARD_FAILED", "Not yet", str(exc)) from exc
    record(
        db,
        actor=p.actor,
        action=f"voice_profile.{cmd}",
        entity_type="voice_profile",
        entity_id=str(profile.id),
    )
    db.commit()
    db.refresh(profile)
    return profile_out(db, request, profile)


def _recent_running(db: Session, profile: VoiceProfile) -> bool:
    job = _recent_job(db, JobProgress.entity_id == profile.id, ("voice.verify",))
    return job is not None and job.status == "RUNNING"  # a queued check finds the profile moved on


@router.get(
    "/voice-profiles/{profile_id}/recordings/{asset_id}/audio",
    responses={
        200: {"content": {"audio/wav": {}}, "description": "The recording (WAV)."},
        404: problem_doc("NOT_FOUND"),
    },
    response_class=Response,
)
def recording_audio(
    profile_id: uuid.UUID, asset_id: uuid.UUID, request: Request, db: Db, p: Owner
) -> Response:
    """Listen to one of your own recordings (samples, consent, the clone sample). Owner only."""
    profile = _mine(db, profile_id, p.user)
    try:
        wav = vp.recording_wav(db, request.app.state.secret_box, _data_dir(request), profile, asset_id)
    except (vp.VoiceError, FileNotFoundError) as exc:
        raise ProblemError(404, "NOT_FOUND", "Not found", "That recording is not available.") from exc
    record(db, actor=p.actor, action="voice_profile.recording_played", entity_type="voice_profile",
           entity_id=str(profile.id), details={"asset_id": str(asset_id)})  # fmt: skip
    db.commit()
    headers = {"Cache-Control": "no-store", "Content-Disposition": "inline"}
    return Response(wav, media_type="audio/wav", headers=headers)


@router.delete(
    "/voice-profiles/{profile_id}/samples/{asset_id}", response_model=VoiceProfileOut, responses=WRITE
)
def remove_sample(
    profile_id: uuid.UUID, asset_id: uuid.UUID, request: Request, db: Db, p: Owner
) -> VoiceProfileOut:
    """Remove one sample you did not like (only while still recording samples)."""
    profile = _mine(db, profile_id, p.user, lock=True)
    try:
        vp.remove_sample(db, _data_dir(request), profile, asset_id, datetime.now(UTC))
    except vp.VoiceError as exc:
        db.rollback()
        raise ProblemError(409, "NOT_NOW", "Not now", str(exc)) from exc
    record(db, actor=p.actor, action="voice_profile.sample_removed", entity_type="voice_profile",
           entity_id=str(profile.id), details={"asset_id": str(asset_id)})  # fmt: skip
    db.commit()
    return profile_out(db, request, profile)


class ClonePreviewIn(BaseModel):
    voice_id: Annotated[str, Field(max_length=80)] = Field(
        description="The TubeForge voice the clone starts from."
    )
    text: Annotated[str, Field(max_length=300)] = ""


@router.post(
    "/voice-profiles/{profile_id}/preview", response_model=QueuedOut, status_code=202, responses=WRITE
)
def clone_preview(
    profile_id: uuid.UUID, body: ClonePreviewIn, request: Request, db: Db, p: Owner
) -> QueuedOut:
    """Hear a sentence in your cloned voice before it narrates a video."""
    from tubeforge_media.tts import registry

    profile = _mine(db, profile_id, p.user)
    if profile.state != "READY":
        raise ProblemError(409, "NOT_NOW", "Not ready", "Your voice profile must be READY first.")
    if not clone.installed(_data_dir(request)):
        raise ProblemError(409, "CLONE_NOT_INSTALLED", "Install the voice clone first",
                           "Run tubeforge.ps1 install-voice-clone, then try again.")  # fmt: skip
    if registry.get(body.voice_id) is None:
        raise ProblemError(422, "VOICE_INVALID", "Unknown voice", "Choose one of the listed voices.")
    args = {"profile_id": str(profile.id), "voice_id": body.voice_id, "text": body.text}
    job = defer_in_transaction(db, "voice.clone_preview", queue="heavy", args=args)
    db.commit()
    return QueuedOut(job_id=job)


class ApplyIn(BaseModel):
    channel_ids: Annotated[list[uuid.UUID], Field(max_length=50)]
    voice_id: Annotated[str, Field(max_length=80)] | None = Field(
        default=None, description="The TubeForge voice the clone starts from; default: the channel's."
    )


class ApplyResultOut(BaseModel):
    channel_id: uuid.UUID
    title: str
    applied: bool
    message: str


@router.post("/voice-profiles/{profile_id}/apply", response_model=list[ApplyResultOut], responses=WRITE)
def apply_to_channels(
    profile_id: uuid.UUID, body: ApplyIn, request: Request, db: Db, p: Owner
) -> list[ApplyResultOut]:
    """Narrate these channels in your cloned voice (each channel's voice settings, saved in one step)."""
    from tubeforge_agents import narration as nar
    from tubeforge_media.tts import registry

    from tubeforge.db.ids import uuid7

    profile = _mine(db, profile_id, p.user)
    if profile.state != "READY":
        not_ready = "Your voice profile must be READY (samples and consent checked) first."
        raise ProblemError(409, "VOICE_BLOCKED", "Voice not ready", not_ready)
    if not p.has("channel.manage"):
        raise ProblemError(403, "FORBIDDEN", "Not allowed", "You may not change channel settings.")
    results: list[ApplyResultOut] = []
    for channel_id in dict.fromkeys(body.channel_ids):
        channel = db.get(Channel, channel_id)
        if channel is None or channel.deleted_at is not None:
            results.append(
                ApplyResultOut(channel_id=channel_id, title="", applied=False, message="No such channel.")
            )
            continue
        language = nar.channel_language(channel)
        current = nar.voice_choice(db, channel)
        voice = (
            registry.get(body.voice_id or "")
            or current.voice
            or registry.default_voice(
                language, monetised=bool(channel.is_monetised), accepted=nar.accepted_voices(db)
            )
        )
        why = None if voice is None else registry.blocked_reason(
            voice, language=language, monetised=bool(channel.is_monetised),
            accepted=voice.id in nar.accepted_voices(db),
        )  # fmt: skip
        if voice is None or why:
            results.append(ApplyResultOut(
                channel_id=channel.id, title=channel.name, applied=False,
                message=why or "No TubeForge voice can start your clone in this channel's language yet: "
                "listen to one and accept it in the Voiceover Studio.",
            ))  # fmt: skip
            continue
        row = db.scalar(select(VoiceConfiguration).where(
            VoiceConfiguration.channel_id == channel.id, VoiceConfiguration.language == language
        ))  # fmt: skip
        if row is None:
            row = VoiceConfiguration(
                id=uuid7(), channel_id=channel.id, language=language, source="OWNER_CLONE"
            )
            db.add(row)
        row.source, row.tts_voice_id, row.tts_provider_code = "OWNER_CLONE", voice.id, voice.engine
        row.voice_profile_id, row.clone_mode = profile.id, "CONVERTER"
        db.flush()
        details = {"source": "OWNER_CLONE", "voice_id": voice.id, "voice_profile_id": str(profile.id)}
        record(db, actor=p.actor, action="voice.config_saved", entity_type="channel",
               entity_id=str(channel.id), details=details)  # fmt: skip
        done = f"Narrated in your voice (starting from {voice.label})."
        if not clone.installed(_data_dir(request)):
            # owner report 2027-01-02: without the clone tools the videos wait at the voice-over
            done += (
                " Your voice clone is not installed on this PC yet, so videos wait at the voice-over: "
                "run tubeforge.ps1 install-voice-clone (or record the narration yourself)."
            )
            results.append(
                ApplyResultOut(channel_id=channel.id, title=channel.name, applied=True, message=done)
            )
            continue
        queued, waiting = revoice(db, channel_projects(db, channel.id))
        if queued:
            done += f" {queued} video(s) at Voice-over are being narrated again in your voice."
        if waiting:
            names = ", ".join(f"“{w.working_title}”" for w in waiting[:3])
            done += (
                f" Already past the voice-over: {names}. Open it in the AI Video Studio and press "
                "Narrate again in my voice."
            )
        results.append(ApplyResultOut(channel_id=channel.id, title=channel.name, applied=True, message=done))
    db.commit()
    return results
