"""Phase 8 step D: the owner's own voice profile, live consent and clone narration (ADR-0019), and
narration styles (owner request 2026-11-28: documentary style for their own voice and the free voices)."""
# ruff: noqa: E501  (table-style requests)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import narration as nar
from tubeforge_agents import voice_profiles as vp
from tubeforge_media import audio
from tubeforge_media.tts import clone, engines, registry

from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tests.integration.test_narration import NARRATION, voiceover_project
from tubeforge.assets import blob_path
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    MediaAsset,
    NarrationSegment,
    SecurityEvent,
    SystemSettings,
    VoiceConfiguration,
    VoiceConsent,
    VoiceProfile,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        row = s.get_one(SystemSettings, 1)
        row.settings = {**(row.settings or {}), "voice_min_sample_seconds": 2}  # 3 minutes in real use
        s.commit()
        yield s
    engine_.dispose()


SPOKEN: dict[str, str] = {"consent": ""}  # what the stand-in speech-to-text "hears"
TONE = clone.Embedding((1.0, 0.0, 0.5), (1, 3, 1))


@pytest.fixture(autouse=True)
def stand_ins() -> Iterator[list[tuple[str, float]]]:
    """Stand-ins for Kokoro/Piper and OpenVoice/whisper (the real ones run as separate programs)."""
    calls: list[tuple[str, float]] = []

    def speak(_v: registry.Voice, text: str, speed: float) -> bytes:
        calls.append((text, round(speed, 3)))
        return audio.tone(0.5)

    engines.use_engine(speak)
    clone.use_clone(clone.StandIn(
        embed=lambda wavs: TONE if len(wavs) > 1 else clone.Embedding((0.9, 0.1, 0.5), (1, 3, 1)),
        convert=lambda take, _tgt: audio.tone(0.6, hz=180),
        stt=lambda _wav, _lang: SPOKEN["consent"],
    ))  # fmt: skip
    yield calls
    engines.use_engine(None)
    clone.use_clone(None)


@pytest.fixture
def api(env: Env) -> Iterator[tuple[TestClient, dict[str, str]]]:
    with env.client() as client:
        yield client, login(client)


def idem(h: dict[str, str]) -> dict[str, str]:
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def record(
    client: TestClient, h: dict[str, str], pid: str, purpose: str, seconds: float = 1.5
) -> tuple[dict[str, object], object]:
    session = client.post(
        f"/api/v1/voice-profiles/{pid}/recording-session", json={"purpose": purpose}, headers=h
    ).json()
    path = "samples" if purpose == "SAMPLE" else "consent"
    resp = client.post(f"/api/v1/voice-profiles/{pid}/{path}", content=audio.tone(seconds),
                       headers={**h, "Content-Type": "audio/wav", "X-Recording-Token": session["token"]})  # fmt: skip
    return session, resp


