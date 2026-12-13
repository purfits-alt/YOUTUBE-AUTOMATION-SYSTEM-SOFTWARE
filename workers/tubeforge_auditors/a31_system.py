"""A31 — System Auditor (AUDIT_AND_POLICY_SPEC §3, AI_AGENT_ARCHITECTURE A31). Phase 11 step E.

Deterministic, read-only. Job ``a31.system_scan``, hourly. It watches how the agents behave:

- **permission violations:** refusals by the guards and allowlists in the last hour
  (``PERMISSION_DENIED``, ``*_BLOCKED``, YouTube preflight refusals);
- **failure rate** per agent over 24 h above 20 % (at least 5 runs);
- **repair rate** per agent over 24 h above 30 % (at least 5 runs);
- **usage spikes:** runs per agent in 24 h above 3 × the median of the 7 days before;
- **stuck jobs:** a job running for more than 2 × its usual time (median of the last 7 days,
  30 minutes when there is no history; never less than 10 minutes);
- **audit-log hash chain** intact.

Each anomaly writes one ``SYSTEM_ANOMALY`` security event and one notification per 24 h for the
same thing; the report is stored as this agent's run. It changes nothing.
"""

from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.audit import security_event, verify_chain
from tubeforge.db.models import AgentRun, JobProgress, SecurityEvent
from tubeforge.notifications import notify_owners
from tubeforge_auditors.a30_security import log_run

CODE = "A31_SYSTEM_AUDITOR"
HOUR = timedelta(hours=1)
DAY = timedelta(hours=24)
WEEK = timedelta(days=7)
MIN_RUNS = 5
FAILURE_RATE = 0.20
REPAIR_RATE = 0.30
SPIKE_FACTOR = 3
STUCK_FACTOR = 2
DEFAULT_RUNTIME = timedelta(minutes=30)
MIN_STUCK = timedelta(minutes=10)
VIOLATION_KINDS = (
    "PERMISSION_DENIED",
    "FETCH_BLOCKED",
    "SOURCE_BLOCKED",
    "STOCK_BLOCKED",
    "VOICE_BLOCKED",
    "MUSIC_BLOCKED",
    "CONSENT_DENIED",
    "YOUTUBE_PREFLIGHT_REFUSED",
)
#: The auditors' own runs are not judged by this scan (they are periodic by design).
SELF = ("A30_SECURITY_AUDITOR", "A31_SYSTEM_AUDITOR", "A32_COST_MONITOR")


@dataclass
class Anomaly:
    code: str
    severity: Literal["WARNING", "CRITICAL"]
    subject: str
    detail: str

    @property
    def key(self) -> str:
        return f"{self.code}:{self.subject}"


@dataclass
class SystemReport:
    generated_at: str
    agents_checked: int = 0
    jobs_running: int = 0
    chain_ok: bool = True
    chain_checked: int = 0
    anomalies: list[Anomaly] = field(default_factory=list)


def violations(db: Session, now: datetime) -> list[Anomaly]:
    rows = db.execute(
        select(SecurityEvent.kind, func.count())
        .where(SecurityEvent.kind.in_(VIOLATION_KINDS), SecurityEvent.occurred_at >= now - HOUR)
        .group_by(SecurityEvent.kind)
    )
    return [
        Anomaly("PERMISSION_VIOLATION", "WARNING", kind, f"{n} refused in the last hour.")
        for kind, n in sorted(rows)
    ]


def _runs(db: Session, since: datetime, until: datetime) -> list[AgentRun]:
    return list(
        db.scalars(
            select(AgentRun).where(
                AgentRun.started_at >= since, AgentRun.started_at < until, AgentRun.agent_code.not_in(SELF)
            )
        )
    )


def rates(db: Session, now: datetime) -> tuple[int, list[Anomaly]]:
    by_agent: dict[str, list[AgentRun]] = {}
    for run in _runs(db, now - DAY, now):
        by_agent.setdefault(run.agent_code, []).append(run)
    found: list[Anomaly] = []
    for code, runs in sorted(by_agent.items()):
        n = len(runs)
        if n < MIN_RUNS:
            continue
        failed = sum(r.status in ("FAILED", "ABORTED") for r in runs)
        repaired = sum(bool(r.repair_attempted) for r in runs)
        if failed / n > FAILURE_RATE:
            found.append(
                Anomaly(
                    "FAILURE_RATE",
                    "WARNING",
                    code,
                    f"{failed} of {n} runs failed in 24 h ({failed * 100 // n} %).",
                )
            )
        if repaired / n > REPAIR_RATE:
            found.append(
                Anomaly(
                    "REPAIR_RATE",
                    "WARNING",
                    code,
                    f"{repaired} of {n} answers needed a repair in 24 h ({repaired * 100 // n} %).",
                )
            )
    return len(by_agent), found


