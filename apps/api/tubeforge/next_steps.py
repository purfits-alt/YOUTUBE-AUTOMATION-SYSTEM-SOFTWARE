"""What needs the owner now: a short, read-only list for ``tubeforge.ps1 status`` (owner request
2027-01-01, Phase 16). Each line says what, and where in the dashboard to act. Nothing is changed
and nothing leaves this PC; the same facts the dashboard already shows, gathered in one place."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from tubeforge.db.models import (
    AgentConfiguration,
    AgentRun,
    ApprovalRequest,
    Backup,
    Channel,
    Invitation,
    RenderJob,
    SystemSettings,
    VideoProject,
    WorkflowTransition,
)

Level = Literal["CRITICAL", "WARN", "TODO"]
BACKUP_STALE = timedelta(days=2)
RESTORE_TEST_STALE = timedelta(days=30)
INVITE_SOON = timedelta(days=3)
JOB_STUCK = timedelta(minutes=15)
HEALTH_KEYS = ("money", "unintended_public", "duplicates", "blocked_audit_uploads", "disk")


@dataclass(frozen=True)
class Step:
    level: Level
    text: str


def _count(db: Session, stmt: object) -> int:
    return int(db.scalar(stmt) or 0)  # type: ignore[call-overload]


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _controls(db: Session) -> list[Step]:
    s = db.scalar(select(SystemSettings).limit(1))
    out: list[Step] = []
    if s is not None and s.emergency_stop:
        out.append(Step("CRITICAL", "Emergency Stop is ON: nothing runs. When it is safe: Emergency Stop › "
                                    "Clear Emergency Stop (runbook 6)."))  # fmt: skip
    if s is not None and s.publishing_kill_switch:
        out.append(Step("WARN", "Uploads are stopped. When you want them back: Upload Manager › "
                                "Let uploads run again."))  # fmt: skip
    return out


def _channels(db: Session) -> list[Step]:
    names = db.scalars(
        select(Channel.name).where(Channel.state == "NEEDS_REAUTH", Channel.deleted_at.is_(None))
    ).all()
    if not names:
        return []
    return [Step("CRITICAL", f"Channel needs you to sign in to Google again: {', '.join(names)}. "
                             "Channel Onboarding › Reconnect with Google (runbook 1).")]  # fmt: skip


def _videos(db: Session) -> list[Step]:
    out: list[Step] = []
    live = (VideoProject.deleted_at.is_(None),)
    pending = _count(
        db, select(func.count()).select_from(ApprovalRequest).where(ApprovalRequest.state == "PENDING")
    )
    if pending:
        out.append(Step("TODO", f"{_plural(pending, 'approval waits', 'approvals wait')} for you: "
                                "Owner Approval Center."))  # fmt: skip
    blocked = _count(
        db, select(func.count()).select_from(VideoProject).where(VideoProject.state == "BLOCKED", *live)
    )
    if blocked:
        what = _plural(blocked, "video", "videos")
        out.append(Step("WARN", f"A final check found a problem in {what}: YouTube SEO Studio shows the "
                                "list (Back to packaging to fix it)."))  # fmt: skip
    ready = _count(
        db,
        select(func.count())
        .select_from(VideoProject)
        .where(VideoProject.state == "PACKAGING", VideoProject.selected_thumbnail_id.is_not(None), *live),
    )
    if ready:
        what = _plural(ready, "video has", "videos have")
        out.append(Step("TODO", f"{what} a chosen thumbnail: finish the Packaging checklist on "
                                "YouTube SEO Studio and press Send to the final checks."))  # fmt: skip
    failed = _count(
        db, select(func.count()).select_from(VideoProject).where(VideoProject.state == "FAILED", *live)
    )
    if failed:
        out.append(Step("WARN", f"{_plural(failed, 'video', 'videos')} failed: Pipeline says why "
                                "(runbook 3 for uploads)."))  # fmt: skip
    return out


def _backups(db: Session, now: datetime) -> list[Step]:
    ok = select(Backup).where(Backup.kind == "DB", Backup.status == "OK")
    newest = db.scalar(ok.order_by(Backup.finished_at.desc().nulls_last()).limit(1))
    out: list[Step] = []
    if newest is None or newest.finished_at is None:
        out.append(Step("WARN", "No database backup yet: Settings & Integrations › Backups › Back up now."))
    elif now - newest.finished_at > BACKUP_STALE:
        days = (now - newest.finished_at).days
        out.append(Step("WARN", f"The last backup is {days} days old (it runs at 03:00 while the PC is on): "
                                "Settings & Integrations › Backups › Back up now."))  # fmt: skip
    tested = db.scalar(select(func.max(Backup.restore_tested_at)).where(Backup.kind == "DB"))
    if newest is not None and (tested is None or now - tested > RESTORE_TEST_STALE):
        out.append(Step("TODO", "No backup was test-restored in the last 30 days: "
                                "Settings & Integrations › Backups › Test restore."))  # fmt: skip
    return out


def _invitations(db: Session, now: datetime) -> list[Step]:
    rows = db.execute(
        select(Invitation.expires_at).where(
            Invitation.accepted_at.is_(None),
            Invitation.cancelled_at.is_(None),
            Invitation.expires_at > now,
            Invitation.expires_at < now + INVITE_SOON,
        )
    ).all()
    expired = _count(
        db,
        select(func.count())
        .select_from(Invitation)
        .where(
            Invitation.accepted_at.is_(None), Invitation.cancelled_at.is_(None), Invitation.expires_at <= now
        ),
    )
    out: list[Step] = []
    if rows:
        first = min(r[0] for r in rows).astimezone(UTC).strftime("%d %b %Y")
        what = _plural(len(rows), "invitation code runs", "invitation codes run")
        out.append(Step("TODO", f"{what} out soon (first on {first}): "
                                "Settings & Integrations › Invitations."))  # fmt: skip
    if expired:
        what = _plural(expired, "invitation code has", "invitation codes have")
        out.append(Step("TODO", f"{what} run out: Settings & Integrations › Invitations › Cancel, "
                                "then invite again."))  # fmt: skip
    return out


def _health(db: Session, data_dir: Path, now: datetime) -> list[Step]:
    from tubeforge import health_report

    report = health_report.build(db, days=7, data_dir=data_dir, now=now)
    return [
        Step("WARN", f"{line.label}: {line.value} (goal {line.target}). {line.detail}".strip())
        for line in report.lines
        if line.key in HEALTH_KEYS and line.status == "BAD"
    ]


def _voices(db: Session, data_dir: Path) -> list[Step]:
    """Videos whose narration waits (owner report 2027-01-02: the clone was chosen, two videos kept the
    old voice and did not move on): a voice that cannot be used now (often the clone tools are not
    installed), or takes in the old voice on a video past the voice-over."""
    from tubeforge_agents import narration as nar

    out: list[Step] = []
    rows = db.scalars(
        select(VideoProject).where(
            VideoProject.deleted_at.is_(None),
            VideoProject.state.in_(nar.NARRATION_STATES | nar.REVOICE_STATES),
        )
    )
    for project in rows:
        channel = db.get(Channel, project.channel_id)
        if channel is None:
            continue
        choice = nar.voice_choice(db, channel, data_dir, project)
        title = f"“{project.working_title}”"
        if project.state in nar.NARRATION_STATES and choice.blocked:
            out.append(Step("WARN", f"{title} waits at the voice-over: {choice.blocked}"))
        elif project.state in nar.REVOICE_STATES and nar.stale_takes(db, project, choice):
            if choice.blocked:
                out.append(Step("WARN", f"{title} is still in the old voice, and the new voice can't be "
                                        f"used yet: {choice.blocked}"))  # fmt: skip
            else:
                out.append(Step("TODO", f"{title} is still in the old voice: open it in the AI Video Studio "
                                        "and press Narrate again in my voice."))  # fmt: skip
    return out


#: What a heavy-worker job makes, in the owner's words.
TASK_WORDS = {
    "render.run": "a render", "content.narration": "a voice-over", "content.assemble": "a video cut",
    "content.visuals": "scene visuals", "content.thumbnails": "thumbnails", "content.captions": "captions",
    "media.voice_preview": "a voice sample", "media.recording": "your recording",
}  # fmt: skip
JOB_HUNG = timedelta(hours=3)


def _task_words(task: str) -> str:
    return TASK_WORDS.get(task.split(":", 1)[-1], task)


def _workers(db: Session, now: datetime) -> list[Step]:
    """Jobs that were due over 15 minutes ago and no worker has taken (owner report 2027-01-02: videos
    stuck at the voice-over, rendering and editing). The heavy worker makes voices, cuts and renders one
    at a time, so the line names what it is busy with, for which video and since when."""
    from tubeforge.queue import HEAVY_QUEUES

    rows = db.execute(
        text(
            "SELECT j.queue_name, j.task_name, count(*) FROM procrastinate_jobs j"
            " WHERE j.status = 'todo' AND (j.scheduled_at IS NULL OR j.scheduled_at < :old)"
            " AND EXISTS (SELECT 1 FROM procrastinate_events e WHERE e.job_id = j.id"
            " AND e.type = 'deferred' AND e.at < :old) GROUP BY j.queue_name, j.task_name"
        ),
        {"old": now - JOB_STUCK},
    ).all()
    heavy: dict[str, int] = {}
    light = 0
    for queue, task, n in rows:
        if str(queue) in HEAVY_QUEUES:
            heavy[_task_words(str(task))] = heavy.get(_task_words(str(task)), 0) + int(str(n))
        else:
            light += int(str(n))
    out: list[Step] = []
    if heavy:
        total = sum(heavy.values())
        what = _plural(total, "job has", "jobs have")
        kinds = ", ".join(f"{n} × {k}" for k, n in sorted(heavy.items(), key=lambda kv: -kv[1]))
        first = db.scalars(select(VideoProject).where(VideoProject.first_at.is_not(None)).limit(1)).first()
        if first is not None:
            kinds += f"; “{first.working_title}” goes first"
        busy = db.execute(
            text(
                "SELECT j.task_name, j.args->>'project_id', (SELECT max(e.at) FROM procrastinate_events e"
                " WHERE e.job_id = j.id AND e.type = 'started') FROM procrastinate_jobs j"
                " JOIN procrastinate_workers w ON w.id = j.worker_id"
                " WHERE j.status = 'doing' AND j.queue_name = ANY(:q) AND w.last_heartbeat > :alive"
            ),
            {"q": list(HEAVY_QUEUES), "alive": now - timedelta(minutes=5)},
        ).first()
        if busy is None:
            out.append(Step("WARN", f"{what} waited over 15 minutes for the heavy worker ({kinds}), and it "
                                    "is not working on anything: run tubeforge.ps1 stop, then tubeforge.ps1 "
                                    "start."))  # fmt: skip
        else:
            task, pid, since = busy
            title = ""
            if pid:
                project = db.get(VideoProject, pid)
                title = f" for “{project.working_title}”" if project is not None else ""
            began = since if isinstance(since, datetime) else now
            minutes = max(0, int((now - began).total_seconds() // 60))
            doing = f"{_task_words(str(task))}{title}, for {minutes} min"
            if now - began > JOB_HUNG:
                out.append(Step("WARN", f"{what} waited for the heavy worker ({kinds}). It has been making "
                                        f"{doing}: that looks stuck. Run tubeforge.ps1 stop, then "
                                        "tubeforge.ps1 start (that job then runs again)."))  # fmt: skip
            else:
                out.append(Step("TODO", f"{what} waited for the heavy worker ({kinds}). It makes one at a "
                                        f"time and is busy with {doing}; the others follow."))  # fmt: skip
    if light:
        what = _plural(light, "job has", "jobs have")
        out.append(Step("WARN", f"{what} waited over 15 minutes for the light worker (research, scripts, "
                                "checks): run tubeforge.ps1 stop, then tubeforge.ps1 start."))  # fmt: skip
    return out


def _stalled(db: Session) -> list[Step]:
    """What each video at rendering, the cut review, external editing or paused is waiting for."""
    out: list[Step] = []
    rows = db.scalars(
        select(VideoProject).where(
            VideoProject.deleted_at.is_(None),
            VideoProject.state.in_(("RENDERING", "ROUGH_CUT_REVIEW", "EXTERNAL_EDITING", "PAUSED")),
        )
    )
    for project in rows:
        title = f"“{project.working_title}”"
        if project.state == "PAUSED":
            out.append(Step("TODO", f"{title} is paused: open it in Script Studio and press Resume."))
        elif project.state == "ROUGH_CUT_REVIEW":
            out.append(Step("TODO", f"{title} waits for you: watch the preview in the AI Video Studio and "
                                    "press Approve the cut (the final video renders next)."))  # fmt: skip
        elif project.state == "EXTERNAL_EDITING":
            out.append(Step("TODO", f"{title} is in Edit in another app: upload the exported video there, "
                                    "or press Stop and go back."))  # fmt: skip
        else:
            final = db.scalars(
                select(RenderJob)
                .where(RenderJob.project_id == project.id, RenderJob.kind == "FINAL")
                .order_by(RenderJob.created_at.desc())
                .limit(1)
            ).first()
            if final is None or final.state in ("CANCELLED", "FAILED", "QC_FAILED"):
                out.append(Step("WARN", f"{title} is at rendering, but no final render is running: open "
                                        "Render Manager and press Render again."))  # fmt: skip
            elif final.state in ("QUEUED", "WAITING_RESOURCES") and final.error_detail:
                out.append(Step("TODO", f"{title} renders later: {final.error_detail} (Render Manager)"))
    return out


def gather(db: Session, data_dir: Path, now: datetime | None = None) -> list[Step]:
    """Everything that needs the owner, most urgent first."""
    now = now or datetime.now(UTC)
    steps = [
        *_controls(db),
        *_channels(db),
        *_health(db, data_dir, now),
        *_videos(db),
        *_voices(db, data_dir),
        *_stalled(db),
        *_workers(db, now),
        *_backups(db, now),
        *_invitations(db, now),
    ]
    order = {"CRITICAL": 0, "WARN": 1, "TODO": 2}
    return sorted(steps, key=lambda s: order[s.level])


def _when(at: datetime | None) -> str:
    # The database hands times back in the PC's own time zone: turn them into UTC before saying "UTC"
    # (owner's report 2027-01-02 showed "11:20 UTC" for 06:20 UTC).
    return at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if at is not None else "-"


def video_report(db: Session, title: str = "") -> list[str]:
    """``tubeforge.ps1 video-report -Title T`` (owner report 2027-01-02: "the RAG video is stuck"):
    one video's stage, its last moves, its renders and its background jobs, to paste to support.
    Read-only. Titles, states and TubeForge's own messages only: no keys, no addresses."""
    query = select(VideoProject).where(VideoProject.deleted_at.is_(None))
    if title:
        query = query.where(VideoProject.working_title.ilike(f"%{title}%"))
    else:
        query = query.where(VideoProject.state.not_in(("PUBLISHED", "ARCHIVED", "CANCELLED")))
    projects = db.scalars(query.order_by(VideoProject.updated_at.desc()).limit(5)).all()
    if not projects:
        return [f"No video found{f' with “{title}” in its title' if title else ''}."]
    out: list[str] = []
    for p in projects:
        channel = db.get(Channel, p.channel_id)
        out.append(f"== “{p.working_title}” ({channel.name if channel else '?'}, {p.format})")
        out.append(
            f"   stage: {p.state}" + (f" (resumes to {p.resume_to_state})" if p.resume_to_state else "")
        )
        if p.first_at is not None:
            out.append(f"   goes first (Do this video first, since {_when(p.first_at)})")
        out.append(f"   final chosen: {'yes' if p.final_render_job_id else 'no'} · "
                   f"thumbnail chosen: {'yes' if p.selected_thumbnail_id else 'no'}")  # fmt: skip
        moves = db.scalars(
            select(WorkflowTransition)
            .where(WorkflowTransition.entity_type == "video_project", WorkflowTransition.entity_id == p.id)
            .order_by(WorkflowTransition.id.desc())
            .limit(8)
        ).all()
        out.append("   last moves (newest first):")
        for m in moves:
            why = f" — {m.reason[:120]}" if m.reason else ""
            move = f"{m.from_state} -> {m.to_state} ({m.event}, {m.actor_type})"
            out.append(f"     {_when(m.occurred_at)}  {move}{why}")
        renders = db.scalars(
            select(RenderJob)
            .where(RenderJob.project_id == p.id)
            .order_by(RenderJob.created_at.desc())
            .limit(6)
        ).all()
        out.append("   renders (newest first):")
        for r in renders:
            gone = " [deleted]" if r.deleted_at else ""
            chosen = " [the chosen final]" if r.id == p.final_render_job_id else ""
            note = f" — {r.error_detail[:160]}" if r.error_detail else ""
            done = f"{r.segments_done}/{r.segments_total} scenes"
            out.append(f"     {_when(r.created_at)}  {r.kind} {r.state} {done}{chosen}{gone}{note}")
        if not renders:
            out.append("     none")
        runs = db.scalars(
            select(AgentRun).where(AgentRun.project_id == p.id).order_by(AgentRun.started_at.desc()).limit(10)
        ).all()
        out.append("   AI agent runs (newest first):")
        for run in runs:
            why = f" — {run.error_detail[:160]}" if run.error_detail else ""
            by = f" via {run.provider_code}" if run.provider_code else ""
            out.append(f"     {_when(run.started_at)}  {run.agent_code} {run.status}{by}{why}")
        if not runs:
            out.append("     none")
        jobs = db.execute(
            text(
                "SELECT j.task_name, j.queue_name, j.status, j.scheduled_at, j.attempts,"
                " (SELECT max(e.at) FROM procrastinate_events e WHERE e.job_id = j.id) AS last_at,"
                " CASE WHEN j.status = 'todo' THEN 1 + (SELECT count(*) FROM procrastinate_jobs o"
                "  WHERE o.status = 'todo' AND o.queue_name = j.queue_name AND (o.priority > j.priority"
                "  OR (o.priority = j.priority AND o.id < j.id))) END AS place"
                " FROM procrastinate_jobs j WHERE j.args->>'project_id' = :p ORDER BY j.id DESC LIMIT 10"
            ),
            {"p": str(p.id)},
        ).all()
        out.append("   background jobs (newest first):")
        for row in jobs:
            task, queue, status, scheduled, attempts, last_at, place = row
            later = f", scheduled {_when(scheduled)}" if isinstance(scheduled, datetime) else ""
            at = _when(last_at if isinstance(last_at, datetime) else None)
            line = f", number {place} in the {queue} line" if place is not None else ""
            out.append(f"     {at}  {task} on {queue}: {status}{line}{later}, tries {attempts}")
        if not jobs:
            out.append("     none")
    return out