def test_own_voice_profile_live_consent_and_clone_narration(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, stand_ins: list[tuple[str, float]]
) -> None:
    client, h = api
    profile = client.post("/api/v1/voice-profiles", json={"label": "My narrator voice"}, headers=h).json()
    pid = profile["id"]
    assert profile["state"] == "RECORDING_SAMPLES" and profile["need_seconds"] == 2

    # Only live recordings: no token, a used token and a consent token for a sample are refused.
    no_token = client.post(f"/api/v1/voice-profiles/{pid}/samples", content=audio.tone(1.0),
                           headers={**h, "Content-Type": "audio/wav"})  # fmt: skip
    assert no_token.status_code == 422 and "not started in the Voiceover Studio" in no_token.text
    session, first = record(client, h, pid, "SAMPLE")
    assert first.status_code == 200, first.text  # type: ignore[attr-defined]
    assert "morning light" in str(session["prompt_text"])
    again = client.post(f"/api/v1/voice-profiles/{pid}/samples", content=audio.tone(1.0),
                        headers={**h, "Content-Type": "audio/wav", "X-Recording-Token": str(session["token"])})  # fmt: skip
    assert again.status_code == 422 and "already saved" in again.text
    too_early = client.post(
        f"/api/v1/voice-profiles/{pid}/recording-session", json={"purpose": "CONSENT"}, headers=h
    )
    assert too_early.status_code == 409

    # Samples are encrypted and never served.
    row = db.get_one(VoiceProfile, uuid.UUID(pid))
    sample = db.get_one(MediaAsset, row.sample_asset_ids[0])
    stored = blob_path(
        client.app.state.settings.resolved_data_dir, sample.sha256, sample.mime_type
    ).read_bytes()  # type: ignore[attr-defined]
    assert (
        sample.retention_class == "SENSITIVE"
        and b"RIFF" not in stored
        and db.get(AssetRights, sample.id) is None
    )
    assert client.get(f"/api/v1/assets/{sample.id}/download", headers=h).status_code == 404

    _, second = record(client, h, pid, "SAMPLE")
    assert second.json()["sample_seconds"] >= 2  # type: ignore[attr-defined]
    done = client.post(f"/api/v1/voice-profiles/{pid}/commands/samples-done", headers=h)
    assert done.status_code == 200 and done.json()["state"] == "CONSENT_PENDING"

    # Consent: the sentence with a one-time code, read live; the job checks code and speaker.
    consent_session, queued = record(client, h, pid, "CONSENT")
    code = str(consent_session["one_time_code"])
    assert len(code) == 8 and " ".join(code) in str(consent_session["prompt_text"])
    assert queued.status_code == 202  # type: ignore[attr-defined]
    (args,) = [
        r[0] for r in env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%voice.verify'")
    ]
    box = client.app.state.secret_box  # type: ignore[attr-defined]
    data_dir = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    SPOKEN["consent"] = f"I am the owner. My code is {' '.join(code[:4])}, {code[4:]}."
    consent = vp.verify(db, box, data_dir, uuid.UUID(pid), uuid.UUID(args["consent_asset_id"]),
                        uuid.UUID(args["token_id"]), now=datetime.now(UTC))  # fmt: skip
    db.commit()
    assert consent.result == "ACCEPTED" and consent.code_matched and float(consent.speaker_similarity) > 0.9
    listed = client.get("/api/v1/voice-profiles", headers=h).json()[0]
    assert listed["state"] == "READY" and listed["consent"]["result"] == "ACCEPTED"
    db.refresh(row)
    assert row.embedding_enc is not None and b"values" not in row.embedding_enc  # encrypted

    # Narrate with your cloned voice in the nature-documentary style.
    project = voiceover_project(db)
    url = f"/api/v1/channels/{project.channel_id}/voice"
    saved = client.put(url, json={"source": "OWNER_CLONE", "voice_id": "kokoro:bm_daniel", "voice_profile_id": pid,
                                  "style": "NATURE_DOCUMENTARY"}, headers=idem(h))  # fmt: skip
    assert saved.status_code == 200, saved.text
    assert saved.json()["source"] == "OWNER_CLONE" and saved.json()["style"] == "NATURE_DOCUMENTARY"
    assert {s["id"] for s in saved.json()["styles"]} >= {"NONE", "NATURE_DOCUMENTARY", "EXPLAINER"}
    stand_ins.clear()
    assert nar.run_narration(db, data_dir, project.id, box=box).spoken == 3
    assert {speed for _t, speed in stand_ins} == {0.88}  # the style's slower pace
    take = nar.selected_take(db, project.id, nar.text_sha(NARRATION[1]))
    assert take is not None and take.source == "OWNER_CLONE"
    rights = db.get_one(AssetRights, take.audio_asset_id)
    assert rights.lineage["voice_source"] == "owner_clone" and rights.lineage["style"] == "NATURE_DOCUMENTARY"
    assert db.get_one(MediaAsset, take.audio_asset_id).origin == "VOICE_CLONE"
    facts = nar.facts(db, project)
    assert facts["voice_source"] == "owner_clone" and facts["voice_profile_id"] == pid

    # Delete: samples, consent audio, embedding and clone takes are gone; the consent record stays.
    # A sensitive action: the password is asked again first (OAUTH_SECURITY §2, Phase 15 step B).
    asked = client.post(f"/api/v1/voice-profiles/{pid}/commands/delete", headers=h)
    assert asked.status_code == 403 and asked.json()["code"] == "REAUTH_REQUIRED"
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204
    gone = client.post(f"/api/v1/voice-profiles/{pid}/commands/delete", headers=h)
    assert gone.status_code == 200 and gone.json()["state"] == "DELETED"
    db.expire_all()
    assert db.get_one(VoiceProfile, uuid.UUID(pid)).embedding_enc is None
    assert not blob_path(data_dir, sample.sha256, sample.mime_type).exists()
    assert db.scalar(select(NarrationSegment).where(NarrationSegment.source == "OWNER_CLONE")) is None
    assert db.scalar(select(VoiceConsent).where(VoiceConsent.voice_profile_id == uuid.UUID(pid))) is not None
    assert client.get("/api/v1/voice-profiles", headers=h).json() == []


