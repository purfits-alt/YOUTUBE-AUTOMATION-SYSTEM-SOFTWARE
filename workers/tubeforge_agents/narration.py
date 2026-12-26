"""Narration per scene (Phase 8 step C): TTS with a licensed voice, or the owner's own recording.

- The channel's voice choice (``voice_configurations``) says how: ``TTS`` (a registry voice) or
  ``OWNER_RECORDING`` (the owner records each scene in the Voiceover Studio). Without a saved choice
  TubeForge uses the first usable free voice for the channel's language, and asks the owner to
  record if there is none (e.g. Urdu before the listening check).
- :func:`run_narration` (job ``content.narration``) speaks every scene that has no take yet, cleans
  each take (:mod:`tubeforge_media.audio`) and stores it with a rights record. Then it is the
  owner's turn: listen, record any scene yourself, and press **Use this narration** (:func:`finish`:
  ``narration_ready`` with the guards ``narration_complete`` + ``voice_consent_valid``).
- :func:`add_recording` stores the owner's own take (OWNER_CREATED rights) and selects it.
- A take belongs to the scene's **words**: it is found by the text's sha256, so it stays valid when
  the owner saves a new storyboard version (the words never change there).
- Never a voice that is not the owner's own or a licensed TTS voice (ADR-0019; cloning is step D).
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from tubeforge_media import audio
from tubeforge_media.tts import clone, engines, registry

from tubeforge import progress
from tubeforge.assets import Rights, add_asset
from tubeforge.audit import Actor
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    Channel,
    MediaAsset,
    NarrationSegment,
    Scene,
    Storyboard,
    SystemSettings,
    VideoProject,
    VoiceConfiguration,
    VoiceProfile,
)
from tubeforge.notifications import notify_owners
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.secrets import SecretBox
from tubeforge_agents.discovery import PipelineError
from tubeforge_agents.storyboard import _split, latest_storyboard, scenes_of

ORCH = Actor("ORCH", "orchestrator")
A15 = "A15_VOICEOVER"
#: The owner may record or change takes until video assembly starts (Phase 9).
NARRATION_STATES = {"VOICEOVER"}
#: Past the voice-over, the owner can send a video back to be narrated again (owner report 2026-12-26:
#: the clone applied after the narration was made did not reach the video).
REVOICE_STATES = {"ROUGH_CUT_REVIEW"}
SOURCES = ("OWNER_RECORDING", "TTS")


def text_sha(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------- voice choice
def accepted_voices(db: Session) -> set[str]:
    """Voices the owner listened to and accepted (``system_settings.settings.voice_checks``)."""
    row = db.get(SystemSettings, 1)
    checks: dict[str, Any] = dict((row.settings or {}).get("voice_checks", {})) if row else {}
    return {vid for vid, c in checks.items() if isinstance(c, dict) and c.get("accepted")}


def set_listening_check(
    db: Session, voice_id: str, accepted: bool, user_id: uuid.UUID, now: datetime
) -> None:
    row = db.get_one(SystemSettings, 1, with_for_update=True)
    settings = dict(row.settings or {})
    checks = dict(settings.get("voice_checks", {}))
    checks[voice_id] = {"accepted": accepted, "by": str(user_id), "at": now.isoformat()}
    row.settings = {**settings, "voice_checks": checks}


@dataclass(frozen=True)
class VoiceChoice:
    source: str  # TTS | OWNER_RECORDING | OWNER_CLONE
    voice: registry.Voice | None  # the TubeForge voice that speaks (for a clone: the base voice)
    speed: float
    saved: bool  # False: TubeForge's default (no saved choice)
    blocked: str | None  # why TTS / the clone cannot be used (then the owner records)
    style: registry.Style = field(default_factory=lambda: registry.style(None))
    profile_id: uuid.UUID | None = None


def channel_language(channel: Channel) -> str:
    return channel.content_language or "en"


def voice_choice(
    db: Session, channel: Channel, data_dir: Path | None = None, project: VideoProject | None = None
) -> VoiceChoice:
    """The narration choice: the video's own (``video_projects.voice``, owner 2026-12-26) or else the
    channel's; with ``data_dir`` the clone's installation is checked too."""
    own = (project.voice if project is not None else None) or {}
    if own.get("source") == "OWNER_CLONE" and own.get("voice_profile_id"):
        base = _channel_choice(db, channel, data_dir)
        voice = base.voice or registry.default_voice(
            channel_language(channel), monetised=bool(channel.is_monetised), accepted=accepted_voices(db)
        )
        if voice is None:
            why = "No TubeForge voice can start your clone in this language yet: listen to one and accept it."
            return VoiceChoice("OWNER_CLONE", None, base.speed, True, why, base.style)
        return _clone_choice(
            db, voice, uuid.UUID(str(own["voice_profile_id"])), base.speed, base.style, data_dir
        )
    return _channel_choice(db, channel, data_dir)


def _clone_choice(
    db: Session, voice: registry.Voice, profile_id: uuid.UUID | None, speed: float,
    style: registry.Style, data_dir: Path | None,
) -> VoiceChoice:  # fmt: skip
    profile = db.get(VoiceProfile, profile_id) if profile_id else None
    blocked = None
    if profile is None or profile.state != "READY":
        blocked = "Your voice profile is not ready: finish the consent step in My voice, or record yourself."
    elif data_dir is not None and not clone.installed(data_dir):
        blocked = "Your voice clone is not installed yet: run tubeforge.ps1 install-voice-clone."
    return VoiceChoice("OWNER_CLONE", voice, speed, True, blocked, style, profile.id if profile else None)


def _channel_choice(db: Session, channel: Channel, data_dir: Path | None = None) -> VoiceChoice:
    language = channel_language(channel)
    monetised = bool(channel.is_monetised)
    ok = accepted_voices(db)
    row = db.scalar(
        select(VoiceConfiguration).where(
            VoiceConfiguration.channel_id == channel.id, VoiceConfiguration.language == language
        )
    )
    speed = float(row.speaking_rate) if row else 1.0
    style = registry.style(row.style if row else None)
    if row is not None and row.source == "OWNER_RECORDING":
        return VoiceChoice("OWNER_RECORDING", None, speed, True, None, style)
    voice = registry.get(row.tts_voice_id or "") if row is not None else None
    if voice is None:
        voice = registry.default_voice(language, monetised=monetised, accepted=ok)
        if voice is None:
            return VoiceChoice(
                "OWNER_RECORDING", None, speed, row is not None,
                "No free voice can narrate this channel yet: record it yourself, or listen to a voice "
                "and accept it in the Voiceover Studio.",
            )  # fmt: skip
    blocked = registry.blocked_reason(voice, language=language, monetised=monetised, accepted=voice.id in ok)
    if row is not None and row.source == "OWNER_CLONE":
        clone_choice = _clone_choice(db, voice, row.voice_profile_id, speed, style, data_dir)
        return clone_choice if clone_choice.blocked else replace(clone_choice, blocked=blocked)
    return VoiceChoice("TTS", voice, speed, row is not None, blocked, style)


def speak_styled(
    data_dir: Path, voice: registry.Voice, text: str, speed: float, style: registry.Style
) -> audio.Pcm:
    """Speak the text in a style: sentence by sentence at the style's pace, with its pauses between."""
    parts = _split(text) or [text]
    joined: audio.Pcm | None = None
    for part in parts:
        pcm = audio.read_wav(engines.speak(data_dir, voice, part, speed * style.speed))
        joined = pcm if joined is None else audio.join(joined, pcm, pause_s=style.pause_s)
    assert joined is not None
    return audio.clean(joined)


