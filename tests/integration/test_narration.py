"""Phase 8 step C: narration per scene — licensed TTS voice or the owner's own recording."""
# ruff: noqa: E501  (table-style test data)

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import narration as nar
from tubeforge_agents.discovery import PipelineError
from tubeforge_media import audio
from tubeforge_media.tts import engines, registry

from tests.integration.conftest import Env
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    Channel,
    MediaAsset,
    NarrationSegment,
    Notification,
    Scene,
    Storyboard,
    VideoProject,
    VoiceConfiguration,
)
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 28, 6, 0, tzinfo=UTC)
NARRATION = [
    "Your heart slows down at night.",
    "Deep sleep is when the body recovers.",
    "Try an earlier dinner.",
]


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture(autouse=True)
def tone_engine() -> Iterator[list[tuple[str, str, float]]]:
    """A stand-in for Kokoro/Piper: one second of tone per call (the real engines run as programs)."""
    calls: list[tuple[str, str, float]] = []

    def speak(voice: registry.Voice, text: str, speed: float) -> bytes:
        calls.append((voice.id, text, speed))
        return audio.tone(1.0, rate=24_000)

    engines.use_engine(speak)
    yield calls
    engines.use_engine(None)


def voiceover_project(db: Session, language: str = "en", monetised: bool = False) -> VideoProject:
    ch = Channel(
        id=uuid7(), name="Calm Science", state="ACTIVE", content_language=language, is_monetised=monetised
    )
    db.add(ch)
    db.flush()
    project = VideoProject(id=uuid7(), channel_id=ch.id, working_title="Late dinners and sleep", format="LONG",
                           state="VOICEOVER", target_duration_s=480, render_profile={})  # fmt: skip
    db.add(project)
    db.flush()
    board = Storyboard(id=uuid7(), project_id=project.id, channel_id=ch.id, version=1, author_type="AGENT")
    db.add(board)
    db.flush()
    db.add_all(
        Scene(id=uuid7(), storyboard_id=board.id, position=i, narration=text, visual_instruction="x",
              duration_s=Decimal("2.0"), is_hook=i == 1)
        for i, text in enumerate(NARRATION, start=1)
    )  # fmt: skip
    db.commit()
    return project


def test_tts_narration_then_owner_takes_then_use_this_narration(
    db: Session, env: Env, tmp_path: Path, tone_engine: list[tuple[str, str, float]]
) -> None:
    project = voiceover_project(db)
    result = nar.run_narration(db, tmp_path, project.id, now=NOW)
    assert (result.spoken, result.waiting_for_owner, result.moved_on) == (3, 0, False)
    assert [c[0] for c in tone_engine] == ["kokoro:af_heart"] * 3  # the first free English voice
    assert [c[1] for c in tone_engine] == NARRATION  # the scene's words, nothing else
    takes = list(db.scalars(select(NarrationSegment).where(NarrationSegment.project_id == project.id)))
    assert len(takes) == 3 and all(t.source == "TTS" and t.selected for t in takes)
    for t in takes:
        asset = db.get_one(MediaAsset, t.audio_asset_id)
        rights = db.get_one(AssetRights, asset.id)
        assert asset.kind == "AUDIO_NARRATION" and asset.origin == "TTS" and asset.mime_type == "audio/wav"
        assert asset.duration_s is not None and 0.9 < float(asset.duration_s) < 1.4
        assert rights.rights_basis == "MODEL_OUTPUT" and rights.commercial_use_allowed
        assert rights.lineage["voice_id"] == "kokoro:af_heart" and "Apache-2.0" in rights.licence_name
    db.refresh(project)
    assert project.state == "VOICEOVER"  # the owner listens first
    assert "Narration ready: listen to it" in set(db.scalars(select(Notification.title)))

    # The owner records scene 2 themselves: a new take, selected; the TTS take stays as take 1.
    scenes = list(db.scalars(select(Scene).order_by(Scene.position).where(Scene.narration.in_(NARRATION))))
    own = nar.add_recording(db, tmp_path, scenes[1].id, audio.tone(2.0, rate=48_000), env.owner.id)
    db.commit()
    assert own.source == "OWNER_RECORDING" and own.take == 2 and own.selected
    rights = db.get_one(AssetRights, own.audio_asset_id)
    assert rights.rights_basis == "OWNER_CREATED" and rights.commercial_use_allowed
    sha = nar.text_sha(NARRATION[1])
    assert [t.selected for t in nar.takes_for(db, project.id, sha)] == [False, True]
    # Back to TubeForge's take, then to the recording again.
    first = nar.takes_for(db, project.id, sha)[0]
    nar.select_take(db, first.id)
    db.commit()
    assert nar.selected_take(db, project.id, sha) == first
    nar.select_take(db, own.id)
    with pytest.raises(audio.AudioError, match="not a WAV"):
        nar.add_recording(db, tmp_path, scenes[0].id, b"webm bytes", env.owner.id)

    # Making the voice-over again re-speaks only TubeForge's takes; the owner's recording stays.
    tone_engine.clear()
    again = nar.run_narration(db, tmp_path, project.id, redo=True, now=NOW)
    assert again.spoken == 2 and [c[1] for c in tone_engine] == [NARRATION[0], NARRATION[2]]
    assert nar.selected_take(db, project.id, sha) == own

    # Use this narration → video assembly; no more takes after that.
    assert nar.facts(db, project) == {
        "scenes_without_narration": 0, "voice_source": "tts", "tts_licence_commercial": True,
    }  # fmt: skip
    nar.finish(db, project, now=NOW)
    db.commit()
    db.refresh(project)
    assert project.state == "ASSEMBLY"
    with pytest.raises(audio.AudioError, match="at Voice-over"):
        nar.add_recording(db, tmp_path, scenes[0].id, audio.tone(1.0), env.owner.id)
    with pytest.raises(PipelineError, match="not VOICEOVER"):
        nar.run_narration(db, tmp_path, project.id, now=NOW)


