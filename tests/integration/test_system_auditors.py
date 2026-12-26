"""A30 security posture and A31 system audit (AUDIT_AND_POLICY_SPEC §3; Phase 11 step E)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from tubeforge_auditors import a30_security as a30
from tubeforge_auditors import a31_system as a31

from tests.integration.conftest import Env
from tubeforge.audit import SYSTEM, record
from tubeforge.db.ids import uuid7
from tubeforge.db.models import AgentRun, JobProgress, Notification, ProviderRegistry, SecurityEvent

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
AGENT = "A11_SCRIPTWRITING"


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine = create_engine(env.db_url)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


def _event(db: Session, kind: str, at: datetime, n: int = 1) -> None:
    for _ in range(n):
        db.add(SecurityEvent(kind=kind, severity="WARNING", occurred_at=at, details={}))


def _runs(
    db: Session, code: str, n: int, at: datetime, *, status: str = "SUCCEEDED", repair: bool = False
) -> None:
    for i in range(n):
        db.add(
            AgentRun(
                id=uuid7(),
                agent_code=code,
                input_sha256=f"{i:064d}",
                input={},
                status=status,
                repair_attempted=repair,
                started_at=at,
                finished_at=at,
            )
        )


def _count(db: Session, kind: str) -> int:
    return db.scalar(select(func.count()).select_from(SecurityEvent).where(SecurityEvent.kind == kind)) or 0


# ------------------------------------------------------------------------------------------ A30


def test_posture_flags_sign_ins_paid_and_keyring_once_a_day(db: Session, tmp_path: Path) -> None:
    _event(db, "LOGIN_FAILED", NOW - timedelta(hours=2), n=5)
    _event(db, "LOGIN_FAILED", NOW - timedelta(days=2), n=10)  # too old to count
    _event(db, "FETCH_BLOCKED", NOW - timedelta(hours=1), n=19)
    db.commit()

    report = a30.posture(
        db, keystore_ok=lambda: False, data_dir=tmp_path, now=NOW, system="Windows", release="11"
    )
    by = {c.code: c for c in report.checks}
    assert by["TOTP"].status == "WARN"  # the test owner has no authenticator yet
    assert by["SIGN_INS"].status == "WARN" and by["SIGN_INS"].detail.startswith("5 failed")
    assert by["KEYRING"].status == "FAIL"
    assert by["OUTBOUND"].status == "OK"  # 19 < 20
    assert by["PAID_PROVIDERS"].status == "OK"
    assert by["YOUTUBE_TOKENS"].status == "INFO"
    assert by["BACKUPS"].status == "WARN"  # no database backup yet (Phase 15 step A)
    assert by["WINDOWS"].status == "OK"
    # Phase 15 step B: where PostgreSQL listens (the test server listens on localhost only).
    assert by["DATABASE_REACH"].status in ("OK", "WARN") and by["DATABASE_REACH"].title == "Database reach"
    assert report.worst == "FAIL"

    assert _count(db, "SECURITY_POSTURE") == 1
    notes = list(db.scalars(select(Notification).where(Notification.event_type == "security.report")))
    assert len(notes) == 1 and notes[0].link == "/security" and notes[0].severity == "CRITICAL"
    run = db.scalars(select(AgentRun).where(AgentRun.agent_code == a30.CODE)).one()
    assert run.output is not None and run.output["worst"] == "FAIL" and len(run.output["checks"]) == 10

    a30.posture(db, keystore_ok=lambda: False, data_dir=tmp_path, now=NOW + timedelta(hours=1))
    assert db.scalar(select(func.count()).select_from(Notification)) == 1  # one notification a day


def test_posture_paid_provider_and_outbound(db: Session, tmp_path: Path) -> None:
    paid = db.scalars(select(ProviderRegistry).where(ProviderRegistry.tier == "P")).first()
    assert paid is not None
    paid.enabled = True
    _event(db, "SOURCE_BLOCKED", NOW - timedelta(hours=1), n=20)
    db.commit()
    report = a30.posture(
        db, keystore_ok=lambda: True, data_dir=tmp_path, now=NOW, system="Linux", release="6"
    )
    by = {c.code: c for c in report.checks}
    assert by["PAID_PROVIDERS"].status == "WARN" and paid.code in by["PAID_PROVIDERS"].detail
    assert by["OUTBOUND"].status == "WARN"
    assert by["KEYRING"].status == "OK"


# ------------------------------------------------------------------------------------------ A31


def test_a31_is_quiet_on_a_healthy_system(db: Session) -> None:
    _runs(db, AGENT, 10, NOW - timedelta(hours=3))
    db.commit()
    report = a31.scan(db, now=NOW)
    assert report.anomalies == [] and report.agents_checked == 1 and report.chain_ok
    assert _count(db, "SYSTEM_ANOMALY") == 0
    assert db.scalars(select(AgentRun).where(AgentRun.agent_code == a31.CODE)).one().output is not None


def test_a31_failure_and_repair_rates(db: Session) -> None:
    _runs(db, AGENT, 7, NOW - timedelta(hours=3))
    _runs(db, AGENT, 3, NOW - timedelta(hours=2), status="FAILED", repair=True)
    _runs(db, AGENT, 1, NOW - timedelta(hours=2), repair=True)
    _runs(db, "A19_YOUTUBE_SEO", 4, NOW - timedelta(hours=2), status="FAILED")  # under 5 runs: ignored
    _runs(db, a30.CODE, 10, NOW - timedelta(hours=2), status="FAILED")  # the auditors are not judged
    db.commit()
    codes = sorted((a.code, a.subject) for a in a31.scan(db, now=NOW).anomalies)
    assert codes == [("FAILURE_RATE", AGENT), ("REPAIR_RATE", AGENT)]


def test_a31_usage_spike_against_the_7_day_median(db: Session) -> None:
    for day in range(1, 8):
        _runs(db, AGENT, 2, NOW - timedelta(days=day, hours=6))
    _runs(db, AGENT, 7, NOW - timedelta(hours=1))
    db.commit()
    [spike] = a31.scan(db, now=NOW).anomalies
    assert (spike.code, spike.subject) == ("USAGE_SPIKE", AGENT) and "about 2 a day" in spike.detail


def test_a31_stuck_job_uses_the_usual_runtime(db: Session) -> None:
    entity = uuid.uuid4()
    for minutes in (20, 30, 40):  # median 30 min → limit 60 min
        db.add(
            JobProgress(
                kind="render.final",
                entity_type="video_project",
                entity_id=uuid.uuid4(),
                status="DONE",
                stage="done",
                started_at=NOW - timedelta(days=1, minutes=minutes),
                finished_at=NOW - timedelta(days=1),
            )
        )
    db.add(
        JobProgress(
            kind="render.final",
            entity_type="video_project",
            entity_id=entity,
            status="RUNNING",
            stage="encode",
            started_at=NOW - timedelta(minutes=50),
        )
    )
    db.commit()
    assert a31.scan(db, now=NOW).anomalies == []  # 50 min < 60 min
    later = NOW + timedelta(minutes=20)
    [found] = a31.scan(db, now=later).anomalies
    assert found.code == "STUCK_JOB" and found.subject == f"render.final:{entity}"
    assert "usual limit 60 min" in found.detail


def test_a31_violations_report_once_per_day(db: Session) -> None:
    _event(db, "YOUTUBE_PREFLIGHT_REFUSED", NOW - timedelta(minutes=10))
    _event(db, "PERMISSION_DENIED", NOW - timedelta(minutes=20), n=2)
    _event(db, "STOCK_BLOCKED", NOW - timedelta(hours=3))  # older than the hour
    db.commit()
    report = a31.scan(db, now=NOW)
    assert sorted(a.subject for a in report.anomalies) == ["PERMISSION_DENIED", "YOUTUBE_PREFLIGHT_REFUSED"]
    assert _count(db, "SYSTEM_ANOMALY") == 2
    notes = list(db.scalars(select(Notification).where(Notification.event_type == "system.report")))
    assert len(notes) == 2

    a31.scan(db, now=NOW + timedelta(minutes=30))  # still in the window, already reported
    assert _count(db, "SYSTEM_ANOMALY") == 2


def test_a31_reports_a_broken_audit_chain(db: Session, env: Env) -> None:
    for action in ("test.one", "test.two"):
        record(db, actor=SYSTEM, action=action, entity_type="test", entity_id="x")
    db.commit()
    env.sql("ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only")
    env.sql("UPDATE audit_log SET action = 'tampered' WHERE action = 'test.one'")
    env.sql("ALTER TABLE audit_log ENABLE TRIGGER audit_log_append_only")
    report = a31.scan(db, now=NOW)
    assert not report.chain_ok
    [broken] = [a for a in report.anomalies if a.code == "AUDIT_CHAIN_BROKEN"]
    assert broken.severity == "CRITICAL"


# ------------------------------------------------------------------------------------------ API


def test_posture_api_reads_the_latest_reports_and_queues_a_run(
    db: Session, tmp_path: Path, owner_client: tuple[TestClient, dict[str, str]], env: Env
) -> None:
    client, headers = owner_client
    empty = client.get("/api/v1/security/posture")
    assert empty.status_code == 200 and empty.json() == {"security": None, "system": None}

    a30.posture(db, keystore_ok=lambda: True, data_dir=tmp_path, now=NOW, system="Windows", release="10")
    a31.scan(db, now=NOW)
    body = client.get("/api/v1/security/posture").json()
    assert body["security"]["worst"] == "WARN"
    assert {"code": "WINDOWS", "status": "WARN"}.items() <= {
        k: v for c in body["security"]["checks"] if c["code"] == "WINDOWS" for k, v in c.items()
    }.items()
    assert body["system"]["chain_ok"] is True and body["system"]["anomalies"] == []

    ran = client.post("/api/v1/security/posture/run", headers=headers)
    assert ran.status_code == 202 and ran.json() == {"queued": ["a30.posture", "a31.system_scan"]}
    again = client.post("/api/v1/security/posture/run", headers=headers)
    assert again.json() == {"queued": []}  # still waiting: not queued twice
    jobs = env.sql("SELECT task_name, args FROM procrastinate_jobs WHERE task_name LIKE 'tf:a3%'")
    assert sorted(j[0] for j in jobs) == ["tf:a30.posture", "tf:a31.system_scan"]
    assert env.sql("SELECT count(*) FROM audit_log WHERE action = 'security.posture_run'") == [(2,)]
