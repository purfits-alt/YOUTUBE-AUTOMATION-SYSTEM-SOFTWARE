"""Phase 15T step T7 (ADR-0055): the owner's demo script, end to end, in one test.

"Invite yourself as an Author on a second PC, install the Team edition with the code, make a video on
a test channel, approve it as Admin, then revoke the user and see the PC lock."

One test database stands in for both PCs and the hub runs in-process, as in test_team_hub.py. The
real try on two PCs and the test channel is the owner's part (docs/TEAM_TEST_T7.md).
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tests.integration.test_client_portal import YTID, _connect, _linked_member, _member_login
from tests.integration.test_team_hub import _admin, _channel, _team, hub_link, pc  # noqa: F401 - fixtures
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Channel, VideoProject
from tubeforge.team import machine
from tubeforge.youtube import oauth

pytestmark = pytest.mark.integration


def _idem(h: dict[str, str]) -> dict[str, str]:
    return {**h, "Idempotency-Key": str(uuid7())}


def _portal(team: TestClient, m: dict[str, str]) -> dict[str, Any]:
    return dict(team.get("/api/v1/team/portal", headers=m).json()["channels"][0])


def test_invite_install_make_approve_then_revoke_locks(
    env: Env,
    pc: str,  # noqa: F811
    hub_link: TestClient,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cid = _channel(env)
    with _admin(env) as admin, _team(env) as team:
        h = login(admin)

        # 1-2. Invite an Author; the member PC replies through the hub and opens with its licence.
        _linked_member(admin, team, h, cid)
        m = _member_login(env, team)
        me = team.get("/api/v1/auth/me", headers=m).json()
        assert me["roles"] == ["AUTHOR"]

        # A worker PC has no admin pages and refuses admin actions.
        assert team.get("/api/v1/users", headers=m).status_code in (403, 409)
        assert team.get("/api/v1/audit-log", headers=m).status_code == 403
        assert team.get("/api/v1/team/channel-requests", headers=m).status_code in (403, 409)

        # 3. Make a video on the channel. Until the Admin approves the channel, nothing can upload.
        made = team.post(
            "/api/v1/projects",
            json={"channel_id": cid, "working_title": "Why forests make their own rain"},
            headers=_idem(m),
        )
        assert made.status_code == 201, made.text
        pid = made.json()["id"]
        assert _portal(team, m)["can_upload"] is False
        _connect(env, cid, [oauth.UPLOAD, oauth.READONLY, oauth.ANALYTICS])
        assert team.post(f"/api/v1/team/portal/{cid}/send", headers=m).status_code == 200
        assert _portal(team, m)["status"] == "PENDING"

        # 4. Approve it as Admin; the member PC learns it at its next check-in.
        req = admin.get("/api/v1/team/channel-requests", params={"status": "PENDING"}, headers=h).json()
        one = req["items"][0]
        assert one["youtube_channel_id"] == YTID
        ok = admin.post(
            f"/api/v1/team/channel-requests/{one['id']}/approve", json={"owner_confirmed": True}, headers=h
        )
        assert ok.status_code == 200, ok.text
        team.post("/api/v1/team/hub-check")
        approved = _portal(team, m)
        assert approved["status"] == "APPROVED" and approved["can_upload"] is True

        # The admin panel shows the person's channel, PC and work.
        profile = admin.get(f"/api/v1/users/{one['user_id']}/portal", headers=h).json()
        assert profile["pc"]["pc_code"] == pc and profile["pc"]["last_seen_at"] is not None
        assert profile["channels"][0]["work"]["made"] >= 1

        # A licence copied to another PC does not open there.
        monkeypatch.setenv(machine.ENV_OVERRIDE, "a-pc-the-folder-was-copied-to")
        machine.this_pc.cache_clear()
        copied = team.get("/api/v1/auth/me", headers=m)
        assert copied.status_code == 423 and copied.json()["code"] == "LICENCE_OTHER_PC"
        monkeypatch.setenv(machine.ENV_OVERRIDE, "member-pc")
        machine.this_pc.cache_clear()
        assert team.get("/api/v1/auth/me", headers=m).status_code == 200

        # 5. Revoke the user: the PC locks at its next check-in; the work stays on it.
        users = admin.get("/api/v1/users", headers=h).json()["items"]
        licence = next(u for u in users if u["id"] == one["user_id"])["licences"][0]
        assert (
            admin.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204
        )
        assert admin.post(f"/api/v1/licences/{licence['id']}/revoke", headers=h).status_code == 200
        locked = team.post("/api/v1/team/hub-check").json()
        assert locked["licensed"] is False and locked["code"] == "LICENCE_REVOKED"
        refused = team.get("/api/v1/auth/me", headers=m)
        assert refused.status_code == 423 and refused.json()["code"] == "LICENCE_REVOKED"
        engine = create_engine(env.db_url)
        with Session(engine) as s:
            assert s.get(VideoProject, pid) is not None
            assert s.scalar(select(Channel.portal_status).where(Channel.id == cid)) == "APPROVED"
        engine.dispose()
