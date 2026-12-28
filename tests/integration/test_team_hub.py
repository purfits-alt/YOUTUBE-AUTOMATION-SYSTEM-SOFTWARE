"""Phase 15T step T4 (ADR-0055): the Team hub over Tailscale.

One test database stands in for both PCs (their tables are separate); the hub runs in-process and the
member PC reaches it through a TestClient, at a Tailscale address.

- The Admin turns the hub on (this PC's Tailscale address only). The invitation e-mail then carries it.
- The member PC sends its reply to the hub, signed with its own key. The invitation waits for the
  Admin's press (REPLIED); the owner is notified. Nothing is signed on its own.
- After "Make their licence", the member PC fetches the licence itself, installs it, and checks in:
  the Admin sees last seen and version. A revoke reaches the PC at the next check-in and locks it.
- Signatures, fresh times, Tailscale callers and the 7-day lock are checked on both sides.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from tests.integration.conftest import BASE_URL, OWNER_PASSWORD, Env, login
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Channel, InstalledLicence, Licence, Notification, SystemSettings
from tubeforge.hub_app import create_hub_app
from tubeforge.main import create_app
from tubeforge.secrets import SecretBox, default_store
from tubeforge.team import hub, machine
from tubeforge.team import pc as worker_pc

pytestmark = pytest.mark.integration
MEMBER = "member@gmail.com"
PASSWORD = "a long member pass phrase 7"
TS_IP = "100.101.102.103"


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv(machine.ENV_OVERRIDE, "member-pc")
    machine.this_pc.cache_clear()
    yield machine.this_pc("test")
    machine.this_pc.cache_clear()


@pytest.fixture
def hub_link(env: Env, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """The Admin's hub, in-process; member PCs reach it as if over Tailscale."""
    hub_client = TestClient(
        create_hub_app(env.app_settings, any_caller=True), base_url=f"http://{TS_IP}:8766"
    )
    monkeypatch.setattr(hub, "CLIENT_FACTORY", lambda address: hub.HubClient(address, http=hub_client))
    yield hub_client


def _reauth(client: TestClient, h: dict[str, str]) -> None:
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204


def _admin(env: Env) -> TestClient:
    app = create_app(env.app_settings)
    app.state.tailscale_ip = lambda: TS_IP
    return TestClient(app, base_url=BASE_URL)


def _team(env: Env) -> TestClient:
    return TestClient(create_app(env.app_settings.model_copy(update={"edition": "team"})), base_url=BASE_URL)


def _channel(env: Env) -> str:
    engine = create_engine(env.db_url)
    with Session(engine) as s:
        cid = uuid7()
        s.add(Channel(id=cid, name="Nature Facts", state="ACTIVE", content_language="en"))
        s.commit()
    engine.dispose()
    return str(cid)


def _invite(client: TestClient, h: dict[str, str], cid: str) -> dict[str, Any]:
    body = {
        "email": MEMBER,
        "display_name": "Bilal",
        "role": "AUTHOR",
        "channel_ids": [cid],
        "licence_days": 90,
    }
    r = client.post("/api/v1/invitations", json=body, headers=h)
    assert r.status_code == 201, r.text
    return dict(r.json())