def spikes(db: Session, now: datetime) -> list[Anomaly]:
    today: dict[str, int] = {}
    for run in _runs(db, now - DAY, now):
        today[run.agent_code] = today.get(run.agent_code, 0) + 1
    history: dict[str, list[int]] = {}
    for run in _runs(db, now - DAY - WEEK, now - DAY):
        days = history.setdefault(run.agent_code, [0] * 7)
        days[min(6, int((now - DAY - run.started_at) / DAY))] += 1
    found: list[Anomaly] = []
    for code, count in sorted(today.items()):
        median = statistics.median(history.get(code, [0] * 7))
        if median > 0 and count > SPIKE_FACTOR * median:
            found.append(
                Anomaly(
                    "USAGE_SPIKE",
                    "WARNING",
                    code,
                    f"{count} runs in 24 h; usually about {median:g} a day.",
                )
            )
    return found


def _usual(db: Session, kind: str, now: datetime) -> timedelta:
    rows = db.execute(
        select(JobProgress.started_at, JobProgress.finished_at).where(
            JobProgress.kind == kind,
            JobProgress.status == "DONE",
            JobProgress.started_at.is_not(None),
            JobProgress.finished_at >= now - WEEK,
        )
    )
    took = [(end - start).total_seconds() for start, end in rows if start and end and end > start]
    return timedelta(seconds=statistics.median(took)) if took else DEFAULT_RUNTIME


def stuck(db: Session, now: datetime) -> tuple[int, list[Anomaly]]:
    running = list(
        db.scalars(
            select(JobProgress).where(JobProgress.status == "RUNNING", JobProgress.started_at.is_not(None))
        )
    )
    found: list[Anomaly] = []
    for job in running:
        assert job.started_at is not None
        limit = max(MIN_STUCK, STUCK_FACTOR * _usual(db, job.kind, now))
        took = now - job.started_at
        if took > limit:
            found.append(
                Anomaly(
                    "STUCK_JOB",
                    "WARNING",
                    f"{job.kind}:{job.entity_id}",
                    f"{job.kind} has run for {int(took.total_seconds() // 60)} min "
                    f"(usual limit {int(limit.total_seconds() // 60)} min). Stage: {job.stage}.",
                )
            )
    return len(running), found


def _reported(db: Session, key: str, now: datetime) -> bool:
    return (
        db.scalar(
            select(func.count())
            .select_from(SecurityEvent)
            .where(
                SecurityEvent.kind == "SYSTEM_ANOMALY",
                SecurityEvent.occurred_at >= now - DAY,
                SecurityEvent.details["key"].astext == key,
            )
        )
        or 0
    ) > 0


def scan(db: Session, *, now: datetime | None = None) -> SystemReport:
    now = now or datetime.now(UTC)
    report = SystemReport(generated_at=now.isoformat())
    report.anomalies.extend(violations(db, now))
    report.agents_checked, found = rates(db, now)
    report.anomalies.extend(found)
    report.anomalies.extend(spikes(db, now))
    report.jobs_running, found = stuck(db, now)
    report.anomalies.extend(found)
    chain = verify_chain(db)
    report.chain_ok, report.chain_checked = chain.ok, chain.checked
    if not chain.ok:
        report.anomalies.append(
            Anomaly(
                "AUDIT_CHAIN_BROKEN",
                "CRITICAL",
                "audit_log",
                f"The audit log was changed after it was written (first broken row {chain.first_broken_id}).",
            )
        )
    for anomaly in report.anomalies:
        if _reported(db, anomaly.key, now):
            continue
        security_event(
            db,
            "SYSTEM_ANOMALY",
            anomaly.severity,
            details={
                "key": anomaly.key,
                "code": anomaly.code,
                "subject": anomaly.subject,
                "detail": anomaly.detail,
            },
        )
        notify_owners(
            db,
            event_type="system.report",
            severity=anomaly.severity,
            title=f"System check: {anomaly.code.replace('_', ' ').lower()} — {anomaly.subject}",
            body=anomaly.detail,
            dedup_key=f"system.report:{anomaly.key}",
            dedup_window=DAY,
            link="/security",
            now=now,
        )
    log_run(db, CODE, asdict(report), now)
    db.commit()
    return report