# -------------------------------------------------------------------------------------- takes
def _current_scenes(db: Session, project: VideoProject) -> list[Scene]:
    board = latest_storyboard(db, project.id)
    return scenes_of(db, board.id) if board else []


def takes_for(db: Session, project_id: uuid.UUID, sha: str) -> list[NarrationSegment]:
    return list(
        db.scalars(
            select(NarrationSegment)
            .where(NarrationSegment.project_id == project_id, NarrationSegment.text_sha256 == sha)
            .order_by(NarrationSegment.take)
        )
    )


def selected_take(db: Session, project_id: uuid.UUID, sha: str) -> NarrationSegment | None:
    return next((t for t in reversed(takes_for(db, project_id, sha)) if t.selected), None)


def _add_take(
    db: Session,
    data_dir: Path,
    project: VideoProject,
    scene: Scene,
    pcm: audio.Pcm,
    *,
    source: str,
    rights: Rights,
    created_by: tuple[str, str],
) -> NarrationSegment:
    sha = text_sha(scene.narration)
    asset = add_asset(
        db,
        data_dir,
        audio.to_wav(pcm),
        mime_type="audio/wav",
        kind="AUDIO_NARRATION",
        origin={"OWNER_RECORDING": "OWNER_RECORDING", "OWNER_CLONE": "VOICE_CLONE"}.get(source, "TTS"),
        rights=rights,
        created_by=created_by,
        channel_id=project.channel_id,
        project_id=project.id,
        duration_s=pcm.seconds,
    )
    number = (
        db.scalar(
            select(func.coalesce(func.max(NarrationSegment.take), 0)).where(
                NarrationSegment.project_id == project.id, NarrationSegment.text_sha256 == sha
            )
        )
        or 0
    ) + 1
    db.execute(
        update(NarrationSegment)
        .where(NarrationSegment.project_id == project.id, NarrationSegment.text_sha256 == sha)
        .values(selected=False)
    )
    take = NarrationSegment(
        id=uuid7(),
        project_id=project.id,
        scene_id=scene.id,
        source=source,
        audio_asset_id=asset.id,
        text_sha256=sha,
        take=number,
        selected=True,
    )
    db.add(take)
    db.flush()
    return take


