"""Phase 11 step C: the owner accepts a failed final check with a reason (AUDIT_AND_POLICY_SPEC §4), and the
Copyright & Policy Center lists every report (BACKEND_SPECIFICATION §4.12)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import packaging as pk
from tubeforge_auditors import preupload

from tests.integration import test_preupload_audits as base
from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tests.integration.test_preupload_audits import music_rights, reports, sent
from tests.integration.test_storyboard_api import idem
from tubeforge.audit import Actor
from tubeforge.db.models import AuditLog, AuditOverride, Thumbnail, User, VideoProject
from tubeforge.gateway.core import Gateway

pytestmark = pytest.mark.integration


ai, gw = base.ai, base.gw  # fixtures


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


REASON = "My own channel style: the computer voice is the brand, and the facts are mine."


def _blocked_on_originality(db: Session, gw: Gateway, data_dir: Path) -> VideoProject:
    """TTS and nothing of the owner's: only the content check fails (ORIGINALITY_LOW, can be accepted)."""
    project = sent(db, gw, data_dir, value_add=False)
    assert preupload.run(db, project.id, gw).state == "BLOCKED"
    return project


def _reauth(client: TestClient, h: dict[str, str]) -> None:
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204


def test_accepting_low_originality_needs_a_reason_and_the_password_then_moves_on(
    db: Session, env: Env, gw: Gateway
) -> None:
    with env.client() as client:
        h = login(client)
        project = _blocked_on_originality(db, gw, client.app.state.settings.resolved_data_dir)  # type: ignore[attr-defined]
        content = reports(db, project)["CONTENT"]
        url = f"/api/v1/audit-reports/{content.id}/override"
        detail = client.get(f"/api/v1/audit-reports/{content.id}", headers=h).json()
        assert detail["report"]["can_override"] and detail["report"]["result"] == "FAILED"
        assert {f["code"] for f in detail["report"]["findings"]} == {"VALUE_ADD_MISSING", "ORIGINALITY_LOW"}
        assert detail["report"]["findings"][0]["responsible_agent"] == "OWNER" and detail["accepted"] is None

        short = client.post(url, json={"reason": "  fine, really fine  "}, headers=idem(h))
        assert short.status_code == 400, short.text
        no_reauth = client.post(url, json={"reason": REASON}, headers=idem(h))
        assert no_reauth.status_code == 403 and no_reauth.json()["code"] == "REAUTH_REQUIRED"

        _reauth(client, h)
        headers = idem(h)
        done = client.post(url, json={"reason": REASON}, headers=headers)
        assert done.status_code == 200, done.text
        assert done.json()["project_state"] == "READY_FOR_APPROVAL"
        assert done.json()["accepted"]["reason"] == REASON and not done.json()["accepted"]["carried"]
        assert done.json()["report"]["overridden"] and not done.json()["report"]["can_override"]
        again = client.post(url, json={"reason": REASON}, headers=headers)  # same key → same answer
        assert again.status_code == 200 and again.json() == done.json()
        twice = client.post(url, json={"reason": REASON}, headers=idem(h))
        assert twice.status_code == 409

    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "READY_FOR_APPROVAL"
    rows = db.scalars(select(AuditOverride).where(AuditOverride.audit_report_id == content.id)).all()
    assert len(rows) == 1 and rows[0].reason == REASON
    log = db.scalar(select(AuditLog).where(AuditLog.action == "audit.overridden"))
    assert log is not None and log.details["audit_type"] == "CONTENT" and log.details["reason"] == REASON


def test_what_must_be_fixed_cannot_be_accepted(db: Session, env: Env, gw: Gateway) -> None:
    with env.client() as client:
        h = login(client)
        project = sent(db, gw, client.app.state.settings.resolved_data_dir)  # type: ignore[attr-defined]
        music_rights(db, project).commercial_use_allowed = False
        db.commit()
        assert preupload.run(db, project.id, gw).state == "BLOCKED"
        copyright_ = reports(db, project)["COPYRIGHT"]
        _reauth(client, h)
        view = client.get(f"/api/v1/audit-reports/{copyright_.id}", headers=h).json()["report"]
        assert not view["can_override"] and "LICENCE_NONCOMMERCIAL" in view["why_not_override"]
        refused = client.post(
            f"/api/v1/audit-reports/{copyright_.id}/override", json={"reason": REASON}, headers=idem(h)
        )
        assert refused.status_code == 409 and "must be fixed" in refused.json()["detail"]
        passed = reports(db, project)["THUMBNAIL"]
        nothing = client.post(
            f"/api/v1/audit-reports/{passed.id}/override", json={"reason": REASON}, headers=idem(h)
        )
        assert nothing.status_code == 409 and "Only a failed check" in nothing.json()["detail"]
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "BLOCKED"
    assert db.scalar(select(AuditOverride)) is None


