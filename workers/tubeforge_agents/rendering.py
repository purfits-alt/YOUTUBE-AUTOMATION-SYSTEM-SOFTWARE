"""Render jobs (Phase 9 step B): the proxy for the owner's review and the final video.

- :func:`request_render` queues a render of one timeline version (job ``render.run``, heavy queue).
  The same version, kind and preset never render twice (``render_jobs.idempotency_key``); a newer
  version stops an older render of the same kind that has not finished.
- :func:`run_render` does the work: Emergency Stop → nothing starts; the **RAM guard** waits when
  free memory is below what the preset needs; a long-form **final** waits for the night render
  window (Settings, default 01:00–07:00) unless the owner pressed *Start now*. Then FFmpeg renders
  scene by scene (resumable), mixes and normalises the sound, joins the file and checks it.
- **Rights:** every input file is checked again right before the render; a file without a rights
  record (or not commercial-OK on a monetised channel) stops it (CLAUDE.md).
- **Proxy:** when the proxy of the latest cut is ready, the project moves to the rough-cut review
  (``cut_ready``) and an approval of exactly that cut (its SHA-256) is requested.
- **Final:** the file is kept as ``RENDER_FINAL`` and the quality check (A23, job
  ``a23.quality_check``) is queued. :func:`after_quality_check` (job ``render.after_qc``) acts on its
  verdict: passed → the project goes to packaging (``render_ok``); only loudness / true peak / A/V
  drift wrong → one more render with the sound fixed (``preset.fix``, at most 2); anything else →
  the project fails and the owner is told what the check found.
- A failure is retried twice (after 1 and 5 minutes), then the owner is told.
- :func:`recover` (every 2 minutes, with the reconciler; owner report 2026-12-27 "the video stays in
  editing") moves on what would otherwise wait for ever: a render or check whose worker stopped
  (the PC restarted mid-render), a render, check or after-check step whose job was lost, and a
  video at editing whose cut already has its preview.
"""

from __future__ import annotations

import contextlib
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_media.render import compiler, tools
from tubeforge_media.render.profiles import Kind, preset_for

from tubeforge import progress
from tubeforge.assets import Rights, add_asset, blob_path, usable
from tubeforge.audit import Actor
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AuditOverride,
    AuditReport,
    Channel,
    MediaAsset,
    RenderJob,
    SystemSettings,
    TimelineVersion,
    VideoProject,
    WorkflowTransition,
)
from tubeforge.notifications import notify_owners
from tubeforge.orchestrator import approvals, engine
from tubeforge.orchestrator.engine import TransitionRejected
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.queue import defer_in_transaction, run_waiting_now
from tubeforge_agents.storyboard import channel_brand

RENDER = MACHINES["render_job"]
PROJECT = MACHINES["video_project"]
RENDERER = Actor("SYSTEM", "renderer")
ORCH = Actor("ORCH", "orchestrator")
ACTIVE = {"QUEUED", "WAITING_RESOURCES", "RUNNING", "SEGMENT_DONE", "CONCATENATING", "RETRYING"}
REDO = {"FAILED", "CANCELLED", "QC_FAILED"}
BACKOFF_S = (60, 300)
RAM_WAIT_S = 300
#: After this long waiting for free memory the render starts anyway (slower while memory is short).
RAM_MAX_WAIT = timedelta(minutes=20)
JOB = "render.run"
QC_JOB = "a23.quality_check"
MAX_FIXES = 2


class CancelledError(Exception):
    """The owner (or a newer cut) cancelled the render while it ran."""


@dataclass(frozen=True)
class Outcome:
    state: str
    message: str


# ------------------------------------------------------------------------------------- queueing
def _defer(db: Session, job: RenderJob, at: datetime | None = None) -> int | None:
    """Queue ``render.run`` for this render (at ``at``, or now). A render waiting in the queue already
    is not queued twice; asked for now, the waiting one runs now (e.g. *Start now* at night)."""
    lock = f"render:{job.id}"
    queued = defer_in_transaction(
        db, JOB, queue="heavy", args={"render_id": str(job.id), "project_id": str(job.project_id)},
        queueing_lock=lock, lock=lock, schedule_at=at,
    )  # fmt: skip
    if queued is None and at is None:
        return run_waiting_now(db, lock)
    return queued


def _cancel(db: Session, job: RenderJob, reason: str, actor: Actor = RENDERER) -> None:
    try:
        engine.transition(db, RENDER, job.id, "cancel", actor=actor, reason=reason)
    except TransitionRejected:
        return
    job.finished_at = datetime.now(UTC)


def cancel_active(db: Session, project_id: uuid.UUID, reason: str) -> int:
    """Cancel every render of a project that has not finished. Returns how many were cancelled."""
    jobs = list(
        db.scalars(
            select(RenderJob).where(
                RenderJob.project_id == project_id,
                RenderJob.state.in_((*ACTIVE, "QC_CHECK")),
                RenderJob.deleted_at.is_(None),
            )
        )
    )
    for job in jobs:
        _cancel(db, job, reason)
    return sum(1 for job in jobs if job.state == "CANCELLED")


