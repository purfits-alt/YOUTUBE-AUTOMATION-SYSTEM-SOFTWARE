""" "Allow Gmail" end to end against a fake Google (ADR-0052): sign-in, test e-mail, alerts, and what
happens when Google ends the sign-in."""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.conftest import BASE_URL, Env, login
from tubeforge.api.v1 import notify_settings
from tubeforge.db.models import Notification, NotificationDelivery, OAuthPendingFlow
from tubeforge.db.session import get_engine
from tubeforge.main import create_app
from tubeforge.notifications import notify_owners
from tubeforge.notify import dispatch, gmail, targets
from tubeforge.notify.senders import Email, GuardedHttp, Semrs, Telegram
from tubeforge.secrets import EnvStore, SecretBox
from tubeforge.youtube import oauth

pytestmark = pytest.mark.integration
CLIENT_ID = "123456789-abcdef.apps.googleusercontent.com"
DAY = datetime(2026, 12, 23, 7, 0, tzinfo=UTC)  # 12:00 PKT


def _jwt(claims: dict[str, Any]) -> str:
    def enc(d: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


@dataclass
class FakeGoogle:
    """Token, revoke and Gmail send endpoints."""

    challenges: dict[str, str] = field(default_factory=dict)
    granted: str = " ".join(gmail.SCOPES)
    refresh_fails: bool = False
    api_off: bool = False
    revoked: list[str] = field(default_factory=list)
    mails: list[dict[str, Any]] = field(default_factory=list)
    counter: int = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.googleapis.com" and req.url.path == "/token":
            form = parse_qs(req.content.decode())
            assert form["client_id"] == [CLIENT_ID] and form["client_secret"] == ["s3cret-value"]
            if form["grant_type"] == ["authorization_code"]:
                digest = hashlib.sha256(form["code_verifier"][0].encode()).digest()
                if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() != self.challenges.get(
                    form["code"][0]
                ):
                    return httpx.Response(400, json={"error": "invalid_grant"})
                self.counter += 1
                claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID}
                claims |= {"email": "owner@gmail.com", "email_verified": True}
                return httpx.Response(
                    200,
                    json={
                        "access_token": f"at-{self.counter}",
                        "refresh_token": f"rt-gmail-{uuid.uuid4().hex}",
                        "expires_in": 3599,
                        "scope": self.granted,
                        "id_token": _jwt(claims),
                    },
                )
            if self.refresh_fails:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "at-refreshed", "expires_in": 3599})
        if req.url.path == "/revoke":
            self.revoked.append(parse_qs(req.content.decode())["token"][0])
            return httpx.Response(200)
        if req.url.host == gmail.GMAIL_HOST:
            if self.api_off:
                return httpx.Response(403, json={"error": {"details": [{"reason": "SERVICE_DISABLED"}]}})
            self.mails.append(json.loads(req.content))
            return httpx.Response(200, json={"id": f"m-{len(self.mails)}"})
        return httpx.Response(404)


class _Closable:
    def close(self) -> None:
        return None


@dataclass
class Ctx:
    env: Env
    client: TestClient
    headers: dict[str, str]
    google: FakeGoogle

    def senders(self) -> dispatch.Senders:
        transport = httpx.MockTransport(self.google)
        http = GuardedHttp((gmail.GMAIL_HOST,), transport=transport, resolver=lambda h, p: ["142.250.181.10"])
        none = GuardedHttp(("example.invalid",))
        return dispatch.Senders(
            Telegram(none), Email(), Semrs(none), gmail.Gmail(http, oauth.GoogleOAuth(transport=transport))
        )

    def allow(self, code: str = "code-1") -> httpx.Response:
        r = self.client.post("/api/v1/notification-channels/email/gmail", headers=self.headers)
        assert r.status_code == 200, r.text
        params = parse_qs(urlparse(r.json()["authorization_url"]).query)
        assert params["scope"] == [" ".join(gmail.SCOPES)] and params["prompt"] == ["consent"]
        assert "youtube" not in params["scope"][0]  # least privilege: no YouTube scopes on this sign-in
        self.google.challenges[code] = params["code_challenge"][0]
        fresh = TestClient(self.client.app, base_url=BASE_URL)
        return fresh.get("/oauth/callback", params={"state": params["state"][0], "code": code})


