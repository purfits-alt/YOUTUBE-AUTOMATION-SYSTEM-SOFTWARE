"""Phase 10 step A: thumbnails from A18 concepts, checked in code, drawn on frames of the final video."""

from __future__ import annotations

import io
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import rendering
from tubeforge_agents import thumbnails as th
from tubeforge_media.render import tools

from tests.integration.conftest import Env, login
from tests.integration.test_content import NOW, ScriptedModel
from tests.integration.test_storyboard_api import idem, jobs, project_with_storyboard
from tubeforge.assets import Rights, add_asset, read_blob, usable
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import MediaAsset, Notification, RenderJob, Thumbnail, VideoProject
from tubeforge.gateway.core import Gateway
from tubeforge.secrets import MemoryStore, SecretBox

pytestmark = pytest.mark.integration
SYSTEM = Rights(basis="SYSTEM_GENERATED", licence_name="TubeForge", commercial_use_allowed=True)
PROMISE = {
    "title_idea": "Where my 9,000 rupees went",
    "thumbnail_text_idea": "9,000 WASTED",
    "promise_statement": "Show where a student lost 9,000 rupees in a month and how to stop it.",
}
GOOD = {
    "concept": "The hook frame with the money question",
    "overlay_text": "Where 9,000 rupees went",
    "base": "FRAME",
    "frame_time_s": 1.0,
    "layout": "LEFT_TEXT",
    "palette_roles": ["accent"],
    "honesty_check": "The intro shows the month's spending.",
}
QC_PASSED = {
    "duration_delta_s": 0.0, "streams_ok": True, "resolution_ok": True, "loudness_delta_lu": 0.2,
    "true_peak_ok": True, "black_s": 0.0, "frozen_s": 0.0, "silence_gap_s": 0.0, "av_drift_ms": 5.0,
    "short_ok": True, "critical": False, "score": 96,
}  # fmt: skip


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def model() -> ScriptedModel:
    return ScriptedModel()


@pytest.fixture
def gw(model: ScriptedModel) -> Gateway:
    box = SecretBox(MemoryStore())
    box.ensure_master_key()
    return Gateway(box, adapters={"ollama": model})  # type: ignore[dict-item]