def request_render(
    db: Session,
    project: VideoProject,
    kind: Kind,
    *,
    version: TimelineVersion | None = None,
    start_now: bool = False,
    fix: bool = False,
) -> tuple[RenderJob, int | None]:
    """Queue a render of ``version`` (default: the latest cut). Returns (job, queued job id or None)."""
    version = version or tlm.latest(db, project.id)
    if version is None:
        raise tlm.EditError("There is no cut to render yet.")
    tl = tlm.parse(version.timeline)
    preset = preset_for(kind, project.render_profile, project.format, tl.canvas.fps)
    key = f"{project.id}:{version.content_sha256}:{kind}:{preset.key()[:16]}"
    same = db.scalars(
        select(RenderJob)
        .where(RenderJob.idempotency_key.startswith(key))
        .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
    ).all()
    if same and same[0].state not in REDO and same[0].deleted_at is None:
        return same[0], None
    for old in db.scalars(
        select(RenderJob).where(
            RenderJob.project_id == project.id, RenderJob.kind == kind, RenderJob.state.in_(ACTIVE)
        )
    ):
        _cancel(db, old, "a newer cut replaced it")
    job = RenderJob(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        timeline_version_id=version.id,
        kind=kind,
        state="QUEUED",
        preset={**preset.dump(), "start_now": start_now, **({"fix": True} if fix else {})},
        segments_total=max(1, len(tl.video.clips)),
        segments_done=0,
        attempt=0,
        idempotency_key=key if not same else f"{key}:{uuid7().hex[-8:]}",
    )
    db.add(job)
    db.flush()
    return job, _defer(db, job)


def request_proxy(db: Session, project: VideoProject) -> int | None:
    """After an assembly or an edit: a proxy of the latest cut for the owner's review.

    When the cut is the same as one already previewed (assembled again after *Request changes*, or
    the same sounds saved again), no new render runs: that preview goes to the review at once.
    Before 2026-12-27 the video then stayed at editing for ever (owner report)."""
    version = tlm.latest(db, project.id)
    if version is None:
        return None
    job, queued = request_render(db, project, "PROXY", version=version)
    if queued is None and job.state == "SUCCEEDED":
        _proxy_ready(db, job, version, again=True)
    return queued


def start_now(db: Session, job: RenderJob) -> int | None:
    """The owner does not want to wait for the night window."""
    job.preset = {**job.preset, "start_now": True}
    if job.state in ("QUEUED", "WAITING_RESOURCES"):
        return _defer(db, job)
    return None


def retry(db: Session, job: RenderJob) -> tuple[RenderJob, int | None]:
    """Render the same version again (after a failure or a cancel), or nudge a waiting one."""
    if job.state in ("QUEUED", "WAITING_RESOURCES", "RETRYING"):
        return job, _defer(db, job)
    project = db.get_one(VideoProject, job.project_id)
    version = db.get_one(TimelineVersion, job.timeline_version_id)
    kind: Kind = "FINAL" if job.kind == "FINAL" else "PROXY"
    return request_render(db, project, kind, version=version, start_now=bool(job.preset.get("start_now")))


# ----------------------------------------------------------------------------------- the worker
def _settings(db: Session) -> SystemSettings | None:
    return db.get(SystemSettings, 1)


def _waiting(db: Session, job: RenderJob, reason: str, until: datetime) -> Outcome:
    if job.state == "QUEUED":
        engine.transition(db, RENDER, job.id, "wait_resources", actor=RENDERER, reason=reason)
    job.error_detail = reason
    _defer(db, job, until)
    db.commit()
    return Outcome("WAITING_RESOURCES", reason)


def _must_wait(
    db: Session, job: RenderJob, project: VideoProject, now: datetime
) -> tuple[str, datetime] | None:
    need = int(job.preset.get("ram_mb", 1200))
    free = tools.available_mb()
    if free is not None and free < need:
        since_text = job.preset.get("ram_wait_since")
        since = datetime.fromisoformat(since_text) if since_text else now
        if since_text is None:
            job.preset = {**job.preset, "ram_wait_since": now.isoformat()}
        if now - since < RAM_MAX_WAIT:
            s = _settings(db)
            zone = ZoneInfo(s.owner_timezone if s is not None else "UTC")
            start_by = (since + RAM_MAX_WAIT).astimezone(zone).strftime("%H:%M")
            return (
                f"Waiting for free memory: {free} MB free, {need} MB is best. Closing other programs "
                f"helps; it starts anyway at {start_by} (slower while memory is short).",
                min(now + timedelta(seconds=RAM_WAIT_S), since + RAM_MAX_WAIT),
            )
    s = _settings(db)
    night = job.kind == "FINAL" and project.format == "LONG" and not job.preset.get("start_now")
    if (
        night
        and s is not None
        and not tools.in_window(now, s.night_render_start, s.night_render_end, s.owner_timezone)
    ):
        at = tools.next_window_start(now, s.night_render_start, s.owner_timezone)
        return (
            f"Waiting for the night render window ({s.night_render_start:%H:%M}–"
            f"{s.night_render_end:%H:%M}). Press Start now to render at once.",
            at,
        )
    return None


