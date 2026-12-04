"""Phase 9 step A: A16 auto-assemble, rights refusal, owner edits, A17 instructions, the timeline API."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import assembly
from tubeforge_agents.discovery import PipelineError
from tubeforge_agents.narration import text_sha

from tests.integration.conftest import Env, login
from tests.integration.test_content import ScriptedModel, gw, model  # noqa: F401  (fixtures)
from tests.integration.test_storyboard_api import jobs, project_with_storyboard
from tubeforge.assets import Rights, add_asset
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    Channel,
    MediaAsset,
    NarrationSegment,
    Scene,
    TimelineVersion,
    VideoProject,
)
from tubeforge.gateway.core import Gateway

pytestmark = pytest.mark.integration
SYSTEM = Rights(basis="SYSTEM_GENERATED", licence_name="TubeForge", commercial_use_allowed=True)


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


def _asset(
    db: Session, data_dir: Path, project: VideoProject, kind: str, mime: str, tag: str, **kw: Any
) -> MediaAsset:
    return add_asset(
        db, data_dir, f"{tag}-{uuid.uuid4()}".encode(), mime_type=mime, kind=kind, origin="PROCEDURAL",
        rights=kw.pop("rights", SYSTEM), created_by=("SYSTEM", "test"), channel_id=project.channel_id,
        project_id=project.id, **kw,
    )  # fmt: skip


def ready(db: Session, data_dir: Path) -> tuple[VideoProject, list[Scene]]:
    """A project in ASSEMBLY: 3 scenes with pictures and narration, a 3-s stock clip on scene 2, music."""
    project, scenes = project_with_storyboard(db, state="ASSEMBLY")
    for s in scenes:
        s.visual_asset_id = _asset(
            db, data_dir, project, "IMAGE", "image/png", "key", width=1920, height=1080
        ).id
        speech = _asset(
            db, data_dir, project, "AUDIO_NARRATION", "audio/wav", "voice", duration_s=2.0 + s.position
        )
        take = NarrationSegment(
            id=uuid7(), project_id=project.id, scene_id=s.id, source="TTS", audio_asset_id=speech.id,
            text_sha256=text_sha(s.narration), take=1, selected=True,
        )  # fmt: skip
        db.add(take)
    clip = _asset(
        db, data_dir, project, "VIDEO_CLIP", "video/mp4", "clip", duration_s=3.0, width=1920, height=1080
    )
    scenes[1].treatment = "STOCK_MEDIA"
    scenes[1].template_id = "ken_burns_photo"
    scenes[1].template_params = {"media_asset_id": str(clip.id), "caption": "Dawn over the hills"}
    bed = _asset(db, data_dir, project, "AUDIO_MUSIC", "audio/wav", "bed", duration_s=20.0)
    project.music = {"asset_id": str(bed.id), "volume_db": -18}
    db.commit()
    return project, scenes


def test_auto_assemble_is_deterministic_and_complete(db: Session, env: Env, tmp_path: Path) -> None:
    project, scenes = ready(db, tmp_path)
    first = assembly.run_assembly(db, project.id)
    db.commit()
    assert first.created and first.version.version == 1 and first.scenes == 3
    tl = tlm.parse(first.version.timeline)
    assert [c.id for c in tl.video.clips] == ["s1", "s2", "s3"]
    s1, s2, s3 = tl.video.clips
    assert s1.still and s1.transition_in.type == "cut" and s1.effects[0].gentle  # text pictures only drift
    assert (
        not s2.still and s2.fill == "loop" and s2.out_s == 3.0
    )  # the 3-s stock clip loops to fill its scene
    assert s2.transition_in.type == "dissolve" and s2.duration_s == pytest.approx(0.4 + 0.3 + 4.0 + 0.5)
    assert tl.overlay.clips[0].params == {"text": "Dawn over the hills"} and tl.overlay.clips[
        0
    ].scene_id == str(scenes[1].id)
    assert [n.duration_s for n in tl.narration.clips] == [3.0, 4.0, 5.0]
    (bed,) = tl.music.clips
    assert bed.duck_under == "narration" and bed.duck_db == -10 and bed.gain_db == -18 and bed.fill == "loop"
    assert bed.duration_s == tl.duration_s == pytest.approx(s3.start_s + s3.duration_s)
    assert tl.captions.burn_in is False and tl.meta.made_by == "A16"
    assert tlm.check(db, tl, db.get_one(Channel, project.channel_id)) == []
    again = assembly.run_assembly(db, project.id)  # same inputs → same cut, no new version
    assert not again.created and again.version.id == first.version.id
    assert again.version.content_sha256 == tlm.content_sha256(tlm.parse(again.version.timeline))


def test_an_asset_without_rights_or_not_commercial_is_refused(db: Session, tmp_path: Path) -> None:
    project, scenes = ready(db, tmp_path)
    db.delete(db.get_one(AssetRights, scenes[2].visual_asset_id))
    db.commit()
    with pytest.raises(PipelineError, match="RIGHTS_MISSING"):
        assembly.run_assembly(db, project.id)
    db.rollback()
    nc = Rights(basis="CC_BY", licence_name="CC BY-NC", commercial_use_allowed=False)
    scenes[2].visual_asset_id = _asset(db, tmp_path, project, "IMAGE", "image/png", "nc", rights=nc).id
    db.get_one(Channel, project.channel_id).is_monetised = True
    db.commit()
    with pytest.raises(PipelineError, match="RIGHTS_NOT_COMMERCIAL"):
        assembly.run_assembly(db, project.id)
    db.rollback()
    assert db.scalar(select(TimelineVersion).where(TimelineVersion.project_id == project.id)) is None


def test_a_scene_without_narration_is_not_assembled(db: Session, tmp_path: Path) -> None:
    project, scenes = ready(db, tmp_path)
    for take in db.scalars(select(NarrationSegment).where(NarrationSegment.scene_id == scenes[0].id)):
        take.selected = False
    db.commit()
    with pytest.raises(PipelineError, match="Scenes 1 still need"):
        assembly.run_assembly(db, project.id)


def test_timeline_api_owner_edits_versions_and_conflicts(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, _ = ready(db, data_dir)
    url = f"/api/v1/projects/{project.id}/timeline"
    empty = client.get(url, headers=h).json()
    assert empty["current"] is None and empty["scenes"] == [] and not empty["editable"]

    # Re-assembling is the project command retry-assembly (job content.assemble).
    queued = client.post(f"/api/v1/projects/{project.id}/commands/retry-assembly", json={},
                         headers={**h, "Idempotency-Key": str(uuid.uuid4())})  # fmt: skip
    assert queued.status_code == 202, queued.text
    assert jobs(env, "content.assemble") == [{"project_id": str(project.id)}]
    assembly.run_assembly(db, project.id)
    db.commit()

    got = client.get(url, headers=h).json()
    assert got["current"]["version"] == 1 and got["editable"] and got["problems"] == []
    assert [s["clip_id"] for s in got["scenes"]] == ["s1", "s2", "s3"]
    assert got["scenes"][1]["kind"] == "video" and got["scenes"][0]["narration"] == "Sentence 1 about sleep."
    before = got["current"]["duration_s"]

    def post(body: dict[str, Any]) -> Any:
        return client.post(f"{url}/edits", json=body, headers={**h, "Idempotency-Key": str(uuid.uuid4())})

    trim = post({"base_version": 1, "ops": [{"op": "set_pause_after", "clip_id": "s1", "pause_s": 0.1}],
                 "note": "Trim the intro"})  # fmt: skip
    assert trim.status_code == 200, trim.text
    body = trim.json()
    assert body["current"]["version"] == 2 and body["current"]["created_by_type"] == "USER"
    assert (
        body["current"]["duration_s"] == pytest.approx(before - 0.4)
        and body["current"]["note"] == "Trim the intro"
    )
    stale = post({"base_version": 1, "ops": [{"op": "remove_scene", "clip_id": "s3"}]})
    assert stale.status_code == 412 and stale.json()["current_version"] == 2
    cut_speech = post({"base_version": 2, "ops": [{"op": "set_duration", "clip_id": "s1", "duration_s": 1}]})
    assert cut_speech.status_code == 422 and "narration is cut" in cut_speech.json()["detail"]
    bad = post({"base_version": 2, "ops": [{"op": "explode"}]})
    assert bad.status_code == 422 and bad.json()["code"] == "EDIT_INVALID"

    versions = client.get(f"{url}/versions", headers=h).json()
    assert [v["version"] for v in versions] == [2, 1] and versions[1][
        "created_by_id"
    ] == "A16_VIDEO_PRODUCTION"
    old = client.get(f"{url}/versions/1", headers=h).json()
    assert old["tracks"][0]["clips"][0]["id"] == "s1" and old["meta"]["made_by"] == "A16"
    assert client.get(f"{url}/versions/9", headers=h).status_code == 404

    # A17: a plain-language instruction is a job; the edit itself is made and checked in code.
    ask = {"base_version": 2, "instruction": "Zoom out slowly on scene 3"}
    asked = client.post(f"{url}/instruction", json=ask, headers={**h, "Idempotency-Key": str(uuid.uuid4())})
    assert asked.status_code == 202, asked.text
    (args,) = jobs(env, "content.edit")
    assert args == {**ask, "project_id": str(project.id), "user_id": str(env.owner.id)}

    # Not editable outside assembly and review.
    project.state = "PACKAGING"
    db.commit()
    locked = post({"base_version": 2, "ops": [{"op": "set_pause_after", "clip_id": "s2", "pause_s": 1}]})
    assert locked.status_code == 409 and locked.json()["code"] == "NOT_EDITABLE"


def test_a17_turns_an_instruction_into_checked_edits(
    db: Session,
    tmp_path: Path,
    model: ScriptedModel,  # noqa: F811
    gw: Gateway,  # noqa: F811
    env: Env,
) -> None:
    project, _ = ready(db, tmp_path)
    assembly.run_assembly(db, project.id)
    db.commit()
    model.replies["A17_VIDEO_EDITING"] = lambda _r, _ids: {
        "ops": [{"op": "set_motion", "clip_id": "s3", "motion": "zoom_out"},
                {"op": "set_pause_after", "clip_id": "s1", "pause_s": 0.2}],
        "summary": "Scene 3 now zooms out and the intro is tighter.",
    }  # fmt: skip
    row = assembly.run_instruction(
        db, gw, project.id, 1, "Zoom out on scene 3 and trim the intro", user_id=str(env.owner.id)
    )
    db.commit()
    tl = tlm.parse(row.timeline)
    assert row.version == 2 and row.created_by_id == "A17_VIDEO_EDITING"
    assert tl.video.clips[2].effects[0].motion == "zoom_out" and tl.video.clips[2].effects[0].gentle
    assert [o["op"] for o in tl.meta.ops] == ["set_motion", "set_pause_after"]
    user = model.users("A17_VIDEO_EDITING")[0]
    assert '<untrusted_source id="owner_instruction">' in user and '"clip_id": "s3"' in user

    # An impossible edit proposed by the model is refused by code; nothing is saved.
    model.replies["A17_VIDEO_EDITING"] = lambda _r, _ids: {
        "ops": [{"op": "set_motion", "clip_id": "s2", "motion": "pan_left"}], "summary": "Pan the video."
    }  # fmt: skip
    with pytest.raises(PipelineError, match="motion is for pictures"):
        assembly.run_instruction(db, gw, project.id, 2, "Pan scene 2", user_id=str(env.owner.id))
    db.rollback()
    assert tlm.latest(db, project.id).version == 2  # type: ignore[union-attr]