#: Owner report 2027-01-02 ("the AI agents don't do their job"): which stage each content agent serves.
AGENT_STAGE = {
    "A08": "ideas", "A09": "research", "A10": "fact check", "A11": "script", "A12": "storyboard",
    "A13": "scene visuals", "A14": "AI pictures", "A15": "voice-over", "A16": "assembly",
    "A17": "editing", "A18": "thumbnails", "A19": "title & description", "A20": "captions",
    "A21": "copyright check", "A22": "policy check", "A23": "quality check",
}  # fmt: skip
OK_RUN = ("SUCCEEDED", "REPAIRED")


def _uses_ai(agent_code: str) -> bool:
    """Agents with a prompt ask an AI; the others (voice-over, assembly, captions, upload…) are
    TubeForge's own code, so "never ran" is normal for them (owner's agent-report 2027-01-02)."""
    from tubeforge_agents.prompting import PROMPTS

    return (PROMPTS / agent_code).is_dir()


def agent_report(db: Session, *, now: datetime | None = None) -> list[str]:
    """``tubeforge.ps1 agent-report``: per AI agent, whether it is on, its last run and its results in
    the last 7 days with the last error. Read-only; TubeForge's own records (no prompts, no keys)."""
    now = now or datetime.now(UTC)
    since = now - timedelta(days=7)
    out = ["AI agents, last 7 days (ok / failed / waiting for quota / stopped):"]
    problems = 0
    for cfg in db.scalars(select(AgentConfiguration).order_by(AgentConfiguration.agent_code)):
        code = cfg.agent_code.split("_")[0]
        runs = db.scalars(
            select(AgentRun).where(AgentRun.agent_code == cfg.agent_code, AgentRun.started_at >= since)
        ).all()
        last = db.scalars(
            select(AgentRun)
            .where(AgentRun.agent_code == cfg.agent_code)
            .order_by(AgentRun.started_at.desc())
            .limit(1)
        ).first()
        ok = sum(r.status in OK_RUN for r in runs)
        failed = sum(r.status == "FAILED" for r in runs)
        quota = sum(r.status == "WAITING_QUOTA" for r in runs)
        stopped = sum(r.status == "ABORTED" for r in runs)
        stage = f" [{AGENT_STAGE[code]}]" if code in AGENT_STAGE else ""
        state = "ON" if cfg.enabled else "OFF"
        if not runs and last is None and not _uses_ai(cfg.agent_code):
            out.append(f"{cfg.agent_code}{stage} {state}: no AI, TubeForge's own code does this step")
            continue
        # a run left RUNNING for over an hour: TubeForge was stopped while it ran (it is not busy)
        left = [r for r in runs if r.status == "RUNNING" and now - r.started_at > timedelta(hours=1)]
        line = f"{cfg.agent_code}{stage} {state}: {ok} / {failed} / {quota} / {stopped}"
        if last is None:
            line += ", never ran"
        elif last.status == "RUNNING" and now - last.started_at > timedelta(hours=1):
            line += (
                f", last run {_when(last.started_at)} left unfinished (TubeForge was stopped while it ran)"
            )
        else:
            line += f", last run {_when(last.started_at)} {last.status}"
        out.append(line)
        runs = [r for r in runs if r not in left]
        newest = sorted(runs, key=lambda r: r.started_at, reverse=True)
        bad = next((r for r in newest if r.status not in (*OK_RUN, "RUNNING")), None)
        if bad is not None and bad.error_detail:
            out.append(f"    last problem: {bad.error_class or bad.status}: {bad.error_detail[:200]}")
        if not cfg.enabled or (runs and ok == 0):
            problems += 1
    out.append(
        f"{problems} agent(s) are off or had no successful run this week."
        if problems
        else "Every agent that ran this week finished at least once."
    )
    return out