def _sources(
    db: Session, data_dir: Path, tl: tlm.Timeline, channel: Channel
) -> dict[uuid.UUID, compiler.Source]:
    problems = tlm.check(db, tl, channel)
    if problems:
        p = problems[0]
        raise tools.RenderError(f"{p.code}: {p.message}")
    out: dict[uuid.UUID, compiler.Source] = {}
    for asset_id in compiler.asset_ids(tl):
        asset = db.get(MediaAsset, asset_id)
        if asset is None or usable(db, asset) is None:  # no rights record → never into a render
            raise tools.RenderError(f"RIGHTS_MISSING: file {asset_id} has no rights record.")
        path = blob_path(data_dir, asset.sha256, asset.mime_type)
        if not path.exists():
            raise tools.RenderError(f"ASSET_MISSING: the file of {asset.kind.lower()} {asset_id} is missing.")
        out[asset_id] = compiler.Source(path, float(asset.duration_s) if asset.duration_s else None)
    return out


def _rights(db: Session, tl: tlm.Timeline, version: TimelineVersion) -> Rights:
    """The video is TubeForge's work; it is commercial-OK only if every input is."""
    commercial, credits = True, []
    for asset_id in sorted(compiler.asset_ids(tl), key=str):
        asset = db.get_one(MediaAsset, asset_id)
        r = usable(db, asset)
        assert r is not None
        commercial = commercial and r.commercial_use_allowed
        if r.attribution_required and r.attribution_text:
            credits.append(r.attribution_text)
    return Rights(
        basis="SYSTEM_GENERATED",
        licence_name="Rendered by TubeForge from the files of this cut (see lineage)",
        commercial_use_allowed=commercial,
        attribution_required=bool(credits),
        attribution_text="; ".join(dict.fromkeys(credits))[:2000] or None,
        lineage={
            "timeline_version_id": str(version.id),
            "timeline_sha256": version.content_sha256,
            "inputs": sorted(str(a) for a in compiler.asset_ids(tl)),
        },
    )


def drawn_captions(
    db: Session, data_dir: Path, tl: tlm.Timeline, t: tools.Ffmpeg, runner: tools.Runner
) -> list[compiler.Caption]:
    """The captions drawn on the picture (gap G7): the scenes' narration, timed on the voice."""
    from tubeforge.content import captions as cap
    from tubeforge_agents.captions import timeline_segments

    segments = timeline_segments(db, data_dir, tl, tools=t, runner=runner)
    return [
        compiler.Caption(c.start_s, round(c.end_s - c.start_s, 3), c.text)
        for c in cap.build(segments, duration_s=tl.duration_s)
    ]


def basic_check(t: tools.Ffmpeg, path: Path, expected_s: float, width: int, height: int) -> dict[str, Any]:
    """Technical check of a rendered file (duration, streams, size); the full QC is A23 (step C)."""
    info = tools.probe(t, path)
    video = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    audio = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    duration = float(info.get("format", {}).get("duration", 0) or 0)
    return {
        "duration_s": round(duration, 3),
        "duration_delta_s": round(duration - expected_s, 3),
        "streams_ok": len(video) == 1 and len(audio) == 1,
        "resolution_ok": bool(video) and (video[0].get("width"), video[0].get("height")) == (width, height),
    }


def _proxy_ready(db: Session, job: RenderJob, version: TimelineVersion, again: bool = False) -> None:
    """The proxy of the latest cut is ready: the project goes to the rough-cut review."""
    project = db.get_one(VideoProject, job.project_id, with_for_update=True, populate_existing=True)
    latest = tlm.latest(db, project.id)
    if project.state != "ASSEMBLY" or latest is None or latest.id != version.id:
        return
    engine.transition(
        db,
        PROJECT,
        project.id,
        "cut_ready",
        actor=ORCH,
        payload={"timeline_version_id": str(version.id), "proxy_ready": True},
        # back from a failed final with the same cut: a second review of it is a new transition
        idempotency_key=f"cut_ready:{version.id}" + (f":{uuid7().hex[-12:]}" if again else ""),
    )
    approvals.request(
        db,
        subject_type="ROUGH_CUT",
        subject_id=project.id,
        subject_sha256=version.content_sha256,
        channel_id=project.channel_id,
        actor=ORCH,
        payload={
            "version": version.version,
            "proxy_asset_id": str(job.output_asset_id),
            "duration_s": float(tlm.parse(version.timeline).duration_s),
        },
    )


