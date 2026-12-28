"""Phase 15T step T3 (ADR-0055): invitations by e-mail.

- The Admin invites a person by Gmail, role and channels: a one-time code, valid 7 days. Nothing is
  e-mailed until the Admin presses Send, and then only from the Admin's working Gmail sender.
- The member's PC turns the code into a reply code (code + this PC's code). The Admin pastes it and
  the PC licence is signed with no PC code typed; the invitation is used up.
- The licence then opens that member's PC (T2), and the licence can be e-mailed on a press too.
"""

from __future__ import annotations

import base64
import email
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from tests.integration.conftest import BASE_URL, OWNER_PASSWORD, Env, login
from tests.integration.test_notify_gmail_flow import Ctx, ctx  # noqa: F401  (the fixture)
from tubeforge.db.ids import uuid7
from tubeforge.db.models import AuditLog, Channel, Invitation
from tubeforge.main import create_app
from tubeforge.team import invite, machine

pytestmark = pytest.mark.integration
MEMBER = "member@gmail.com"
PASSWORD = "a long member pass phrase 7"


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv(machine.ENV_OVERRIDE, "member-pc")
    machine.this_pc.cache_clear()
    yield machine.this_pc("test")
    machine.this_pc.cache_clear()


def _reauth(client: TestClient, h: dict[str, str]) -> None:
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204


def _channel(env: Env, name: str = "Nature Facts") -> str:
    engine = create_engine(env.db_url)
    with Session(engine) as s:
        cid = uuid7()
        s.add(Channel(id=cid, name=name, state="ACTIVE", content_language="en"))
        s.commit()
    engine.dispose()
    return str(cid)


def _mail_text(raw: dict[str, str]) -> tuple[str, str, str]:
    msg = email.message_from_bytes(base64.urlsafe_b64decode(raw["raw"]))
    body = msg.get_payload(decode=True)
    assert isinstance(body, bytes)
    return str(msg["To"]), str(msg["Subject"]), body.decode()


def test_invite_reply_accept_then_the_licence_opens_the_members_pc(
    env: Env,
    ctx: Ctx,  # noqa: F811
    pc: str,
) -> None:
    client, h = ctx.client, ctx.headers
    cid = _channel(env)
    body = {
        "email": MEMBER,
        "display_name": "Bilal",
        "role": "AUTHOR",
        "channel_ids": [cid],
        "licence_days": 90,
    }
    r = client.post("/api/v1/invitations", json=body, headers=h)
    assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
    _reauth(client, h)
    r = client.post("/api/v1/invitations", json=body, headers=h)
    assert r.status_code == 201, r.text
    made = r.json()
    code, inv = made["code"], made["invitation"]
    assert invite.is_code(code) and inv["status"] == "INVITED" and inv["role"] == "AUTHOR"
    assert inv["channels"] == ["Nature Facts"] and inv["sent_at"] is None
    expires = datetime.fromisoformat(inv["expires_at"]) - datetime.fromisoformat(inv["created_at"])
    assert expires == timedelta(days=7)
    assert made["email"]["to"] == MEMBER and code in made["email"]["text"]
    assert "install-team-pc.ps1" in made["email"]["text"] and "Nature Facts" in made["email"]["text"]
    assert ctx.google.mails == []  # nothing is sent on its own

    # No working Gmail yet: Send explains where to connect one, and sends nothing.
    listed = client.get("/api/v1/invitations", headers=h).json()
    assert listed["sender"] is None and "Channels" in listed["sender_problem"]
    nope = client.post(f"/api/v1/invitations/{inv['id']}/send", headers=h).json()
    assert nope["ok"] is False and "Gmail" in nope["message"] and ctx.google.mails == []

    # With the Admin's Gmail connected (and tested), Send goes to the member, not to the Admin.
    assert ctx.save_client().status_code == 200
    assert ctx.connect("owner@gmail.com").status_code == 200
    ctx.google.mails.clear()
    assert client.get("/api/v1/invitations", headers=h).json()["sender"] == "owner@gmail.com"
    sent = client.post(f"/api/v1/invitations/{inv['id']}/send", headers=h).json()
    assert sent["ok"] is True and sent["invitation"]["sent_at"] is not None, sent
    to, subject, text = _mail_text(ctx.google.mails[-1])
    assert to == MEMBER and "invitation" in subject and code in text

    # The member's PC (Team edition) turns the code into a reply code.
    team = TestClient(create_app(env.app_settings.model_copy(update={"edition": "team"})), base_url=BASE_URL)
    with team:
        bad = team.post("/api/v1/team/reply-code", json={"code": "TFI-1234-5678"})
        assert bad.status_code == 422 and bad.json()["code"] == "INVITE_CODE_INVALID"
        rep = team.post("/api/v1/team/reply-code", json={"code": code.lower()})
        assert rep.status_code == 200, rep.text
        reply = rep.json()["reply"]
        assert rep.json()["pc_code"] == pc and reply.startswith("TFR1.")
    admin_side = client.post("/api/v1/team/reply-code", json={"code": code})
    assert admin_side.status_code == 409 and admin_side.json()["code"] == "ADMIN_EDITION"

    # The Admin pastes it: the licence is signed for that PC, and the invitation is used up.
    bad = client.post("/api/v1/invitations/accept", json={"reply": "TFR1.nonsense-here"}, headers=h)
    assert bad.status_code == 422 and bad.json()["code"] == "REPLY_INVALID"
    ok = client.post("/api/v1/invitations/accept", json={"reply": reply}, headers=h)
    assert ok.status_code == 200, ok.text
    accepted = ok.json()
    assert accepted["invitation"]["status"] == "ACCEPTED" and accepted["invitation"]["pc_code"] == pc
    issued = accepted["issued"]
    assert issued["licence"]["pc_code"] == pc and issued["licence"]["role"] == "AUTHOR"
    assert issued["licence"]["channels"] == [{"id": cid, "name": "Nature Facts"}]
    assert accepted["email"]["to"] == MEMBER and issued["token"] in accepted["email"]["text"]
    again = client.post("/api/v1/invitations/accept", json={"reply": reply}, headers=h)
    assert again.status_code == 409 and again.json()["code"] == "INVITATION_ACCEPTED"  # single use

    # The licence can be e-mailed on a press as well.
    lid = issued["licence"]["id"]
    sent = client.post(f"/api/v1/licences/{lid}/send", headers=h).json()
    assert sent["ok"] is True
    to, _, text = _mail_text(ctx.google.mails[-1])
    assert to == MEMBER and issued["token"] in text.replace("\n", "")

    # And it opens the member's PC.
    with team:
        opened = team.post("/api/v1/team/activate", json={"licence": issued["token"], "password": PASSWORD})
        assert opened.status_code == 200, opened.text
        assert opened.json()["licensed"] and opened.json()["licence"]["email"] == MEMBER

    engine = create_engine(env.db_url)
    with Session(engine) as s:
        actions = set(s.scalars(select(AuditLog.action)))
        row = s.scalar(select(Invitation))
        assert row is not None and code.encode() not in row.code_enc  # sealed, not plain
    engine.dispose()
    assert {"invitation.created", "invitation.sent", "invitation.accepted", "licence.sent"} <= actions
    assert code not in json.dumps(client.get("/api/v1/invitations", headers=h).json())