def test_unchecked_or_unlicensed_voices_never_narrate(
    db: Session, env: Env, tmp_path: Path, tone_engine: list[tuple[str, str, float]]
) -> None:
    # Urdu: no voice is accepted yet → the owner is asked to record; nothing is spoken.
    urdu = voiceover_project(db, language="ur")
    result = nar.run_narration(db, tmp_path, urdu.id, now=NOW)
    assert (result.spoken, result.waiting_for_owner) == (0, 3) and tone_engine == []
    assert "Your turn: record the narration" in set(db.scalars(select(Notification.title)))
    # The owner listens and accepts Fasih → it narrates (the channel is not monetised).
    nar.set_listening_check(db, "piper:ur_PK-fasih-medium", True, env.owner.id, NOW)
    db.commit()
    assert nar.run_narration(db, tmp_path, urdu.id, now=NOW).spoken == 3
    assert {c[0] for c in tone_engine} == {"piper:ur_PK-fasih-medium"}
    take = nar.selected_take(db, urdu.id, nar.text_sha(NARRATION[0]))
    assert take is not None and not db.get_one(AssetRights, take.audio_asset_id).commercial_use_allowed

    # The same channel becomes monetised: the unverified voice is refused, and so is finishing with it.
    channel = db.get_one(Channel, urdu.channel_id)
    channel.is_monetised = True
    db.add(VoiceConfiguration(id=uuid7(), channel_id=channel.id, language="ur", source="TTS",
                              tts_voice_id="piper:ur_PK-fasih-medium"))  # fmt: skip
    db.commit()
    choice = nar.voice_choice(db, channel)
    assert choice.blocked and "monetised" in choice.blocked
    assert nar.facts(db, urdu)["tts_licence_commercial"] is False
    with pytest.raises(engine.TransitionRejected, match="licence"):
        engine.transition(db, MACHINES["video_project"], urdu.id, "narration_ready",
                          actor=nar.ORCH, payload=nar.facts(db, urdu))  # fmt: skip
    db.rollback()

    # A scene without any take blocks "Use this narration".
    english = voiceover_project(db)
    assert nar.facts(db, english)["scenes_without_narration"] == 3
    with pytest.raises(engine.TransitionRejected, match="no narration"):
        nar.finish(db, english, now=NOW)


def test_cc_by_voices_keep_their_credit_on_every_take(db: Session, tmp_path: Path) -> None:
    spanish = voiceover_project(db, language="es", monetised=True)
    db.add(VoiceConfiguration(id=uuid7(), channel_id=spanish.channel_id, language="es", source="TTS",
                              tts_voice_id="piper:es_ES-sharvard-medium:F"))  # fmt: skip
    db.commit()
    assert nar.run_narration(db, tmp_path, spanish.id, now=NOW).spoken == 3
    take = nar.selected_take(db, spanish.id, nar.text_sha(NARRATION[0]))
    assert take is not None
    rights = db.get_one(AssetRights, take.audio_asset_id)
    assert rights.attribution_required and "SHARVARD" in (rights.attribution_text or "")
    assert rights.commercial_use_allowed and nar.facts(db, spanish)["tts_licence_commercial"] is True