def _failed(db: Session, job: RenderJob, message: str) -> Outcome:
    """Retry after a pause, twice; then tell the owner."""
    job.error_class, job.error_detail = "RENDER", message[:1000]
    if job.state == "RUNNING":  # the failed attempt's later moves were rolled back with it
        engine.transition(db, RENDER, job.id, "error", actor=RENDERER, reason=message[:200])
    if job.attempt < len(BACKOFF_S):
        _defer(db, job, datetime.now(UTC) + timedelta(seconds=BACKOFF_S[job.attempt]))
        db.commit()
        return Outcome("RETRYING", message)
    engine.transition(db, RENDER, job.id, "give_up", actor=RENDERER, reason=message[:200])
    job.finished_at = datetime.now(UTC)
    project = db.get_one(VideoProject, job.project_id)
    what = "The preview of your cut" if job.kind == "PROXY" else "The final video"
    notify_owners(
        db,
        event_type="render.failed",
        severity="WARNING",
        title=f"{what} could not be rendered",
        body=(message[:220] + " — Open the Video Studio and press Render again.")[:300],
        dedup_key=f"render:{job.id}:failed",
        link=f"/projects/{project.id}/studio",
        channel_id=project.channel_id,
        entity_type="render_job",
        entity_id=job.id,
    )
    if job.kind == "FINAL" and project.state == "RENDERING":
        with contextlib.suppress(TransitionRejected):
            engine.transition(db, PROJECT, project.id, "fail", actor=ORCH, reason="render failed")
    db.commit()
    return Outcome("FAILED", message)