def tts_rights(voice: registry.Voice, scene: Scene, speed: float) -> Rights:
    engine = registry.engines()[voice.engine]
    return Rights(
        basis="MODEL_OUTPUT",
        licence_name=f"{voice.label}: {voice.licence} ({engine.label})",
        licence_url=voice.licence_url,
        commercial_use_allowed=voice.commercial_use == "OK",
        attribution_required=voice.attribution is not None,
        attribution_text=voice.attribution,
        source_provider=voice.engine,
        lineage={
            "voice_id": voice.id,
            "engine": engine.label,
            "engine_licence": engine.licence,
            "voice_licence": voice.licence,
            "commercial_use": voice.commercial_use,
            "speed": speed,
            "scene_id": str(scene.id),
            "text_sha256": text_sha(scene.narration),
        },
    )


def clone_rights(base: Rights, profile_id: uuid.UUID) -> Rights:
    """The owner's cloned voice: their own voice (consent on record), spoken via a licensed base voice."""
    return Rights(
        basis="MODEL_OUTPUT",
        licence_name=f"Your own voice (clone, consent recorded) over {base.licence_name}",
        licence_url=base.licence_url,
        commercial_use_allowed=base.commercial_use_allowed,
        attribution_required=base.attribution_required,
        attribution_text=base.attribution_text,
        source_provider="OPENVOICE_V2",
        lineage={**base.lineage, "voice_source": "owner_clone", "voice_profile_id": str(profile_id)},
    )


