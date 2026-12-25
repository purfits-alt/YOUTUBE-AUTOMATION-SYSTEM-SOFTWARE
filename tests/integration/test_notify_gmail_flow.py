"""Gmail alerts end to end against a fake Google (ADR-0052, ADR-0053).

Covers: the Gmail-only Google client (separate from YouTube's), several Gmail accounts with their
own tokens, choosing the sender, reconnect / disconnect, tokens tied to their client, and the
clear messages for SERVICE_DISABLED, invalid_client, access_denied, invalid_grant and a missing scope.
"""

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
from tubeforge.db.models import GmailAccount, Notification, NotificationDelivery, OAuthPendingFlow
from tubeforge.db.session import get_engine
from tubeforge.main import create_app
from tubeforge.notifications import notify_owners
from tubeforge.notify import dispatch, gmail, targets
from tubeforge.notify.senders import Email, GuardedHttp, Semrs, Telegram
from tubeforge.secrets import EnvStore, SecretBox
from tubeforge.youtube import oauth

pytestmark = pytest.mark.integration
# Fake values only (the repo is public): a "YouTube" client in one project, Gmail clients in others.
YT_CLIENT = "111111111111-youtube.apps.googleusercontent.com"
CLIENT_ID = "222222222222-gmailnew.apps.googleusercontent.com"
OTHER_CLIENT = "333333333333-gmailold.apps.googleusercontent.com"
SECRETS = {CLIENT_ID: "s3cret-value", OTHER_CLIENT: "old-s3cret", YT_CLIENT: "yt-s3cret"}
DAY = datetime(2026, 12, 23, 7, 0, tzinfo=UTC)  # 12:00 PKT


