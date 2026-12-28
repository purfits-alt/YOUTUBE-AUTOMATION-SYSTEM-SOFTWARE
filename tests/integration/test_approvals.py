"""Phase 11 step F: the Owner Approval Center (BACKEND_SPECIFICATION §4.12) and the acceptance test
"a blocked video cannot be uploaded through any path" (IMPLEMENTATION_ROADMAP Phase 11)."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import packaging as pk
from tubeforge_auditors import preupload

from tests.integration import test_preupload_audits as base
from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tests.integration.test_preupload_audits import music_rights, sent
from tests.integration.test_storyboard_api import idem
from tubeforge.audit import Actor
from tubeforge.auth import scope
from tubeforge.content import upload_package
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    ApprovalRequest,
    AuditLog,
    Channel,
    OAuthClient,
    OAuthConnection,
    SeoPackage,
    Thumbnail,
    UploadJob,
    User,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.youtube.client import PreflightRefused, UploadIntent, preflight
from tubeforge.youtube.uploads import run_upload_job

pytestmark = pytest.mark.integration
ai, gw = base.ai, base.gw  # fixtures
PROJECT = MACHINES["video_project"]
PRIVATE = {"privacy_status": "private", "made_for_kids": False, "contains_synthetic_media": False}


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


def _data(client: TestClient) -> Path:
    return client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined,no-any-return]


def _ready(db: Session, gw: Gateway, data_dir: Path) -> VideoProject:
    project = sent(db, gw, data_dir)
    assert preupload.run(db, project.id, gw).state == "READY_FOR_APPROVAL"
    db.refresh(project)
    return project


def _blocked(db: Session, gw: Gateway, data_dir: Path) -> VideoProject:
    project = sent(db, gw, data_dir)
    music_rights(db, project).commercial_use_allowed = False  # licence problem: must be fixed
    db.commit()
    assert preupload.run(db, project.id, gw).state == "BLOCKED"
    db.refresh(project)
    return project


def _pending(db: Session, project: VideoProject) -> ApprovalRequest:
    row = upload_package.open_request(db, project)
    assert row is not None
    return row


def _reauth(client: TestClient, h: dict[str, str]) -> None:
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204


def _decide(client: TestClient, h: dict[str, str], row_id: object, sha: str, **body: Any) -> Any:
    return client.post(
        f"/api/v1/approvals/{row_id}/decision", json={"subject_sha256": sha, **body}, headers=idem(h)
    )


def test_the_owner_approves_exactly_the_package_that_passed(db: Session, env: Env, gw: Gateway) -> None:
    with env.client() as client:
        h = login(client)
        project = _ready(db, gw, _data(client))
        row = _pending(db, project)
        assert row.subject_sha256 == upload_package.package_sha256(db, project)

        page = client.get("/api/v1/approvals", headers=h).json()
        assert page["pending"] >= 1
        mine = [i for i in page["items"] if i["id"] == str(row.id)]
        assert mine and mine[0]["subject_label"] == "Publish to YouTube" and mine[0]["state"] == "PENDING"
        # The Approval Center follows the channel picked in the top bar (owner, 2026-12-28).
        here = client.get(f"/api/v1/approvals?channel_id={project.channel_id}", headers=h).json()
        assert str(row.id) in [i["id"] for i in here["items"]] and here["pending"] >= 1
        elsewhere = client.get(f"/api/v1/approvals?channel_id={uuid.uuid4()}", headers=h).json()
        assert str(row.id) not in [i["id"] for i in elsewhere["items"]]
        assert all(i["channel_id"] is None for i in elsewhere["items"])
        detail = client.get(f"/api/v1/approvals/{row.id}", headers=h).json()
        assert detail["can_decide"] and not detail["stale"] and detail["subject_sha256"] == row.subject_sha256
        assert {a["kind"] for a in detail["audits"]} == set(preupload.ALL)
        pkg = detail["package"]
        assert pkg["title"] and pkg["made_for_kids"] is False and pkg["contains_synthetic_media"] is False
        assert pkg["final_url"].endswith("/download") and pkg["thumbnail_url"].endswith("/download")

        sha = row.subject_sha256
        no_reauth = _decide(client, h, row.id, sha, decision="APPROVE", upload_choices=PRIVATE)
        assert no_reauth.status_code == 403 and no_reauth.json()["code"] == "REAUTH_REQUIRED"
        _reauth(client, h)
        no_choices = _decide(client, h, row.id, sha, decision="APPROVE")
        assert no_choices.status_code == 400
        kids = _decide(
            client, h, row.id, sha, decision="APPROVE", upload_choices={**PRIVATE, "made_for_kids": True}
        )
        assert kids.status_code == 409 and "packaging" in kids.json()["detail"]
        early = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
        too_soon = _decide(
            client, h, row.id, sha, decision="APPROVE", upload_choices={**PRIVATE, "publish_at": early}
        )
        assert too_soon.status_code == 409 and "15 minutes" in too_soon.json()["detail"]

        headers = idem(h)
        body = {"subject_sha256": sha, "decision": "APPROVE", "upload_choices": PRIVATE, "comment": "Good."}
        done = client.post(f"/api/v1/approvals/{row.id}/decision", json=body, headers=headers)
        assert done.status_code == 200, done.text
        again = client.post(f"/api/v1/approvals/{row.id}/decision", json=body, headers=headers)
        assert again.json() == done.json()  # same key → same answer
        out = done.json()
        assert out["approval"]["state"] == "APPROVED" and out["project_state"] == "APPROVED"
        assert out["choices"]["privacy_status"] == "private" and not out["can_decide"]
        twice = _decide(client, h, row.id, sha, decision="APPROVE", upload_choices=PRIVATE)
        assert twice.status_code == 409 and twice.json()["code"] == "NOT_PENDING"

    db.expire_all()
    row = db.get_one(ApprovalRequest, row.id)
    assert row.decided_by is not None and row.payload["upload_choices"]["privacy_status"] == "private"
    log = db.scalar(select(AuditLog).where(AuditLog.action == "approval.approve"))
    assert log is not None and log.details["package_sha256"] == sha
    # Approved: the upload preflight's own checks (I-4/I-5) agree, for exactly this package.
    project = db.get_one(VideoProject, project.id)
    assert upload_package.release_problem(db, project, row) is None


def test_a_changed_package_makes_the_request_stale_and_opens_a_new_one(
    db: Session, env: Env, gw: Gateway
) -> None:
    with env.client() as client:
        h = login(client)
        project = _ready(db, gw, _data(client))
        row = _pending(db, project)
        seo = db.scalars(
            select(SeoPackage).where(SeoPackage.project_id == project.id).order_by(SeoPackage.version.desc())
        ).first()
        assert seo is not None
        seo.selected_title = seo.title_options[1]  # changed outside the approval
        db.commit()
        assert client.get(f"/api/v1/approvals/{row.id}", headers=h).json()["stale"]
        _reauth(client, h)
        stale = _decide(client, h, row.id, row.subject_sha256, decision="APPROVE", upload_choices=PRIVATE)
        assert stale.status_code == 422 and stale.json()["code"] == "APPROVAL_STALE"
    db.expire_all()
    assert db.get_one(ApprovalRequest, row.id).state == "EXPIRED"
    fresh = _pending(db, project)
    assert fresh.id != row.id and fresh.subject_sha256 == upload_package.package_sha256(db, project)


def test_request_changes_and_reject_send_the_video_back_to_packaging(
    db: Session, env: Env, gw: Gateway
) -> None:
    with env.client() as client:
        h = login(client)
        project = _ready(db, gw, _data(client))
        row = _pending(db, project)
        silent = _decide(client, h, row.id, row.subject_sha256, decision="REQUEST_CHANGES")
        assert silent.status_code == 400  # a comment is required
        changes = _decide(
            client, h, row.id, row.subject_sha256, decision="REQUEST_CHANGES", comment="Shorter title."
        )
        assert changes.status_code == 200, changes.text
        assert changes.json()["approval"]["state"] == "CHANGES_REQUESTED"
        assert changes.json()["project_state"] == "PACKAGING"

        # Sent again and passed again: a new request; re-opening the package from packaging expires it.
        user = db.get_one(User, env.owner.id)
        db.expire_all()
        project = db.get_one(VideoProject, project.id)
        pk.submit(db, project, user_id=user.id)
        db.commit()
        assert preupload.run(db, project.id, gw).state == "READY_FOR_APPROVAL"
        second = _pending(db, project)
        pk.reopen(db, project, actor=Actor("OWNER", str(user.id)))
        db.commit()
        db.expire_all()
        assert db.get_one(ApprovalRequest, second.id).state == "EXPIRED"
        assert client.get("/api/v1/approvals", params={"state": "EXPIRED"}, headers=h).json()["items"]


def test_only_a_publisher_may_decide(db: Session, env: Env, gw: Gateway, add_user) -> None:  # type: ignore[no-untyped-def]
    """An Author (Phase 15T T1) makes videos on their channel; an Editor or the Admin decides the upload."""
    author = add_user("author@example.com", "AUTHOR")
    with env.client() as client:
        project = _ready(db, gw, _data(client))
        row = _pending(db, project)
        scope.grant(db, author.id, project.channel_id, by=env.owner.id)
        db.commit()
        h = login(client, "author@example.com")
        assert client.get(f"/api/v1/approvals/{row.id}", headers=h).status_code == 200
        r = _decide(client, h, row.id, row.subject_sha256, decision="REJECT", comment="no")
        assert r.status_code == 403 and r.json()["code"] != "REAUTH_REQUIRED"


# ---------------------------------------------------------------- a blocked video never reaches YouTube
def _connect(db: Session, channel_id: object) -> None:
    """An active channel with a healthy token, so the upload checks reach I-4 (audits)."""
    channel = db.get_one(Channel, channel_id)
    channel.state = "ACTIVE"
    client = OAuthClient(id=uuid7(), label="Desktop", client_id="1-abc.apps.googleusercontent.com")
    db.add(client)
    db.flush()
    db.add(
        OAuthConnection(
            id=uuid7(), channel_id=channel.id, oauth_client_id=client.id, scopes=["youtube.upload"],
            refresh_token_enc=b"x", key_id="master-key-v1", status="ACTIVE", authorized_at=datetime.now(UTC),
        )
    )  # fmt: skip
    db.commit()


def _forged_approval(db: Session, project: VideoProject, owner: uuid.UUID) -> ApprovalRequest:
    """An APPROVED row written straight into the database, as if someone bypassed the Approval Center."""
    row = ApprovalRequest(
        id=uuid7(), channel_id=project.channel_id, subject_type="UPLOAD_PACKAGE", subject_id=project.id,
        subject_sha256=upload_package.package_sha256(db, project), state="APPROVED", requested_by_type="ORCH",
        decided_by=owner, decided_at=datetime.now(UTC), expires_at=datetime.now(UTC) + timedelta(days=1),
    )  # fmt: skip
    db.add(row)
    db.commit()
    return row


def _intent(project: VideoProject, approval: ApprovalRequest, *, is_test: bool = False) -> UploadIntent:
    return UploadIntent(
        channel_id=project.channel_id, project_id=project.id, file_sha256="f" * 64,
        approval_request_id=approval.id, subject_sha256=approval.subject_sha256, format=project.format,
        privacy_status="private", made_for_kids=False, contains_synthetic_media=False, is_test=is_test,
    )  # fmt: skip


def _refused(db: Session, intent: UploadIntent) -> PreflightRefused:
    with pytest.raises(PreflightRefused) as exc:
        preflight(db, intent)
    db.commit()  # the refusal is recorded (audit log, security event, notification)
    return exc.value


def test_a_blocked_video_cannot_be_uploaded_through_any_path(
    db: Session, env: Env, gw: Gateway, tmp_path: Path
) -> None:
    with env.client() as client:
        h = login(client)
        project = _blocked(db, gw, _data(client))
        _connect(db, project.channel_id)
        owner = Actor("OWNER", str(env.owner.id))

        # 1. The Approval Center: no request is open for a blocked package, so there is nothing to approve.
        assert upload_package.open_request(db, project) is None
        rows = client.get("/api/v1/approvals", headers=h).json()["items"]
        assert not [
            r for r in rows if r["subject_id"] == str(project.id) and r["subject_type"] == "UPLOAD_PACKAGE"
        ]

        # 2. The state machine: neither approving nor uploading leaves BLOCKED.
        for event in ("approve_publish", "start_upload"):
            with pytest.raises(engine.TransitionRejected):
                engine.transition(db, PROJECT, project.id, event, actor=owner, payload=PRIVATE)
            db.rollback()

        # 3. A forged approval of exactly this package: the upload checks refuse it (I-4).
        forged = _forged_approval(db, project, env.owner.id)
        refusal = _refused(db, _intent(project, forged))
        assert refusal.code == "REFUSED_AUDIT" and "blocked" in refusal.message

        # 4. Dressed up as a test upload: refused too, only TubeForge's own test project is a test upload.
        assert _refused(db, _intent(project, forged, is_test=True)).code == "REFUSED_AUDIT"

        # 5. The project's state forced to APPROVED behind the orchestrator's back: the failed check still
        #    refuses it.
        db.get_one(VideoProject, project.id).state = "APPROVED"
        db.commit()
        refusal = _refused(db, _intent(project, forged))
        assert refusal.code == "REFUSED_AUDIT" and "copyright" in refusal.message

        # 6. An upload job queued for it anyway: the runner checks again before any byte is sent.
        clip = tmp_path / "final.mp4"
        clip.write_bytes(b"not really a video")
        job = UploadJob(
            id=uuid7(), project_id=project.id, channel_id=project.channel_id, approval_request_id=forged.id,
            file_asset_id=upload_package.contents(db, project)["final_asset_id"],
            file_sha256=hashlib.sha256(clip.read_bytes()).hexdigest(), state="PREFLIGHT",
            privacy_status="private", made_for_kids=False, contains_synthetic_media=False,
            bytes_total=clip.stat().st_size, is_test=False,
        )  # fmt: skip
        db.add(job)
        db.commit()
        finished = run_upload_job(db, None, None, None, job.id, file_path=clip)  # type: ignore[arg-type]
        assert finished.state == "FAILED" and finished.session_uri_enc is None
        assert finished.error_class == "POLICY" and "copyright" in (finished.error_detail or "")
        assert db.get_one(VideoProject, project.id).state == "APPROVED"  # refused, not failed

        security = client.get(
            "/api/v1/security-events", params={"kind": "YOUTUBE_PREFLIGHT_REFUSED"}, headers=h
        )
        assert len(security.json()["items"]) == 4


def test_an_approved_video_is_refused_once_its_package_or_checks_change(
    db: Session, env: Env, gw: Gateway
) -> None:
    with env.client() as client:
        h = login(client)
        project = _ready(db, gw, _data(client))
        _connect(db, project.channel_id)
        row = _pending(db, project)
        _reauth(client, h)
        ok = _decide(client, h, row.id, row.subject_sha256, decision="APPROVE", upload_choices=PRIVATE)
        assert ok.status_code == 200, ok.text
    db.expire_all()
    project = db.get_one(VideoProject, project.id)
    row = db.get_one(ApprovalRequest, row.id)
    assert upload_package.release_problem(db, project, row) is None

    # Another thumbnail chosen after approval: a different package, approve it again.
    chosen = db.get_one(Thumbnail, project.selected_thumbnail_id)
    other = db.scalars(
        select(Thumbnail).where(Thumbnail.project_id == project.id, Thumbnail.id != chosen.id)
    ).first()
    assert other is not None
    project.selected_thumbnail_id = other.id
    db.commit()
    refusal = _refused(db, _intent(project, row))
    assert refusal.code == "REFUSED_AUDIT" and "changed after it was approved" in refusal.message

    # Back to the approved thumbnail, but a check now fails: refused again.
    project.selected_thumbnail_id = chosen.id
    db.commit()
    assert upload_package.release_problem(db, project, row) is None
    base.quality_report(db, project, "FAILED")
    refusal = _refused(db, _intent(project, row))
    assert refusal.code == "REFUSED_AUDIT" and "quality" in refusal.message
