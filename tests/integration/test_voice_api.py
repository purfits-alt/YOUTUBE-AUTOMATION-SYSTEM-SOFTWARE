"""Phase 8 step C: Voiceover Studio API (page 15)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from tubeforge_agents import narration as nar
from tubeforge_media import audio
from tubeforge_media.tts import engines

from tests.integration.conftest import Env, login
from tests.integration.test_narration import voiceover_project

pytestmark = pytest.mark.integration


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def api(env: Env) -> Iterator[tuple[TestClient, dict[str, str]]]:
    engines.use_engine(lambda _v, _t, _s: audio.tone(1.0))
    with env.client() as client:
        yield client, login(client)
    engines.use_engine(None)


def idem(h: dict[str, str]) -> dict[str, str]:
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def jobs(env: Env, name: str) -> list[object]:
    return [
        r[0] for r in env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE :n", n=f"%{name}")
    ]


def test_channel_voice_choice_licence_rules_and_preview(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    client, h = api
    project = voiceover_project(db, language="ur", monetised=True)
    url = f"/api/v1/channels/{project.channel_id}/voice"
    got = client.get(url, headers=h).json()
    assert got["language"] == "ur" and got["monetised"] and got["source"] == "OWNER_RECORDING"
    assert "record it yourself" in got["blocked"]
    fasih = next(v for v in got["voices"] if v["id"] == "piper:ur_PK-fasih-medium")
    assert (
        fasih["commercial_use"] == "UNVERIFIED"
        and fasih["listening_check"]
        and "monetised" in fasih["blocked"]
    )
    assert got["voices"][0]["language"] == "ur"  # the channel's language first
    assert next(v for v in got["voices"] if v["id"] == "kokoro:af_heart")["blocked"].endswith("language.")

    refused = client.put(url, json={"source": "TTS", "voice_id": "piper:ur_PK-fasih-medium"}, headers=idem(h))
    assert refused.status_code == 409 and refused.json()["code"] == "VOICE_BLOCKED"
    assert client.put(url, json={"source": "TTS", "voice_id": "nope"}, headers=idem(h)).status_code == 422
    own = client.put(url, json={"source": "OWNER_RECORDING", "speaking_rate": 1.1}, headers=idem(h))
    assert own.status_code == 200 and own.json()["saved"] and own.json()["speaking_rate"] == 1.1

    # Listen first: a sample is a heavy job; then the owner accepts the voice.
    sample = client.post(
        f"{url}/preview", json={"voice_id": "piper:ur_PK-aegis_female-medium"}, headers=idem(h)
    )
    assert sample.status_code == 202
    assert jobs(env, "media.voice_preview") == [
        {"channel_id": str(project.channel_id), "voice_id": "piper:ur_PK-aegis_female-medium", "text": ""}
    ]
    ok = client.post(
        "/api/v1/voices/piper:ur_PK-aegis_female-medium/listening-check",
        json={"accepted": True},
        headers=idem(h),
    )
    assert ok.status_code == 200 and ok.json()["accepted"] and ok.json()["blocked"] is None
    assert "piper:ur_PK-aegis_female-medium" in nar.accepted_voices(db)


def test_narration_takes_recording_upload_and_use_this_narration(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: object
) -> None:
    client, h = api
    project = voiceover_project(db)
    base = f"/api/v1/projects/{project.id}"
    got = client.get(f"{base}/narration", headers=h).json()
    assert got["editable"] and got["missing"] == 3 and got["voice"]["voice_id"] == "kokoro:af_heart"
    assert [s["takes"] for s in got["scenes"]] == [[], [], []]

    # "Use this narration" is refused while a scene has no take.
    early = client.post(f"{base}/commands/finish-narration", headers=idem(h))
    assert early.status_code == 409 and "no narration" in early.text

    # Your own take: stored for the recording job; only WAV is accepted.
    scene = got["scenes"][0]["scene_id"]
    up = client.post(f"{base}/scenes/{scene}/recording", content=audio.tone(1.5, rate=48_000),
                     headers={**idem(h), "Content-Type": "audio/wav"})  # fmt: skip
    assert up.status_code == 202, up.text
    (args,) = jobs(env, "media.recording")
    assert args["scene_id"] == scene and args["file"].endswith(".wav")  # type: ignore[index]
    webm = client.post(f"{base}/scenes/{scene}/recording", content=b"\x1aE\xdf\xa3webm",
                       headers={**idem(h), "Content-Type": "audio/webm"})  # fmt: skip
    assert webm.status_code == 415

    # TubeForge speaks every scene (the job), then the owner's take is added and chosen.
    data_dir = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    nar.run_narration(db, data_dir, project.id)
    nar.add_recording(db, data_dir, uuid.UUID(scene), audio.tone(2.0), env.owner.id)
    db.commit()
    got = client.get(f"{base}/narration", headers=h).json()
    first = got["scenes"][0]["takes"]
    assert [(t["take"], t["source"], t["selected"]) for t in first] == [
        (1, "TTS", False),
        (2, "OWNER_RECORDING", True),
    ]
    assert first[0]["voice"] == "Heart (US English, female)" and first[1]["voice"] is None
    assert got["missing"] == 0 and got["total_s"] > 3
    audio_file = client.get(first[1]["audio_url"], headers=h)
    assert audio_file.status_code == 200 and audio_file.content[:4] == b"RIFF"
    back = client.post(f"/api/v1/narration/{first[0]['id']}/select", headers=idem(h))
    assert back.status_code == 200 and back.json()["selected"]

    again = client.post(f"{base}/commands/retry-voice", headers=idem(h))
    assert again.status_code == 202 and jobs(env, "content.narration")[-1] == {
        "project_id": str(project.id),
        "redo": True,
    }
    done = client.post(f"{base}/commands/finish-narration", headers=idem(h))
    assert done.status_code == 202, done.text  # the rough cut is assembled next (Phase 9, content.assemble)
    assert done.json()["project"]["state"] == "ASSEMBLY"
    assert jobs(env, "content.assemble") == [{"project_id": str(project.id)}]
    late = client.post(f"/api/v1/narration/{first[1]['id']}/select", headers=idem(h))
    assert late.status_code == 409
