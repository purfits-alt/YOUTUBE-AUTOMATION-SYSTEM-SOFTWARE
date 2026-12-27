"""Phase 15S step S3: nature/ambience layers under the narration, for the whole video or one scene."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from tubeforge_agents import assembly
from tubeforge_agents.sound_style import auto_sounds
from tubeforge_media import ambience

from tests.integration.conftest import Env, login
from tests.integration.test_render import NOON, SYSTEM, real_project, renders, run
from tubeforge.assets import Rights, add_asset
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    Channel,
    ChannelStrategy,
    MediaAsset,
    Scene,
    Storyboard,
    VideoProject,
)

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


def _sound(db: Session, data_dir: Path, sound: str, rights: Rights = SYSTEM) -> MediaAsset:
    data = ambience.make(sound, 10)
    return add_asset(
        db, data_dir, data, mime_type="audio/wav", kind="AUDIO_SFX", origin="PROCEDURAL",
        rights=rights, created_by=("SYSTEM", "test"), duration_s=10.0,
    )  # fmt: skip


def test_layers_go_under_the_whole_video_or_one_scene_and_render(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project = real_project(db, data_dir, tmp_path)
    scenes = list(
        db.scalars(
            select(Scene).join(Storyboard, Storyboard.id == Scene.storyboard_id)
            .where(Storyboard.project_id == project.id).order_by(Scene.position)
        )
    )  # fmt: skip
    rain, owl = _sound(db, data_dir, "RAIN"), _sound(db, data_dir, "OWL")
    db.commit()
    url = f"/api/v1/projects/{project.id}/ambience"
    got = client.get(url, headers=h).json()
    assert (got["layers"], got["chosen"], got["cut_version"], len(got["scenes"])) == ([], False, None, 3)

    # Before the cut: the choice is stored, and assembly uses it.
    layers = [
        {"asset_id": str(rain.id), "volume_db": -8},
        {"asset_id": str(owl.id), "volume_db": -4, "scene_ids": [str(scenes[1].id)]},
    ]
    put = client.put(url, json={"layers": layers}, headers=h)
    assert put.status_code == 200, put.text
    body = put.json()
    assert (
        body["chosen"]
        and body["cut_version"] is None
        and [x["sound"]["title"] for x in body["layers"]] == ["Untitled", "Untitled"]
    )
    assert body["layers"][0]["scene_ids"] is None and body["layers"][1]["scene_ids"] == [str(scenes[1].id)]

    db.expire_all()  # the API saved the layers in its own session
    assembly.run_assembly(db, project.id)
    db.commit()
    version = tlm.latest(db, project.id)
    assert version is not None
    tl = tlm.parse(version.timeline)
    lane = {c.id: c for c in tl.music.clips}
    assert set(lane) == {"m1", "a1", "a2s1"}
    assert lane["m1"].layer == "music" and lane["a1"].layer == lane["a2s1"].layer == "ambience"
    whole, one = lane["a1"], lane["a2s1"]
    assert (whole.start_s, whole.duration_s, whole.gain_db, whole.fill, whole.duck_under) == (
        0.0, tl.duration_s, -8.0, "loop", "narration",
    )  # fmt: skip
    clip = next(c for c in tl.video.clips if c.scene_id == str(scenes[1].id))
    assert (one.start_s, one.duration_s, one.scene_id, one.gain_db) == (
        clip.start_s, clip.duration_s, str(scenes[1].id), -4.0,
    )  # fmt: skip
    assert 0 < one.fade_in_s == one.fade_out_s <= 1.0

    # The preview mixes every layer: the sounds are inputs of the render, with their rights.
    (proxy,) = renders(db, project.id, "PROXY")
    done = run(env, db, data_dir, proxy.id, now=lambda: NOON)
    assert done.state == "SUCCEEDED", done.message
    db.expire_all()
    rights = db.get_one(AssetRights, db.get_one(type(proxy), proxy.id).output_asset_id)
    assert {str(rain.id), str(owl.id)} <= {str(i) for i in rights.lineage["inputs"]}
    assert db.get_one(VideoProject, project.id).state == "ROUGH_CUT_REVIEW"

    # During the review: no ambience any more → a new cut version, back to assembly, a new preview.
    put = client.put(url, json={"layers": []}, headers=h)
    assert put.status_code == 200, put.text
    assert put.json()["cut_version"] == 2 and put.json()["layers"] == []
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "ASSEMBLY"
    latest = tlm.latest(db, project.id)
    assert latest is not None and [c.id for c in tlm.parse(latest.timeline).music.clips] == ["m1"]
    assert len(renders(db, project.id, "PROXY")) == 2
    assert env.sql("SELECT count(*) FROM audit_log WHERE action = 'project.ambience_chosen'") == [(2,)]

    # Turning the music down is put on the cut too.
    music = client.put(
        f"/api/v1/projects/{project.id}/music",
        json={"asset_id": str(tlm.parse(latest.timeline).music.clips[0].asset_id), "volume_db": -24},
        headers=h,
    )
    assert music.status_code == 200 and music.json()["cut_version"] == 3
    db.expire_all()
    latest = tlm.latest(db, project.id)
    assert latest is not None and tlm.parse(latest.timeline).music.clips[0].gain_db == -24.0


def test_only_licensed_ambience_sounds_and_the_videos_own_scenes(
    api: tuple[TestClient, dict[str, str]], db: Session, tmp_path: Path
) -> None:
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project = real_project(db, data_dir, tmp_path)
    rain = _sound(db, data_dir, "RAIN")
    nc = _sound(
        db, data_dir, "OWL",
        Rights(basis="OWNER_CREATED", licence_name="Personal use only", commercial_use_allowed=False),
    )  # fmt: skip
    db.commit()
    url = f"/api/v1/projects/{project.id}/ambience"

    def put(*layers: dict[str, object]) -> int:
        return client.put(url, json={"layers": list(layers)}, headers=h).status_code

    music_id = str(project.music["asset_id"]) if project.music else ""
    assert put({"asset_id": music_id}) == 422  # music is not an ambience sound
    assert put({"asset_id": str(uuid.uuid4())}) == 422
    assert put({"asset_id": str(nc.id)}) == 409  # not cleared for a monetised channel
    assert put({"asset_id": str(rain.id), "scene_ids": []}) == 422
    assert put({"asset_id": str(rain.id), "scene_ids": [str(uuid.uuid4())]}) == 422  # not this video's
    assert put({"asset_id": str(rain.id), "volume_db": 3}) == 400
    assert put(*[{"asset_id": str(rain.id)}] * 9) == 400  # at most 8 layers
    assert put({"asset_id": str(rain.id)}) == 200


def test_a_channel_sound_style_chooses_music_and_ambience_automatically(
    api: tuple[TestClient, dict[str, str]], db: Session, tmp_path: Path
) -> None:
    """Phase 15S step S4: the channel's style (suggested from its blueprint) picks the sounds of a
    new cut; the owner's own choice is never replaced; the sounds are reused from the library."""
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project = real_project(db, data_dir, tmp_path)
    project.music = None  # nothing chosen for this video yet
    channel = db.get_one(Channel, project.channel_id)
    db.add(
        ChannelStrategy(
            id=uuid7(), channel_id=channel.id, version=1, status="APPROVED",
            blueprint={"niche": {"name": "Rainforest wildlife", "language": "en"},
                       "brand": {"tone": ["calm", "curious"]}},
        )
    )  # fmt: skip
    scenes = list(
        db.scalars(
            select(Scene).join(Storyboard, Storyboard.id == Scene.storyboard_id)
            .where(Storyboard.project_id == project.id).order_by(Scene.position)
        )
    )  # fmt: skip
    scenes[2].visual_instruction = "Heavy rain on the leaves"  # its words suggest rain
    db.commit()
    url = f"/api/v1/channels/{channel.id}/sound-style"
    got = client.get(url, headers=h).json()
    assert got["style"] is None  # nothing automatic until the owner sets a style
    assert got["suggested"] == {"mood": "CALM_DOCUMENTARY", "ambience": ["JUNGLE"], "scene_sounds": True}

    style = {"mood": "CALM_DOCUMENTARY", "ambience": ["JUNGLE"], "scene_sounds": True}
    assert client.put(url, json={"style": {**style, "mood": "DUBSTEP"}}, headers=h).status_code == 400
    assert client.put(url, json={"style": {**style, "ambience": ["RAIN"] * 4}}, headers=h).status_code == 400
    put = client.put(url, json={"style": style}, headers=h)
    assert put.status_code == 200 and put.json()["style"] == style
    db.expire_all()

    assembly.run_assembly(db, project.id)
    db.commit()
    db.expire_all()
    project = db.get_one(VideoProject, project.id)
    assert project.music is not None and project.music["auto"] is True
    bed = db.get_one(MediaAsset, uuid.UUID(project.music["asset_id"]))
    assert bed.kind == "AUDIO_MUSIC" and db.get_one(AssetRights, bed.id).lineage["mood"] == "CALM_DOCUMENTARY"
    layers = project.ambience or []
    assert [(x["scene_ids"], x["auto"]) for x in layers] == [(None, True), ([str(scenes[2].id)], True)]
    sounds = [db.get_one(AssetRights, uuid.UUID(x["asset_id"])).lineage["sound"] for x in layers]
    assert sounds == ["JUNGLE", "RAIN"]
    version = tlm.latest(db, project.id)
    assert version is not None
    lane = tlm.parse(version.timeline).music.clips
    assert [(c.id, c.layer) for c in lane] == [("m1", "music"), ("a1", "ambience"), ("a2s1", "ambience")]
    shown = client.get(f"/api/v1/projects/{project.id}/ambience", headers=h).json()
    assert all(x["auto"] for x in shown["layers"]) and shown["scenes"][2]["suggested"] == ["RAIN"]
    assert client.get(f"/api/v1/projects/{project.id}/music", headers=h).json()["auto"] is True

    # A second video reuses the library's sounds; the owner's own choice is kept.
    count = db.scalar(
        select(func.count()).select_from(MediaAsset).where(MediaAsset.kind.in_(["AUDIO_MUSIC", "AUDIO_SFX"]))
    )
    project.ambience, project.music = [], {"asset_id": str(bed.id), "volume_db": -20}
    db.commit()
    assert auto_sounds(db, data_dir, project, scenes) is False  # both chosen: nothing replaced
    project.ambience = None
    assert auto_sounds(db, data_dir, project, scenes) is True
    assert project.music == {"asset_id": str(bed.id), "volume_db": -20}
    assert (
        db.scalar(
            select(func.count())
            .select_from(MediaAsset)
            .where(MediaAsset.kind.in_(["AUDIO_MUSIC", "AUDIO_SFX"]))
        )
        == count
    )