def add_recording(
    db: Session, data_dir: Path, scene_id: uuid.UUID, wav: bytes, user_id: uuid.UUID
) -> NarrationSegment:
    """The owner's own take of one scene: checked, cleaned, stored with OWNER_CREATED rights, selected."""
    scene = db.get_one(Scene, scene_id)
    project = _project_of(db, scene)
    if project.state not in NARRATION_STATES:
        raise audio.AudioError(
            f"Narration can be recorded while the project is at Voice-over, not {project.state}."
        )
    pcm = audio.clean(audio.read_wav(wav))
    rights = Rights(
        basis="OWNER_CREATED",
        licence_name="Your own voice recording",
        commercial_use_allowed=True,
        lineage={"recorded_by": str(user_id), "scene_id": str(scene.id), "cleaned": "trim + peak −1 dBFS"},
    )
    return _add_take(db, data_dir, project, scene, pcm, source="OWNER_RECORDING", rights=rights,
                     created_by=("USER", str(user_id)))  # fmt: skip


def select_take(db: Session, take_id: uuid.UUID) -> NarrationSegment:
    take = db.get_one(NarrationSegment, take_id)
    project = db.get_one(VideoProject, take.project_id)
    if project.state not in NARRATION_STATES:
        raise audio.AudioError(
            f"Takes can be changed while the project is at Voice-over, not {project.state}."
        )
    db.execute(
        update(NarrationSegment)
        .where(
            NarrationSegment.project_id == take.project_id, NarrationSegment.text_sha256 == take.text_sha256
        )
        .values(selected=False)
    )
    take.selected = True
    db.flush()
    return take


def _project_of(db: Session, scene: Scene) -> VideoProject:
    board = db.get_one(Storyboard, scene.storyboard_id)
    return db.get_one(VideoProject, board.project_id)


# ------------------------------------------------------------------------------------- status
@dataclass
class NarrationStatus:
    scenes: list[Scene]
    missing: list[Scene]
    sources: set[str]
    licence_ok: bool  # every TTS take may be used on this channel


def status(db: Session, project: VideoProject) -> NarrationStatus:
    channel = db.get_one(Channel, project.channel_id)
    scenes = _current_scenes(db, project)
    missing, sources, licence_ok = [], set(), True
    for scene in scenes:
        take = selected_take(db, project.id, text_sha(scene.narration))
        if take is None:
            missing.append(scene)
            continue
        sources.add(take.source)
        if take.source in ("TTS", "OWNER_CLONE"):
            asset = db.get_one(MediaAsset, take.audio_asset_id)
            rights = db.get(AssetRights, asset.id)
            commercial = bool(rights and rights.commercial_use_allowed)
            if channel.is_monetised and not commercial:
                licence_ok = False
    return NarrationStatus(scenes, missing, sources, licence_ok)


def stale_takes(db: Session, project: VideoProject, choice: VoiceChoice | None = None) -> int:
    """How many scenes are narrated by TubeForge in another voice than the one chosen now (the channel's
    or this video's): they are spoken again by "Make the voice-over again". Your own recordings never
    count; nothing counts while the choice is to record yourself or is blocked."""
    if choice is None:
        choice = voice_choice(db, db.get_one(Channel, project.channel_id), None, project)
    if choice.source == "OWNER_RECORDING" or choice.voice is None:
        return 0
    n = 0
    for s in status(db, project).scenes:
        take = selected_take(db, project.id, text_sha(s.narration))
        if take is None or take.source not in ("TTS", "OWNER_CLONE"):
            continue
        lineage = db.get_one(AssetRights, take.audio_asset_id).lineage or {}
        if choice.source == "OWNER_CLONE":
            same = take.source == "OWNER_CLONE" and lineage.get("voice_profile_id") == str(choice.profile_id)
        else:
            same = take.source == "TTS" and lineage.get("voice_id") == choice.voice.id
        n += not same
    return n


