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
    Scene,
    SecurityEvent,
    Storyboard,
    SystemSettings,
    VideoProject,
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
    assert listed["consent"]["code_shown"] == code and code in listed["consent"]["code_heard"]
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
    # Not accepted is not a dead end: the consent is recorded again with a new code, samples kept.
    vp.record_consent_again(db, profile, now)  # type: ignore[arg-type]
    db.refresh(profile)
    assert profile.state == "CONSENT_PENDING" and len(profile.sample_asset_ids or []) == 2
    _token, again = vp.issue_token(db, profile, "CONSENT", "Owner", now)
    assert again.one_time_code and again.one_time_code != row.one_time_code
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


# ------------------------------------------- owner report 2026-12-26: the whole clone pipeline
def _to_consent(client: TestClient, h: dict[str, str]) -> str:
    pid = str(client.post("/api/v1/voice-profiles", json={"label": "Mine"}, headers=h).json()["id"])
    for _ in range(2):
        _, resp = record(client, h, pid, "SAMPLE")
        assert resp.status_code == 200  # type: ignore[attr-defined]
    assert client.post(f"/api/v1/voice-profiles/{pid}/commands/samples-done", headers=h).status_code == 200
    return pid


def _ready(client: TestClient, h: dict[str, str], db: Session, env: Env) -> str:
    pid = _to_consent(client, h)
    session, _ = record(client, h, pid, "CONSENT")
    code = str(session["one_time_code"])
    args = env.sql(
        "SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%voice.verify' ORDER BY id DESC"
    )[0][0]
    SPOKEN["consent"] = f"My code is {' '.join(code)}."
    box, data_dir = client.app.state.secret_box, client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    vp.verify(db, box, data_dir, uuid.UUID(pid), uuid.UUID(args["consent_asset_id"]),
              uuid.UUID(args["token_id"]), now=datetime.now(UTC))  # fmt: skip
    db.commit()
    return pid


def test_listen_to_my_recordings_and_remove_a_bad_sample(
    api: tuple[TestClient, dict[str, str]], db: Session
) -> None:
    client, h = api
    pid = str(client.post("/api/v1/voice-profiles", json={"label": "Mine"}, headers=h).json()["id"])
    record(client, h, pid, "SAMPLE", seconds=1.5)
    _, resp = record(client, h, pid, "SAMPLE", seconds=1.0)
    listed = resp.json()  # type: ignore[attr-defined]
    assert [r["kind"] for r in listed["recordings"]] == ["SAMPLE", "SAMPLE"]
    first, second = listed["recordings"]

    # Only the owner hears it, decrypted on request, never cached; each play is audited.
    heard = client.get(first["audio_url"], headers=h)
    assert heard.status_code == 200 and heard.content[:4] == b"RIFF"
    assert heard.headers["content-type"] == "audio/wav" and heard.headers["cache-control"] == "no-store"
    assert env_count(db, "voice_profile.recording_played") == 1
    other = client.get(f"/api/v1/voice-profiles/{pid}/recordings/{uuid.uuid4()}/audio", headers=h)
    assert other.status_code == 404

    # Remove the take you did not like: the minutes go down and its file is gone.
    data_dir = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    asset = db.get_one(MediaAsset, uuid.UUID(second["id"]))
    removed = client.delete(f"/api/v1/voice-profiles/{pid}/samples/{second['id']}", headers=h)
    assert removed.status_code == 200 and removed.json()["samples"] == 1
    assert abs(removed.json()["sample_seconds"] - first["seconds"]) < 0.01
    assert not blob_path(data_dir, asset.sha256, asset.mime_type).exists()
    assert client.get(second["audio_url"], headers=h).status_code == 404


def env_count(db: Session, action: str) -> int:
    from sqlalchemy import func

    from tubeforge.db.models import AuditLog

    db.expire_all()
    return int(db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == action)) or 0)