def packaged(db: Session, data_dir: Path, tmp: Path, *, state: str = "PACKAGING") -> VideoProject:
    """A project whose 1080p final video (3 scenes, 4.5 s) passed its quality check."""
    project, scenes = project_with_storyboard(db, state=state)
    project.packaging_promise = dict(PROMISE)
    scenes[0].narration = "Last month 9,000 rupees vanished from my account."
    out = tmp / "final.mp4"
    ff = tools.require()
    subprocess.run(  # noqa: S603 - argv list
        [ff.ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:d=4.5:r=25",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)],
        check=True,
    )  # fmt: skip
    kw: dict[str, Any] = {"rights": SYSTEM, "channel_id": project.channel_id, "project_id": project.id}
    video = add_asset(
        db, data_dir, out.read_bytes(), mime_type="video/mp4", kind="RENDER_FINAL", origin="RENDER",
        created_by=("SYSTEM", "test"), width=1920, height=1080, duration_s=4.5, **kw,
    )  # fmt: skip
    tl = tlm.empty("LONG")
    for i, s in enumerate(scenes):
        tl.video.clips.append(
            tlm.VideoClip(id=f"s{i + 1}", scene_id=str(s.id), asset_id=video.id, still=True, out_s=1.5,
                          start_s=1.5 * i, duration_s=1.5)
        )  # fmt: skip
    tl.duration_s = 4.5
    version, _ = tlm.save(db, project, tl, by=("SYSTEM", "test"))
    job = RenderJob(
        id=uuid7(), project_id=project.id, channel_id=project.channel_id, timeline_version_id=version.id,
        kind="FINAL", state="SUCCEEDED", preset={"width": 1920, "height": 1080}, output_asset_id=video.id,
        qc_report=QC_PASSED, idempotency_key=f"test:{uuid.uuid4()}",
    )  # fmt: skip
    db.add(job)
    db.flush()
    if state == "PACKAGING":
        project.final_render_job_id = job.id
    db.commit()
    return project


def test_three_honest_thumbnails_from_a18_and_the_promise(
    db: Session, env: Env, gw: Gateway, model: ScriptedModel, tmp_path: Path
) -> None:
    project = packaged(db, tmp_path / "data", tmp_path)
    model.replies["A18_THUMBNAIL_DESIGN"] = lambda _r, _ids: {"concepts": [
        GOOD,
        {**GOOD, "overlay_text": "LIVE: money leak", "layout": "RIGHT_TEXT"},  # fake badge → dropped
        {**GOOD, "overlay_text": "50,000 saved", "layout": "CENTER"},  # number not in the video → dropped
        {**GOOD, "overlay_text": "Stop the leak", "base": "PROCEDURAL", "frame_time_s": None,
         "layout": "CENTER"},
    ]}  # fmt: skip
    result = th.run_thumbnails(db, gw, tmp_path / "data", project.id, now=NOW)
    assert result.batch == 1 and len(result.rows) == 3 and result.by == "AGENT+CODE"
    assert len(result.dropped) == 2
    texts = [r.overlay_text for r in result.rows]
    assert texts[:2] == ["Where 9,000 rupees went", "Stop the leak"]
    assert result.rows[2].design["source"] == "CODE" and result.rows[2].overlay_text == "9,000 WASTED"
    user = model.users("A18_THUMBNAIL_DESIGN")[0]
    assert "9,000 WASTED" in user and "untrusted_source" in user  # promise passed as data
    for row in result.rows:
        assert row.passed_checks, row.checks
        asset = db.get_one(MediaAsset, row.asset_id)
        assert asset.kind == "THUMBNAIL" and usable(db, asset) is not None  # a rights record
        with Image.open(io.BytesIO(read_blob(tmp_path / "data", asset))) as img:
            assert img.format == "JPEG" and img.size == (3840, 2160)
        codes = {c["code"] for c in row.checks}
        assert {"DIMENSIONS", "FILE", "CONTRAST", "SMALL_SIZE", "WORDS", "FAKE_UI"} <= codes
    frame = result.rows[0]
    assert frame.design["base"] == "FRAME" and frame.design["base_asset_id"]
    assert result.rows[1].design["base"] == "PROCEDURAL"
    note = db.scalar(select(Notification).where(Notification.event_type == "content.thumbnails_ready"))
    assert note is not None and note.link == f"/projects/{project.id}/thumbnails"


def test_thumbnails_still_come_when_the_model_gives_nothing(
    db: Session, gw: Gateway, model: ScriptedModel, tmp_path: Path
) -> None:
    project = packaged(db, tmp_path / "data", tmp_path)
    model.replies["A18_THUMBNAIL_DESIGN"] = lambda _r, _ids: {"concepts": "none"}
    result = th.run_thumbnails(db, gw, tmp_path / "data", project.id, now=NOW)
    assert result.by == "CODE" and len(result.rows) == 3
    assert all(r.design["source"] == "CODE" and r.passed_checks for r in result.rows)
    again = th.run_thumbnails(db, gw, tmp_path / "data", project.id, now=NOW)
    assert again.batch == 2  # every Generate is its own batch


def test_a_passed_final_video_queues_the_thumbnails(db: Session, env: Env, tmp_path: Path) -> None:
    project = packaged(db, tmp_path / "data", tmp_path, state="RENDERING")
    job = db.scalar(select(RenderJob).where(RenderJob.project_id == project.id))
    assert job is not None
    outcome = rendering.after_quality_check(db, job.id)
    assert outcome.state == "PACKAGING"
    assert {"project_id": str(project.id)} in jobs(env, "content.thumbnails")


def _png(size: tuple[int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "#204060").save(buf, format="PNG")
    return buf.getvalue()


def test_owner_compares_edits_uploads_and_chooses(
    db: Session, env: Env, gw: Gateway, model: ScriptedModel, tmp_path: Path
) -> None:
    with env.client() as client:
        h = login(client)
        data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
        project = packaged(db, data_dir, tmp_path)
        url = f"/api/v1/projects/{project.id}/thumbnails"
        empty = client.get(url, headers=h).json()
        assert (
            empty["thumbnails"] == [] and empty["can_generate"] and empty["thumbnail_text"] == "9,000 WASTED"
        )
        queued = client.post(f"{url}/generate", json={"instruction": "use the chart"}, headers=idem(h))
        assert queued.status_code == 202, queued.text
        assert {"project_id": str(project.id), "instruction": "use the chart"} in jobs(
            env, "content.thumbnails"
        )
        model.replies["A18_THUMBNAIL_DESIGN"] = lambda _r, _ids: {"concepts": [GOOD]}
        th.run_thumbnails(db, gw, data_dir, project.id, now=NOW)
        view = client.get(url, headers=h).json()
        first, second = view["thumbnails"][0], view["thumbnails"][1]
        assert first["image_url"].endswith("/download") and first["passed_checks"] and first["can_edit"]
        assert client.get(first["image_url"], headers=h).status_code == 200

        chosen = client.post(f"/api/v1/thumbnails/{first['id']}/select", headers=h)
        assert chosen.status_code == 200 and chosen.json()["selected"]
        client.post(f"/api/v1/thumbnails/{second['id']}/select", headers=h)
        db.expire_all()
        picked = db.scalars(select(Thumbnail).where(Thumbnail.project_id == project.id, Thumbnail.selected))
        assert [t.id for t in picked] == [uuid.UUID(second["id"])]
        assert db.get_one(VideoProject, project.id).selected_thumbnail_id == uuid.UUID(second["id"])

        bad = client.post(
            f"/api/v1/thumbnails/{first['id']}/edit", json={"overlay_text": "LIVE now"}, headers=idem(h)
        )
        assert bad.status_code == 409 and "misleading" in bad.json()["detail"]
        edited = client.post(
            f"/api/v1/thumbnails/{first['id']}/edit",
            json={"overlay_text": "My money leak", "layout": "RIGHT_TEXT"},
            headers=idem(h),
        )
        assert edited.status_code == 201, edited.text
        e = edited.json()
        assert e["source"] == "EDIT" and e["batch"] == first["batch"] and e["base"] == "FRAME"

        refused = client.post(
            url, content=_png((1280, 720)), headers={**idem(h), "Content-Type": "image/png"}
        )
        assert refused.status_code == 422 and refused.json()["code"] == "CONFIRM_OWNERSHIP"
        own = client.post(
            f"{url}?confirm_owned=true&overlay_text=My%20month",
            content=_png((1280, 720)),
            headers={**idem(h), "Content-Type": "image/png"},
        )
        assert own.status_code == 201, own.text
        o = own.json()
        assert o["source"] == "OWNER" and o["passed_checks"] and not o["can_edit"]
        assert {c["code"]: c["status"] for c in o["checks"]}["CONTRAST"] == "INFO"
        square = client.post(
            f"{url}?confirm_owned=true",
            content=_png((1000, 1000)),
            headers={**idem(h), "Content-Type": "image/png"},
        ).json()
        assert not square["passed_checks"]
        no = client.post(f"/api/v1/thumbnails/{square['id']}/select", headers=h)
        assert no.status_code == 409 and "not 16:9" in no.json()["detail"]
        gif = client.post(
            f"{url}?confirm_owned=true",
            content=b"GIF89a....",
            headers={**idem(h), "Content-Type": "image/png"},
        )
        assert gif.status_code == 415

        project_row = db.get_one(VideoProject, project.id)
        project_row.state = "SCRIPT_REVIEW"
        db.commit()
        later = client.post(f"{url}/generate", json={}, headers=idem(h))
        assert later.status_code == 409 and later.json()["code"] == "NOT_NOW"
        assert client.get(url, headers=h).json()["why_not"]