def test_the_hub_way_reply_press_fetch_checkin_then_revoke(env: Env, pc: str, hub_link: TestClient) -> None:
    cid = _channel(env)
    with _admin(env) as admin, _team(env) as team:
        h = login(admin)
        # Settings › Team hub: Tailscale is seen; turning it on needs the password again.
        got = admin.get("/api/v1/team/hub", headers=h).json()
        assert got["enabled"] is False and got["detected"] == TS_IP and got["port"] == 8766
        r = admin.put("/api/v1/team/hub", json={"enabled": True}, headers=h)
        assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
        _reauth(admin, h)
        bad = admin.put("/api/v1/team/hub", json={"enabled": True, "address": "192.168.1.10"}, headers=h)
        assert bad.status_code == 422 and bad.json()["code"] == "HUB_ADDRESS_INVALID"
        on = admin.put("/api/v1/team/hub", json={"enabled": True}, headers=h).json()
        assert on["enabled"] and on["address"] == f"{TS_IP}:8766" and "Tailscale only" in on["message"]
        assert team.get("/api/v1/team/hub").status_code in (401, 423)  # Admin PC only

        made = _invite(admin, h, cid)
        code, inv = made["code"], made["invitation"]
        assert f"{TS_IP}:8766" in made["email"]["text"] and "Send my reply" in made["email"]["text"]

        # The member PC sends its reply to the hub (not to a LAN or internet address).
        no = team.post("/api/v1/team/hub-join", json={"code": code, "hub": "192.168.1.10"})
        assert no.status_code == 422 and no.json()["code"] == "HUB_ADDRESS_INVALID"
        sent = team.post("/api/v1/team/hub-join", json={"code": code, "hub": TS_IP})
        assert sent.status_code == 200, sent.text
        status = sent.json()
        assert status["licensed"] is False and status["hub"]["join"]["status"] == "WAITING"
        assert status["hub"]["join"]["licence"] is None

        # The Admin sees it waiting for their press, and gets a notification. Nothing is signed yet.
        listed = admin.get("/api/v1/invitations", headers=h).json()["items"]
        row = next(i for i in listed if i["id"] == inv["id"])
        assert row["status"] == "REPLIED" and row["pc_code"] == pc and row["licence_id"] is None
        engine = create_engine(env.db_url)
        with Session(engine) as s:
            assert s.scalar(select(Notification).where(Notification.event_type == "team.reply_waiting"))
            assert s.scalar(select(Licence)) is None
        waiting = team.post("/api/v1/team/hub-check").json()
        assert waiting["hub"]["join"]["status"] == "WAITING" and waiting["hub"]["join"]["problem"] is None

        # "Make their licence": signed for the PC that answered, with the hub in it.
        approved = admin.post(f"/api/v1/invitations/{inv['id']}/approve", headers=h)
        assert approved.status_code == 200, approved.text
        issued = approved.json()["issued"]
        assert approved.json()["invitation"]["status"] == "ACCEPTED" and issued["licence"]["pc_code"] == pc
        again = admin.post(f"/api/v1/invitations/{inv['id']}/approve", headers=h)
        assert again.status_code == 409 and again.json()["code"] == "INVITATION_ACCEPTED"

        # The member PC fetches it by itself, installs it, and checks in at once.
        ready = team.post("/api/v1/team/hub-check").json()["hub"]["join"]
        assert ready["status"] == "READY" and ready["licence"] == issued["token"]
        opened = team.post("/api/v1/team/activate", json={"licence": ready["licence"], "password": PASSWORD})
        assert opened.status_code == 200, opened.text
        link = opened.json()["hub"]
        assert opened.json()["licensed"] and link["address"] == f"{TS_IP}:8766" and link["join"] is None
        assert link["last_ok_at"] is not None and link["problem"] is None

        # Users › PC licences: last seen, version and the counts (nothing else).
        users = admin.get("/api/v1/users", headers=h).json()["items"]
        lic_out = next(u for u in users if u["email"] == MEMBER)["licences"][0]
        assert lic_out["last_seen_at"] is not None and lic_out["last_version"]
        assert {"channels", "projects", "uploads_7d", "videos_made"} <= set(lic_out["last_report"])

        # A revoke reaches the PC at its next check-in and locks it; its work stays.
        _reauth(admin, h)
        assert admin.post(f"/api/v1/licences/{issued['licence']['id']}/revoke", headers=h).status_code == 200
        locked = team.post("/api/v1/team/hub-check").json()
        assert locked["licensed"] is False and locked["code"] == "LICENCE_REVOKED"
        with Session(engine) as s:
            installed = s.get(InstalledLicence, 1)
            assert installed is not None and installed.revoked_at is not None
        engine.dispose()


