"""Phase 11 step A: the pre-upload audits run when the owner sends the package (A21 copyright, the
thumbnail audit, A23's quality report), and a failed audit blocks the video until it is fixed."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import packaging as pk
from tubeforge_auditors import preupload

from tests.integration.conftest import Env, login
from tests.integration.test_content import ScriptedModel
from tests.integration.test_packaging import ANSWER, complete, with_seo
from tests.integration.test_storyboard_api import idem, jobs
from tubeforge.audit import Actor
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    AuditReport,
    MediaAsset,
    Notification,
    RenderJob,
    Thumbnail,
    TimelineVersion,
    User,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.secrets import MemoryStore, SecretBox

pytestmark = pytest.mark.integration


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def gw() -> Gateway:
    model = ScriptedModel()
    model.replies["A19_YOUTUBE_SEO"] = lambda _r, _ids: ANSWER
    box = SecretBox(MemoryStore())
    box.ensure_master_key()
    return Gateway(box, adapters={"ollama": model})  # type: ignore[dict-item]


def _user(db: Session) -> uuid.UUID:
    user = db.scalar(select(User).limit(1))
    assert user is not None
    return user.id


def quality_report(db: Session, project: VideoProject, result: str = "PASSED") -> AuditReport:
    """What A23 wrote for the final file in Phase 9."""
    job = db.get_one(RenderJob, project.final_render_job_id)
    asset = db.get_one(MediaAsset, job.output_asset_id)
    row = AuditReport(
        id=uuid7(), project_id=project.id, channel_id=project.channel_id, audit_type="QUALITY",
        subject_sha256=asset.sha256, result=result, critical=result == "FAILED",
        score=Decimal(100 if result == "PASSED" else 60), findings=[], auditor_agent="A23_QUALITY_AUDITOR",
    )  # fmt: skip
    db.add(row)
    db.commit()
    return row


def sent(db: Session, gw: Gateway, data_dir: Path, *, quality: str | None = "PASSED") -> VideoProject:
    """A complete package, both owner decisions made, sent to the final checks."""
    project = with_seo(db, gw, data_dir)
    complete(db, project)
    user = _user(db)
    pk.decide_made_for_kids(db, project, made_for_kids=False, user_id=user)
    pk.confirm_disclosure(db, project, value=False, reason="TTS voice and drawn pictures only.", user_id=user)
    if quality:
        quality_report(db, project, quality)
    pk.submit(db, project, user_id=user)
    db.commit()
    return project


def music_rights(db: Session, project: VideoProject) -> AssetRights:
    job = db.get_one(RenderJob, project.final_render_job_id)
    version = db.get_one(TimelineVersion, job.timeline_version_id)
    music_id = uuid.UUID(version.timeline["tracks"][3]["clips"][0]["asset_id"])
    return db.get_one(AssetRights, music_id)


def codes(report: dict[str, object] | AuditReport) -> set[str]:
    findings = report.findings if isinstance(report, AuditReport) else report["findings"]
    return {str(f["code"]) for f in findings}  # type: ignore[union-attr, index]


def reports(db: Session, project: VideoProject) -> dict[str, AuditReport]:
    rows = db.scalars(
        select(AuditReport).where(AuditReport.project_id == project.id).order_by(AuditReport.created_at)
    ).all()
    return {r.audit_type: r for r in rows}


def test_a_clean_package_passes_copyright_thumbnail_and_quality_and_waits_for_the_rest(
    db: Session, env: Env, gw: Gateway, tmp_path: Path
) -> None:
    project = sent(db, gw, tmp_path / "data")
    assert {"project_id": str(project.id)} in jobs(env, "audit.preupload")
    outcome = preupload.run(db, project.id)
    assert outcome.state == "QC_AUDIT" and "content, policy" in outcome.message
    found = reports(db, project)
    assert (
        found["COPYRIGHT"].result == "PASSED" and found["COPYRIGHT"].auditor_agent == "A21_COPYRIGHT_AUDITOR"
    )
    assert found["THUMBNAIL"].result == "PASSED"
    assert {a["kind"]: a["status"] for a in outcome.audits} == {
        "COPYRIGHT": "PASSED", "THUMBNAIL": "PASSED", "QUALITY": "PASSED"
    }  # fmt: skip
    assert found["COPYRIGHT"].agent_run_id is not None
    again = preupload.run(db, project.id)  # same files → same subject
    assert again.audits[0]["subject_sha256"] == outcome.audits[0]["subject_sha256"]


def test_music_not_cleared_for_a_monetised_channel_blocks_until_fixed(
    db: Session, gw: Gateway, tmp_path: Path
) -> None:
    project = sent(db, gw, tmp_path / "data")
    rights = music_rights(db, project)
    rights.commercial_use_allowed = False
    rights.attribution_text = "Music: a credit that is not in the description"
    db.commit()
    outcome = preupload.run(db, project.id)
    db.refresh(project)
    assert outcome.state == "BLOCKED" and project.state == "BLOCKED"
    report = reports(db, project)["COPYRIGHT"]
    assert report.result == "FAILED" and report.critical
    assert codes(report) == {"LICENCE_NONCOMMERCIAL", "ATTRIBUTION_MISSING"}
    assert all(not f["overridable"] for f in report.findings)
    assert all(
        f["responsible_agent"] == "A16" and f["affected_component"] == "AUDIO" for f in report.findings
    )
    note = db.scalar(select(Notification).where(Notification.event_type == "audit.failed"))
    assert note is not None and "copyright" in note.body

    pk.reopen(db, project, actor=Actor("OWNER", str(_user(db))))  # fix_packaging: BLOCKED → PACKAGING
    db.commit()
    db.refresh(project)
    assert project.state == "PACKAGING"


def test_clone_without_consent_a_missing_quality_check_and_a_misleading_thumbnail(
    db: Session, gw: Gateway, tmp_path: Path
) -> None:
    project = sent(db, gw, tmp_path / "data", quality=None)
    job = db.get_one(RenderJob, project.final_render_job_id)
    version = db.get_one(TimelineVersion, job.timeline_version_id)
    speech = db.get_one(MediaAsset, uuid.UUID(version.timeline["tracks"][2]["clips"][0]["asset_id"]))
    speech.origin = "VOICE_CLONE"
    db.get_one(AssetRights, speech.id).lineage = {
        "voice_source": "owner_clone",
        "voice_profile_id": str(uuid7()),
    }
    thumb = db.get_one(Thumbnail, project.selected_thumbnail_id)
    thumb.checks = [
        {"code": "FAKE_UI", "status": "FAIL", "detail": "Misleading: play button."},
        {"code": "WORDS", "status": "WARN", "detail": "7 words: 5 or fewer read best on a phone."},
    ]
    db.commit()
    outcome = preupload.run(db, project.id)
    assert outcome.state == "BLOCKED"
    found = reports(db, project)
    assert codes(found["COPYRIGHT"]) == {"VOICE_CONSENT_MISSING"}
    assert codes(found["THUMBNAIL"]) == {"THUMBNAIL_MISLEADING", "THUMBNAIL_READABILITY"}
    assert found["THUMBNAIL"].score == 45 and found["THUMBNAIL"].result == "FAILED"
    quality = next(a for a in outcome.audits if a["kind"] == "QUALITY")
    assert quality["status"] == "FAILED" and quality["missing"]


def test_only_a_package_waiting_for_the_checks_is_audited(db: Session, gw: Gateway, tmp_path: Path) -> None:
    project = with_seo(db, gw, tmp_path / "data")
    outcome = preupload.run(db, project.id)
    assert outcome.state == "PACKAGING" and outcome.audits == []
    assert not reports(db, project)


def test_the_checklist_shows_the_audits_and_reopens_a_blocked_package(
    db: Session, env: Env, gw: Gateway
) -> None:
    with env.client() as client:
        h = login(client)
        data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
        project = sent(db, gw, data_dir)
        music_rights(db, project).commercial_use_allowed = False
        db.commit()
        preupload.run(db, project.id)
        base = f"/api/v1/projects/{project.id}/packaging"
        view = client.get(base, headers=h).json()
        assert view["project_state"] == "BLOCKED" and view["can_reopen"] and not view["can_submit"]
        audits = {a["kind"]: a for a in view["audits"]}
        assert audits["COPYRIGHT"]["result"] == "FAILED"
        assert audits["COPYRIGHT"]["findings"][0]["code"] == "LICENCE_NONCOMMERCIAL"
        assert audits["COPYRIGHT"]["findings"][0]["overridable"] is False
        assert audits["THUMBNAIL"]["result"] == "PASSED" and audits["QUALITY"]["result"] == "PASSED"
        assert "found problems" in view["note"]
        back = client.post(f"{base}/reopen", headers=idem(h))
        assert back.status_code == 200, back.text
        assert back.json()["project_state"] == "PACKAGING"