def facts(db: Session, project: VideoProject) -> dict[str, Any]:
    """The guard payload for ``narration_ready`` (``narration_complete``, ``voice_consent_valid``)."""
    st = status(db, project)
    out: dict[str, Any] = {
        "scenes_without_narration": len(st.missing) if st.scenes else 1,
        "voice_source": "tts" if "TTS" in st.sources else "owner_recording",
        "tts_licence_commercial": st.licence_ok,
    }
    if "OWNER_CLONE" in st.sources:
        profiles = {
            str(db.get_one(AssetRights, t.audio_asset_id).lineage.get("voice_profile_id"))
            for s in st.scenes
            if (t := selected_take(db, project.id, text_sha(s.narration))) and t.source == "OWNER_CLONE"
        }
        # Every clone take must come from one READY profile (the guard checks its consent).
        out["voice_source"] = "owner_clone"
        out["voice_profile_id"] = profiles.pop() if len(profiles) == 1 else None
    return out


def finish(db: Session, project: VideoProject, *, now: datetime | None = None) -> None:
    """Use this narration: move to video assembly (the guards check every scene and every licence)."""
    engine.transition(
        db, MACHINES["video_project"], project.id, "narration_ready", actor=ORCH, payload=facts(db, project),
        idempotency_key=f"narration-ready:{project.id}:{project.version}", now=now,
    )  # fmt: skip


# ----------------------------------------------------------------------------------- pipeline
@dataclass
class NarrationResult:
    spoken: int
    waiting_for_owner: int
    moved_on: bool


