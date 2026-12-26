"""My voice (Voiceover Studio, Phase 8 step D, ADR-0019): the owner's own voice profile and clone.

Owner only (``voice.profile``). Audio is accepted only with a single-use recording token from the
live recorder (no file upload), encrypted at once and never served back. Consent is checked by the
job ``voice.verify`` (spoken one-time code + same speaker).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Request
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
from tubeforge.api.v1.voice import _recent_job
from tubeforge.audit import record
from tubeforge.db.models import JobProgress, User, VoiceConsent, VoiceProfile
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
Command = Literal["samples-done", "disable", "enable", "delete"]


class VoiceConsentOut(BaseModel):
    result: str
    code_matched: bool
    speaker_similarity: float
    threshold: float
    recorded_at: datetime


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
            recorded_at=consent.recorded_at,
        ) if consent else None,
        clone_installed=clone.installed(_data_dir(request)),
        job=_recent_job(db, JobProgress.entity_id == p.id, ("voice.verify",)),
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
    profile_id: uuid.UUID, body: RecordingSessionIn, db: Db, p: Owner
) -> RecordingSessionOut:
    """Start one live recording: a single-use token and the text to read (with a code for consent)."""
    profile = _mine(db, profile_id, p.user, lock=True)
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
