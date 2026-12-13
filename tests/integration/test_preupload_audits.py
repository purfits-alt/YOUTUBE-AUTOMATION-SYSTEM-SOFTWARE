"""Phase 11 steps A–B: the pre-upload audits run when the owner sends the package (A21 copyright, the
thumbnail audit, the A22 content and policy audits, A23's quality report), and a failed audit blocks the
video until it is fixed; a clean package is ready for approval."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from tubeforge_agents import packaging as pk
from tubeforge_auditors import a21_copyright, preupload
from tubeforge_auditors.role import role_ready, save_report

from tests.integration.conftest import Env, login
from tests.integration.test_content import ScriptedModel
from tests.integration.test_packaging import ANSWER, complete, with_seo
from tests.integration.test_storyboard_api import idem, jobs
from tubeforge.audit import Actor
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AgentConfiguration,
    AgentRun,
    ApprovalRequest,
    AssetRights,
    AuditReport,
    Channel,
    DisclosureAssessment,
    FactCheckClaim,
    MediaAsset,
    Notification,
    OwnerValueAdd,
    RenderJob,
    Script,
    ScriptVersion,
    SeoPackage,
    Thumbnail,
    TimelineVersion,
    UploadJob,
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


CLEAN: dict[str, object] = {"score": 100, "findings": []}


@pytest.fixture
def ai() -> ScriptedModel:
    model = ScriptedModel()
    model.replies["A19_YOUTUBE_SEO"] = lambda _r, _ids: ANSWER
    model.replies["A22_POLICY_AUDITOR"] = lambda _r, _ids: CLEAN
    return model


@pytest.fixture
def gw(ai: ScriptedModel) -> Gateway:
    model = ai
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
    save_report(db, row)
    db.commit()
    return row


def sent(
    db: Session, gw: Gateway, data_dir: Path, *, quality: str | None = "PASSED", value_add: bool = True
) -> VideoProject:
    """A complete package, both owner decisions made, sent to the final checks."""
    project = with_seo(db, gw, data_dir)
    complete(db, project)
    user = _user(db)
    pk.decide_made_for_kids(db, project, made_for_kids=False, user_id=user)
    pk.confirm_disclosure(db, project, value=False, reason="TTS voice and drawn pictures only.", user_id=user)
    if quality:
        quality_report(db, project, quality)
    if value_add:
        db.merge(
            OwnerValueAdd(
                project_id=project.id, own_experience="I tracked my own spending for a whole month.",
                own_opinion="Small daily buys hurt more than one big purchase.",
                own_data="My own receipts: 212 small payments in thirty days.",
                own_examples="The tea stall, the bus pass and the phone top-ups.", score=Decimal(80),
            )
        )  # fmt: skip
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


def test_a_clean_package_passes_every_check_and_is_ready_for_approval(
    db: Session, env: Env, gw: Gateway, ai: ScriptedModel, tmp_path: Path
) -> None:
    project = sent(db, gw, tmp_path / "data")
    assert {"project_id": str(project.id)} in jobs(env, "audit.preupload")
    outcome = preupload.run(db, project.id, gw)
    assert outcome.state == "READY_FOR_APPROVAL", outcome
    db.refresh(project)
    assert project.state == "READY_FOR_APPROVAL"
    found = reports(db, project)
    assert {k: r.result for k, r in found.items()} == dict.fromkeys(preupload.ALL, "PASSED")
    assert found["COPYRIGHT"].auditor_agent == "A21_COPYRIGHT_AUDITOR"
    assert found["CONTENT"].auditor_agent == found["POLICY"].auditor_agent == "A22_POLICY_AUDITOR"
    assert all(r.agent_run_id is not None for r in found.values() if r.audit_type != "QUALITY")
    # 30×0.8 value-add + 20×0.4 TTS + 20×(1 − 0 similarity) + 15×(1 − 2/3 template reuse) + 15 (no stock)
    assert project.originality_score == Decimal("72.0") and project.inauthentic_risk == "LOW"
    review = db.scalars(
        select(AgentRun).where(AgentRun.project_id == project.id, AgentRun.agent_code == "A22_POLICY_AUDITOR",
                               AgentRun.status == "SUCCEEDED", AgentRun.provider_code.is_not(None))
    ).all()  # fmt: skip
    assert len(review) == 1 and review[0].input["features"]["voice"] == "TTS"
    message = ai.users("A22_POLICY_AUDITOR")[0]
    assert '<untrusted_source id="script">' in message and "template_reuse" in message
    assert "(A22_POLICY_AUDITOR v1.1)" in ai.systems("A22_POLICY_AUDITOR")[0]
    verdict, _ = a21_copyright.audit(db, project)  # same files → same subject
    assert verdict.subject_sha256 == found["COPYRIGHT"].subject_sha256
    again = preupload.run(db, project.id, gw)
    assert again.state == "READY_FOR_APPROVAL" and again.audits == []


def test_music_not_cleared_for_a_monetised_channel_blocks_until_fixed(
    db: Session, gw: Gateway, tmp_path: Path
) -> None:
    project = sent(db, gw, tmp_path / "data")
    rights = music_rights(db, project)
    rights.commercial_use_allowed = False
    rights.attribution_text = "Music: a credit that is not in the description"
    db.commit()
    outcome = preupload.run(db, project.id, gw)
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
    outcome = preupload.run(db, project.id, gw)
    assert outcome.state == "BLOCKED"
    found = reports(db, project)
    assert codes(found["COPYRIGHT"]) == {"VOICE_CONSENT_MISSING"}
    assert codes(found["THUMBNAIL"]) == {"THUMBNAIL_MISLEADING", "THUMBNAIL_READABILITY"}
    assert found["THUMBNAIL"].score == 45 and found["THUMBNAIL"].result == "FAILED"
    quality = next(a for a in outcome.audits if a["kind"] == "QUALITY")
    assert quality["status"] == "FAILED" and quality["missing"]


def test_only_a_package_waiting_for_the_checks_is_audited(db: Session, gw: Gateway, tmp_path: Path) -> None:
    project = with_seo(db, gw, tmp_path / "data")
    outcome = preupload.run(db, project.id, gw)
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
        preupload.run(db, project.id, gw)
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


# ------------------------------------------------------------------------- Phase 11 step B: A22 audits
def _timeline(db: Session, project: VideoProject) -> TimelineVersion:
    job = db.get_one(RenderJob, project.final_render_job_id)
    return db.get_one(TimelineVersion, job.timeline_version_id)


SCRIPT_TEXT = "Where did 9,000 rupees go in one month? I will show you where every rupee went."


def _body(promise_at: float, loop_closed: int | None = 2) -> dict[str, object]:
    return {
        "hook": {"text": "Where did 9,000 rupees go in one month?"},
        "promise_delivery": {"promise_statement": "where the money went", "delivered_at_s": promise_at,
                             "text": "I will show you where every rupee went."},
        "sections": [{"heading": h, "text": f"Part {h}."} for h in ("one", "two", "three")],
        "re_hooks": [],
        "open_loops": [{"id": "L1", "text": "the biggest leak", "opened_in_section": 0,
                        "closed_in_section": loop_closed}],
        "payoff": {"text": "Track the small buys."}, "cta": {"text": "Try it for a week."},
    }  # fmt: skip


def _locked_script(db: Session, project: VideoProject, body: dict[str, object]) -> ScriptVersion:
    script = Script(id=uuid7(), project_id=project.id, channel_id=project.channel_id)
    db.add(script)
    db.flush()
    version = ScriptVersion(
        id=uuid7(), script_id=script.id, version=1, author_type="AGENT", author_id="A11_SCRIPTWRITING",
        body=body, plain_text=SCRIPT_TEXT, word_count=17, est_duration_s=90, content_sha256="a" * 64,
        locked=True,
    )  # fmt: skip
    db.add(version)
    db.flush()
    project.locked_script_version_id = version.id
    return version


def _sibling(db: Session, project: VideoProject) -> VideoProject:
    """An earlier video of the same channel with the same locked script."""
    other = VideoProject(
        id=uuid7(), channel_id=project.channel_id, format=project.format, state="PUBLISHED",
        working_title="An older video", target_duration_s=project.target_duration_s, render_profile={},
        locked_script_version_id=project.locked_script_version_id,
    )  # fmt: skip
    db.add(other)
    db.flush()
    return other


def test_f3_slideshow_with_no_narration_is_inauthentic(db: Session, gw: Gateway, tmp_path: Path) -> None:
    project = sent(db, gw, tmp_path / "data")
    version = _timeline(db, project)
    version.timeline = {**version.timeline, "tracks": [
        t if i != 2 else {**t, "clips": []} for i, t in enumerate(version.timeline["tracks"])
    ]}  # fmt: skip
    db.commit()
    outcome = preupload.run(db, project.id, gw)
    found = reports(db, project)
    policy = {f["code"]: f for f in found["POLICY"].findings}
    assert (
        policy["INAUTHENTIC_TEMPLATE"]["severity"] == "WARNING"
    )  # manual mode, the channel did not block it
    assert "no narration" in policy["INAUTHENTIC_TEMPLATE"]["message"]
    db.refresh(project)
    assert project.inauthentic_risk == "HIGH"
    assert "ORIGINALITY_LOW" in codes(found["CONTENT"]) and outcome.state == "BLOCKED"  # no voice: 64


def test_f3_templated_ai_script_repeating_the_catalogue_blocks_in_semi_automatic_mode(
    db: Session, gw: Gateway, tmp_path: Path
) -> None:
    project = sent(db, gw, tmp_path / "data", value_add=False)
    _locked_script(db, project, _body(5.0))
    _sibling(db, project)
    db.get_one(Channel, project.channel_id).operating_mode = "SEMI_AUTOMATIC"
    db.commit()
    outcome = preupload.run(db, project.id, gw)
    assert outcome.state == "BLOCKED"
    found = reports(db, project)
    content = {f["code"]: f for f in found["CONTENT"].findings}
    assert content["CATALOGUE_REPETITION"]["severity"] == "CRITICAL"
    assert "An older video" in content["CATALOGUE_REPETITION"]["message"]
    assert content["VALUE_ADD_MISSING"]["severity"] == "CRITICAL"  # semi-automatic mode
    assert content["ORIGINALITY_LOW"]["overridable"] is True
    policy = {f["code"]: f for f in found["POLICY"].findings}
    assert policy["INAUTHENTIC_TEMPLATE"]["severity"] == "CRITICAL"
    assert "has no input of yours" in policy["INAUTHENTIC_TEMPLATE"]["message"]
    note = db.scalar(select(Notification).where(Notification.event_type == "audit.failed"))
    assert note is not None and "content" in note.body and "policy" in note.body


def test_f3_reused_stock_montage_is_reported(db: Session, gw: Gateway, tmp_path: Path) -> None:
    project = sent(db, gw, tmp_path / "data")
    for clip in _timeline(db, project).timeline["tracks"][0]["clips"]:
        db.get_one(MediaAsset, uuid.UUID(clip["asset_id"])).origin = "STOCK_FREE_API"
    db.commit()
    preupload.run(db, project.id, gw)
    policy = {f["code"]: f for f in reports(db, project)["POLICY"].findings}
    assert policy["REUSED_CONTENT"]["severity"] == "WARNING"
    assert "100% of the picture is stock" in policy["REUSED_CONTENT"]["message"]


def test_the_ai_review_findings_are_weighed_by_the_rules(
    db: Session, gw: Gateway, ai: ScriptedModel, tmp_path: Path
) -> None:
    def risky(_r: object, _ids: object) -> dict[str, object]:
        item = {"message": "m", "evidence": "e", "affected_component": "SCRIPT", "remediation": "r"}
        return {"score": 40, "findings": [
            {**item, "code": "IMPERSONATION", "severity": "WARNING", "message": "A real minister is quoted."},
            {**item, "code": "ADVERTISER_RISK", "severity": "CRITICAL"},
            {**item, "code": "VIEWER_VALUE_LOW", "severity": "CRITICAL"},
        ]}  # fmt: skip

    ai.replies["A22_POLICY_AUDITOR"] = risky
    project = sent(db, gw, tmp_path / "data")
    outcome = preupload.run(db, project.id, gw)
    assert outcome.state == "BLOCKED"
    found = reports(db, project)
    policy = {f["code"]: f for f in found["POLICY"].findings}
    assert policy["IMPERSONATION"]["severity"] == "CRITICAL" and not policy["IMPERSONATION"]["overridable"]
    assert policy["IMPERSONATION"]["message"].startswith("AI review: ")
    assert policy["ADVERTISER_RISK"]["severity"] == "WARNING"  # informs, never blocks
    assert codes(found["CONTENT"]) == {"VIEWER_VALUE_LOW"}
    assert found["CONTENT"].findings[0]["severity"] == "WARNING" and found["CONTENT"].result == "WARNING"


def test_without_the_ai_review_the_video_cannot_pass(db: Session, gw: Gateway, tmp_path: Path) -> None:
    project = sent(db, gw, tmp_path / "data")
    db.get_one(AgentConfiguration, "A22_POLICY_AUDITOR").enabled = False
    db.commit()
    outcome = preupload.run(db, project.id, gw)
    assert outcome.state == "BLOCKED"
    policy = reports(db, project)["POLICY"]
    assert codes(policy) == {"CLASSIFIER_UNAVAILABLE"} and not policy.findings[0]["overridable"]
    run = db.scalar(select(AgentRun).where(AgentRun.project_id == project.id, AgentRun.status == "ABORTED"))
    assert run is not None and run.agent_code == "A22_POLICY_AUDITOR"


def test_owner_decisions_missing_and_the_cap_used_up(db: Session, gw: Gateway, tmp_path: Path) -> None:
    project = sent(db, gw, tmp_path / "data")
    seo = db.scalars(
        select(SeoPackage).where(SeoPackage.project_id == project.id).order_by(SeoPackage.version.desc())
    ).first()
    assert seo is not None
    seo.made_for_kids = None
    assessment = db.scalars(
        select(DisclosureAssessment).where(DisclosureAssessment.project_id == project.id)
    ).all()
    for row in assessment:
        row.recommended_value, row.owner_confirmed_value = True, False
    other = _sibling(db, project)
    asset = db.get_one(MediaAsset, db.get_one(RenderJob, project.final_render_job_id).output_asset_id)
    approval = ApprovalRequest(
        id=uuid7(), channel_id=project.channel_id, subject_type="UPLOAD_PACKAGE", subject_id=other.id,
        subject_sha256=asset.sha256, state="APPROVED", requested_by_type="ORCH",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )  # fmt: skip
    db.add(approval)
    db.flush()
    db.add(
        UploadJob(
            id=uuid7(), project_id=other.id, channel_id=project.channel_id, approval_request_id=approval.id,
            file_asset_id=asset.id, file_sha256=asset.sha256, state="COMPLETED", privacy_status="private",
            made_for_kids=False, contains_synthetic_media=False, bytes_total=asset.size_bytes,
        )
    )  # fmt: skip
    db.commit()
    outcome = preupload.run(db, project.id, gw)
    assert outcome.state == "BLOCKED"
    policy = {f["code"]: f for f in reports(db, project)["POLICY"].findings}
    assert set(policy) == {"MADE_FOR_KIDS_UNSET", "DISCLOSURE_MISSING", "CAP_EXCEEDED"}
    assert policy["DISCLOSURE_MISSING"]["overridable"] is True  # with a reason (step C)
    assert not policy["MADE_FOR_KIDS_UNSET"]["overridable"] and not policy["CAP_EXCEEDED"]["overridable"]
    assert "1 long videos a day" in policy["CAP_EXCEEDED"]["message"]


def test_a_late_promise_an_open_loop_and_a_contradicted_claim(
    db: Session, gw: Gateway, tmp_path: Path
) -> None:
    project = sent(db, gw, tmp_path / "data")
    version = _locked_script(db, project, _body(25.0, loop_closed=None))
    db.add(
        FactCheckClaim(
            id=uuid7(), project_id=project.id, channel_id=project.channel_id, subject_type="SCRIPT_VERSION",
            subject_id=version.id, claim_text="Tea costs 900 rupees a cup.", verdict="CONTRADICTED",
            explanation="The source says 20 rupees.",
        )
    )  # fmt: skip
    db.commit()
    assert preupload.run(db, project.id, gw).state == "BLOCKED"
    found = reports(db, project)
    policy = {f["code"]: f for f in found["POLICY"].findings}
    assert (
        policy["PROMISE_NOT_DELIVERED"]["severity"] == "CRITICAL"
        and "25 s" in policy["PROMISE_NOT_DELIVERED"]["message"]
    )
    assert policy["OPEN_LOOP_UNCLOSED"]["severity"] == "WARNING"
    fact = next(f for f in found["CONTENT"].findings if f["code"] == "FACT_CONTRADICTED")
    assert fact["severity"] == "CRITICAL" and "900 rupees" in fact["evidence"]


def test_a_passed_package_shows_its_originality_and_can_still_be_changed(
    db: Session, env: Env, gw: Gateway
) -> None:
    with env.client() as client:
        h = login(client)
        data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
        project = sent(db, gw, data_dir)
        assert preupload.run(db, project.id, gw).state == "READY_FOR_APPROVAL"
        base = f"/api/v1/projects/{project.id}/packaging"
        view = client.get(base, headers=h).json()
        assert view["project_state"] == "READY_FOR_APPROVAL" and view["can_reopen"]
        assert view["originality_score"] == 72.0 and view["min_originality_score"] == 70.0
        assert "Every final check passed" in view["note"]
        assert {a["kind"] for a in view["audits"]} == set(preupload.ALL)
        back = client.post(f"{base}/reopen", headers=idem(h))
        assert back.status_code == 200, back.text
        assert back.json()["project_state"] == "PACKAGING"


def test_only_the_auditor_role_can_write_a_report(env: Env, db: Session, gw: Gateway, tmp_path: Path) -> None:
    """Phase 11 step D (AUDIT_AND_POLICY_SPEC §5.2): the database refuses verdicts from anyone else."""
    project = with_seo(db, gw, tmp_path / "data")

    def verdict() -> AuditReport:
        return AuditReport(
            id=uuid7(), project_id=project.id, channel_id=project.channel_id, audit_type="POLICY",
            subject_sha256="0" * 64, result="PASSED", critical=False, score=Decimal(100), findings=[],
            auditor_agent="A22_POLICY_AUDITOR",
        )  # fmt: skip

    # The application's own role (here even a superuser) cannot insert one, through the ORM or SQL.
    db.add(verdict())
    with pytest.raises(DBAPIError, match="written only by the auditors"):
        db.flush()
    db.rollback()
    with pytest.raises(DBAPIError, match="written only by the auditors"):
        env.sql(
            "INSERT INTO audit_reports (id, project_id, channel_id, audit_type, subject_sha256, result,"
            " score, findings, auditor_agent)"
            " VALUES (:id, :p, :c, 'POLICY', :h, 'PASSED', 100, '[]', 'FAKE')",
            id=uuid7(), p=project.id, c=project.channel_id, h="0" * 64,
        )  # fmt: skip

    # The auditors switch to tf_auditor for the insert alone; pending rows go in first as the app role.
    me = db.scalar(text("SELECT current_user"))
    db.add(
        Notification(
            id=uuid7(),
            user_id=_user(db),
            event_type="role.test",
            severity="INFO",
            title="t",
            body="b",
            dedup_key="role-1",
        )
    )
    row = save_report(db, verdict())
    assert db.scalar(text("SELECT current_user")) == me
    db.add(
        Notification(
            id=uuid7(),
            user_id=_user(db),
            event_type="role.test",
            severity="INFO",
            title="t2",
            body="b",
            dedup_key="role-2",
        )
    )
    db.commit()
    assert db.get(AuditReport, row.id) is not None
    assert db.scalar(text("SELECT count(*) FROM notifications WHERE event_type = 'role.test'")) == 2

    # The role can add verdicts and nothing else.
    privileges = env.sql(
        "SELECT table_name, privilege_type FROM information_schema.role_table_grants"
        " WHERE grantee = 'tf_auditor' ORDER BY 1, 2"
    )
    assert privileges == [("audit_reports", "INSERT"), ("audit_reports", "SELECT")]


def test_without_the_role_the_auditors_marker_is_accepted_and_nothing_else(
    env: Env, db: Session, gw: Gateway, tmp_path: Path
) -> None:
    """ADR-0040: on a PC where tf_auditor could not be created, the reports still go in through the
    auditors' switch (a transaction marker), and the database still refuses everyone else."""
    project = with_seo(db, gw, tmp_path / "data")

    def verdict() -> AuditReport:
        return AuditReport(
            id=uuid7(), project_id=project.id, channel_id=project.channel_id, audit_type="CONTENT",
            subject_sha256="1" * 64, result="PASSED", critical=False, score=Decimal(100), findings=[],
            auditor_agent="A22_POLICY_AUDITOR",
        )  # fmt: skip

    assert role_ready(db)
    # Same as a role that exists but may not write reports (or does not exist): not ready.
    db.execute(text("REVOKE INSERT ON audit_reports FROM tf_auditor"))
    assert not role_ready(db)
    row = save_report(db, verdict())
    assert db.scalar(text("SELECT current_setting('tubeforge.writer', true)")) == ""
    db.add(verdict())
    with pytest.raises(DBAPIError, match="written only by the auditors"):
        db.flush()
    db.rollback()  # also restores the grant
    assert role_ready(db)
    assert db.get(AuditReport, row.id) is None

    # The marker is ignored while the role is usable: the role is the only way in then.
    db.execute(text("SELECT set_config('tubeforge.writer', 'auditor', true)"))
    db.add(verdict())
    with pytest.raises(DBAPIError, match="written only by the auditors"):
        db.flush()
    db.rollback()