def test_two_failed_checks_need_two_decisions_and_an_unchanged_package_is_not_asked_again(
    db: Session, env: Env, gw: Gateway
) -> None:
    with env.client() as client:
        h = login(client)
        project = sent(db, gw, client.app.state.settings.resolved_data_dir, value_add=False)  # type: ignore[attr-defined]
        thumb = db.get_one(Thumbnail, project.selected_thumbnail_id)
        thumb.checks = [{"code": "NUMBERS", "status": "FAIL", "detail": "9,000 is not said in the video."}]
        db.commit()
        assert preupload.run(db, project.id, gw).state == "BLOCKED"
        found = reports(db, project)
        _reauth(client, h)
        first = client.post(
            f"/api/v1/audit-reports/{found['CONTENT'].id}/override", json={"reason": REASON}, headers=idem(h)
        )
        assert first.status_code == 200 and first.json()["project_state"] == "BLOCKED"
        why = "The number is in the description and the pinned comment, so it is not misleading."
        second = client.post(
            f"/api/v1/audit-reports/{found['THUMBNAIL'].id}/override", json={"reason": why}, headers=idem(h)
        )
        assert second.status_code == 200 and second.json()["project_state"] == "READY_FOR_APPROVAL"

        page = client.get("/api/v1/audits", params={"result": "FAILED"}, headers=h).json()
        assert {r["audit_type"] for r in page["items"]} == {"CONTENT", "THUMBNAIL"}
        assert all(r["overridden"] and r["project_title"] for r in page["items"])
        assert page["summary"]["overrides_30d"] == 2 and page["summary"]["blocked"] == 0
        # The Copyright & Policy Center follows the channel picked in the top bar (owner, 2026-12-28).
        here = client.get("/api/v1/audits", params={"channel_id": str(project.channel_id)}, headers=h).json()
        assert here["summary"]["overrides_30d"] == 2 and here["items"]
        away = client.get("/api/v1/audits", params={"channel_id": str(uuid.uuid4())}, headers=h).json()
        assert away["items"] == []
        assert away["summary"] == {"blocked": 0, "warnings_30d": 0, "overrides_30d": 0}
        one = client.get("/api/v1/audits", params={"limit": 1}, headers=h).json()
        assert len(one["items"]) == 1 and one["next_cursor"]
        more = client.get("/api/v1/audits", params={"limit": 1, "cursor": one["next_cursor"]}, headers=h)
        assert more.status_code == 200 and more.json()["items"][0]["id"] != one["items"][0]["id"]

    # Opened again and sent unchanged: the same findings on the same subject stay accepted.
    user = db.scalar(select(User).limit(1))
    assert user is not None
    db.expire_all()
    project = db.get_one(VideoProject, project.id)
    pk.reopen(db, project, actor=Actor("OWNER", str(user.id)))
    pk.submit(db, project, user_id=user.id)
    db.commit()
    outcome = preupload.run(db, project.id, gw)
    assert outcome.state == "READY_FOR_APPROVAL", outcome
    assert {a["kind"] for a in outcome.audits if a["overridden"]} == {"CONTENT", "THUMBNAIL"}
    with env.client() as client:
        h = login(client)
        latest = client.get(f"/api/v1/projects/{project.id}/audits", headers=h).json()
        assert len(latest["latest"]) == 5 and len(latest["history"]) == 9  # quality is written once (A23)
        content = next(a for a in latest["latest"] if a["kind"] == "CONTENT")
        assert content["overridden"] and content["override_reason"] == REASON
        carried = client.get(f"/api/v1/audit-reports/{content['id']}", headers=h).json()["accepted"]
        assert carried["carried"] and carried["by"]


def test_only_the_owner_may_accept(db: Session, env: Env, gw: Gateway, add_user) -> None:  # type: ignore[no-untyped-def]
    add_user("viewer@example.com", "EDITOR")
    with env.client() as client:
        project = _blocked_on_originality(db, gw, client.app.state.settings.resolved_data_dir)  # type: ignore[attr-defined]
        h = login(client, "viewer@example.com")
        report = reports(db, project)["CONTENT"]
        assert client.get("/api/v1/audits", headers=h).status_code == 200
        r = client.post(
            f"/api/v1/audit-reports/{report.id}/override", json={"reason": REASON}, headers=idem(h)
        )
        assert r.status_code == 403 and r.json()["code"] != "REAUTH_REQUIRED"
