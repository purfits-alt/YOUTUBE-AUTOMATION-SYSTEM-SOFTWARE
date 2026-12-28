"""Phase 15T step T5 (ADR-0055, TEAM_ROLES_PLAN §5): client portals and earnings.

One test database stands in for both PCs, as in test_team_hub.py; the hub runs in-process.

- The member sends a connected channel from Settings › Client portal; it reaches the Admin through the
  hub and the owner is notified. Until approved, no upload leaves the member's PC (I-13).
- The owner approves it only once the channel is connected on the Admin PC with their own sign-in and
  they tick "I am an Owner". The member PC learns it from the signed answer (send or check-in).
- The person's profile shows views, watch time, subscribers and estimated earnings (only with the
  read-only earnings permission), the PC's last check-in and the work its report counts.
- Remove stops it again at the next check-in; earnings are asked for on the Admin PC only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from tests.integration.conftest import Env, login
from tests.integration.test_team_hub import (  # noqa: F401 - fixtures
    MEMBER,
    PASSWORD,
    TS_IP,
    _admin,
    _channel,
    _invite,
    _reauth,
    _team,
    hub_link,
    pc,
)
from tubeforge.auth.passwords import hash_password
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AnalyticsSnapshot,
    Channel,
    ChannelRequest,
    Notification,
    OAuthClient,
    OAuthConnection,
    User,
    UserChannel,
    VideoProject,
)
from tubeforge.youtube import oauth

pytestmark = pytest.mark.integration
YTID = "UCportalTest0123456789ab"


def _connect(env: Env, cid: str, scopes: list[str]) -> None:
    """The channel connected with the owner's own sign-in (as Channels › Add channel does)."""
    engine = create_engine(env.db_url)
    with Session(engine) as s:
        channel = s.get_one(Channel, cid)
        channel.youtube_channel_id, channel.state = YTID, "ACTIVE"
        client = OAuthClient(id=uuid7(), label="Desktop", client_id="1-abc.apps.googleusercontent.com")
        s.add(client)
        s.flush()
        s.add(OAuthConnection(
            id=uuid7(), channel_id=channel.id, oauth_client_id=client.id, scopes=scopes,
            refresh_token_enc=b"x", key_id="master-key-v1", status="ACTIVE", authorized_at=datetime.now(UTC),
        ))  # fmt: skip
        s.add(VideoProject(
            id=uuid7(), channel_id=channel.id, format="LONG", state="PUBLISHED", working_title="One",
            target_duration_s=60, render_profile={},
        ))  # fmt: skip
        s.commit()
    engine.dispose()


def _linked_member(admin: TestClient, team: TestClient, h: dict[str, str], cid: str) -> None:
    _reauth(admin, h)
    admin.put("/api/v1/team/hub", json={"enabled": True}, headers=h)
    inv = _invite(admin, h, cid)
    team.post("/api/v1/team/hub-join", json={"code": inv["code"], "hub": TS_IP})
    admin.post(f"/api/v1/invitations/{inv['invitation']['id']}/approve", headers=h)
    token = team.post("/api/v1/team/hub-check").json()["hub"]["join"]["licence"]
    opened = team.post("/api/v1/team/activate", json={"licence": token, "password": PASSWORD})
    assert opened.json()["licensed"], opened.text


def _member_login(env: Env, team: TestClient) -> dict[str, str]:
    """One database for both PCs: the Admin's invitation already made the member's row, so the member
    PC kept it; give it the member's own password, as their own PC would have."""
    engine = create_engine(env.db_url)
    with Session(engine) as s:
        s.execute(update(User).where(User.email == MEMBER).values(password_hash=hash_password(PASSWORD)))
        s.commit()
    engine.dispose()
    return login(team, MEMBER, PASSWORD)