def _jwt(claims: dict[str, Any]) -> str:
    def enc(d: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


@dataclass
class FakeGoogle:
    """Token, revoke and Gmail send endpoints."""

    challenges: dict[str, tuple[str, str]] = field(default_factory=dict)  # code -> (challenge, email)
    granted: str = " ".join(gmail.SCOPES)
    refresh_fails: bool = False
    api_off_project: str | None = None
    revoked: list[str] = field(default_factory=list)
    mails: list[dict[str, Any]] = field(default_factory=list)
    token_clients: list[str] = field(default_factory=list)
    counter: int = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.googleapis.com" and req.url.path == "/token":
            form = parse_qs(req.content.decode())
            cid = form["client_id"][0]
            self.token_clients.append(cid)
            if SECRETS.get(cid) != form.get("client_secret", [""])[0]:
                return httpx.Response(401, json={"error": "invalid_client"})
            if form["grant_type"] == ["authorization_code"]:
                digest = hashlib.sha256(form["code_verifier"][0].encode()).digest()
                challenge, email = self.challenges.get(form["code"][0], ("", ""))
                if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() != challenge:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                self.counter += 1
                claims = {"iss": "https://accounts.google.com", "aud": cid, "email": email}
                claims["email_verified"] = True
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
            return httpx.Response(200, json={"access_token": f"at-refreshed-{cid[:4]}", "expires_in": 3599})
        if req.url.path == "/revoke":
            self.revoked.append(parse_qs(req.content.decode())["token"][0])
            return httpx.Response(200)
        if req.url.host == gmail.GMAIL_HOST:
            if self.api_off_project:
                msg = (
                    f"Gmail API has not been used in project {self.api_off_project} before or it is "
                    "disabled. Enable it by visiting the console."
                )
                body = {
                    "error": {
                        "status": "PERMISSION_DENIED",
                        "message": msg,
                        "details": [{"reason": "SERVICE_DISABLED"}],
                    }
                }
                return httpx.Response(403, json=body)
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

    def save_client(self, client_id: str = CLIENT_ID, secret: str | None = None) -> httpx.Response:
        body = {
            "client_id": client_id,
            "client_secret": SECRETS[client_id] if secret is None else secret,
            "gcp_project_id": "my-gmail-project",
        }
        return self.client.put(
            "/api/v1/notification-channels/email/gmail/client", json=body, headers=self.headers
        )

    def connect(
        self, email: str = "owner@gmail.com", code: str | None = None, account_id: str | None = None
    ) -> httpx.Response:
        code = code or f"code-{uuid.uuid4().hex[:6]}"
        body = {"account_id": account_id} if account_id else None
        r = self.client.post("/api/v1/notification-channels/email/gmail", json=body, headers=self.headers)
        assert r.status_code == 200, r.text
        url = urlparse(r.json()["authorization_url"])
        params = parse_qs(url.query)
        assert params["scope"] == [" ".join(gmail.SCOPES)]
        assert params["prompt"] == ["consent"] and params["access_type"] == ["offline"]
        assert params["code_challenge_method"] == ["S256"] and len(params["state"][0]) >= 43
        assert params["redirect_uri"][0].startswith("http://127.0.0.1:")
        assert "youtube" not in params["scope"][0] and "mail.google.com" not in params["scope"][0]
        self.google.challenges[code] = (params["code_challenge"][0], email)
        fresh = TestClient(self.client.app, base_url=BASE_URL)
        return fresh.get("/oauth/callback", params={"state": params["state"][0], "code": code})

    def gmail(self) -> dict[str, Any]:
        r = self.client.get("/api/v1/notification-channels/email/gmail")
        assert r.status_code == 200, r.text
        data: dict[str, Any] = r.json()
        return data

    def account(self, email: str) -> dict[str, Any]:
        return next(a for a in self.gmail()["accounts"] if a["email"] == email)


@pytest.fixture
def ctx(env: Env, monkeypatch: pytest.MonkeyPatch) -> Iterator[Ctx]:
    google = FakeGoogle()
    app = create_app(env.app_settings)
    app.state.google_oauth = oauth.GoogleOAuth(transport=httpx.MockTransport(google))
    with TestClient(app, base_url=BASE_URL) as client:
        c = Ctx(env, client, login(client), google)
        monkeypatch.setattr(notify_settings, "SENDERS", lambda: (_Closable(), _Closable(), c.senders()))
        # The YouTube sign-in's client (onboarding) is a different project: Gmail must never use it.
        r = client.post(
            "/api/v1/oauth/clients",
            json={"label": "Desktop", "client_id": YT_CLIENT, "client_secret": SECRETS[YT_CLIENT]},
            headers={**c.headers, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert r.status_code == 201, r.text
        yield c


def _email_channel(c: Ctx) -> dict[str, Any]:
    chans = c.client.get("/api/v1/notification-settings").json()["channels"]
    return next(ch for ch in chans if ch["channel"] == "EMAIL")


# ------------------------------------------------------------------------------- the Gmail client
def test_gmail_needs_its_own_client_and_never_uses_youtubes(ctx: Ctx) -> None:
    r = ctx.client.post("/api/v1/notification-channels/email/gmail", headers=ctx.headers)
    assert r.status_code == 409 and "Google client for Gmail" in r.text
    assert ctx.gmail()["client"] is None

    r = ctx.save_client()
    assert r.status_code == 200, r.text
    out = r.json()["gmail"]["client"]
    assert out["project_number"] == "222222222222" and out["has_secret"] is True
    assert out["gcp_project_id"] == "my-gmail-project"
    assert "s3cret" not in r.text and CLIENT_ID not in r.text  # secret never, ID only masked
    assert out["client_id_masked"].startswith("222222222222-")

    assert ctx.connect().status_code == 200
    assert set(ctx.google.token_clients) == {CLIENT_ID}  # YouTube's client was never used
    r = ctx.client.get("/api/v1/oauth/clients")
    assert [c["client_id"] for c in r.json()] == [YT_CLIENT]  # YouTube's setting unchanged


def test_client_needs_a_secret_and_a_desktop_client_id(ctx: Ctx) -> None:
    r = ctx.save_client(secret="")
    assert r.status_code == 422 and "client secret" in r.text
    r = ctx.client.put(
        "/api/v1/notification-channels/email/gmail/client",
        json={"client_id": "not-a-google-client-id-at-all", "client_secret": "x"},
        headers=ctx.headers,
    )
    assert r.status_code == 422
    assert ctx.save_client().status_code == 200
    r = ctx.save_client(secret="")  # same client, empty secret keeps the saved one
    assert r.status_code == 200 and r.json()["gmail"]["client"]["has_secret"] is True


def test_secret_is_trimmed_and_hidden_or_spaced_secrets_are_refused(ctx: Ctx) -> None:
    # Owner 2026-12-25: invalid_client after pasting the secret; a copied line break is now removed.
    assert ctx.save_client(secret=f"  {SECRETS[CLIENT_ID]}\n").status_code == 200
    assert ctx.connect().status_code == 200  # the fake Google accepts only the exact secret
    r = ctx.save_client(OTHER_CLIENT, secret="****abcd")
    assert r.status_code == 422 and "hidden form" in r.text
    r = ctx.save_client(OTHER_CLIENT, secret="GOCSPX-ab cd")
    assert r.status_code == 422 and "space" in r.text


def test_wrong_secret_shows_invalid_client(ctx: Ctx) -> None:
    assert ctx.save_client(secret="wrong-secret").status_code == 200
    page = ctx.connect()
    assert page.status_code == 400 and "invalid_client" in page.text
    assert ctx.gmail()["accounts"] == []


# ---------------------------------------------------------------------------------- the accounts
def test_connect_sends_a_test_and_alerts_go_from_the_sender(ctx: Ctx) -> None:
    assert ctx.save_client().status_code == 200
    page = ctx.connect("owner@gmail.com")
    assert page.status_code == 200 and "Gmail connected" in page.text
    assert len(ctx.google.mails) == 1
    acc = ctx.account("owner@gmail.com")
    assert acc["status"] == "WORKING" and acc["is_sender"] and acc["signin_ends"] is not None
    ch = _email_channel(ctx)
    assert ch["verified"] and ch["email_mode"] == "GMAIL" and ch["email_to"] == "owner@gmail.com"
    assert "rt-gmail" not in json.dumps(ctx.gmail()) and "rt-gmail" not in json.dumps(ch)
    with Session(get_engine(ctx.env.db_url)) as db:
        assert db.scalar(select(OAuthPendingFlow)) is None  # single use
        row = db.scalar(select(GmailAccount))
        assert row is not None and b"rt-gmail" not in row.refresh_token_enc  # encrypted

    box = SecretBox(EnvStore())
    with Session(get_engine(ctx.env.db_url), expire_on_commit=False) as db:
        notify_owners(
            db,
            event_type="oauth.revoked",
            severity="CRITICAL",
            title="Video failed",
            body="x",
            dedup_key="a",
            now=DAY,
        )
        db.commit()
        assert dispatch.dispatch_due(db, box, ctx.senders(), DAY)["sent"] == 1
    assert len(ctx.google.mails) == 2


def test_several_accounts_choose_sender_reconnect_and_disconnect(ctx: Ctx) -> None:
    assert ctx.save_client().status_code == 200
    assert ctx.connect("first@gmail.com").status_code == 200
    assert ctx.connect("second@gmail.com").status_code == 200
    accounts = ctx.gmail()["accounts"]
    assert [a["email"] for a in accounts] == ["first@gmail.com", "second@gmail.com"]
    assert [a["is_sender"] for a in accounts] == [True, False]  # the first one stays the sender

    second = ctx.account("second@gmail.com")
    r = ctx.client.post(
        f"/api/v1/notification-channels/email/gmail/accounts/{second['id']}/sender", headers=ctx.headers
    )
    assert r.status_code == 200 and r.json()["ok"]
    assert _email_channel(ctx)["email_to"] == "second@gmail.com"

    # Reconnect = sign in again for the same address: the same row, a new token, Google prefilled.
    with Session(get_engine(ctx.env.db_url)) as db:
        before = db.scalar(select(GmailAccount).where(GmailAccount.email == "second@gmail.com"))
        assert before is not None
        old_token = before.refresh_token_enc
    r = ctx.client.post(
        "/api/v1/notification-channels/email/gmail",
        json={"account_id": second["id"]},
        headers=ctx.headers,
    )
    assert parse_qs(urlparse(r.json()["authorization_url"]).query)["login_hint"] == ["second@gmail.com"]
    assert ctx.connect("second@gmail.com", account_id=second["id"]).status_code == 200
    with Session(get_engine(ctx.env.db_url)) as db:
        rows = db.scalars(select(GmailAccount).where(GmailAccount.email == "second@gmail.com")).all()
        assert len(rows) == 1 and rows[0].refresh_token_enc != old_token
    assert any(t.startswith("rt-gmail-") for t in ctx.google.revoked)  # the old sign-in was returned

    r = ctx.client.post(
        f"/api/v1/notification-channels/email/gmail/accounts/{second['id']}/disconnect", headers=ctx.headers
    )
    assert r.status_code == 200
    gone = ctx.account("second@gmail.com")
    assert gone["status"] == "DISCONNECTED" and not gone["is_sender"]  # kept, not deleted
    assert ctx.account("first@gmail.com")["is_sender"]  # the working one takes over
    assert _email_channel(ctx)["email_to"] == "first@gmail.com"


def test_new_client_marks_old_tokens_reconnect_required_and_does_not_use_them(ctx: Ctx) -> None:
    assert ctx.save_client(OTHER_CLIENT).status_code == 200
    assert ctx.connect("owner@gmail.com").status_code == 200
    assert _email_channel(ctx)["verified"]

    r = ctx.save_client(CLIENT_ID)
    assert r.status_code == 200 and "need Reconnect" in r.json()["message"]
    acc = ctx.account("owner@gmail.com")
    assert acc["status"] == "RECONNECT" and "Reconnect required" in acc["last_problem"]
    assert r.json()["gmail"]["client"]["project_number"] == "222222222222"
    ch = _email_channel(ctx)
    assert not ch["verified"] and "Reconnect required" in ch["last_problem"]

    ctx.google.token_clients.clear()
    r = ctx.client.post(
        f"/api/v1/notification-channels/email/gmail/accounts/{acc['id']}/test", headers=ctx.headers
    )
    assert r.json()["ok"] is False and "Reconnect required" in r.json()["message"]
    assert ctx.google.token_clients == []  # the old token was not sent anywhere
    with Session(get_engine(ctx.env.db_url)) as db:
        row = db.scalar(select(GmailAccount))
        assert row is not None and row.refresh_token_enc  # kept, not deleted

    assert ctx.connect("owner@gmail.com").status_code == 200
    assert ctx.account("owner@gmail.com")["status"] == "WORKING" and _email_channel(ctx)["verified"]


# ---------------------------------------------------------------------------------- the messages
def test_service_disabled_names_the_project_and_warns_when_it_is_another(ctx: Ctx) -> None:
    assert ctx.save_client().status_code == 200
    ctx.google.api_off_project = "999999999999"
    page = ctx.connect()
    assert page.status_code == 200 and "SERVICE_DISABLED" in page.text
    acc = ctx.account("owner@gmail.com")
    assert acc["status"] == "NOT_TESTED"
    assert "project 999999999999" in acc["last_problem"]
    assert "is not the project of your Gmail client (222222222222)" in acc["last_problem"]

    ctx.google.api_off_project = "222222222222"  # same project: no warning
    r = ctx.client.post("/api/v1/notification-channels/EMAIL/test", headers=ctx.headers)
    assert r.json()["ok"] is False and "project 222222222222" in r.json()["message"]
    assert "Warning" not in r.json()["message"]

    ctx.google.api_off_project = None
    r = ctx.client.post("/api/v1/notification-channels/EMAIL/test", headers=ctx.headers)
    assert r.json()["ok"] is True and _email_channel(ctx)["verified"]


def test_access_denied_and_missing_scope(ctx: Ctx) -> None:
    assert ctx.save_client().status_code == 200
    r = ctx.client.post("/api/v1/notification-channels/email/gmail", headers=ctx.headers)
    state = parse_qs(urlparse(r.json()["authorization_url"]).query)["state"][0]
    page = TestClient(ctx.client.app, base_url=BASE_URL).get(
        "/oauth/callback", params={"state": state, "error": "access_denied"}
    )
    assert page.status_code == 400 and "access_denied" in page.text and "test users" in page.text

    ctx.google.granted = "openid " + gmail.EMAIL_SCOPE
    page = ctx.connect()
    assert page.status_code == 400 and "Send email on your behalf" in page.text
    assert ctx.gmail()["accounts"] == [] and ctx.google.revoked == ["at-1"]


def test_expired_signin_marks_reconnect_and_warns_in_the_app(ctx: Ctx) -> None:
    assert ctx.save_client().status_code == 200
    assert ctx.connect().status_code == 200
    box = SecretBox(EnvStore())
    with Session(get_engine(ctx.env.db_url), expire_on_commit=False) as db:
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
        assert warn is not None and warn.severity == "CRITICAL" and "invalid_grant" in warn.body
        email_rows = db.scalars(
            select(NotificationDelivery).where(
                NotificationDelivery.notification_id == warn.id, NotificationDelivery.channel == "EMAIL"
            )
        ).all()
        assert email_rows == []  # not sent by the channel that just stopped working
    acc = ctx.account("owner@gmail.com")
    assert acc["status"] == "RECONNECT" and "invalid_grant" in acc["last_problem"]


def test_disconnecting_email_returns_every_signin_and_keeps_the_rows(ctx: Ctx) -> None:
    assert ctx.save_client().status_code == 200
    assert ctx.connect("first@gmail.com").status_code == 200
    assert ctx.connect("second@gmail.com").status_code == 200
    r = ctx.client.post("/api/v1/notification-channels/EMAIL/disconnect", headers=ctx.headers)
    assert r.status_code == 204
    assert len([t for t in ctx.google.revoked if t.startswith("rt-gmail-")]) == 2
    assert _email_channel(ctx)["connected"] is False
    assert {a["status"] for a in ctx.gmail()["accounts"]} == {"DISCONNECTED"}


def test_old_single_account_signin_is_kept_but_not_used(ctx: Ctx) -> None:
    """A sign-in saved by the ADR-0052 version (in notification_targets) is kept, unused."""
    box = SecretBox(EnvStore())
    with Session(get_engine(ctx.env.db_url)) as db:
        legacy = {
            "mode": "GMAIL",
            "client_id": OTHER_CLIENT,
            "refresh_token": "rt-legacy",
            "to_addr": "o@gmail.com",
        }
        targets.save(db, box, ctx.env.owner.id, "EMAIL", legacy, verified_at=DAY)
        db.commit()
    r = ctx.client.post("/api/v1/notification-channels/EMAIL/test", headers=ctx.headers)
    assert r.status_code == 409 and "Connect a Gmail account" in r.text
    with Session(get_engine(ctx.env.db_url), expire_on_commit=False) as db:
        notify_owners(
            db, event_type="oauth.revoked", severity="CRITICAL", title="T", body="x", dedup_key="l", now=DAY
        )
        db.commit()
        assert dispatch.dispatch_due(db, box, ctx.senders(), DAY)["failed"] == 1
    assert ctx.google.token_clients == []  # the old token was never sent

    assert ctx.save_client().status_code == 200
    assert ctx.connect("owner@gmail.com").status_code == 200
    with Session(get_engine(ctx.env.db_url)) as db:
        cfg = targets.read(db, box, ctx.env.owner.id, "EMAIL")
        assert cfg is not None and cfg["legacy_inactive"]["refresh_token"] == "rt-legacy"
    assert _email_channel(ctx)["verified"]
