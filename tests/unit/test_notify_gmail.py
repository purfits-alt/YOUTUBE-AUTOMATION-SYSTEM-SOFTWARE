"""E-mail through the Gmail API with Google sign-in (ADR-0052, ADR-0053): no mail ports needed."""

from __future__ import annotations

import base64
import json
import smtplib
from email import message_from_bytes
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from tubeforge.notify import gmail
from tubeforge.notify.senders import Email, EmailConfig, GuardedHttp, SendError
from tubeforge.youtube.oauth import GoogleOAuth

CLIENT = "1234567890-abcdefghij.apps.googleusercontent.com"
PUBLIC = "142.250.181.10"


def _jwt(claims: dict[str, Any]) -> str:
    def enc(d: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


def test_id_token_email_checks_issuer_audience_and_verified() -> None:
    good = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT,
        "email": "me@gmail.com",
        "email_verified": True,
    }
    assert gmail.id_token_email(_jwt(good), CLIENT) == "me@gmail.com"
    assert gmail.id_token_email(_jwt({**good, "aud": "other"}), CLIENT) is None
    assert gmail.id_token_email(_jwt({**good, "iss": "https://evil.example"}), CLIENT) is None
    assert gmail.id_token_email(_jwt({**good, "email_verified": False}), CLIENT) is None
    assert gmail.id_token_email("not-a-jwt", CLIENT) is None
    assert gmail.id_token_email(None, CLIENT) is None


class Google:
    def __init__(self, refresh_fails: bool = False) -> None:
        self.refresh_fails, self.refreshes = refresh_fails, 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert req.url.host == "oauth2.googleapis.com"
        form = parse_qs(req.content.decode())
        assert form["grant_type"] == ["refresh_token"] and form["client_id"] == [CLIENT]
        self.refreshes += 1
        if self.refresh_fails:
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(200, json={"access_token": f"at-{self.refreshes}", "expires_in": 3599})


def _sender(handler: Any, google: Google) -> gmail.Gmail:
    http = GuardedHttp(
        (gmail.GMAIL_HOST,), transport=httpx.MockTransport(handler), resolver=lambda h, p: [PUBLIC]
    )
    return gmail.Gmail(http, GoogleOAuth(transport=httpx.MockTransport(google)))


def _cfg(refresh: str) -> dict[str, Any]:
    return {
        "mode": "GMAIL",
        "client_id": CLIENT,
        "client_secret": "",
        "refresh_token": refresh,
        "to_addr": "me@gmail.com",
    }


def test_gmail_sends_to_own_address_over_https_and_reuses_the_token() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"id": "m-1"})

    google = Google()
    sender = _sender(handler, google)
    cfg = _cfg("rt-send-test")
    assert sender.send(cfg, "[TubeForge] Test", "hello").provider_message_id == "m-1"
    sender.send(cfg, "[TubeForge] Again", "hello")
    assert google.refreshes == 1  # the access token stays in memory until it expires
    req = seen[0]
    assert str(req.url) == gmail.SEND_URL and req.headers["Authorization"] == "Bearer at-1"
    raw = json.loads(req.content)["raw"]
    msg = message_from_bytes(base64.urlsafe_b64decode(raw))
    assert msg["To"] == "me@gmail.com" and msg["Subject"] == "[TubeForge] Test" and msg["From"] is None


def test_gmail_expired_signin_asks_to_reconnect() -> None:
    sender = _sender(lambda req: httpx.Response(200, json={}), Google(refresh_fails=True))
    with pytest.raises(SendError) as err:
        sender.send(_cfg("rt-expired"), "s", "t")
    assert err.value.reauth and err.value.permanent and "Press Reconnect" in err.value.message
    assert "invalid_grant" in err.value.message  # Google's own reason, for the owner to pass on


def test_gmail_refusing_the_token_shows_what_gmail_said() -> None:
    body = {
        "error": {"code": 401, "status": "UNAUTHENTICATED", "message": "Request had invalid credentials."}
    }
    sender = _sender(lambda req: httpx.Response(401, json=body), Google())
    with pytest.raises(SendError) as err:
        sender.send(_cfg("rt-refused"), "s", "t")
    msg = err.value.message
    assert err.value.reauth and "HTTP 401 · UNAUTHENTICATED · Request had invalid credentials." in msg
    assert "at-" not in msg  # never the token


