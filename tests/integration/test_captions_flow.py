"""Phase 10 step C: A20 captions from the script, timed on the voice found by FFmpeg, sync-checked; the
owner's edits, review and downloads through the API."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import captions as cap_jobs
from tubeforge_agents import rendering

from tests.integration.conftest import Env, login
from tests.integration.test_storyboard_api import idem, jobs, project_with_storyboard
from tests.integration.test_thumbnails import QC_PASSED, SYSTEM
from tubeforge.assets import add_asset
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    CaptionTrack,
    Channel,
    MediaAsset,
    Notification,
    RenderJob,
    VideoProject,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is installed in CI (apt)"),
]
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
LEAD_S = 0.5  # silence before the voice in every narration file
TALK_S = 4.0
NARRATION = [
    "Last month my money vanished. I wanted to know where it went.",
    "Food came first, and rent came second.",
    "Here is how I stopped the leak.",
]


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


def voice(tmp: Path) -> bytes:
    """0.5 s silence, 4 s of 'voice' (a tone), 1 s silence."""
    out = tmp / f"{uuid.uuid4().hex}.wav"
    subprocess.run(  # noqa: S603 - argv list
        [
            FFMPEG,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=220:duration={TALK_S}",
            "-af",
            f"adelay={int(LEAD_S * 1000)}:all=1,apad=pad_dur=1",
            "-ar",
            "24000",
            "-ac",
            "1",
            str(out),
        ],
        check=True,
    )
    return out.read_bytes()


def packaged(
    db: Session, data_dir: Path, tmp: Path, *, state: str = "PACKAGING", language: str = "en"
) -> VideoProject:
    """A 30-second final (3 scenes of 10 s), each scene with its own narration file."""
    project, scenes = project_with_storyboard(db, state=state)
    db.get_one(Channel, project.channel_id).content_language = language
    kw: dict[str, Any] = {
        "channel_id": project.channel_id,
        "project_id": project.id,
        "created_by": ("SYSTEM", "t"),
    }
    video = add_asset(
        db,
        data_dir,
        b"final-" + uuid.uuid4().bytes,
        mime_type="video/mp4",
        kind="RENDER_FINAL",
        origin="RENDER",
        rights=SYSTEM,
        width=1920,
        height=1080,
        duration_s=30,
        **kw,
    )
    still = add_asset(
        db,
        data_dir,
        b"still-" + uuid.uuid4().bytes,
        mime_type="image/png",
        kind="IMAGE",
        origin="PROCEDURAL",
        rights=SYSTEM,
        width=1920,
        height=1080,
        **kw,
    )
    tl = tlm.empty("LONG")
    for i, s in enumerate(scenes):
        s.narration = NARRATION[i]
        audio = add_asset(
            db,
            data_dir,
            voice(tmp),
            mime_type="audio/wav",
            kind="AUDIO_NARRATION",
            origin="TTS",
            rights=SYSTEM,
            duration_s=LEAD_S + TALK_S + 1,
            **kw,
        )
        tl.video.clips.append(
            tlm.VideoClip(
                id=f"s{i + 1}",
                scene_id=str(s.id),
                asset_id=still.id,
                still=True,
                out_s=10,
                start_s=10 * i,
                duration_s=10,
            )
        )
        tl.narration.clips.append(
            tlm.AudioClip(
                id=f"n{i + 1}",
                scene_id=str(s.id),
                asset_id=audio.id,
                out_s=LEAD_S + TALK_S + 1,
                start_s=10 * i + 0.3,
                duration_s=LEAD_S + TALK_S + 1,
            )
        )
    tl.duration_s = 30
    version, _ = tlm.save(db, project, tl, by=("SYSTEM", "test"))
    job = RenderJob(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        timeline_version_id=version.id,
        kind="FINAL",
        state="SUCCEEDED",
        preset={"width": 1920, "height": 1080},
        output_asset_id=video.id,
        qc_report=QC_PASSED,
        idempotency_key=f"test:{uuid.uuid4()}",
    )
    db.add(job)
    db.flush()
    if state == "PACKAGING":
        project.final_render_job_id = job.id
    db.commit()
    return project


def test_a20_times_the_script_on_the_voice_and_passes_the_sync_check(db: Session, tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    project = packaged(db, data_dir, tmp_path)
    result = cap_jobs.run_captions(db, data_dir, project.id)
    track, cues = result.track, result.cues
    assert track.language == "en" and track.method == "SCRIPT_ALIGNED" and track.version == 1
    assert not track.owner_reviewed and track.format == "SRT"
    assert result.sync.status == "PASS" and result.sync.checked == 3, result.sync.as_json()
    assert result.sync.max_offset_ms <= 60
    starts = {round(10 * i + 0.3 + LEAD_S, 1) for i in range(3)}  # clip start + the silence in the file
    firsts = [next(c for c in cues if c.start_s >= 10 * i) for i in range(3)]
    assert {round(c.start_s, 1) for c in firsts} == starts
    assert " ".join(c.text.replace("\n", " ") for c in cues) == " ".join(NARRATION)
    assert all(c.end_s <= 30 for c in cues)
    asset = db.get_one(MediaAsset, track.asset_id)
    rights = db.get_one(AssetRights, asset.id)
    assert asset.kind == "CAPTION" and asset.mime_type == "application/x-subrip"
    assert rights.rights_basis == "SYSTEM_GENERATED" and rights.commercial_use_allowed
    assert len(track.notes["segments"]) == 3 and track.render_job_id == project.final_render_job_id
    note = db.scalar(select(Notification).where(Notification.event_type == "content.captions_ready"))
    assert note is not None and note.link == f"/projects/{project.id}/captions"
    # again: same row, a new version, the old file kept in the history
    again = cap_jobs.run_captions(db, data_dir, project.id)
    assert again.track.id == track.id and again.track.version == 2
    assert again.track.notes["history"] == [str(asset.id)]


def test_a_passed_final_video_queues_the_captions(db: Session, env: Env, tmp_path: Path) -> None:
    project = packaged(db, tmp_path / "data", tmp_path, state="RENDERING")
    job = db.scalar(select(RenderJob).where(RenderJob.project_id == project.id))
    assert job is not None
    assert rendering.after_quality_check(db, job.id).state == "PACKAGING"
    assert {"project_id": str(project.id)} in jobs(env, "content.captions")


def test_owner_edits_reviews_and_downloads_through_the_api(db: Session, env: Env, tmp_path: Path) -> None:
    with env.client() as client:
        h = login(client)
        data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
        project = packaged(db, data_dir, tmp_path, language="ur")
        url = f"/api/v1/projects/{project.id}/captions"
        empty = client.get(url, headers=h).json()
        assert empty["tracks"] == [] and empty["can_generate"] and not empty["editable"]
        assert empty["language"] == "ur" and empty["limits"]["sync_tolerance_ms"] == 200
        other = client.post(f"{url}/generate", json={"languages": ["en"]}, headers=idem(h))
        assert other.status_code == 409 and other.json()["code"] == "NOT_NOW"
        queued = client.post(f"{url}/generate", json={}, headers=idem(h))
        assert queued.status_code == 202, queued.text
        assert {"project_id": str(project.id)} in jobs(env, "content.captions")
        cap_jobs.run_captions(db, data_dir, project.id)
        view = client.get(url, headers=h).json()
        track = view["tracks"][0]
        assert view["editable"] and view["duration_s"] == 30
        assert track["rtl"] and track["needs_review"] and not track["owner_reviewed"] and not track["stale"]
        assert track["sync"]["status"] == "PASS" and track["version"] == 1
        cues = track["cues"]
        # overlapping cues are refused with the caption number
        bad = [dict(cues[0]), {**cues[1], "start_s": cues[0]["start_s"] + 0.1}, *cues[2:]]
        r = client.put(
            f"/api/v1/captions/{track['id']}", json={"base_version": 1, "cues": bad}, headers=idem(h)
        )
        assert r.status_code == 422 and r.json()["code"] == "CAPTION_RULES"
        assert {e["cue"] for e in r.json()["errors"]} == {2} and r.json()["errors"][0]["code"] == "OVERLAP"
        # a caption moved half a second late is saved but fails the sync check
        late = [{**c} for c in cues]
        late[0]["start_s"] = round(late[0]["start_s"] + 0.5, 3)
        late[0]["text"] = "  Last month   my money vanished. "
        ok = client.put(
            f"/api/v1/captions/{track['id']}", json={"base_version": 1, "cues": late}, headers=idem(h)
        )
        assert ok.status_code == 201, ok.text
        saved = ok.json()["tracks"][0]
        assert saved["method"] == "OWNER_EDITED" and saved["owner_reviewed"] and saved["version"] == 2
        assert saved["cues"][0]["text"] == "Last month my money vanished."
        assert saved["sync"]["status"] == "FAIL"
        assert saved["sync"]["failed"][0] == {
            "cue": 1,
            "scene": 1,
            "code": "OFFSET",
            "offset_ms": saved["sync"]["failed"][0]["offset_ms"],
            "message": saved["sync"]["failed"][0]["message"],
        }
        assert 450 <= saved["sync"]["failed"][0]["offset_ms"] <= 550
        stale = client.put(
            f"/api/v1/captions/{track['id']}", json={"base_version": 1, "cues": cues}, headers=idem(h)
        )
        assert stale.status_code == 409 and stale.json()["code"] == "NOT_ALLOWED"
        row = db.get_one(CaptionTrack, uuid.UUID(track["id"]))
        db.refresh(row)
        rights = db.get_one(AssetRights, row.asset_id)
        assert rights.rights_basis == "OWNER_CREATED"
        # A20 again (not reviewed), then the owner reads and confirms it
        cap_jobs.run_captions(db, data_dir, project.id)
        fresh = client.get(url, headers=h).json()["tracks"][0]
        assert fresh["version"] == 3 and not fresh["owner_reviewed"]
        rev = client.post(f"/api/v1/captions/{track['id']}/review", json={"base_version": 3}, headers=idem(h))
        assert rev.status_code == 200 and rev.json()["tracks"][0]["owner_reviewed"]
        srt = client.get(fresh["srt_url"], headers=h)
        assert srt.status_code == 200 and srt.text.startswith("1\n00:00:00,8")
        assert "attachment" in srt.headers["content-disposition"]
        vtt = client.get(fresh["vtt_url"], headers=h)
        assert vtt.text.startswith("WEBVTT") and "text/vtt" in vtt.headers["content-type"]