@pytest.fixture
def ctx(env: Env, monkeypatch: pytest.MonkeyPatch) -> Iterator[Ctx]:
    google = FakeGoogle()
    app = create_app(env.app_settings)
    app.state.google_oauth = oauth.GoogleOAuth(transport=httpx.MockTransport(google))
    with TestClient(app, base_url=BASE_URL) as client:
        c = Ctx(env, client, login(client), google)
        monkeypatch.setattr(notify_settings, "SENDERS", lambda: (_Closable(), _Closable(), c.senders()))
        r = client.post(
            "/api/v1/oauth/clients",
            json={"label": "Desktop", "client_id": CLIENT_ID, "client_secret": "s3cret-value"},
            headers={**c.headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r.status_code == 201, r.text
        yield c


def _email_channel(c: Ctx) -> dict[str, Any]:
    chans = c.client.get("/api/v1/notification-settings").json()["channels"]
    return next(ch for ch in chans if ch["channel"] == "EMAIL")


def test_allow_gmail_sends_a_test_and_verifies(ctx: Ctx) -> None:
    page = ctx.allow()
    assert page.status_code == 200 and "Gmail connected" in page.text
    assert len(ctx.google.mails) == 1
    ch = _email_channel(ctx)
    assert ch["verified"] and ch["email_mode"] == "GMAIL" and ch["email_to"] == "owner@gmail.com"
    assert ch["email_signin_ends"] is not None  # testing-mode app: about 7 days
    assert "refresh" not in json.dumps(ch)
    with Session(get_engine(ctx.env.db_url)) as db:
        assert db.scalar(select(OAuthPendingFlow)) is None  # single use
        cfg = targets.read(db, SecretBox(EnvStore()), ctx.env.owner.id, "EMAIL")
        assert cfg and cfg["mode"] == "GMAIL" and cfg["refresh_token"].startswith("rt-gmail-")


def test_state_is_single_use_and_unticked_box_is_refused(ctx: Ctx) -> None:
    ctx.google.granted = "openid " + gmail.EMAIL_SCOPE
    page = ctx.allow()
    assert page.status_code == 400 and "Send email on your behalf" in page.text
    assert _email_channel(ctx)["connected"] is False and ctx.google.revoked == ["at-1"]


def test_api_switched_off_is_saved_but_not_verified(ctx: Ctx) -> None:
    ctx.google.api_off = True
    page = ctx.allow()
    assert page.status_code == 200 and "Gmail API" in page.text
    ch = _email_channel(ctx)
    assert ch["connected"] and not ch["verified"] and "Gmail API" in ch["last_problem"]
    r = ctx.client.post("/api/v1/notification-channels/EMAIL/test", headers=ctx.headers)
    assert r.json()["ok"] is False and "Gmail API" in _email_channel(ctx)["last_problem"]
    ctx.google.api_off = False
    r = ctx.client.post("/api/v1/notification-channels/EMAIL/test", headers=ctx.headers)
    ch = _email_channel(ctx)
    assert r.json()["ok"] is True and ch["verified"] and ch["last_problem"] is None


def test_alerts_go_by_gmail_and_expired_signin_stops_email_and_warns(ctx: Ctx) -> None:
    assert ctx.allow().status_code == 200
    box = SecretBox(EnvStore())
    with Session(get_engine(ctx.env.db_url), expire_on_commit=False) as db:
        for key in ("a", "b"):
            notify_owners(
                db,
                event_type="oauth.revoked",
                severity="CRITICAL",
                title="Video failed",
                body="x",
                dedup_key=key,
                now=DAY,
            )
        db.commit()
        assert dispatch.dispatch_due(db, box, ctx.senders(), DAY)["sent"] == 2
        assert len(ctx.google.mails) == 3  # the test e-mail plus two alerts

        gmail._CACHE._tokens.clear()  # force a refresh
        ctx.google.refresh_fails = True
        notify_owners(
            db,
            event_type="oauth.revoked",
            severity="CRITICAL",
            title="Again",
            body="x",
            dedup_key="c",
            now=DAY,
        )
        db.commit()
        assert dispatch.dispatch_due(db, box, ctx.senders(), DAY)["failed"] == 1
        db.expire_all()
        row = targets.get_row(db, ctx.env.owner.id, "EMAIL")
        assert row is not None and row.verified_at is None
        warn = db.scalar(select(Notification).where(Notification.event_type == "notify.signin_needed"))
        assert warn is not None and warn.severity == "CRITICAL"
        email_rows = db.scalars(
            select(NotificationDelivery).where(
                NotificationDelivery.notification_id == warn.id, NotificationDelivery.channel == "EMAIL"
            )
        ).all()
        assert email_rows == []  # not sent by the channel that just stopped working


def test_disconnect_gives_the_signin_back(ctx: Ctx) -> None:
    assert ctx.allow().status_code == 200
    r = ctx.client.post("/api/v1/notification-channels/EMAIL/disconnect", headers=ctx.headers)
    assert r.status_code == 204
    assert any(t.startswith("rt-gmail-") for t in ctx.google.revoked)
    assert _email_channel(ctx)["connected"] is False