def test_gmail_api_switched_off_explains_where_to_enable_it() -> None:
    body = {
        "error": {"code": 403, "status": "PERMISSION_DENIED", "details": [{"reason": "SERVICE_DISABLED"}]}
    }
    sender = _sender(lambda req: httpx.Response(403, json=body), Google())
    with pytest.raises(SendError) as err:
        sender.send(_cfg("rt-api-off"), "s", "t")
    assert err.value.permanent and not err.value.reauth and "Gmail API" in err.value.message


def test_service_disabled_names_googles_project_and_warns_on_a_mismatch() -> None:
    said = (
        "HTTP 403 · PERMISSION_DENIED · SERVICE_DISABLED · Gmail API has not been used in project 111 before"
    )
    other = gmail.api_off_message(said, "222")
    assert "project 111" in other and "Warning: 111 is not the project of your Gmail client (222)" in other
    same = gmail.api_off_message(said.replace("111", "222"), "222")
    assert "project 222" in same and "Warning" not in same
    assert "your Google Cloud project" in gmail.api_off_message("HTTP 403", "222")


def test_invalid_client_on_refresh_is_explained_and_does_not_ask_to_reconnect() -> None:
    class BadClient(Google):
        def __call__(self, req: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": "invalid_client"})

    sender = _sender(lambda req: httpx.Response(200, json={}), BadClient())
    with pytest.raises(SendError) as err:
        sender.send(_cfg("rt-bad-client"), "s", "t")
    assert "invalid_client" in err.value.message and "client secret" in err.value.message
    assert err.value.permanent and not err.value.reauth  # fix the client, not the account


def test_missing_scope_on_send_asks_to_tick_the_box() -> None:
    body = {"error": {"code": 403, "errors": [{"reason": "insufficientPermissions"}]}}
    sender = _sender(lambda req: httpx.Response(403, json=body), Google())
    with pytest.raises(SendError) as err:
        sender.send(_cfg("rt-scope"), "s", "t")
    assert err.value.reauth and "Send email on your behalf" in err.value.message


def test_project_number_and_masked_client_id() -> None:
    assert gmail.project_number(CLIENT) == "1234567890"
    assert gmail.project_number("abc-def.apps.googleusercontent.com") is None
    masked = gmail.masked(CLIENT)
    assert masked.startswith("1234567890-abcd") and "efghij" not in masked


def test_gmail_stale_token_is_refreshed_once() -> None:
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.headers["Authorization"])
        return httpx.Response(401 if len(calls) == 1 else 200, json={"id": "m-2"})

    google = Google()
    assert _sender(handler, google).send(_cfg("rt-stale"), "s", "t").provider_message_id == "m-2"
    assert calls == ["Bearer at-1", "Bearer at-2"]


def test_gmail_only_talks_to_gmail_googleapis_com() -> None:
    http = GuardedHttp(("gmail.googleapis.com",), resolver=lambda h, p: [PUBLIC])
    with pytest.raises(SendError):
        http.request("POST", "https://evil.example/send", body={}, what="Gmail")


def test_smtp_cut_before_signin_explains_the_block() -> None:
    class Cut:
        def __init__(self, *args: Any) -> None:
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

    cfg = EmailConfig("smtp.gmail.com", 587, "me@gmail.com", "pw", "me@gmail.com", "me@gmail.com")
    with pytest.raises(SendError) as err:
        Email(Cut).send(cfg, "s", "t")  # type: ignore[arg-type]
    assert "SMTPServerDisconnected" in err.value.message and "Allow Gmail" in err.value.message
    assert "pw" not in err.value.message.split()


def test_invalid_client_message_says_how_to_get_a_new_secret() -> None:
    assert "Add secret" in gmail.INVALID_CLIENT and "GOCSPX-" in gmail.INVALID_CLIENT
