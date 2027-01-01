"""Phase 16 step B: the weekly health report (PRD §8 numbers) from stored data, the API and the
Monday notification."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_auditors.role import save_report

from tests.integration.conftest import Env, login
from tubeforge import health_report
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    ApprovalRequest,
    AuditOverride,
    AuditReport,
    Channel,
    GrowthSuggestion,
    MediaAsset,
    Notification,
    OwnerValueAdd,
    UploadJob,
    VideoProject,
    WorkflowTransition,
)

pytestmark = pytest.mark.integration
NOW = datetime.now(UTC)
SHA = "a" * 64


def _project(db: Session, channel: Channel, fmt: str = "LONG", *, test: bool = False) -> VideoProject:
    p = VideoProject(
        id=uuid7(), channel_id=channel.id, format=fmt, state="IDEA", working_title="Health",
        target_duration_s=600, render_profile={}, is_test=test,
    )  # fmt: skip
    db.add(p)
    db.flush()
    return p


def _reach(db: Session, p: VideoProject, state: str, when: datetime) -> None:
    db.add(
        WorkflowTransition(
            entity_type="video_project", entity_id=p.id, channel_id=p.channel_id, from_state="APPROVED",
            to_state=state, event="test", actor_type="SYSTEM", actor_id="test",
            idempotency_key=str(uuid7()), occurred_at=when,
        )
    )  # fmt: skip


def _approval(db: Session, p: VideoProject, privacy: str, requested: datetime, decided: datetime,
              owner: uuid.UUID) -> ApprovalRequest:  # fmt: skip
    a = ApprovalRequest(
        id=uuid7(), channel_id=p.channel_id, subject_type="UPLOAD_PACKAGE", subject_id=p.id,
        subject_sha256=SHA, state="APPROVED", requested_by_type="SYSTEM", requested_at=requested,
        decided_by=owner, decided_at=decided, payload={"upload_choices": {"privacy_status": privacy}},
        expires_at=NOW + timedelta(days=14),
    )  # fmt: skip
    db.add(a)
    db.flush()
    return a


def _upload(db: Session, p: VideoProject, ap: ApprovalRequest, *, privacy: str = "private",
            video_id: str | None = None, when: datetime = NOW, test: bool = False,
            sha: str = SHA) -> UploadJob:  # fmt: skip
    asset = MediaAsset(
        id=uuid7(), channel_id=p.channel_id, project_id=p.id, kind="RENDER_FINAL", mime_type="video/mp4",
        size_bytes=1, sha256=SHA, origin="PROCEDURAL", retention_class="CACHE", created_by_type="SYSTEM",
        created_by_id="system",
    )  # fmt: skip
    db.add(asset)
    db.flush()
    j = UploadJob(
        id=uuid7(), project_id=p.id, channel_id=p.channel_id, approval_request_id=ap.id,
        file_asset_id=asset.id, file_sha256=sha, state="COMPLETED", privacy_status=privacy,
        made_for_kids=False, contains_synthetic_media=False, bytes_total=1, youtube_video_id=video_id,
        is_test=test, created_at=when,
    )  # fmt: skip
    db.add(j)
    db.flush()
    return j


def _audit(db: Session, p: VideoProject, result: str, when: datetime, kind: str = "COPYRIGHT") -> AuditReport:
    r = AuditReport(
        id=uuid7(), project_id=p.id, channel_id=p.channel_id, audit_type=kind, subject_sha256=SHA,
        result=result, score=0, findings=[], auditor_agent="A21", created_at=when,
    )  # fmt: skip
    save_report(db, r)
    return r


def _lines(report: health_report.HealthReport) -> dict[str, health_report.Line]:
    return {line.key: line for line in report.lines}


def test_empty_week_is_all_good_or_not_yet(env: Env, tmp_path: Path) -> None:
    with Session(create_engine(env.db_url)) as db:
        lines = _lines(health_report.build(db, days=7, data_dir=tmp_path))
    assert lines["money"].status == "OK"
    assert lines["blocked_audit_uploads"].status == "OK"
    assert lines["unintended_public"].status == "OK"
    assert lines["duplicates"].status == "OK"
    for key in ("reliability", "owner_wait", "throughput", "value_add", "growth"):
        assert lines[key].status == "NONE", key
    assert lines["disk"].status in ("OK", "BAD") and lines["disk"].value.endswith("GB")


def test_a_week_with_problems(env: Env, tmp_path: Path) -> None:
    with Session(create_engine(env.db_url), expire_on_commit=False) as db:
        channel = Channel(name="Health", state="ACTIVE", content_language="en")
        db.add(channel)
        db.flush()
        owner = env.owner.id
        day = timedelta(days=1)

        # 1) A finished long video, uploaded private as chosen, with value-add; approved after 2 h.
        good = _project(db, channel)
        _reach(db, good, "SCHEDULED", NOW - 2 * day)
        ap = _approval(db, good, "private", NOW - 3 * day, NOW - 3 * day + timedelta(hours=2), owner)
        _audit(db, good, "FAILED", NOW - 4 * day)  # an early failure, fixed by a later pass
        _audit(db, good, "PASSED", NOW - 3 * day)
        _upload(db, good, ap, video_id="vidGOOD00001", when=NOW - 2 * day)
        db.add(OwnerValueAdd(project_id=good.id, own_opinion="I think so", score=50))

        # 2) A Short uploaded PUBLIC although private was chosen, after a failed audit that was
        #    not overridden, and uploaded twice (same video id). Approved after 10 h.
        bad = _project(db, channel, "SHORT")
        _reach(db, bad, "PUBLISHED", NOW - day)
        ap2 = _approval(db, bad, "private", NOW - 2 * day, NOW - 2 * day + timedelta(hours=10), owner)
        _audit(db, bad, "FAILED", NOW - 2 * day)
        _upload(db, bad, ap2, privacy="public", video_id="vidBAD000001", when=NOW - day)
        _upload(db, bad, ap2, video_id="vidBAD000002", when=NOW - day + timedelta(minutes=5), sha="b" * 64)

        # 3) A failed audit that WAS overridden does not count.
        over = _project(db, channel)
        _reach(db, over, "PRIVATE_DONE", NOW - day)
        ap3 = _approval(db, over, "private", NOW - 2 * day, NOW - 2 * day + timedelta(hours=1), owner)
        report = _audit(db, over, "FAILED", NOW - 2 * day, kind="QUALITY")
        db.add(AuditOverride(id=uuid7(), audit_report_id=report.id, overridden_by=owner, reason="x" * 20))
        _upload(db, over, ap3, video_id="vidOVER00001", when=NOW - day)

        # 4) A failed video, and a test upload counted on its own.
        failed = _project(db, channel)
        _reach(db, failed, "FAILED", NOW - day)
        test = _project(db, channel, test=True)
        ap4 = _approval(db, test, "private", NOW - day, NOW - day, owner)
        _upload(db, test, ap4, privacy="public", video_id="vidTEST00001", test=True)

        # 5) Old things (10 days ago) are outside the week.
        old = _project(db, channel)
        _reach(db, old, "FAILED", NOW - 10 * day)

        # 6) Growth: one accepted this week, one still new.
        for state, decided in (("ACCEPTED", NOW - day), ("NEW", None)):
            db.add(GrowthSuggestion(channel_id=channel.id, kind="TOPIC", suggestion="s", evidence=[],
                                    state=state, decided_at=decided))  # fmt: skip
        db.commit()

        lines = _lines(health_report.build(db, days=7, data_dir=tmp_path))

    assert lines["unintended_public"].value == "1" and lines["unintended_public"].status == "BAD"
    assert lines["blocked_audit_uploads"].value == "2"  # both uploads of the Short; not the overridden one
    assert lines["duplicates"].value == "1"
    assert lines["reliability"].value == "75% (3 of 4)" and lines["reliability"].status == "WARN"
    assert lines["owner_wait"].value == "1.5 h over 4 decisions"  # median of 0, 1, 2, 10 hours
    assert lines["throughput"].value == "2.0 long · 1.0 Shorts" and lines["throughput"].status == "WARN"
    assert lines["value_add"].value == "33% (1 of 3)"
    assert lines["growth"].value == "1 accepted · 0 rejected · 1 new" and lines["growth"].status == "OK"
    assert lines["money"].status == "OK"


def test_api_and_monday_notification(env: Env) -> None:
    from tubeforge_workers import maintenance

    with env.client() as client:
        headers = login(client)
        r = client.get("/api/v1/health-report?days=30", headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["days"] == 30 and body["test_uploads"] == 0
        assert [line["key"] for line in body["lines"]][:3] == [
            "money",
            "blocked_audit_uploads",
            "unintended_public",
        ]
        assert client.get("/api/v1/health-report?days=400", headers=headers).status_code in (400, 422)

    title = maintenance.health_weekly(0)
    assert title.startswith("Weekly health:")
    assert maintenance.health_weekly(0) == title  # a second run the same week adds nothing
    with Session(create_engine(env.db_url)) as db:
        rows = db.scalars(select(Notification).where(Notification.event_type == "health.weekly")).all()
    assert len(rows) == 1 and rows[0].link == "/security#health"
