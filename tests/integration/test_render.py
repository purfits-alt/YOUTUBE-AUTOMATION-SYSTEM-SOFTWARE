"""Phase 9 step B: render jobs with real FFmpeg (preview, review, approve, final; waits, rights, retries)."""

from __future__ import annotations

import subprocess
import uuid
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import assembly, rendering
from tubeforge_agents.narration import text_sha
from tubeforge_auditors import a23_quality
from tubeforge_media.render import loudness, tools

from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tests.integration.test_storyboard_api import jobs, project_with_storyboard
from tubeforge.assets import Rights, add_asset, blob_path
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AgentRun,
    ApprovalRequest,
    AssetRights,
    AuditOverride,
    AuditReport,
    MediaAsset,
    NarrationSegment,
    Notification,
    RenderJob,
    SystemSettings,
    VideoProject,
)

pytestmark = pytest.mark.integration
SYSTEM = Rights(basis="SYSTEM_GENERATED", licence_name="TubeForge", commercial_use_allowed=True)
NOON = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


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


def _make(tmp: Path, name: str, *args: str) -> bytes:
    out = tmp / name
    t = tools.require()
    subprocess.run([t.ffmpeg, "-y", "-loglevel", "error", *args, str(out)], check=True)  # noqa: S603
    return out.read_bytes()


def real_project(db: Session, data_dir: Path, tmp: Path) -> VideoProject:
    """A project in ASSEMBLY with real pictures, narration (1–2 s), a 1-s stock clip and a music bed."""
    project, scenes = project_with_storyboard(db, state="ASSEMBLY")
    project.render_profile = {"profile": "LONG_720"}
    kw: dict[str, Any] = {
        "origin": "PROCEDURAL",
        "rights": SYSTEM,
        "created_by": ("SYSTEM", "test"),
        "channel_id": project.channel_id,
        "project_id": project.id,
    }
    for s in scenes:
        Image.new("RGB", (960, 540), ("#c0392b", "#27ae60", "#2980b9")[s.position - 1]).save(tmp / "p.png")
        pic = add_asset(
            db,
            data_dir,
            (tmp / "p.png").read_bytes(),
            mime_type="image/png",
            kind="IMAGE",
            width=960,
            height=540,
            **kw,
        )
        s.visual_asset_id = pic.id
        secs = 0.8 + 0.4 * s.position
        wav = _make(
            tmp,
            f"n{s.position}.wav",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={300 + 60 * s.position}:duration={secs}",
            "-ar",
            "24000",
            "-ac",
            "1",
        )
        speech = add_asset(
            db, data_dir, wav, mime_type="audio/wav", kind="AUDIO_NARRATION", duration_s=secs, **kw
        )
        db.add(
            NarrationSegment(
                id=uuid7(),
                project_id=project.id,
                scene_id=s.id,
                source="TTS",
                audio_asset_id=speech.id,
                text_sha256=text_sha(s.narration),
                take=1,
                selected=True,
            )
        )
    mp4 = _make(
        tmp,
        "clip.mp4",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x240:d=1:r=25",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
    )
    clip = add_asset(
        db,
        data_dir,
        mp4,
        mime_type="video/mp4",
        kind="VIDEO_CLIP",
        duration_s=1.0,
        width=320,
        height=240,
        **kw,
    )
    scenes[1].treatment = "STOCK_MEDIA"
    scenes[1].template_id = "ken_burns_photo"
    scenes[1].template_params = {"media_asset_id": str(clip.id), "caption": "Dawn over the hills"}
    bed = _make(tmp, "bed.wav", "-f", "lavfi", "-i", "anoisesrc=d=6:a=0.05", "-ar", "44100", "-ac", "2")
    music = add_asset(db, data_dir, bed, mime_type="audio/wav", kind="AUDIO_MUSIC", duration_s=6.0, **kw)
    project.music = {"asset_id": str(music.id), "volume_db": -18}
    db.commit()
    return project