def run_render(
    db: Session,
    data_dir: Path,
    render_id: uuid.UUID,
    *,
    runner: tools.Runner = tools.run,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Outcome:
    """The ``render.run`` job. Commits as it goes (each finished scene is kept)."""
    found = db.get(RenderJob, render_id, with_for_update=True, populate_existing=True)
    if found is None or found.state not in ("QUEUED", "WAITING_RESOURCES", "RETRYING"):
        return Outcome(found.state if found else "MISSING", "Nothing to do.")
    job = found
    if engine.emergency_stop_active(db):
        db.rollback()
        return Outcome("STOPPED", "Emergency Stop is on; the render waits until it is cleared.")
    project = db.get_one(VideoProject, job.project_id)
    if job.state == "RETRYING":
        try:
            engine.transition(db, RENDER, job.id, "backoff_elapsed", actor=RENDERER)
        except TransitionRejected:
            engine.transition(db, RENDER, job.id, "give_up", actor=RENDERER)
            db.commit()
            return Outcome("FAILED", job.error_detail or "The render failed.")
        job.attempt += 1
    wait = _must_wait(db, job, project, now())
    if wait is not None:
        return _waiting(db, job, *wait)
    if "ram_wait_since" in job.preset:  # a later retry waits afresh
        job.preset = {k: v for k, v in job.preset.items() if k != "ram_wait_since"}
    if job.state == "WAITING_RESOURCES":
        engine.transition(db, RENDER, job.id, "resources_ok", actor=RENDERER)
    version = db.get_one(TimelineVersion, job.timeline_version_id)
    tl = tlm.parse(version.timeline)
    channel = db.get_one(Channel, project.channel_id)
    engine.transition(db, RENDER, job.id, "start", actor=RENDERER)
    job.started_at, job.error_detail, job.segments_done = now(), None, 0
    job.segments_total = max(1, len(compiler.plan_segments(tl, int(job.preset["fps"]))))
    db.commit()

    work = (
        data_dir
        / "work"
        / "render"
        / f"{project.id}"
        / f"{version.content_sha256[:16]}_{job.kind.lower()}_{job.preset['width']}"
    )
    out = work / "output.mp4"
    try:
        t = tools.require()
        sources = _sources(db, data_dir, tl, channel)
        preset = preset_for(job.kind, project.render_profile, project.format, tl.canvas.fps)  # type: ignore[arg-type]

        def step(done: int, total: int) -> None:
            db.refresh(job)
            if job.state != "CANCELLED" and engine.emergency_stop_active(db):
                _cancel(db, job, "Emergency Stop")  # finished scenes are kept: a retry resumes there
                db.commit()
            if job.state == "CANCELLED":
                raise CancelledError
            job.segments_done, job.segments_total = done, total
            db.commit()
            progress.report(min(90, 5 + int(80 * done / max(1, total))), f"Scene {done} of {total} rendered")

        progress.report(5, "Preparing the pictures")
        words = drawn_captions(db, data_dir, tl, t, runner) if tl.captions.burn_in else []
        result = compiler.render(
            tl, sources, channel_brand(db, channel), preset, t, work, out, run=runner, progress=step,
            fix=bool(job.preset.get("fix")), captions=words,
        )  # fmt: skip
        db.refresh(job, with_for_update=True)
        if job.state == "CANCELLED":
            raise CancelledError
        engine.transition(db, RENDER, job.id, "segment_done", actor=RENDERER)
        engine.transition(db, RENDER, job.id, "concatenate", actor=RENDERER)
        progress.report(92, "Checking the file")
        check = {**basic_check(t, out, tl.duration_s, preset.width, preset.height), **result.loudness}
        engine.transition(db, RENDER, job.id, "concatenated", actor=RENDERER)
        asset = add_asset(
            db,
            data_dir,
            out,
            mime_type="video/mp4",
            kind=f"RENDER_{job.kind}",
            origin="RENDER",
            rights=_rights(db, tl, version),
            created_by=("SYSTEM", "renderer"),
            channel_id=project.channel_id,
            project_id=project.id,
            width=preset.width,
            height=preset.height,
            duration_s=result.duration_s,
            retention_class="INTERMEDIATE" if job.kind == "PROXY" else "MASTER",
        )
        job.output_asset_id, job.qc_report = asset.id, check
        if job.kind == "PROXY":
            engine.transition(db, RENDER, job.id, "proxy_ok", actor=RENDERER, payload={"qc": check})
            job.finished_at = now()
            _proxy_ready(db, job, version)
        else:
            progress.report(96, "Queued the quality check")
            defer_in_transaction(
                db, QC_JOB, queue="heavy",
                args={"render_id": str(job.id), "project_id": str(project.id)},
                queueing_lock=f"qc:{job.id}",
            )  # fmt: skip
        db.commit()
    except CancelledError:
        db.rollback()
        return Outcome("CANCELLED", "The render was cancelled.")
    except (tools.RenderError, OSError, TransitionRejected) as exc:
        db.rollback()
        job = db.get_one(RenderJob, render_id, with_for_update=True, populate_existing=True)
        return _failed(db, job, str(exc))
    if job.kind == "PROXY":
        shutil.rmtree(work, ignore_errors=True)  # a proxy is cheap to make again
        return Outcome("SUCCEEDED", f"Preview ready ({result.duration_s:.1f} s)")
    shutil.rmtree(work, ignore_errors=True)
    return Outcome("QC_CHECK", f"Final video rendered ({result.duration_s:.1f} s); the quality check is next")


# ------------------------------------------------------------------------- after the quality check
def _fixes_so_far(db: Session, job: RenderJob) -> int:
    rows = db.scalars(
        select(RenderJob).where(
            RenderJob.project_id == job.project_id,
            RenderJob.timeline_version_id == job.timeline_version_id,
            RenderJob.kind == "FINAL",
        )
    )
    return sum(1 for r in rows if r.preset.get("fix"))


def _found(job: RenderJob) -> str:
    return job.error_detail or "Quality check failed."


def after_quality_check(db: Session, render_id: uuid.UUID) -> Outcome:
    """The ``render.after_qc`` job: move the project on from A23's verdict on a FINAL render."""
    job = db.get(RenderJob, render_id, with_for_update=True, populate_existing=True)
    if job is None or job.kind != "FINAL" or job.state not in ("SUCCEEDED", "QC_FAILED"):
        return Outcome(job.state if job else "MISSING", "Nothing to do.")
    project = db.get_one(VideoProject, job.project_id, with_for_update=True, populate_existing=True)
    latest = tlm.latest(db, project.id)
    if project.state != "RENDERING" or latest is None or latest.id != job.timeline_version_id:
        db.rollback()
        return Outcome(project.state, "The project has moved on; nothing to do.")
    qc = job.qc_report or {}
    if job.state == "SUCCEEDED":
        engine.transition(
            db, PROJECT, project.id, "render_ok", actor=ORCH, payload={"qc": qc},
            idempotency_key=f"render_ok:{job.id}",
        )  # fmt: skip
        project.final_render_job_id = job.id  # the project's video (built-in or external, ADR-0021)
        queue_packaging(db, project)
        notify_owners(
            db,
            event_type="render.ready",
            severity="INFO",
            title="The final video is ready",
            body=f"It passed the quality check (score {qc.get('score', '?')}). TubeForge is making the "
            "thumbnails, title, description and captions now.",
            dedup_key=f"render:{job.id}:ready",
            link=f"/projects/{project.id}/studio",
            channel_id=project.channel_id,
            entity_type="render_job",
            entity_id=job.id,
        )
        db.commit()
        return Outcome("PACKAGING", "Passed the quality check; the project moved to packaging.")
    if qc.get("fixable") and _fixes_so_far(db, job) < MAX_FIXES:
        version = db.get_one(TimelineVersion, job.timeline_version_id)
        new, _ = request_render(
            db, project, "FINAL", version=version, start_now=bool(job.preset.get("start_now")), fix=True
        )
        db.commit()
        return Outcome("RENDERING", f"{_found(job)} Rendering again with the sound fixed ({new.id}).")
    notify_owners(
        db,
        event_type="render.qc_failed",
        severity="WARNING",
        title="The final video failed the quality check",
        body=(_found(job)[:200] + " — Open the Video Studio to see what was found.")[:300],
        dedup_key=f"render:{job.id}:qc_failed",
        link=f"/projects/{project.id}/studio",
        channel_id=project.channel_id,
        entity_type="render_job",
        entity_id=job.id,
    )
    with contextlib.suppress(TransitionRejected):
        engine.transition(db, PROJECT, project.id, "fail", actor=ORCH, reason="quality check failed")
    db.commit()
    return Outcome("FAILED", _found(job))


# ----------------------------------------------------------------- the owner's choices (step D)
MIN_REASON = 20


class NotAllowedError(Exception):
    """The owner's choice is not possible for this render or project now (message for the owner)."""


def quality_report(db: Session, job: RenderJob) -> AuditReport | None:
    """A23's report on this render's file (written by the auditor; read here only)."""
    report_id = (job.qc_report or {}).get("audit_report_id")
    if not report_id:
        return None
    try:
        return db.get(AuditReport, uuid.UUID(str(report_id)))
    except ValueError:
        return None


def overrides(db: Session, report: AuditReport) -> list[AuditOverride]:
    return list(
        db.scalars(
            select(AuditOverride)
            .where(AuditOverride.audit_report_id == report.id)
            .order_by(AuditOverride.created_at)
        )
    )


def _current_final(db: Session, job: RenderJob, project: VideoProject) -> bool:
    latest = tlm.latest(db, project.id)
    newer = db.scalars(
        select(RenderJob).where(
            RenderJob.project_id == project.id,
            RenderJob.kind == "FINAL",
            RenderJob.created_at > job.created_at,
        )
    ).first()
    return latest is not None and latest.id == job.timeline_version_id and newer is None


def override_problem(db: Session, job: RenderJob, project: VideoProject) -> str | None:
    """Why the owner cannot accept this render's findings, or None if they can."""
    if job.kind != "FINAL" or job.state != "QC_FAILED":
        return "Only a final video that failed the quality check can be accepted as it is."
    report = quality_report(db, job)
    if report is None:
        return "There is no quality report for this video."
    if report.critical or any(
        f.get("severity") == "CRITICAL" or f.get("overridable") is False
        for f in report.findings
        if f.get("severity") != "INFO"
    ):
        return "This problem cannot be accepted (for example a broken file or a Short that is too long)."
    if project.state not in ("FAILED", "RENDERING") or (
        project.state == "FAILED" and project.resume_to_state != "RENDERING"
    ):
        return "The project has moved on since this check."
    if not _current_final(db, job, project):
        return "A newer cut or render replaced this video."
    return None


def override_quality(
    db: Session, job: RenderJob, *, user_id: uuid.UUID, actor: Actor, reason: str
) -> AuditOverride:
    """The owner accepts the WARNING findings of a failed check (reason ≥ 20 characters); the project
    moves on to packaging with this file. Critical findings can never be accepted."""
    project = db.get_one(VideoProject, job.project_id, with_for_update=True, populate_existing=True)
    if len(reason.strip()) < MIN_REASON:
        raise NotAllowedError(f"Write at least {MIN_REASON} characters on why the video is fine.")
    problem = override_problem(db, job, project)
    if problem:
        raise NotAllowedError(problem)
    report = quality_report(db, job)
    assert report is not None
    row = AuditOverride(id=uuid7(), audit_report_id=report.id, overridden_by=user_id, reason=reason.strip())
    db.add(row)
    db.flush()
    if project.state == "FAILED":
        engine.transition(db, PROJECT, project.id, "retry", actor=actor, reason="quality findings accepted")
    qc = {**(job.qc_report or {}), "override_id": str(row.id)}
    engine.transition(
        db, PROJECT, project.id, "render_ok", actor=ORCH, payload={"qc": qc},
        reason=f"owner accepted the quality findings: {reason.strip()[:150]}",
        idempotency_key=f"render_ok:{job.id}",
    )  # fmt: skip
    job.qc_report = qc
    project.final_render_job_id = job.id
    queue_packaging(db, project)
    return row


def reuse_final(db: Session, project: VideoProject, job: RenderJob) -> None:
    """The final of this cut already passed (e.g. after an external edit failed and the owner chose
    to render again): use it, without rendering the same cut twice."""
    engine.transition(
        db, PROJECT, project.id, "render_ok", actor=ORCH, payload={"qc": job.qc_report or {}},
        reason="the built-in final of this cut already passed",
        idempotency_key=f"render_ok:{job.id}:{uuid7().hex[-8:]}",
    )  # fmt: skip
    project.final_render_job_id = job.id
    queue_packaging(db, project)


def queue_packaging(db: Session, project: VideoProject) -> None:
    """At PACKAGING with a (new) final video: make the thumbnails (Phase 10 step A), the title,
    description and AI-disclosure assessment (step B) and the captions (step C)."""
    defer_in_transaction(db, "content.thumbnails", queue="heavy", args={"project_id": str(project.id)})
    defer_in_transaction(db, "content.seo", queue="agents", args={"project_id": str(project.id)})
    defer_in_transaction(db, "content.captions", queue="heavy", args={"project_id": str(project.id)})


def reopen_cut(db: Session, project: VideoProject, *, actor: Actor) -> int | None:
    """From packaging back to the cut (gap G7): the cut can be changed again; its preview is shown
    for review (rendered again when it is missing). A new final and new packaging follow."""
    if project.state != "PACKAGING":
        raise NotAllowedError("Going back to the cut is possible while the video is in packaging.")
    engine.transition(db, PROJECT, project.id, "reopen_cut", actor=actor, reason="change the cut")
    version = tlm.latest(db, project.id)
    if version is None:
        return None
    proxy, queued = request_render(db, project, "PROXY", version=version)
    if queued is None and proxy.state == "SUCCEEDED":
        _proxy_ready(db, proxy, version, again=True)
    return queued


def fix_cut(db: Session, project: VideoProject, *, actor: Actor) -> int | None:
    """After a failed final (quality check or render): back to editing the cut, with a new preview."""
    if project.state == "FAILED" and project.resume_to_state == "RENDERING":
        engine.transition(db, PROJECT, project.id, "retry", actor=actor, reason="back to the cut")
    elif project.state != "RENDERING":
        raise NotAllowedError("Going back to the cut is possible after the final video failed.")
    for old in db.scalars(
        select(RenderJob).where(
            RenderJob.project_id == project.id, RenderJob.kind == "FINAL", RenderJob.state.in_(ACTIVE)
        )
    ):
        _cancel(db, old, "the owner went back to the cut", actor)
    engine.transition(db, PROJECT, project.id, "fix_cut", actor=actor, reason="edit the cut")
    version = tlm.latest(db, project.id)
    if version is None:
        return None
    proxy, queued = request_render(db, project, "PROXY", version=version)
    if queued is None and proxy.state == "SUCCEEDED":  # the preview of this cut exists: review it now
        _proxy_ready(db, proxy, version, again=True)
    return queued


# ----------------------------------------------------------------------------- deleting old renders
#: A preview made in these project states may be the one waiting for the owner's review.
_REVIEW_STATES = {"ASSEMBLY", "ROUGH_CUT_REVIEW"}


def delete_problem(db: Session, job: RenderJob, project: VideoProject) -> str | None:
    """Why this render cannot be deleted now (owner request 2026-12-27), or None."""
    if job.deleted_at is not None:
        return "This render is already deleted."
    if job.state in ACTIVE or job.state == "QC_CHECK":
        return "This render is still running or waiting: cancel it first."
    if job.kind == "FINAL" and project.final_render_job_id == job.id:
        return "This is the video's final video (the one that is checked and uploaded); it is kept."
    if job.kind == "PROXY" and job.state == "SUCCEEDED" and project.state in _REVIEW_STATES:
        newest = db.scalar(
            select(RenderJob.id)
            .where(
                RenderJob.project_id == project.id,
                RenderJob.kind == "PROXY",
                RenderJob.state == "SUCCEEDED",
                RenderJob.deleted_at.is_(None),
            )
            .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
            .limit(1)
        )
        if newest == job.id:
            return "This is the preview waiting for your review; it is kept until you approve the cut."
    return None


def delete_render(db: Session, data_dir: Path, job: RenderJob, project: VideoProject, now: datetime) -> int:
    """Delete an old render: its video file leaves the disk, the render is hidden from the lists.

    Returns the bytes freed. The row stays for the history (audit log, quality reports)."""
    problem = delete_problem(db, job, project)
    if problem:
        raise NotAllowedError(problem)
    freed = 0
    asset = db.get(MediaAsset, job.output_asset_id) if job.output_asset_id else None
    if asset is not None and asset.deleted_at is None:
        asset.deleted_at = now
        db.flush()
        shared = db.scalar(
            select(MediaAsset.id)
            .where(MediaAsset.sha256 == asset.sha256, MediaAsset.deleted_at.is_(None))
            .limit(1)
        )
        path = blob_path(data_dir, asset.sha256, asset.mime_type)
        if shared is None and path.exists():  # the same file can belong to another asset
            freed = path.stat().st_size
            path.unlink(missing_ok=True)
    job.deleted_at = now
    db.flush()
    return freed


# ------------------------------------------------------------------------ nothing waits for ever
#: Give a job that was just queued (or a state that was just reached) time to be picked up.
RECOVER_GRACE = timedelta(minutes=2)
#: A running job whose worker has not reported for this long has stopped (as the reconciler).
STALLED_AFTER = timedelta(minutes=5)
_RECOVER_TASKS = (JOB, QC_JOB, "render.after_qc", "content.assemble")
CRASHED = (
    "TubeForge stopped while rendering (for example the PC restarted or went to sleep). "
    "Rendering again; finished scenes are kept."
)


@dataclass
class Recovered:
    restarted: list[str]  # jobs whose worker stopped, run again ("task:id")
    requeued: list[str]  # renders, checks and after-check steps whose job was lost ("task:render id")
    to_review: list[str]  # videos at editing whose cut had its preview: on to the review


def _live_job(db: Session, task: str, arg: str, value: str) -> bool:
    from sqlalchemy import text

    from tubeforge.queue import task_name

    return (
        db.execute(
            text(
                "SELECT 1 FROM procrastinate_jobs WHERE task_name = :t AND status IN ('todo', 'doing') "
                "AND args ->> :a = :v LIMIT 1"
            ),
            {"t": task_name(task), "a": arg, "v": value},
        ).first()
        is not None
    )


def _restart_stalled(db: Session, now: datetime) -> list[str]:
    """Jobs marked running whose worker is gone: the render goes back to the queue and runs again."""
    from sqlalchemy import text

    from tubeforge.queue import task_name

    names = {task_name(t): t for t in _RECOVER_TASKS}
    rows: list[tuple[int, str, dict[str, Any]]] = db.execute(  # type: ignore[assignment]
        text(
            "SELECT job.id, job.task_name, job.args FROM procrastinate_jobs job "
            "LEFT JOIN procrastinate_workers w ON w.id = job.worker_id "
            "WHERE job.status = 'doing' AND job.task_name = ANY(:tasks) "
            "AND (w.id IS NULL OR w.last_heartbeat < :cutoff)"
        ),
        {"tasks": list(names), "cutoff": now - STALLED_AFTER},
    ).all()
    out: list[str] = []
    for job_id, name, args in rows:
        if names[name] == JOB:
            render = db.get(RenderJob, uuid.UUID(str(args["render_id"])), with_for_update=True)
            if render is not None and render.state == "RUNNING":
                _crashed(db, render)
        db.execute(text("SELECT procrastinate_retry_job_v2(:id, now(), NULL, NULL, NULL)"), {"id": job_id})
        out.append(f"{names[name]}:{job_id}")
    return out


def _crashed(db: Session, job: RenderJob) -> None:
    """A render that was running when TubeForge stopped: queued again (this does not count as a
    failed attempt, unless it was already the last one)."""
    engine.transition(db, RENDER, job.id, "error", actor=RENDERER, reason="the worker stopped")
    job.error_detail = CRASHED
    with contextlib.suppress(TransitionRejected):
        engine.transition(db, RENDER, job.id, "backoff_elapsed", actor=RENDERER)


def _requeue_lost(db: Session, now: datetime) -> list[str]:
    """Renders and checks in a waiting or working state with no job to move them on: queued again."""
    out: list[str] = []
    old = now - RECOVER_GRACE
    for job in db.scalars(
        select(RenderJob).where(RenderJob.state.in_((*ACTIVE, "QC_CHECK")), RenderJob.created_at < old)
    ):
        rid = str(job.id)
        if job.state == "QC_CHECK":
            if job.kind == "FINAL" and not _live_job(db, QC_JOB, "render_id", rid):
                defer_in_transaction(
                    db, QC_JOB, queue="heavy", args={"render_id": rid, "project_id": str(job.project_id)},
                    queueing_lock=f"qc:{job.id}",
                )  # fmt: skip
                out.append(f"{QC_JOB}:{rid}")
            continue
        if _live_job(db, JOB, "render_id", rid):
            continue
        if job.state == "RUNNING":
            _crashed(db, job)
        _defer(db, job)
        out.append(f"{JOB}:{rid}")
    # A final that passed or failed its check while the video still waits at rendering.
    for project in db.scalars(select(VideoProject).where(VideoProject.state == "RENDERING")):
        latest = tlm.latest(db, project.id)
        newest = db.scalars(
            select(RenderJob)
            .where(RenderJob.project_id == project.id, RenderJob.kind == "FINAL")
            .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
            .limit(1)
        ).first()
        if (
            latest is None
            or newest is None
            or newest.timeline_version_id != latest.id
            or newest.state not in ("SUCCEEDED", "QC_FAILED")
            or (newest.finished_at is not None and newest.finished_at > old)
            or _live_job(db, "render.after_qc", "render_id", str(newest.id))
        ):
            continue
        defer_in_transaction(
            db, "render.after_qc", queue="orchestrator",
            args={"render_id": str(newest.id), "project_id": str(project.id)},
            queueing_lock=f"after_qc:{newest.id}",
        )  # fmt: skip
        out.append(f"render.after_qc:{newest.id}")
    return out


def _ready_for_review(db: Session, now: datetime) -> list[str]:
    """A video at editing whose latest cut already has its preview, and no assembly running: on to
    the rough-cut review (the case :func:`request_proxy` now handles, for videos stuck before)."""
    out: list[str] = []
    old = now - RECOVER_GRACE
    for project in db.scalars(select(VideoProject).where(VideoProject.state == "ASSEMBLY")):
        since = db.scalar(
            select(WorkflowTransition.occurred_at)
            .where(WorkflowTransition.entity_id == project.id, WorkflowTransition.to_state == "ASSEMBLY")
            .order_by(WorkflowTransition.occurred_at.desc())
            .limit(1)
        )
        if since is not None and since > old:
            continue
        if _live_job(db, "content.assemble", "project_id", str(project.id)):
            continue
        version = tlm.latest(db, project.id)
        if version is None:
            continue
        proxy = db.scalars(
            select(RenderJob)
            .where(
                RenderJob.project_id == project.id,
                RenderJob.kind == "PROXY",
                RenderJob.timeline_version_id == version.id,
                RenderJob.state == "SUCCEEDED",
                RenderJob.deleted_at.is_(None),
            )
            .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
            .limit(1)
        ).first()
        if proxy is None:
            continue
        _proxy_ready(db, proxy, version, again=True)
        out.append(str(project.id))
    return out


def recover(db: Session, *, now: datetime | None = None) -> Recovered:
    """Run with the reconciler (every 2 minutes). Nothing moves while Emergency Stop is on."""
    now = now or datetime.now(UTC)
    if engine.emergency_stop_active(db):
        return Recovered([], [], [])
    result = Recovered(_restart_stalled(db, now), [], [])
    db.flush()
    result.requeued = _requeue_lost(db, now)
    result.to_review = _ready_for_review(db, now)
    db.flush()
    return result