def test_a_half_finished_recording_can_be_deleted_to_start_over(
    api: tuple[TestClient, dict[str, str]], db: Session, stand_ins: list[tuple[str, float]]
) -> None:
    """Owner request 2026-12-04: reset a voice that was not fully recorded."""
    client, h = api
    pid = client.post("/api/v1/voice-profiles", json={"label": "Mine"}, headers=h).json()["id"]
    _, saved = record(client, h, pid, "SAMPLE")
    assert saved.status_code == 200  # type: ignore[attr-defined]
    sample = db.get_one(MediaAsset, db.get_one(VoiceProfile, uuid.UUID(pid)).sample_asset_ids[0])
    data_dir = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    assert blob_path(data_dir, sample.sha256, sample.mime_type).exists()
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204
    gone = client.post(f"/api/v1/voice-profiles/{pid}/commands/delete", headers=h)
    assert gone.status_code == 200 and gone.json()["state"] == "DELETED"
    assert not blob_path(data_dir, sample.sha256, sample.mime_type).exists()
    assert client.get("/api/v1/voice-profiles", headers=h).json() == []
    again = client.post("/api/v1/voice-profiles", json={"label": "Mine"}, headers=h)
    assert again.status_code == 201 and again.json()["state"] == "RECORDING_SAMPLES"


def test_wrong_code_or_another_speaker_is_rejected(db: Session, env: Env, tmp_path: object) -> None:
    from tubeforge.secrets import MemoryStore, SecretBox

    box = SecretBox(MemoryStore())
    box.ensure_master_key()
    user = env.owner
    now = datetime.now(UTC)
    profile = vp.create_profile(db, user, "Me")
    for _ in range(2):
        token, _row = vp.issue_token(db, profile, "SAMPLE", "Owner", now)
        vp.add_sample(db, box, tmp_path, profile, audio.tone(1.5), token, now)  # type: ignore[arg-type]
    vp.samples_done(db, profile, now)
    token, row = vp.issue_token(db, profile, "CONSENT", "Owner", now)
    asset, _ = vp.add_consent(db, box, tmp_path, profile, audio.tone(1.0), token, now)  # type: ignore[arg-type]
    SPOKEN["consent"] = "My code is one two three."
    consent = vp.verify(db, box, tmp_path, profile.id, asset.id, row.id, now=now)  # type: ignore[arg-type]
    db.commit()
    assert consent.result == "REJECTED" and not consent.code_matched
    db.refresh(profile)
    assert profile.state == "REJECTED" and profile.embedding_enc is None
    assert (
        db.scalar(select(SecurityEvent).where(SecurityEvent.kind == "VOICE_VERIFICATION_REJECTED"))
        is not None
    )
    # An expired token is refused.
    other = vp.create_profile(db, user, "Me again")
    token, _ = vp.issue_token(db, other, "SAMPLE", "Owner", now)
    with pytest.raises(vp.VoiceError, match="longer than 10 minutes"):
        vp.add_sample(db, box, tmp_path, other, audio.tone(1.0), token, now + timedelta(minutes=11))  # type: ignore[arg-type]


def test_styles_shape_the_free_voices_too(
    db: Session, tmp_path: object, stand_ins: list[tuple[str, float]]
) -> None:
    project = voiceover_project(db)
    db.add(VoiceConfiguration(id=uuid7(), channel_id=project.channel_id, language="en", source="TTS",
                              tts_voice_id="kokoro:af_heart", style="NATURE_DOCUMENTARY"))  # fmt: skip
    db.commit()
    voice = registry.get("kokoro:af_heart")
    assert voice is not None
    plain = nar.speak_styled(tmp_path, voice, "One. Two. Three.", 1.0, registry.style("NONE"))  # type: ignore[arg-type]
    calm = nar.speak_styled(tmp_path, voice, "One. Two. Three.", 1.0, registry.style("NATURE_DOCUMENTARY"))  # type: ignore[arg-type]
    assert calm.seconds > plain.seconds + 0.8  # longer pauses between the sentences
    assert stand_ins[-1] == ("Three.", 0.88) and stand_ins[0] == ("One.", 1.0)
    assert "pause" in registry.style("NATURE_DOCUMENTARY").tip
