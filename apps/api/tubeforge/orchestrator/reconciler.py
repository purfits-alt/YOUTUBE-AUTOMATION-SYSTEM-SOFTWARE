"""Reconciler (WORKFLOW_STATE_MACHINE rule 3): every 2 minutes, make sure every entity whose state
expects a job has exactly one live job.

1. **Stalled jobs** — a job marked running whose worker is gone (no heartbeat for
   ``STALLED_AFTER``) is handed back to the queue with Procrastinate's own retry function: the
   same job runs again, exactly once, and keeps its lock.
2. **Lost jobs** — an entity in a job-expecting state with no waiting or running job gets one
   (``queueing_lock`` prevents duplicates).
3. **Stuck video stations** (owner report 2026-12-28, "work not forwarded to the next stage") — a video
   at research, script, storyboard, visuals, voice or assembly whose job was lost or stopped mid-run
   (e.g. the PC or TubeForge was stopped or updated) gets its job again; a job that finished without
   moving the video on runs once more. A job that stopped with a reason (FAILED, WAITING) is left for
   the owner (Retry on the Pipeline page). Stalled station jobs are handed back like upload jobs.
4. **Missing packaging steps** (owner rule 2026-12-14, "no stage skip, no step missing") — a video
   at PACKAGING whose thumbnails, title & description or captions job never ran for its current final
   video (or was lost mid-run) gets that job again. A job that stopped with a reason (FAILED,
   WAITING) is left for the owner, who sees it on the Pipeline page and starts it again.

Nothing is re-enqueued while Emergency Stop is on.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from tubeforge.audit import SYSTEM, record
from tubeforge.db.models import (
    Channel,
    ChannelArt,
    ChannelStrategy,
    JobProgress,
    RenderJob,
    UploadJob,
    VideoProject,
    WorkflowTransition,
)
from tubeforge.orchestrator.engine import emergency_stop_active
from tubeforge.queue import QUEUE_AGENTS, QUEUE_HEAVY, QUEUE_YOUTUBE, defer_in_transaction, task_name

STALLED_AFTER = timedelta(minutes=5)


@dataclass(frozen=True)
class Expectation:
    """Entities of ``model`` in ``states`` need a ``task`` job identified by ``arg``."""

    model: type[Any]
    states: tuple[str, ...]
    task: str
    queue: str
    arg: str
    lock: Callable[[Any], str | None]
    queueing_lock: Callable[[Any], str]


EXPECTATIONS: list[Expectation] = [
    Expectation(
        UploadJob,
        ("PREFLIGHT", "SESSION_STARTED", "TRANSFERRING", "RESUMING"),
        "yt.upload",
        QUEUE_YOUTUBE,
        "upload_job_id",
        lambda job: f"upload-channel:{job.channel_id}",
        lambda job: f"upload-job:{job.id}",
    ),
    # Phase 12 step B: an uploaded video still needs its thumbnail, captions, playlist or processing check.
    Expectation(
        UploadJob,
        ("UPLOADED", "SETTING_THUMBNAIL", "SETTING_CAPTIONS", "SETTING_PLAYLIST", "POLLING_PROCESSING"),
        "yt.after_upload",
        QUEUE_YOUTUBE,
        "upload_job_id",
        lambda job: None,
        lambda job: f"after-upload:{job.id}",
    ),
]


#: The jobs a video at PACKAGING needs for its final video (rendering.queue_packaging), and their queue.
PACKAGING_JOBS: tuple[tuple[str, str], ...] = (
    ("content.thumbnails", QUEUE_HEAVY),
    ("content.seo", QUEUE_AGENTS),
    ("content.captions", QUEUE_HEAVY),
)
#: Give the job queued with the transition time to be picked up before calling it lost.
PACKAGING_GRACE = timedelta(minutes=5)

#: The job each video station runs (same as ``api.v1.projects.JOB_FOR_STATE``; a test keeps them equal).
STATION_JOBS: dict[str, tuple[str, str]] = {
    "RESEARCHING": ("content.research", QUEUE_AGENTS),
    "SCRIPTING": ("content.script", QUEUE_AGENTS),
    "STORYBOARDING": ("content.storyboard", QUEUE_AGENTS),
    "ASSET_GENERATION": ("content.visuals", QUEUE_HEAVY),
    "VOICEOVER": ("content.narration", QUEUE_HEAVY),
    "ASSEMBLY": ("content.assemble", QUEUE_HEAVY),
}
#: A render still working (``tubeforge_agents.rendering.ACTIVE``, plus its quality check).
RENDER_ACTIVE = (
    "QUEUED", "WAITING_RESOURCES", "RUNNING", "SEGMENT_DONE", "CONCATENATING", "RETRYING", "QC_CHECK",
)  # fmt: skip
#: Stations where a finished job means the owner's turn (Use this narration), not a lost hand-over.
OWNER_NEXT = {"VOICEOVER"}
#: How often a station job may finish without moving the video on before it is left for the owner.
STATION_DONE_RUNS = 2


@dataclass
class ReconcileResult:
    retried_stalled: list[int] = field(default_factory=list)
    enqueued: list[str] = field(default_factory=list)
    packaging: list[str] = field(default_factory=list)  # "task:project_id" queued again
    channel_art: list[str] = field(default_factory=list)  # channel ids whose logo/banner were queued
    stations: list[str] = field(default_factory=list)  # "task:project_id" of stuck videos queued again
    skipped_emergency_stop: bool = False


def _stalled_jobs(db: Session, tasks: list[str], now: datetime) -> list[int]:
    rows: Any = db.execute(
        text(
            "SELECT job.id FROM procrastinate_jobs job "
            "LEFT JOIN procrastinate_workers w ON w.id = job.worker_id "
            "WHERE job.status = 'doing' AND job.task_name = ANY(:tasks) "
            "AND (w.id IS NULL OR w.last_heartbeat < :cutoff)"
        ),
        {"tasks": tasks, "cutoff": now - STALLED_AFTER},
    ).scalars()
    return [int(r) for r in rows]


def _live(db: Session, task: str, arg: str, entity_id: str) -> bool:
    found = db.execute(
        text(
            "SELECT 1 FROM procrastinate_jobs WHERE task_name = :task AND status IN ('todo', 'doing') "
            "AND args ->> :arg = :id LIMIT 1"
        ),
        {"task": task_name(task), "arg": arg, "id": entity_id},
    ).first()
    return found is not None


def _missing_packaging(db: Session, now: datetime) -> list[str]:
    """Queue the packaging jobs that never ran (or were lost) for each video's current final."""
    queued: list[str] = []
    projects = db.scalars(select(VideoProject).where(VideoProject.state == "PACKAGING"))
    for project in projects:
        pid = str(project.id)
        # The packaging of the current final starts when the render passes (RENDERING → PACKAGING);
        # coming back to packaging later (changes asked, a fix) keeps what was made then.
        since = db.scalar(
            select(func.max(WorkflowTransition.occurred_at)).where(
                WorkflowTransition.entity_type == "video_project",
                WorkflowTransition.entity_id == project.id,
                WorkflowTransition.from_state == "RENDERING",
                WorkflowTransition.to_state == "PACKAGING",
            )
        )
        if since is None or now - since < PACKAGING_GRACE:
            continue
        for task, queue in PACKAGING_JOBS:
            if _live(db, task, "project_id", pid):
                continue
            last = db.scalar(
                select(JobProgress.status)
                .where(
                    JobProgress.project_id == project.id,
                    JobProgress.kind == task,
                    JobProgress.queued_at >= since,
                )
                .order_by(JobProgress.queued_at.desc())
                .limit(1)
            )
            # DONE: the work exists. FAILED / WAITING: stopped with a reason the owner sees.
            if last in ("DONE", "FAILED", "WAITING"):
                continue
            job = defer_in_transaction(
                db, task, queue=queue, args={"project_id": pid}, queueing_lock=f"packaging:{task}:{pid}"
            )
            if job is not None:
                queued.append(f"{task}:{pid}")
    return queued


