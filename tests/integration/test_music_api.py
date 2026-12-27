"""Phase 8 step D: background music library and the music chosen for a video."""
# ruff: noqa: E501  (table-style requests)

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from tubeforge_media import music

from tests.integration.conftest import Env, login
from tests.integration.test_narration import voiceover_project
from tubeforge.assets import Rights, add_asset
from tubeforge.db.models import Channel

pytestmark = pytest.mark.integration


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def api(env: Env) -> Iterator[tuple[TestClient, dict[str, str]]]:
    with env.client() as client:
        yield client, login(client)


def test_music_library_imports_with_licence_and_project_choice(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    client, h = api
    wav = music.bed("CALM_DOCUMENTARY", 10)
    raw = {**h, "Content-Type": "audio/wav"}
    url = "/api/v1/music"
    assert (
        client.post(f"{url}?title=Dawn&source=OWN", content=wav, headers=raw).status_code == 422
    )  # not confirmed
    assert (
        client.post(f"{url}?title=Free&source=CC0&confirm=true", content=wav, headers=raw).status_code == 422
    )  # no source page
    assert (
        client.post(f"{url}?title=Doc&source=OWN&confirm=true", content=b"%PDF-1.7", headers=raw).status_code
        == 415
    )
    yt = client.post(
        f"{url}?title=Morning%20Mist&source=YOUTUBE_AUDIO_LIBRARY&confirm=true&mood=CALM_DOCUMENTARY"
        "&attribution_text=Morning%20Mist%20by%20A%20Composer",
        content=wav, headers=raw,
    )  # fmt: skip
    assert yt.status_code == 201, yt.text
    track = yt.json()
    assert track["source"] == "YOUTUBE_AUDIO_LIBRARY" and track["attribution"] == "Morning Mist by A Composer"
    assert track["duration_s"] == 10.0 and track["commercial_use_allowed"]
    assert client.get(track["audio_url"], headers=h).content[:4] == b"RIFF"
    lib = client.get(f"{url}?mood=CALM_DOCUMENTARY", headers=h).json()
    assert [t["title"] for t in lib["tracks"]] == ["Morning Mist"] and len(lib["moods"]) == 17

    # A TubeForge bed is a heavy job.
    assert client.post(f"{url}/beds", json={"mood": "SUSPENSE", "seconds": 60}, headers=h).status_code == 202
    horror = {"mood": "FEAR_HORROR", "seconds": 30, "variation": 3}  # Phase 15S step S1
    assert client.post(f"{url}/beds", json=horror, headers=h).status_code == 202
    assert client.post(f"{url}/beds", json={**horror, "variation": 4}, headers=h).status_code == 400
    args = [
        r[0]
        for r in env.sql(
            "SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.music_bed' ORDER BY id"
        )
    ]
    assert args == [{"mood": "SUSPENSE", "seconds": 60, "variation": 1}, horror]

    # Choose music for a video; a non-commercial track is refused on a monetised channel.
    project = voiceover_project(db)
    pm = f"/api/v1/projects/{project.id}/music"
    assert client.get(pm, headers=h).json() == {
        "track": None,
        "volume_db": -18.0,
        "auto": False,
        "cut_version": None,
    }
    chosen = client.put(pm, json={"asset_id": track["id"], "volume_db": -20}, headers=h)
    assert chosen.status_code == 200 and chosen.json()["track"]["title"] == "Morning Mist"
    nc = add_asset(db, client.app.state.settings.resolved_data_dir, wav, mime_type="audio/wav", kind="AUDIO_MUSIC",  # type: ignore[attr-defined]
                   origin="STOCK_MANUAL_IMPORT", rights=Rights(basis="CC_BY", licence_name="CC BY-NC", commercial_use_allowed=False,
                   lineage={"title": "NC track"}), created_by=("USER", str(env.owner.id)))  # fmt: skip
    db.get_one(Channel, project.channel_id).is_monetised = True
    db.commit()
    refused = client.put(pm, json={"asset_id": str(nc.id)}, headers=h)
    assert refused.status_code == 409 and refused.json()["code"] == "MUSIC_BLOCKED"
    assert client.put(pm, json={"asset_id": str(uuid.uuid4())}, headers=h).status_code == 422
    off = client.put(pm, json={"asset_id": None}, headers=h)
    assert off.status_code == 200 and off.json()["track"] is None