def test_send_approve_earnings_remove(env: Env, pc: str, hub_link: TestClient) -> None:  # noqa: F811
    cid = _channel(env)
    with _admin(env) as admin, _team(env) as team:
        h = login(admin)
        _linked_member(admin, team, h, cid)
        m = _member_login(env, team)

        # Not connected to YouTube yet: it cannot be sent, and nothing can upload.
        mine = team.get("/api/v1/team/portal", headers=m).json()
        assert mine["linked"] and mine["channels"][0]["status"] == "NOT_SENT"
        assert mine["channels"][0]["can_upload"] is False
        no = team.post(f"/api/v1/team/portal/{cid}/send", headers=m)
        assert no.status_code == 409 and no.json()["code"] == "NOT_CONNECTED"

        _connect(env, cid, [oauth.UPLOAD, oauth.READONLY, oauth.ANALYTICS])
        sent = team.post(f"/api/v1/team/portal/{cid}/send", headers=m)
        assert sent.status_code == 200, sent.text
        assert sent.json()["channels"][0]["status"] == "PENDING"

        # The owner sees it waiting, with a notification, in the person's client portal.
        waiting = admin.get("/api/v1/team/channel-requests", params={"status": "PENDING"}, headers=h).json()
        assert waiting["pending"] == 1
        req = waiting["items"][0]
        assert req["youtube_channel_id"] == YTID and req["title"] == "Nature Facts"
        engine = create_engine(env.db_url)
        with Session(engine) as s:
            assert s.scalar(select(Notification).where(Notification.event_type == "team.channel_waiting"))

        # Approve needs the "I am an Owner" tick.
        tick = admin.post(
            f"/api/v1/team/channel-requests/{req['id']}/approve", json={"owner_confirmed": False}, headers=h
        )
        assert tick.status_code == 422 and tick.json()["code"] == "OWNER_TICK"
        ok = admin.post(
            f"/api/v1/team/channel-requests/{req['id']}/approve", json={"owner_confirmed": True}, headers=h
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["status"] == "APPROVED" and ok.json()["connected_here"]
        with Session(engine) as s:
            assert s.get(UserChannel, (req["user_id"], cid)) is not None

        # The member PC learns it at its next check-in (signed by the Admin key).
        team.post("/api/v1/team/hub-check")
        now_mine = team.get("/api/v1/team/portal", headers=m).json()["channels"][0]
        assert now_mine["status"] == "APPROVED" and now_mine["can_upload"] is True

        # Profile: numbers; no earnings until the owner allows the earnings permission.
        today = datetime.now(UTC).date()
        with Session(engine) as s:
            for back in (1, 2):
                s.add(AnalyticsSnapshot(
                    channel_id=cid, snapshot_date=today - timedelta(days=back), fetched_at=datetime.now(UTC),
                    metrics={"views": 100, "estimatedMinutesWatched": 50, "subscribersGained": 3,
                             "subscribersLost": 1, "estimatedRevenue": 1.25},
                ))  # fmt: skip
            s.commit()
        prof = admin.get(f"/api/v1/users/{req['user_id']}/portal", headers=h).json()
        one = prof["channels"][0]
        assert one["views_28d"] == 200 and one["watch_minutes_28d"] == 100 and one["subscribers_28d"] == 4
        assert one["earnings_allowed"] is False and one["work"] == {"made": 1, "approved": 1, "published": 1}
        assert prof["pc"]["pc_code"] == pc and prof["pc"]["last_seen_at"] is not None
        assert one["earnings_lifetime"] == 2.5 and prof["earnings_lifetime"] == 2.5
        month_start = today.replace(day=1)
        expected = sum(1.25 for back in (1, 2) if today - timedelta(days=back) >= month_start)
        assert one["earnings_month"] == expected and one["earnings_last_day_date"] == str(
            today - timedelta(days=1)
        )
        with Session(engine) as s:
            conn = s.scalar(select(OAuthConnection).where(OAuthConnection.channel_id == cid))
            assert conn is not None
            conn.scopes = [*conn.scopes, oauth.MONETARY]
            s.commit()
        assert admin.get(f"/api/v1/users/{req['user_id']}/portal", headers=h).json()["channels"][0][
            "earnings_allowed"
        ]

        # Earnings are asked for on the Admin PC only.
        refused = team.post(
            f"/api/v1/channels/{cid}/oauth/incremental", json={"features": ["earnings"]},
            headers={**m, "Idempotency-Key": str(uuid7())},
        )  # fmt: skip
        assert refused.status_code == 403 and refused.json()["code"] == "EARNINGS_ADMIN_ONLY"

        # Remove: the member PC stops uploading at its next check-in; the access link goes.
        gone = admin.post(f"/api/v1/team/channel-requests/{req['id']}/remove", headers=h)
        assert gone.status_code == 200 and gone.json()["status"] == "REMOVED"
        team.post("/api/v1/team/hub-check")
        last = team.get("/api/v1/team/portal", headers=m).json()["channels"][0]
        assert last["status"] == "REMOVED" and last["can_upload"] is False
        with Session(engine) as s:
            assert s.get(UserChannel, (req["user_id"], cid)) is None
            row = s.get_one(ChannelRequest, req["id"])
            assert row.decided_by is not None
        # Sending again puts it back in the queue for the owner.
        again = team.post(f"/api/v1/team/portal/{cid}/send", headers=m).json()["channels"][0]
        assert again["status"] == "PENDING"
        engine.dispose()


def test_approve_needs_the_channel_connected_on_the_admin_pc(env: Env, pc: str, hub_link: TestClient) -> None:  # noqa: F811
    cid = _channel(env)
    with _admin(env) as admin, _team(env) as team:
        h = login(admin)
        _linked_member(admin, team, h, cid)
        m = _member_login(env, team)
        _connect(env, cid, [oauth.UPLOAD, oauth.READONLY])
        team.post(f"/api/v1/team/portal/{cid}/send", headers=m)
        req = admin.get("/api/v1/team/channel-requests", headers=h).json()["items"][0]
        engine = create_engine(env.db_url)
        with Session(engine) as s:  # the owner's connection lapsed
            for conn in s.scalars(select(OAuthConnection)):
                conn.status = "NEEDS_REAUTH"
            s.commit()
        engine.dispose()
        first = admin.post(
            f"/api/v1/team/channel-requests/{req['id']}/approve", json={"owner_confirmed": True}, headers=h
        )
        assert first.status_code == 409 and first.json()["code"] == "CONNECT_FIRST"
        assert "Nature Facts" in first.json()["detail"]
        rej = admin.post(f"/api/v1/team/channel-requests/{req['id']}/reject", headers=h)
        assert rej.status_code == 200 and rej.json()["status"] == "REJECTED"
        team.post("/api/v1/team/hub-check")
        assert team.get("/api/v1/team/portal", headers=m).json()["channels"][0]["status"] == "REJECTED"
        # The portal is for team member PCs; the profile is for the Admin PC.
        assert admin.get("/api/v1/team/portal", headers=h).json()["code"] == "ADMIN_EDITION"