def _stuck_stations(db: Session, now: datetime) -> list[str]:
    """Queue again the station job of a video that waits at a station with no job running."""
    queued: list[str] = []
    projects = db.scalars(
        select(VideoProject).where(VideoProject.state.in_(STATION_JOBS), VideoProject.deleted_at.is_(None))
    )
    for project in projects:
        task, queue = STATION_JOBS[project.state]
        pid = str(project.id)
        since = db.scalar(
            select(func.max(WorkflowTransition.occurred_at)).where(
                WorkflowTransition.entity_type == "video_project",
                WorkflowTransition.entity_id == project.id,
                WorkflowTransition.to_state == project.state,
            )
        )
        if since is None or now - since < PACKAGING_GRACE or _live(db, task, "project_id", pid):
            continue
        runs = list(
            db.scalars(
                select(JobProgress.status)
                .where(
                    JobProgress.project_id == project.id,
                    JobProgress.kind == task,
                    JobProgress.queued_at >= since,
                )
                .order_by(JobProgress.queued_at.desc())
            )
        )
        last = runs[0] if runs else None
        if last in ("FAILED", "WAITING"):  # stopped with a reason the owner sees (Retry on the Pipeline)
            continue
        if last == "DONE" and (runs.count("DONE") >= STATION_DONE_RUNS or project.state in OWNER_NEXT):
            continue  # the owner's turn, or finished twice without moving on (the reason is on the page)
        if project.state == "ASSEMBLY" and db.scalar(
            select(RenderJob.id)
            .where(RenderJob.project_id == project.id, RenderJob.state.in_(RENDER_ACTIVE))
            .limit(1)
        ):
            continue  # the cut's preview is being made; it moves the video on when it passes
        # None: never queued · QUEUED / RUNNING with no live job: lost or stopped mid-run · DONE once:
        # finished without moving the video on (e.g. stopped right before the hand-over).
        job = defer_in_transaction(
            db, task, queue=queue, args={"project_id": pid}, queueing_lock=f"station:{task}:{pid}"
        )
        if job is not None:
            queued.append(f"{task}:{pid}")
    return queued