def test_a_new_invitation_replaces_the_open_one_and_ended_ones_do_not_open(env: Env, pc: str) -> None:
    with env.client() as client:
        h = login(client)
        _reauth(client, h)
        body = {"email": MEMBER, "display_name": "Bilal", "role": "EDITOR"}
        first = client.post("/api/v1/invitations", json=body, headers=h).json()
        second = client.post("/api/v1/invitations", json={**body, "role": "SUBSCRIBER"}, headers=h).json()
        items = {i["id"]: i for i in client.get("/api/v1/invitations", headers=h).json()["items"]}
        assert items[first["invitation"]["id"]]["status"] == "CANCELLED"
        assert items[second["invitation"]["id"]]["role"] == "SUBSCRIBER"  # the member's role was updated
        users = client.get("/api/v1/users", headers=h).json()["items"]
        assert [u["role"] for u in users if u["email"] == MEMBER] == ["SUBSCRIBER"]

        old = invite.make_reply(first["code"], pc, "pc")
        r = client.post("/api/v1/invitations/accept", json={"reply": old}, headers=h)
        assert r.status_code == 409 and r.json()["code"] == "INVITATION_CANCELLED"

        engine = create_engine(env.db_url)
        with Session(engine) as s:
            s.execute(update(Invitation).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
            s.commit()
        engine.dispose()
        late = invite.make_reply(second["code"], pc, "pc")
        r = client.post("/api/v1/invitations/accept", json={"reply": late}, headers=h)
        assert r.status_code == 409 and r.json()["code"] == "INVITATION_EXPIRED"
        shown = client.post(f"/api/v1/invitations/{second['invitation']['id']}/show", headers=h)
        assert shown.status_code == 409

        unknown = invite.make_reply(invite.new_code(), pc, "pc")
        r = client.post("/api/v1/invitations/accept", json={"reply": unknown}, headers=h)
        assert r.status_code == 404 and r.json()["code"] == "INVITATION_UNKNOWN"

        admin = client.post("/api/v1/invitations", json={**body, "email": env.owner.email}, headers=h)
        assert admin.status_code == 409 and admin.json()["code"] == "ADMIN_USER"

        third = client.post("/api/v1/invitations", json=body, headers=h).json()
        shown = client.post(f"/api/v1/invitations/{third['invitation']['id']}/show", headers=h)
        assert shown.status_code == 200 and shown.json()["code"] == third["code"]
        cancelled = client.post(f"/api/v1/invitations/{third['invitation']['id']}/cancel", headers=h)
        assert cancelled.json()["status"] == "CANCELLED"


def test_a_team_pc_has_no_invitations(env: Env) -> None:
    app = create_app(env.app_settings.model_copy(update={"edition": "team"}))
    with TestClient(app, base_url=BASE_URL) as team:
        r = team.get("/api/v1/invitations")
        assert r.status_code == 423  # a locked team PC answers nothing but its lock
