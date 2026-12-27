"""Phase 15S step S2: nature and ambience sounds, each a separate item with a rights record."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from tubeforge_media import ambience

from tests.integration.conftest import Env, login

pytestmark = pytest.mark.integration


@pytest.fixture
def api(env: Env) -> Iterator[tuple[TestClient, dict[str, str]]]:
    with env.client() as client:
        yield client, login(client)


def test_sound_library_makes_sounds_and_imports_recordings_with_a_licence(
    api: tuple[TestClient, dict[str, str]], env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, h = api
    url = "/api/v1/ambience"
    lib = client.get(url, headers=h).json()
    assert lib["items"] == [] and len(lib["sounds"]) == 15
    assert {"id": "WATERFALL", "label": "Waterfall", "group": "WATER"} in lib["sounds"]

    # A TubeForge sound is a heavy job; an unknown sound is refused.
    assert client.post(f"{url}/make", json={"sound": "RAIN", "seconds": 30}, headers=h).status_code == 202
    assert client.post(f"{url}/make", json={"sound": "DRAGON"}, headers=h).status_code == 400
    (args,) = [
        r[0] for r in env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.ambience'")
    ]
    assert args == {"sound": "RAIN", "seconds": 30}

    # Run the job as the worker would: the sound is SYSTEM_GENERATED, commercial use OK.
    from tubeforge.config import get_settings
    from tubeforge_workers import maintenance

    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", env.db_url)
    monkeypatch.setenv("TUBEFORGE_HOME", str(env.app_settings.home_dir))
    monkeypatch.setenv("TUBEFORGE_ENV", "test")
    get_settings.cache_clear()
    try:
        assert maintenance.ambience("RAIN", 10) == "RAIN sound, 10 s"
    finally:
        get_settings.cache_clear()
    (made,) = client.get(f"{url}?sound=RAIN", headers=h).json()["items"]
    assert made["title"] == "Rain" and made["source"] == "TUBEFORGE" and made["commercial_use_allowed"]
    assert made["licence"] == "Made by TubeForge (original ambience sound)" and made["duration_s"] == 10.0
    assert client.get(made["audio_url"], headers=h).content[:4] == b"RIFF"
    assert env.sql("SELECT kind, origin FROM media_assets WHERE id = :id", id=made["id"]) == [
        ("AUDIO_SFX", "PROCEDURAL")
    ]

    # A real recording needs its licence: confirmed, and a source page for CC0.
    wav = ambience.make("OWL", 10)
    raw = {**h, "Content-Type": "audio/wav"}
    assert client.post(f"{url}?title=Owl&source=OWN", content=wav, headers=raw).status_code == 422
    assert (
        client.post(f"{url}?title=Owl&source=CC0&confirm=true", content=wav, headers=raw).status_code == 422
    )
    assert (
        client.post(f"{url}?title=Owl&source=OWN&confirm=true", content=b"%PDF-1.7", headers=raw).status_code
        == 415
    )
    yt = client.post(
        f"{url}?title=Barn%20owl&source=YOUTUBE_AUDIO_LIBRARY&confirm=true&sound=OWL&attribution_text=Barn%20owl%20by%20A%20Recordist",
        content=wav, headers=raw,
    )  # fmt: skip
    assert yt.status_code == 201, yt.text
    owl = yt.json()
    assert (
        owl["source"] == "YOUTUBE_AUDIO_LIBRARY"
        and owl["attribution"] == "Barn owl by A Recordist"
        and owl["sound"] == "OWL"
    )
    cc0 = client.post(
        f"{url}?title=Brook&source=CC0&confirm=true&sound=RIVER&source_url=https://example.org/brook",
        content=wav,
        headers=raw,
    )
    assert cc0.status_code == 201 and cc0.json()["licence"].startswith("CC0")
    titles = [i["title"] for i in client.get(url, headers=h).json()["items"]]
    assert titles == ["Brook", "Barn owl", "Rain"]
    # Music and ambience stay separate.
    assert client.get("/api/v1/music", headers=h).json()["tracks"] == []