def _missing_channel_art(db: Session, now: datetime) -> list[str]:
    """Queue logo and banner for a channel whose approved blueprint has none yet (owner request 2026-12-14).

    Covers channels approved before art was automatic and a lost job. A run that already happened for
    this blueprint (done, failed or waiting) is not repeated: a failure is shown to the owner."""
    queued: list[str] = []
    rows = db.execute(
        select(ChannelStrategy.id, ChannelStrategy.channel_id, ChannelStrategy.approved_at)
        .join(Channel, Channel.id == ChannelStrategy.channel_id)
        .where(ChannelStrategy.status == "APPROVED", Channel.deleted_at.is_(None))
    ).all()
    for strategy_id, channel_id, approved_at in rows:
        if approved_at is None or now - approved_at < PACKAGING_GRACE:
            continue
        if db.scalar(select(ChannelArt.id).where(ChannelArt.strategy_id == strategy_id).limit(1)):
            continue
        cid = str(channel_id)
        if _live(db, "media.channel_art", "channel_id", cid):
            continue
        ran = db.scalar(
            select(JobProgress.id)
            .where(
                JobProgress.kind == "media.channel_art",
                JobProgress.entity_id == channel_id,
                JobProgress.queued_at >= approved_at,
            )
            .limit(1)
        )
        if ran is not None:
            continue
        job = defer_in_transaction(
            db, "media.channel_art", queue=QUEUE_HEAVY, args={"channel_id": cid, "tagline": None},
            queueing_lock=f"channel-art:{cid}",
        )  # fmt: skip
        if job is not None:
            queued.append(cid)
    return queued


def reconcile(db: Session, *, now: datetime | None = None) -> ReconcileResult:
    now = now or datetime.now(UTC)
    result = ReconcileResult()
    if emergency_stop_active(db):
        result.skipped_emergency_stop = True
        return result
    tasks = [task_name(e.task) for e in EXPECTATIONS] + [task_name(t) for t, _ in STATION_JOBS.values()]
    for job_id in _stalled_jobs(db, tasks, now):
        db.execute(text("SELECT procrastinate_retry_job_v2(:id, now(), NULL, NULL, NULL)"), {"id": job_id})
        result.retried_stalled.append(job_id)
    for exp in EXPECTATIONS:
        entities: list[Any] = list(db.scalars(select(exp.model).where(exp.model.state.in_(exp.states))))
        for entity in entities:
            eid = str(entity.id)
            if _live(db, exp.task, exp.arg, eid):
                continue
            job = defer_in_transaction(
                db,
                exp.task,
                queue=exp.queue,
                args={exp.arg: eid},
                queueing_lock=exp.queueing_lock(entity),
                lock=exp.lock(entity),
            )
            if job is not None:
                result.enqueued.append(eid)
    result.packaging = _missing_packaging(db, now)
    result.channel_art = _missing_channel_art(db, now)
    result.stations = _stuck_stations(db, now)
    if result.retried_stalled or result.enqueued or result.packaging or result.channel_art or result.stations:
        record(
            db,
            actor=SYSTEM,
            action="orch.reconciled",
            entity_type="system",
            entity_id="reconciler",
            details={
                "retried_stalled": result.retried_stalled,
                "enqueued": result.enqueued,
                "packaging": result.packaging,
                "channel_art": result.channel_art,
                "stations": result.stations,
            },
        )
    db.flush()
    return result
