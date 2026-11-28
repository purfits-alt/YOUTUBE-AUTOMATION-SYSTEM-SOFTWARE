"""Phase 8 step D3: your own photos and clips in scenes, with rights; licence proof."""
# ruff: noqa: E501  (table-style requests)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from tubeforge_agents import storyboard as sb

from tests.integration.conftest import Env, login
from tests.integration.test_storyboard_api import project_with_storyboard
from tests.unit.test_scene_media import photo
from tubeforge.audit import Actor
from tubeforge.db.models import AssetRights, Channel, MediaAsset, Scene
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES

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


def jobs(env: Env) -> list[dict[str, str]]:
    return [
        r[0] for r in env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.scene_media'")
    ]  # type: ignore[misc]


def test_own_photo_and_licensed_clip_in_scenes_with_rights(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    client, h = api
    project, scenes = project_with_storyboard(db)
    raw = {**h, "Content-Type": "image/jpeg"}
    base = f"/api/v1/projects/{project.id}/scenes/{scenes[1].id}/media"
    assert (
        client.post(
            f"{base}?template_id=ken_burns_photo&source=OWN", content=photo(), headers=raw
        ).status_code
        == 422
    )  # not confirmed
    assert (
        client.post(
            f"{base}?template_id=ken_burns_photo&source=LICENSED&confirm=true", content=photo(), headers=raw
        ).status_code
        == 422
    )  # no licence
    assert (
        client.post(
            f"{base}?template_id=ken_burns_photo&source=OWN&confirm=true", content=b"GIF89a....", headers=raw
        ).status_code
        == 415
    )
    ok = client.post(
        f"{base}?template_id=ken_burns_photo&source=OWN&confirm=true&caption=The%20valley%20at%20dawn",
        content=photo(),
        headers=raw,
    )
    assert ok.status_code == 202, ok.text
    (args,) = jobs(env)
    media = db.get_one(MediaAsset, uuid.UUID(args["media_asset_id"]))
    assert media.kind == "IMAGE" and media.origin == "OWNER_UPLOAD"
    assert db.get_one(AssetRights, media.id).rights_basis == "OWNER_CREATED"

    # The job draws the scene from the photo; the keyframe carries the photo's rights.
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    scene = sb.attach_media(db, data_dir, scenes[1].id, media.id, args["template_id"], args["caption"])
    db.commit()
    assert scene.treatment == "OWNER_MEDIA" and scene.template_id == "ken_burns_photo"
    key = db.get_one(AssetRights, scene.visual_asset_id)
    assert key.rights_basis == "OWNER_CREATED" and key.lineage["derived_from"] == str(media.id)
    got = client.get(f"/api/v1/projects/{project.id}/storyboard", headers=h).json()
    assert got["scenes"][1]["template_params"] == {
        "media_asset_id": str(media.id),
        "caption": "The valley at dawn",
    }

    # A licensed clip that does not allow commercial use: fine here, refused on a monetised channel.
    db.get_one(Channel, project.channel_id).is_monetised = False  # channels are monetised by default (strict)
    db.commit()
    clip = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2000
    lic = f"/api/v1/projects/{project.id}/scenes/{scenes[2].id}/media?template_id=owner_cam_frame&source=LICENSED&confirm=true&licence_name=Editorial%20licence&commercial_use_allowed=false&attribution_text=Clip%20by%20A%20Filmer"
    first_clip = client.post(lic, content=clip, headers={**h, "Content-Type": "video/mp4"})
    assert first_clip.status_code == 202, first_clip.text
    db.get_one(Channel, project.channel_id).is_monetised = True
    db.commit()
    assert client.post(lic, content=clip, headers={**h, "Content-Type": "video/mp4"}).status_code == 409
    licensed = db.get_one(MediaAsset, uuid.UUID(jobs(env)[-1]["media_asset_id"]))
    assert licensed.kind == "VIDEO_CLIP" and not db.get_one(AssetRights, licensed.id).commercial_use_allowed
    # ...and the guard before the voice-over refuses it too (rights are checked on every project asset).
    with pytest.raises(engine.TransitionRejected, match="non-commercial"):
        engine.transition(db, MACHINES["video_project"], project.id, "assets_ready", actor=Actor("ORCH", "orchestrator"),
                          payload={"scenes_without_visual": 0, "unconfirmed_stock_purchases": 0})  # fmt: skip
    db.rollback()

    # Proof of the licence is kept with the rights record.
    proof = client.post(
        f"/api/v1/assets/{licensed.id}/licence-proof",
        content=b"%PDF-1.7 receipt",
        headers={**h, "Content-Type": "application/pdf"},
    )
    assert proof.status_code == 200, proof.text
    db.expire_all()
    rights = db.get_one(AssetRights, licensed.id)
    assert rights.proof_asset_id is not None and rights.verified_by == env.owner.id
    assert db.get_one(MediaAsset, rights.proof_asset_id).kind == "LICENCE_PROOF"
    assert db.get(Scene, scenes[2].id) is not None