def run_narration(
    db: Session,
    data_dir: Path,
    project_id: uuid.UUID,
    *,
    redo: bool = False,
    box: SecretBox | None = None,
    now: datetime | None = None,
) -> NarrationResult:
    project = db.get_one(VideoProject, project_id)
    if project.state != "VOICEOVER":
        raise PipelineError("FAILED", f"The project is {project.state}, not VOICEOVER.")
    scenes = _current_scenes(db, project)
    if not scenes:
        raise PipelineError("FAILED", "There is no storyboard yet.")
    channel = db.get_one(Channel, project.channel_id)
    choice = voice_choice(db, channel, data_dir, project)
    todo: list[Scene] = []
    for s in scenes:
        take = selected_take(db, project.id, text_sha(s.narration))
        if take is None or (redo and take.source in ("TTS", "OWNER_CLONE")):
            todo.append(s)
    if choice.source == "OWNER_RECORDING" or choice.voice is None or choice.blocked:
        why = choice.blocked or "This channel narrates with your own voice."
        notify_owners(
            db,
            event_type="narration.record",
            severity="INFO",
            title="Your turn: record the narration",
            body=f"“{project.working_title}”: {len(todo)} scene(s) to record. {why}"[:300],
            dedup_key=f"narration-record:{project.id}",
            channel_id=project.channel_id,
            link=f"/projects/{project.id}/voice",
            entity_type="video_project",
            entity_id=project.id,
        )
        db.commit()
        return NarrationResult(0, len(todo), False)
    voice = choice.voice
    target = None
    if choice.source == "OWNER_CLONE":
        from tubeforge_agents.voice_profiles import VoiceError, embedding_of

        profile = db.get_one(VoiceProfile, choice.profile_id)
        if box is None:
            raise PipelineError("FAILED", "The voice clone needs the master key.")
        try:
            target = embedding_of(box, profile)
        except VoiceError as exc:
            raise PipelineError("FAILED", str(exc)) from exc
    for i, scene in enumerate(todo):
        progress.report(5 + 85 * i // max(len(todo), 1), f"Speaking scene {scene.position} of {len(scenes)}")
        try:
            pcm = speak_styled(data_dir, voice, scene.narration, choice.speed, choice.style)
            if target is not None:
                pcm = audio.clean(audio.read_wav(clone.convert(data_dir, audio.to_wav(pcm), target)))
        except (engines.TtsError, audio.AudioError) as exc:
            raise PipelineError("FAILED", str(exc)) from exc
        rights = tts_rights(voice, scene, choice.speed)
        source = "TTS"
        if target is not None and choice.profile_id is not None:
            source = "OWNER_CLONE"
            rights = clone_rights(rights, choice.profile_id)
        rights.lineage["style"] = choice.style.id
        _add_take(db, data_dir, project, scene, pcm, source=source, rights=rights, created_by=("AGENT", A15))
    db.flush()
    if todo:
        notify_owners(
            db,
            event_type="narration.ready",
            severity="INFO",
            title="Narration ready: listen to it",
            body=f"“{project.working_title}”: every scene is narrated with "
            f"{'your own voice' if target is not None else voice.label}. Listen in the "
            "Voiceover Studio, record any scene yourself if you like, then press Use this narration.",
            dedup_key=f"narration-ready:{project.id}",
            channel_id=project.channel_id,
            link=f"/projects/{project.id}/voice",
            entity_type="video_project",
            entity_id=project.id,
        )
    db.commit()
    return NarrationResult(len(todo), 0, False)


def total_seconds(db: Session, project: VideoProject) -> Decimal:
    st = status(db, project)
    total = Decimal(0)
    for scene in st.scenes:
        take = selected_take(db, project.id, text_sha(scene.narration))
        if take is not None:
            total += db.get_one(MediaAsset, take.audio_asset_id).duration_s or Decimal(0)
    return total


# ------------------------------------------------------------------------------------ preview
SAMPLE_TEXT = {
    "en": "Hello. This is how your videos could sound with this voice.",
    "es": "Hola. Así podrían sonar tus vídeos con esta voz.",
    "fr": "Bonjour. Voici comment vos vidéos pourraient sonner avec cette voix.",
    "de": "Hallo. So könnten deine Videos mit dieser Stimme klingen.",
    "ur": "السلام علیکم۔ اس آواز کے ساتھ آپ کی ویڈیوز ایسی سنائی دیں گی۔",
}


def preview_asset(db: Session, voice_id: str) -> MediaAsset | None:
    """The latest preview of a voice (any channel)."""
    return db.scalar(
        select(MediaAsset)
        .join(AssetRights, AssetRights.asset_id == MediaAsset.id)
        .where(AssetRights.lineage["preview_voice"].astext == voice_id, MediaAsset.deleted_at.is_(None))
        .order_by(MediaAsset.created_at.desc())
        .limit(1)
    )


def make_preview(
    db: Session, data_dir: Path, channel_id: uuid.UUID, voice_id: str, text: str = ""
) -> MediaAsset:
    """A short sample of a voice (job ``media.voice_preview``), so the owner can listen before choosing."""
    voice = registry.get(voice_id)
    if voice is None:
        raise PipelineError("FAILED", f"There is no voice {voice_id!r}.")
    words = " ".join(text.split())[:300] or SAMPLE_TEXT.get(voice.language, SAMPLE_TEXT["en"])
    progress.report(20, f"Speaking a sample with {voice.label}")
    try:
        pcm = audio.clean(audio.read_wav(engines.speak(data_dir, voice, words, 1.0)))
    except (engines.TtsError, audio.AudioError) as exc:
        raise PipelineError("FAILED", str(exc)) from exc
    engine_info = registry.engines()[voice.engine]
    asset = add_asset(
        db,
        data_dir,
        audio.to_wav(pcm),
        mime_type="audio/wav",
        kind="AUDIO_NARRATION",
        origin="TTS",
        rights=Rights(
            basis="MODEL_OUTPUT",
            licence_name=f"{voice.label}: {voice.licence} ({engine_info.label})",
            licence_url=voice.licence_url,
            commercial_use_allowed=voice.commercial_use == "OK",
            attribution_required=voice.attribution is not None,
            attribution_text=voice.attribution,
            source_provider=voice.engine,
            lineage={"preview_voice": voice.id, "text": words},
        ),
        created_by=("AGENT", A15),
        channel_id=channel_id,
        duration_s=pcm.seconds,
        retention_class="CACHE",
    )
    db.flush()
    return asset