def test_seven_days_without_a_checkin_locks_and_a_good_one_opens_again(
    env: Env, pc: str, hub_link: TestClient
) -> None:
    cid = _channel(env)
    with _admin(env) as admin, _team(env) as team:
        h = login(admin)
        _reauth(admin, h)
        admin.put("/api/v1/team/hub", json={"enabled": True}, headers=h)
        inv = _invite(admin, h, cid)
        team.post("/api/v1/team/hub-join", json={"code": inv["code"], "hub": TS_IP})
        admin.post(f"/api/v1/invitations/{inv['invitation']['id']}/approve", headers=h)
        token = team.post("/api/v1/team/hub-check").json()["hub"]["join"]["licence"]
        assert team.post("/api/v1/team/activate", json={"licence": token, "password": PASSWORD}).json()[
            "licensed"
        ]

        engine = create_engine(env.db_url)
        old = datetime.now(UTC) - timedelta(days=8)
        with Session(engine) as s:
            s.execute(update(InstalledLicence).values(installed_at=old, last_ok_at=old))
            s.execute(update(SystemSettings).values(hub_enabled=False))  # the Admin's hub is off
            s.commit()
        locked = team.get("/api/v1/team/status").json()
        assert locked["licensed"] is False and locked["code"] == "HUB_OFFLINE"
        failed = team.post("/api/v1/team/hub-check").json()
        assert failed["code"] == "HUB_OFFLINE" and "turned the hub off" in failed["hub"]["problem"]
        with Session(engine) as s:
            s.execute(update(SystemSettings).values(hub_enabled=True))
            s.commit()
        back = team.post("/api/v1/team/hub-check").json()
        assert back["licensed"] is True and back["hub"]["problem"] is None
        engine.dispose()


def test_the_hub_refuses_unsigned_stale_and_outside_callers(env: Env, pc: str, hub_link: TestClient) -> None:
    engine = create_engine(env.db_url)
    with Session(engine) as s:
        s.execute(update(SystemSettings).values(hub_enabled=True, hub_address=f"{TS_IP}:8766"))
        s.commit()
    with Session(engine) as s:
        key, public = hub.pc_signer(s, SecretBox(default_store(env.app_settings.env)))
        s.commit()
    now = datetime.now(UTC)
    body = {"reply": "TFR1.x", "pc_key": hub.b64(public), "ts": hub.now_iso(now)}
    unsigned = hub_link.post("/hub/v1/reply", json={**body, "sig": "AAAA"})
    assert unsigned.status_code == 403 and unsigned.json()["code"] == "BAD_SIGNATURE"
    stale = hub_link.post(
        "/hub/v1/reply", json=hub.signed(key, {**body, "ts": hub.now_iso(now - timedelta(hours=1))})
    )
    assert stale.status_code == 409 and stale.json()["code"] == "CLOCK"
    unknown = hub_link.post("/hub/v1/checkin", json=hub.signed(key, {
        "licence_id": str(uuid7()), "pc": pc, "ts": hub.now_iso(now), "pc_key": hub.b64(public),
    }))  # fmt: skip
    assert unknown.status_code == 200 and unknown.json()["status"] == "UNKNOWN"

    # Outside Tailscale (the test client's own address), the real hub answers nothing.
    strict = TestClient(create_hub_app(env.app_settings), base_url=f"http://{TS_IP}:8766")
    outside = strict.post("/hub/v1/ping", json={})
    assert outside.status_code == 403 and outside.json()["code"] == "NOT_TAILSCALE"
    # The hub never serves the dashboard or the API.
    assert hub_link.get("/").status_code == 404 and hub_link.get("/api/v1/team/status").status_code == 404
    with Session(engine) as s:
        assert worker_pc.state(s, env.app_settings).edition == "admin"
    engine.dispose()