def renders(db: Session, project_id: uuid.UUID, kind: str) -> list[RenderJob]:
    db.expire_all()
    return list(
        db.scalars(
            select(RenderJob)
            .where(RenderJob.project_id == project_id, RenderJob.kind == kind)
            .order_by(RenderJob.created_at)
        )
    )


def scheduled(env: Env, render_id: uuid.UUID) -> list[object]:
    rows = env.sql(
        "SELECT scheduled_at FROM procrastinate_jobs WHERE task_name LIKE '%render.run'"
        " AND args->>'render_id' = :r ORDER BY id",
        r=str(render_id),
    )
    return [r[0] for r in rows]


def run(env: Env, db: Session, data_dir: Path, render_id: uuid.UUID, **kw: Any) -> rendering.Outcome:
    """What the heavy worker does: finish the last run, take the waiting job (``doing``), run it."""
    env.sql(
        "UPDATE procrastinate_jobs SET status = 'succeeded' WHERE task_name LIKE '%render.run'"
        " AND args->>'render_id' = :r AND status = 'doing'",
        r=str(render_id),
    )
    env.sql(
        "UPDATE procrastinate_jobs SET status = 'doing' WHERE task_name LIKE '%render.run'"
        " AND args->>'render_id' = :r AND status = 'todo'",
        r=str(render_id),
    )
    return rendering.run_render(db, data_dir, render_id, **kw)


def assembled(db: Session, data_dir: Path, tmp: Path) -> tuple[VideoProject, RenderJob]:
    project = real_project(db, data_dir, tmp)
    assembly.run_assembly(db, project.id)
    db.commit()
    (proxy,) = renders(db, project.id, "PROXY")
    return project, proxy