def test_consent_is_never_left_checking(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    """The profile stayed "Checking…" when the clone tools were missing (owner report 2026-12-26)."""
    client, h = api
    pid = _to_consent(client, h)

    # Without the clone tools the consent is not even started: the owner is told to install them.
    clone.use_clone(None)
    try:
        refused = client.post(
            f"/api/v1/voice-profiles/{pid}/recording-session", json={"purpose": "CONSENT"}, headers=h
        )
        assert refused.status_code == 409 and refused.json()["code"] == "CLONE_NOT_INSTALLED"
        assert "install-voice-clone" in refused.json()["detail"]
        assert client.get("/api/v1/voice-profiles", headers=h).json()[0]["clone_installed"] is False
    finally:
        clone.use_clone(clone.StandIn(embed=lambda w: TONE, convert=lambda t, _g: t, stt=lambda _w, _l: ""))

    # The check cannot run (an error): back to consent with the reason, consent playable.
    record(client, h, pid, "CONSENT")
    assert vp.check_failed(db, uuid.UUID(pid), "The speech-to-text tool stopped.", datetime.now(UTC))
    db.commit()
    shown = client.get("/api/v1/voice-profiles", headers=h).json()[0]
    assert shown["state"] == "CONSENT_PENDING" and shown["problem"]
    assert [r["kind"] for r in shown["recordings"]] == ["SAMPLE", "SAMPLE", "CONSENT"]
    assert client.get(shown["recordings"][-1]["audio_url"], headers=h).content[:4] == b"RIFF"

    # Stuck in VERIFYING with no check running: the owner can go back, or delete it.
    record(client, h, pid, "CONSENT")
    again = client.post(f"/api/v1/voice-profiles/{pid}/commands/record-consent-again", headers=h)
    assert again.status_code == 200 and again.json()["state"] == "CONSENT_PENDING"
    record(client, h, pid, "CONSENT")
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204
    gone = client.post(f"/api/v1/voice-profiles/{pid}/commands/delete", headers=h)
    assert gone.status_code == 200 and gone.json()["state"] == "DELETED"
    data_dir = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    from tubeforge.db.models import RecordingToken

    consents = db.scalars(select(RecordingToken.asset_id).where(
        RecordingToken.voice_profile_id == uuid.UUID(pid), RecordingToken.purpose == "CONSENT"
    )).all()  # fmt: skip
    assert len(consents) == 3
    db.expire_all()
    for asset_id in consents:
        asset = db.get_one(MediaAsset, asset_id)
        assert (
            asset.deleted_at is not None and not blob_path(data_dir, asset.sha256, asset.mime_type).exists()
        )


def test_worker_returns_the_profile_to_consent_without_clone_tools(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tubeforge.config import get_settings
    from tubeforge_workers import maintenance

    client, h = api
    pid = _to_consent(client, h)
    record(client, h, pid, "CONSENT")
    args = env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%voice.verify'")[0][0]
    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", env.db_url)
    monkeypatch.setenv("TUBEFORGE_HOME", str(env.app_settings.home_dir))
    get_settings.cache_clear()
    clone.use_clone(None)  # the tools were never installed on this PC
    try:
        assert maintenance.voice_verify(**args) == "failed"
    finally:
        get_settings.cache_clear()
    shown = client.get("/api/v1/voice-profiles", headers=h).json()[0]
    assert shown["state"] == "CONSENT_PENDING" and "install-voice-clone" in shown["problem"]


def test_hear_my_clone_then_apply_it_to_a_channel_or_one_video(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    client, h = api
    pid = _ready(client, h, db, env)
    box, data_dir = client.app.state.secret_box, client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]

    # Hear a sentence in my cloned voice (a job), then play it; it can never go into a video.
    queued = client.post(
        f"/api/v1/voice-profiles/{pid}/preview", json={"voice_id": "kokoro:bm_daniel"}, headers=h
    )
    assert queued.status_code == 202
    sample = vp.make_preview(db, box, data_dir, uuid.UUID(pid), "kokoro:bm_daniel", "", datetime.now(UTC))
    db.commit()
    assert db.get(AssetRights, sample.id) is None
    shown = client.get("/api/v1/voice-profiles", headers=h).json()[0]
    (preview,) = [r for r in shown["recordings"] if r["kind"] == "PREVIEW"]
    assert client.get(preview["audio_url"], headers=h).content[:4] == b"RIFF"

    # One video only: its own voice, the channel keeps TubeForge's voice.
    project = voiceover_project(db)
    channel_url = f"/api/v1/channels/{project.channel_id}/voice"
    client.put(channel_url, json={"source": "TTS", "voice_id": "kokoro:bm_daniel"}, headers=idem(h))
    put = client.put(
        f"/api/v1/projects/{project.id}/voice",
        json={"use": "OWNER_CLONE", "voice_profile_id": pid},
        headers=h,
    )
    assert put.status_code == 200, put.text
    assert put.json()["video_voice"] == "OWNER_CLONE" and put.json()["voice"]["source"] == "OWNER_CLONE"
    assert client.get(channel_url, headers=h).json()["source"] == "TTS"
    db.expire_all()  # the API saved the video's voice in its own session
    assert nar.run_narration(db, data_dir, project.id, box=box).spoken == 3
    take = nar.selected_take(db, project.id, nar.text_sha(NARRATION[1]))
    assert take is not None and take.source == "OWNER_CLONE"
    back = client.put(f"/api/v1/projects/{project.id}/voice", json={"use": "CHANNEL"}, headers=h)
    assert back.json()["video_voice"] == "CHANNEL" and back.json()["voice"]["source"] == "TTS"

    # The whole channel in one step from My voice.
    applied = client.post(f"/api/v1/voice-profiles/{pid}/apply",
                          json={"channel_ids": [str(project.channel_id), str(uuid.uuid4())]}, headers=h)  # fmt: skip
    assert applied.status_code == 200, applied.text
    ok, missing = applied.json()
    assert ok["applied"] and not missing["applied"]
    voice = client.get(channel_url, headers=h).json()
    assert voice["source"] == "OWNER_CLONE" and voice["voice_profile_id"] == pid and voice["blocked"] is None
    listed = client.get("/api/v1/voice-profiles", headers=h).json()[0]
    assert [c["channel_id"] for c in listed["channels"]] == [str(project.channel_id)]


def test_a_video_narrated_before_the_clone_is_narrated_again_in_it(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    """Owner report 2026-12-26: the clone was applied to the channel after the video's narration was
    made, and the preview still spoke in the old TubeForge voice. A video at Voice-over is narrated
    again at once; a video past it shows how many scenes use the old voice and can be sent back."""
    client, h = api
    pid = _ready(client, h, db, env)
    box, data_dir = client.app.state.secret_box, client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    past = voiceover_project(db)  # narrated in TubeForge's voice, now with its preview to review
    assert nar.run_narration(db, data_dir, past.id, box=box).spoken == 3
    past.state = "ROUGH_CUT_REVIEW"
    waiting = VideoProject(id=uuid7(), channel_id=past.channel_id, working_title="Second video", format="LONG",
                           state="VOICEOVER", target_duration_s=480, render_profile={})  # fmt: skip
    db.add(waiting)
    db.commit()
    board = db.scalars(select(Storyboard).where(Storyboard.project_id == past.id)).one()
    board2 = Storyboard(
        id=uuid7(), project_id=waiting.id, channel_id=past.channel_id, version=1, author_type="AGENT"
    )
    db.add(board2)
    db.flush()
    for s in db.scalars(select(Scene).where(Scene.storyboard_id == board.id)):
        db.add(Scene(id=uuid7(), storyboard_id=board2.id, position=s.position, narration=s.narration,
                     visual_instruction="x", duration_s=s.duration_s, is_hook=s.is_hook))  # fmt: skip
    db.commit()
    assert nar.run_narration(db, data_dir, waiting.id, box=box).spoken == 3
    db.commit()
    before = env.sql("SELECT count(*) FROM procrastinate_jobs WHERE task_name LIKE '%content.narration'")[0][
        0
    ]

    # Narrate the channel in my voice: the video at Voice-over is narrated again by itself …
    applied = client.post(f"/api/v1/voice-profiles/{pid}/apply",
                          json={"channel_ids": [str(past.channel_id)]}, headers=h).json()  # fmt: skip
    assert applied[0]["applied"] and "1 video(s) at Voice-over" in applied[0]["message"]
    assert "Late dinners and sleep" in applied[0]["message"]  # … the one past it is named
    jobs = env.sql(
        "SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%content.narration' ORDER BY id"
    )[before:]
    assert [dict(j[0]) for j in jobs] == [{"project_id": str(waiting.id), "redo": True}]

    # The video past the voice-over says so, and goes back with one button.
    shown = client.get(f"/api/v1/projects/{past.id}/narration", headers=h).json()
    assert shown["stale_takes"] == 3 and shown["can_revoice"] is True
    project = client.get(f"/api/v1/projects/{past.id}", headers=h).json()
    assert "redo-voice" in project["allowed_commands"]
    back = client.post(f"/api/v1/projects/{past.id}/commands/redo-voice", headers=idem(h))
    assert back.status_code == 202, back.text
    assert back.json()["project"]["state"] == "VOICEOVER"
    (args,) = env.sql(
        "SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%content.narration' ORDER BY id DESC LIMIT 1"
    )[0]
    assert dict(args) == {"project_id": str(past.id), "redo": True}
    db.expire_all()
    assert nar.run_narration(db, data_dir, past.id, redo=True, box=box).spoken == 3
    db.commit()
    take = nar.selected_take(db, past.id, nar.text_sha(NARRATION[1]))
    assert take is not None and take.source == "OWNER_CLONE"
    again = client.get(f"/api/v1/projects/{past.id}/narration", headers=h).json()
    assert again["stale_takes"] == 0 and again["can_revoice"] is False


def test_without_the_clone_tools_the_waiting_videos_are_named(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    """Owner report 2027-01-02: the channel was set to the clone, but two videos kept the old voice and
    did not move on (the clone tools were not installed). Applying says so, and `status` names them."""
    from tubeforge import next_steps

    client, h = api
    pid = _ready(client, h, db, env)
    box, data_dir = client.app.state.secret_box, client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    past = voiceover_project(db)
    assert nar.run_narration(db, data_dir, past.id, box=box).spoken == 3
    past.state = "ROUGH_CUT_REVIEW"
    waiting = VideoProject(id=uuid7(), channel_id=past.channel_id, working_title="Second video", format="LONG",
                           state="VOICEOVER", target_duration_s=480, render_profile={})  # fmt: skip
    db.add(waiting)
    db.commit()
    stand_in = clone._override
    clone.use_clone(None)  # the clone tools are not installed on this PC
    try:
        applied = client.post(f"/api/v1/voice-profiles/{pid}/apply",
                              json={"channel_ids": [str(past.channel_id)]}, headers=h).json()  # fmt: skip
        assert applied[0]["applied"] and "install-voice-clone" in applied[0]["message"]
        db.expire_all()
        steps = [s.text for s in next_steps.gather(db, data_dir)]
    finally:
        clone.use_clone(stand_in)
    assert any(s.startswith("“Second video” waits at the voice-over") and "install-voice-clone" in s
               for s in steps)  # fmt: skip
    assert any("is still in the old voice" in s and "install-voice-clone" in s for s in steps)