def test_preview_review_approve_and_final_render(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp_path)
    assert proxy.state == "QUEUED" and proxy.preset["width"] == 640 and proxy.segments_total == 3
    assert jobs(env, "render.run") == [{"render_id": str(proxy.id), "project_id": str(project.id)}]

    done = run(env, db, data_dir, proxy.id, now=lambda: NOON)
    assert done.state == "SUCCEEDED", done.message
    db.expire_all()
    proxy = db.get_one(RenderJob, proxy.id)
    assert proxy.segments_done == 3 and proxy.qc_report and proxy.qc_report["streams_ok"]
    asset = db.get_one(MediaAsset, proxy.output_asset_id)
    assert (asset.kind, asset.origin, asset.retention_class, asset.width) == (
        "RENDER_PROXY",
        "RENDER",
        "INTERMEDIATE",
        640,
    )
    rights = db.get_one(AssetRights, asset.id)
    version = tlm.latest(db, project.id)
    assert version is not None and rights.rights_basis == "SYSTEM_GENERATED" and rights.commercial_use_allowed
    assert (
        rights.lineage["timeline_sha256"] == version.content_sha256 and len(rights.lineage["inputs"]) == 7
    )  # 2 pictures, the clip, 3 voices, music
    assert db.get_one(VideoProject, project.id).state == "ROUGH_CUT_REVIEW"
    (pending,) = db.scalars(select(ApprovalRequest).where(ApprovalRequest.subject_id == project.id))
    assert (pending.subject_type, pending.state, pending.subject_sha256) == (
        "ROUGH_CUT",
        "PENDING",
        version.content_sha256,
    )

    listed = client.get(f"/api/v1/projects/{project.id}/renders", headers=h).json()
    assert (
        listed[0]["kind"] == "PROXY"
        and listed[0]["state"] == "SUCCEEDED"
        and listed[0]["timeline_version"] == 1
    )
    video = client.get(f"/api/v1/assets/{asset.id}/download", headers=h)
    assert video.status_code == 200 and video.headers["content-type"] == "video/mp4"
    view = client.get(f"/api/v1/projects/{project.id}", headers=h).json()
    assert view["allowed_commands"][:2] == ["approve-cut", "request-cut-changes"]

    # Approving the cut records the approval of exactly this cut and queues the final render.
    approved = client.post(
        f"/api/v1/projects/{project.id}/commands/approve-cut",
        json={},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert approved.status_code == 202, approved.text
    assert approved.json()["project"]["state"] == "RENDERING"
    db.expire_all()
    assert db.get_one(ApprovalRequest, pending.id).state == "APPROVED"
    (final,) = renders(db, project.id, "FINAL")
    assert final.state == "QUEUED" and final.preset["width"] == 1280 and final.preset["normalise"]

    # A long video renders in the night window (here 01:00–07:00 UTC) unless the owner starts it now.
    settings = db.get_one(SystemSettings, 1)
    settings.night_render_start, settings.night_render_end, settings.owner_timezone = time(1), time(7), "UTC"
    db.commit()
    waits = run(env, db, data_dir, final.id, now=lambda: NOON)
    assert waits.state == "WAITING_RESOURCES" and "night render window" in waits.message
    assert scheduled(env, final.id)[-1] == datetime(2026, 12, 5, 1, 0, tzinfo=UTC)
    out = client.get("/api/v1/renders?active=true", headers=h).json()
    assert [r["id"] for r in out] == [str(final.id)] and "start-now" in out[0]["allowed_commands"]
    # Render Manager follows the channel picked in the top bar (owner, 2026-12-28).
    mine = client.get(f"/api/v1/renders?active=true&channel_id={project.channel_id}", headers=h).json()
    assert [r["id"] for r in mine] == [str(final.id)]
    other = client.get(f"/api/v1/renders?channel_id={uuid.uuid4()}", headers=h).json()
    assert other == []
    now_ = client.post(
        f"/api/v1/renders/{final.id}/commands/start-now", headers={**h, "Idempotency-Key": str(uuid.uuid4())}
    )
    assert now_.status_code == 200 and now_.json()["render"]["start_now"]
    assert scheduled(env, final.id)[-1] is None  # the job waiting for the night now runs at once
    rendered = run(env, db, data_dir, final.id, now=lambda: NOON)
    assert rendered.state == "QC_CHECK", rendered.message
    assert jobs(env, "a23.quality_check") == [{"render_id": str(final.id), "project_id": str(project.id)}]
    db.expire_all()
    final = db.get_one(RenderJob, final.id)
    file = db.get_one(MediaAsset, final.output_asset_id)
    assert (file.kind, file.retention_class, file.width, file.height) == ("RENDER_FINAL", "MASTER", 1280, 720)
    assert (
        final.qc_report
        and final.qc_report["resolution_ok"]
        and abs(final.qc_report["duration_delta_s"]) <= 0.1
    )
    path = data_dir / "media" / "blobs" / "sha256" / file.sha256[:2] / file.sha256[2:4] / f"{file.sha256}.mp4"
    measured = loudness.measure(tools.require(), path, run=tools.run)
    assert measured["input_i"] == pytest.approx(-14.0, abs=1.0)
    assert db.get_one(VideoProject, project.id).state == "RENDERING"

    # Step C: A23 checks the file, writes its report and passes the render; the project moves on.
    checked = a23_quality.run_quality_check(db, data_dir, final.id)
    assert checked.state == "SUCCEEDED", checked.message
    db.expire_all()
    report = db.get_one(AuditReport, checked.report_id)
    assert (report.audit_type, report.result, report.critical, report.subject_sha256) == (
        "QUALITY",
        "PASSED",
        False,
        file.sha256,
    )
    assert report.score == 100 and report.auditor_agent == "A23_QUALITY_AUDITOR"
    assert {f["code"] for f in report.findings} == {"CAPTIONS_NOT_CHECKED"}
    agent_run = db.get_one(AgentRun, report.agent_run_id)
    assert agent_run.agent_code == "A23_QUALITY_AUDITOR" and agent_run.output["qc"]["score"] == 100
    final = db.get_one(RenderJob, final.id)
    assert final.qc_report and final.qc_report["audit_report_id"] == str(report.id)
    assert jobs(env, "render.after_qc") == [{"render_id": str(final.id), "project_id": str(project.id)}]
    moved = rendering.after_quality_check(db, final.id)
    assert moved.state == "PACKAGING", moved.message
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "PACKAGING"
    assert db.scalars(select(Notification).where(Notification.event_type == "render.ready")).first()
    assert rendering.after_quality_check(db, final.id).state == "PACKAGING"  # a second run does nothing
    assert a23_quality.run_quality_check(db, data_dir, final.id).state == "SUCCEEDED"  # nor here


def final_rendered(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp: Path
) -> tuple[Path, VideoProject, RenderJob]:
    """A project whose final video is rendered and waits for the quality check."""
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp)
    assert run(env, db, data_dir, proxy.id, now=lambda: NOON).state == "SUCCEEDED"
    approved = client.post(
        f"/api/v1/projects/{project.id}/commands/approve-cut",
        json={},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert approved.status_code == 202, approved.text
    (final,) = renders(db, project.id, "FINAL")
    rendering.start_now(db, final)
    db.commit()
    assert run(env, db, data_dir, final.id, now=lambda: NOON).state == "QC_CHECK"
    db.expire_all()
    return data_dir, db.get_one(VideoProject, project.id), db.get_one(RenderJob, final.id)


def test_quality_check_fixes_the_sound_automatically(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    data_dir, project, final = final_rendered(api, db, env, tmp_path)
    final.preset = {**final.preset, "lufs": -20.0}  # the file is now 6 LU too loud for its preset
    db.commit()
    failed = a23_quality.run_quality_check(db, data_dir, final.id)
    assert failed.state == "QC_FAILED", failed.message
    db.expire_all()
    report = db.get_one(AuditReport, failed.report_id)
    assert (report.result, report.critical, report.score) == ("WARNING", False, 85)  # blocks the render
    assert "LOUDNESS_OUT_OF_RANGE" in {f["code"] for f in report.findings}
    again = rendering.after_quality_check(db, final.id)
    assert again.state == "RENDERING", again.message
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "RENDERING"
    first, fix = renders(db, project.id, "FINAL")
    assert (first.state, fix.state, fix.preset.get("fix")) == ("QC_FAILED", "QUEUED", True)
    assert fix.preset["start_now"]  # the owner already chose not to wait

    assert run(env, db, data_dir, fix.id, now=lambda: NOON).state == "QC_CHECK"
    assert a23_quality.run_quality_check(db, data_dir, fix.id).state == "SUCCEEDED"
    assert rendering.after_quality_check(db, fix.id).state == "PACKAGING"
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "PACKAGING"


def test_a_corrupt_final_video_fails_the_project(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    data_dir, project, final = final_rendered(api, db, env, tmp_path)
    file = db.get_one(MediaAsset, final.output_asset_id)
    path = data_dir / "media" / "blobs" / "sha256" / file.sha256[:2] / file.sha256[2:4] / f"{file.sha256}.mp4"
    path.write_bytes(path.read_bytes()[:4000])  # cut off: unreadable
    checked = a23_quality.run_quality_check(db, data_dir, final.id)
    assert checked.state == "QC_FAILED"
    db.expire_all()
    report = db.get_one(AuditReport, checked.report_id)
    assert report.critical and report.result == "FAILED"
    (finding,) = [f for f in report.findings if f["severity"] == "CRITICAL"]
    assert finding["code"] == "FILE_CORRUPT" and finding["overridable"] is False
    assert "FILE_CORRUPT" in (db.get_one(RenderJob, final.id).error_detail or "")
    done = rendering.after_quality_check(db, final.id)
    assert done.state == "FAILED"
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "FAILED"
    note = db.scalars(select(Notification).where(Notification.event_type == "render.qc_failed")).one()
    assert note.severity == "WARNING" and "FILE_CORRUPT" in note.body
    assert len(renders(db, project.id, "FINAL")) == 1  # a corrupt file is not re-rendered on its own


def test_an_edit_during_review_needs_a_new_preview(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp_path)
    assert run(env, db, data_dir, proxy.id).state == "SUCCEEDED"
    edit = client.post(
        f"/api/v1/projects/{project.id}/timeline/edits",
        json={"base_version": 1, "ops": [{"op": "set_transition", "clip_id": "s3", "type": "cut"}]},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert edit.status_code == 200, edit.text
    assert edit.json()["project_state"] == "ASSEMBLY"  # back to assembly: the new cut needs its own preview
    first, second = renders(db, project.id, "PROXY")
    assert first.state == "SUCCEEDED" and second.state == "QUEUED"
    early = client.post(
        f"/api/v1/projects/{project.id}/commands/approve-cut",
        json={},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert early.status_code == 409
    assert run(env, db, data_dir, second.id).state == "SUCCEEDED"
    db.expire_all()
    rows = {
        r.subject_sha256: r.state
        for r in db.scalars(select(ApprovalRequest).where(ApprovalRequest.subject_id == project.id))
    }
    latest = tlm.latest(db, project.id)
    assert latest is not None and latest.version == 2
    assert rows[latest.content_sha256] == "PENDING" and sorted(rows.values()) == ["EXPIRED", "PENDING"]
    assert db.get_one(VideoProject, project.id).state == "ROUGH_CUT_REVIEW"


def test_ram_guard_and_emergency_stop(
    db: Session, env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    _project, proxy = assembled(db, data_dir, tmp_path)
    monkeypatch.setattr(rendering.tools, "available_mb", lambda: 300)
    low = run(env, db, data_dir, proxy.id, now=lambda: NOON)
    assert low.state == "WAITING_RESOURCES" and "free memory: 300 MB free, 600 MB is best" in low.message
    assert "starts anyway at" in low.message
    db.expire_all()
    assert db.get_one(RenderJob, proxy.id).state == "WAITING_RESOURCES"
    assert scheduled(env, proxy.id)[-1] == datetime(2026, 12, 4, 12, 5, tzinfo=UTC)

    db.get_one(SystemSettings, 1).emergency_stop = True
    db.commit()
    monkeypatch.setattr(rendering.tools, "available_mb", lambda: 64_000)
    stopped = run(env, db, data_dir, proxy.id)
    assert stopped.state == "STOPPED" and db.get_one(RenderJob, proxy.id).state == "WAITING_RESOURCES"
    db.get_one(SystemSettings, 1).emergency_stop = False
    db.commit()
    assert run(env, db, data_dir, proxy.id).state == "SUCCEEDED"
    assert run(env, db, data_dir, proxy.id).state == "SUCCEEDED"  # a duplicate job does nothing


def test_a_render_short_of_memory_starts_anyway_after_20_minutes(
    db: Session, env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner PC 2026-12-27: a final waited forever with 670-1926 MB free on 8 GB; it rendered fine with
    877 MB free in the benchmark (Windows pages). The wait is now at most 20 minutes."""
    data_dir = tmp_path / "data"
    _project, proxy = assembled(db, data_dir, tmp_path)
    monkeypatch.setattr(rendering.tools, "available_mb", lambda: 300)
    first = run(env, db, data_dir, proxy.id, now=lambda: NOON)
    assert first.state == "WAITING_RESOURCES" and "starts anyway at" in first.message
    later = run(env, db, data_dir, proxy.id, now=lambda: NOON + timedelta(minutes=17))
    assert later.state == "WAITING_RESOURCES"
    assert scheduled(env, proxy.id)[-1] == NOON + timedelta(minutes=20)  # not past the 20 minutes
    started = run(env, db, data_dir, proxy.id, now=lambda: NOON + timedelta(minutes=20))
    assert started.state == "SUCCEEDED"
    db.expire_all()
    assert "ram_wait_since" not in db.get_one(RenderJob, proxy.id).preset


def test_a_file_without_rights_is_never_rendered(db: Session, env: Env, tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    project, proxy = assembled(db, data_dir, tmp_path)
    narration = db.scalars(select(NarrationSegment).where(NarrationSegment.project_id == project.id)).first()
    assert narration is not None
    db.delete(db.get_one(AssetRights, narration.audio_asset_id))
    db.commit()
    states = [run(env, db, data_dir, proxy.id).state for _ in range(3)]
    assert states == ["RETRYING", "RETRYING", "FAILED"]  # retried twice, then the owner is told
    db.expire_all()
    job = db.get_one(RenderJob, proxy.id)
    assert job.state == "FAILED" and job.attempt == 2 and job.output_asset_id is None
    assert job.error_detail is not None and job.error_detail.startswith("RIGHTS_MISSING")
    assert len(scheduled(env, proxy.id)) == 3  # the first job and the two retries
    note = db.scalars(select(Notification).where(Notification.event_type == "render.failed")).first()
    assert note is not None and "could not be rendered" in note.title
    assert db.scalar(select(MediaAsset).where(MediaAsset.kind == "RENDER_PROXY")) is None
    assert db.get_one(VideoProject, project.id).state == "ASSEMBLY"


def test_cancel_stops_between_scenes_and_a_newer_cut_replaces_a_queued_one(
    db: Session, env: Env, tmp_path: Path
) -> None:
    data_dir = tmp_path / "data"
    project, proxy = assembled(db, data_dir, tmp_path)
    engine_ = create_engine(env.db_url)

    def cancel_after_first(argv: Sequence[str]) -> str:
        out = tools.run(argv)
        if Path(argv[-1]).name == "seg_00000.mp4":
            with Session(engine_) as other:  # the owner presses Cancel while scene 1 renders
                rendering.engine.transition(
                    other, rendering.RENDER, proxy.id, "cancel", actor=rendering.Actor("OWNER", "owner")
                )
                other.commit()
        return out

    stopped = run(env, db, data_dir, proxy.id, runner=cancel_after_first)
    engine_.dispose()
    assert stopped.state == "CANCELLED"
    db.expire_all()
    job = db.get_one(RenderJob, proxy.id)
    assert job.state == "CANCELLED" and job.output_asset_id is None

    again, queued = rendering.retry(db, job)
    db.commit()
    assert again.id != job.id and again.state == "QUEUED" and queued is not None
    edited, _ = assembly.edit(
        db,
        db.get_one(VideoProject, project.id),
        1,
        [{"op": "set_transition", "clip_id": "s2", "type": "cut"}],
        by=("USER", "owner"),
    )
    db.commit()
    db.expire_all()
    assert db.get_one(RenderJob, again.id).state == "CANCELLED"  # a newer cut replaced the queued preview
    newest = renders(db, project.id, "PROXY")[-1]
    assert newest.timeline_version_id == edited.id and newest.state == "QUEUED"


def test_emergency_stop_stops_a_running_render_and_a_retry_resumes(
    db: Session, env: Env, tmp_path: Path
) -> None:
    data_dir = tmp_path / "data"
    project, proxy = assembled(db, data_dir, tmp_path)
    rendered: list[str] = []

    def stop_after_first(argv: Sequence[str]) -> str:
        out = tools.run(argv)
        name = Path(argv[-1]).name
        if name.startswith("seg_"):
            rendered.append(name)
        if name == "seg_00000.mp4":
            env.sql("UPDATE system_settings SET emergency_stop = true WHERE id = 1")
        return out

    stopped = run(env, db, data_dir, proxy.id, runner=stop_after_first)
    assert stopped.state == "CANCELLED" and rendered == ["seg_00000.mp4"]
    db.expire_all()
    assert db.get_one(RenderJob, proxy.id).state == "CANCELLED"
    env.sql("UPDATE system_settings SET emergency_stop = false WHERE id = 1")
    db.expire_all()
    again, _ = rendering.retry(db, db.get_one(RenderJob, proxy.id))
    db.commit()
    assert run(env, db, data_dir, again.id, runner=stop_after_first).state == "SUCCEEDED"
    assert rendered == ["seg_00000.mp4", "seg_00001.mp4", "seg_00002.mp4"]  # scene 1 was not rendered again
    assert db.get_one(VideoProject, project.id).state == "ROUGH_CUT_REVIEW"


def failed_with_a_warning(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp: Path
) -> tuple[VideoProject, RenderJob]:
    """A final that failed A23 with a WARNING only (the wrong picture size): the project FAILED."""
    data_dir, project, final = final_rendered(api, db, env, tmp)
    final.preset = {**final.preset, "width": 1920, "height": 1080}  # expected size ≠ the file's
    db.commit()
    assert a23_quality.run_quality_check(db, data_dir, final.id).state == "QC_FAILED"
    assert rendering.after_quality_check(db, final.id).state == "FAILED"
    db.expire_all()
    return db.get_one(VideoProject, project.id), db.get_one(RenderJob, final.id)


def test_the_owner_can_accept_warnings_with_a_reason(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, h = api
    project, final = failed_with_a_warning(api, db, env, tmp_path)
    assert project.state == "FAILED"
    view = client.get(f"/api/v1/projects/{project.id}", headers=h).json()
    assert view["allowed_commands"] == ["retry", "choose-fix-path", "cancel"]
    got = client.get(f"/api/v1/renders/{final.id}", headers=h).json()
    q = got["quality"]
    assert got["state"] == "QC_FAILED" and got["video_url"].endswith("/download") and got["project_title"]
    assert (
        q["result"] == "WARNING" and not q["critical"] and q["can_override"] and q["override_blocked"] is None
    )
    assert "RESOLUTION_WRONG" in {f["code"] for f in q["findings"]}

    url = f"/api/v1/renders/{final.id}/override"
    short = client.post(url, json={"reason": "fine"}, headers={**h, "Idempotency-Key": str(uuid.uuid4())})
    assert short.status_code == 400  # AUDIT_AND_POLICY_SPEC §6: reason < 20 → 400
    reason = "The size is what I want for this test video."
    no_reauth = client.post(url, json={"reason": reason}, headers={**h, "Idempotency-Key": str(uuid.uuid4())})
    assert no_reauth.status_code == 403 and no_reauth.json()["code"] == "REAUTH_REQUIRED"
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204
    ok = client.post(url, json={"reason": reason}, headers={**h, "Idempotency-Key": str(uuid.uuid4())})
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["quality"]["overrides"][0]["reason"] == reason and not body["quality"]["can_override"]
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "PACKAGING"
    (row,) = db.scalars(select(AuditOverride))
    assert row.audit_report_id == uuid.UUID(body["quality"]["report_id"])
    again = client.post(url, json={"reason": reason}, headers={**h, "Idempotency-Key": str(uuid.uuid4())})
    assert again.status_code == 409 and again.json()["code"] == "NOT_OVERRIDABLE"


def test_after_a_failed_final_the_owner_can_go_back_to_the_cut(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, h = api
    project, _final = failed_with_a_warning(api, db, env, tmp_path)
    r = client.post(
        f"/api/v1/projects/{project.id}/commands/choose-fix-path",
        json={"target": "cut"},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code == 200, r.text
    # The cut did not change, so its preview is reused: straight back to the review, where the owner
    # can edit the cut (back to assembly with a new preview) or approve it again.
    assert r.json()["project"]["state"] == "ROUGH_CUT_REVIEW"
    assert r.json()["project"]["allowed_commands"][:2] == ["approve-cut", "request-cut-changes"]
    assert len(renders(db, project.id, "PROXY")) == 1
    (final,) = renders(db, project.id, "FINAL")
    assert final.state == "QC_FAILED"


def test_critical_findings_can_never_be_accepted(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, h = api
    data_dir, project, final = final_rendered(api, db, env, tmp_path)
    final.preset = {**final.preset, "lufs": -20.0}
    db.commit()
    file = db.get_one(MediaAsset, final.output_asset_id)
    path = data_dir / "media" / "blobs" / "sha256" / file.sha256[:2] / file.sha256[2:4] / f"{file.sha256}.mp4"
    path.write_bytes(b"broken")
    assert a23_quality.run_quality_check(db, data_dir, final.id).state == "QC_FAILED"
    rendering.after_quality_check(db, final.id)
    got = client.get(f"/api/v1/renders/{final.id}", headers=h).json()["quality"]
    assert got["critical"] and not got["can_override"] and got["override_blocked"]
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204
    r = client.post(
        f"/api/v1/renders/{final.id}/override",
        json={"reason": "I really want to publish this broken file."},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code == 409 and r.json()["code"] == "NOT_OVERRIDABLE"
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "FAILED"


def test_old_renders_can_be_deleted_but_the_final_and_the_review_preview_are_kept(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    """Owner request 2026-12-27: "there is no delete button … to remove old rendered videos"."""
    client, h = api
    data_dir, project, final = final_rendered(api, db, env, tmp_path)
    (proxy,) = renders(db, project.id, "PROXY")
    asset = db.get_one(MediaAsset, proxy.output_asset_id)
    file = blob_path(data_dir, asset.sha256, asset.mime_type)
    assert file.exists()
    listed = {r["id"]: r for r in client.get(f"/api/v1/projects/{project.id}/renders", headers=h).json()}
    assert listed[str(proxy.id)]["can_delete"] is True  # the cut is approved: the preview is old now
    assert listed[str(final.id)]["can_delete"] is False
    assert "running" in listed[str(final.id)]["delete_blocked"]
    refused = client.delete(f"/api/v1/renders/{final.id}", headers=h)
    assert refused.status_code == 409 and refused.json()["code"] == "NOT_DELETABLE"

    gone = client.delete(f"/api/v1/renders/{proxy.id}", headers=h)
    assert gone.status_code == 200, gone.text
    assert gone.json()["freed_bytes"] > 0 and not file.exists()
    db.expire_all()
    assert db.get_one(RenderJob, proxy.id).deleted_at is not None
    assert db.get_one(MediaAsset, asset.id).deleted_at is not None
    ids = [r["id"] for r in client.get(f"/api/v1/projects/{project.id}/renders", headers=h).json()]
    assert str(proxy.id) not in ids and str(final.id) in ids
    assert str(proxy.id) not in [r["id"] for r in client.get("/api/v1/renders", headers=h).json()]
    assert client.delete(f"/api/v1/renders/{proxy.id}", headers=h).status_code == 409  # already
    assert (
        env.sql(
            "SELECT count(*) FROM audit_log WHERE action = 'render.deleted' AND details->>'render_id' = :r",
            r=str(proxy.id),
        )[0][0]
        == 1
    )

    # The video's final video is never deleted.
    job = db.get_one(RenderJob, final.id)
    job.state = "SUCCEEDED"
    db.get_one(VideoProject, project.id).final_render_job_id = job.id
    db.commit()
    kept = client.delete(f"/api/v1/renders/{final.id}", headers=h)
    assert kept.status_code == 409 and "final video" in kept.json()["detail"]


def test_the_preview_waiting_for_review_is_kept(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    _project, proxy = assembled(db, data_dir, tmp_path)
    assert run(env, db, data_dir, proxy.id, now=lambda: NOON).state == "SUCCEEDED"
    kept = client.delete(f"/api/v1/renders/{proxy.id}", headers=h)
    assert kept.status_code == 409 and "waiting for your review" in kept.json()["detail"]
