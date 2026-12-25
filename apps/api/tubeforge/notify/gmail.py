"""E-mail alerts through the Gmail API with Google sign-in (ADR-0052).

For owners whose PC or internet provider blocks mail ports 465 and 587 (owner, 2026-12-23:
``SMTPServerDisconnected`` on both). Everything goes over HTTPS instead:

- Sign-in: the owner's own Desktop OAuth client (the one used for YouTube), PKCE, single-use
  ``state`` in ``oauth_pending_flows`` with ``purpose = 'NOTIFY_GMAIL'``, 10-minute TTL.
- Scopes: ``gmail.send`` (send only: TubeForge cannot read, list or delete mail) plus
  ``openid email`` so we know the address to send to. Alerts go to that same Gmail address.
- Hosts: ``oauth2.googleapis.com`` (tokens) and ``gmail.googleapis.com`` (send) only.
- The refresh token, client ID and secret are kept encrypted in the EMAIL row of
  ``notification_targets`` (``mode = 'GMAIL'``). Testing-mode Google apps end the sign-in after
  about 7 days; the dispatcher then stops e-mail and tells the owner in the app (CRITICAL).
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tubeforge.db.models import OAuthClient, OAuthPendingFlow
from tubeforge.notify.senders import ADDRESS, GuardedHttp, SendError, Sent
from tubeforge.secrets import SecretBox, aad
from tubeforge.youtube import oauth
from tubeforge.youtube.errors import ErrorClass, YouTubeApiError

GMAIL_HOST = "gmail.googleapis.com"
SEND_URL = f"https://{GMAIL_HOST}/gmail/v1/users/me/messages/send"
GMAIL_SEND = "https://www.googleapis.com/auth/gmail.send"
EMAIL_SCOPE = "https://www.googleapis.com/auth/userinfo.email"
SCOPES = ("openid", EMAIL_SCOPE, GMAIL_SEND)
PURPOSE = "NOTIFY_GMAIL"
MODE = "GMAIL"
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
TESTING_LIFETIME = timedelta(days=7)
REAUTH = (
    "Google ended the Gmail sign-in (apps in testing mode end it after about 7 days). "
    "Go to Notifications › Channels › E-mail and press Allow Gmail again."
)
API_OFF = (
    "The Gmail API is not turned on in your Google Cloud project. Open console.cloud.google.com › "
    "APIs & Services › Library › Gmail API › Enable, wait a minute, then press Send a test."
)


class GmailFlowError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# ------------------------------------------------------------------------------------------- sign-in
def newest_client(db: Session) -> OAuthClient:
    client = db.scalar(select(OAuthClient).order_by(OAuthClient.created_at.desc(), OAuthClient.id.desc()))
    if client is None:
        raise GmailFlowError(
            "Add your Google OAuth client first (Channels › onboarding), the one you use for YouTube."
        )
    return client


def start(
    db: Session, box: SecretBox, *, user_id: uuid.UUID, redirect: str, now: datetime | None = None
) -> tuple[str, datetime]:
    """Create a pending Gmail sign-in and return (Google consent URL, expiry)."""
    now = now or datetime.now(UTC)
    client = newest_client(db)
    db.execute(delete(OAuthPendingFlow).where(OAuthPendingFlow.expires_at < now))
    state, verifier = oauth.new_state(), oauth.new_verifier()
    sealed = box.seal(
        verifier.encode(),
        purpose="oauth-pkce",
        associated=aad("oauth_pending_flows", "code_verifier_enc", state),
    )
    expires = now + oauth.STATE_TTL
    db.add(
        OAuthPendingFlow(
            state=state,
            code_verifier_enc=sealed.ciphertext,
            key_id=sealed.key_id,
            channel_id=None,
            user_id=user_id,
            purpose=PURPOSE,
            scopes=list(SCOPES),
            created_at=now,
            expires_at=expires,
        )
    )
    db.flush()
    params = {
        "client_id": client.client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": oauth.code_challenge(verifier),
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",  # always return a refresh token
    }
    return f"{oauth.AUTH_URL}?{urlencode(params)}", expires


def id_token_email(id_token: str | None, client_id: str) -> str | None:
    """The verified e-mail address in Google's ID token.

    The token came straight from Google's token endpoint over TLS, so the signature check is not
    needed (OpenID Connect Core §3.1.3.7); issuer, audience and ``email_verified`` are still checked.
    """
    if not id_token or id_token.count(".") != 2:
        return None
    part = id_token.split(".")[1]
    try:
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (ValueError, TypeError):
        return None
    if not isinstance(claims, dict) or claims.get("iss") not in ISSUERS or claims.get("aud") != client_id:
        return None
    email = claims.get("email")
    verified = claims.get("email_verified") in (True, "true")
    return email if isinstance(email, str) and verified and ADDRESS.match(email) else None


def complete(
    db: Session,
    box: SecretBox,
    google: oauth.GoogleOAuth,
    pending: OAuthPendingFlow,
    *,
    code: str | None,
    error: str | None,
    redirect: str,
    now: datetime | None = None,
) -> tuple[uuid.UUID, dict[str, Any]]:
    """Finish "Allow Gmail": returns (user id, EMAIL target config). Consumes the state."""
    now = now or datetime.now(UTC)
    db.delete(pending)  # single use, whatever happens next
    db.flush()
    if pending.expires_at <= now:
        raise GmailFlowError("The sign-in took longer than 10 minutes. Press Allow Gmail again.")
    if error or not code:
        raise GmailFlowError("Google sign-in was cancelled. E-mail was not changed.")
    if pending.user_id is None:
        raise GmailFlowError("This sign-in link is not valid. Start again from TubeForge.")
    client = newest_client(db)
    secret = oauth._client_secret(box, client)
    verifier = box.open(
        pending.code_verifier_enc,
        key_id=pending.key_id,
        purpose="oauth-pkce",
        associated=aad("oauth_pending_flows", "code_verifier_enc", pending.state),
    ).decode()
    try:
        tokens = google.exchange(
            client_id=client.client_id, client_secret=secret, code=code, verifier=verifier, redirect=redirect
        )
    except YouTubeApiError as exc:
        raise GmailFlowError(f"Google did not accept the sign-in ({exc.error_class}). Try again.") from exc
    if GMAIL_SEND not in tokens.scopes:
        _try_revoke(google, tokens.access_token)
        raise GmailFlowError("Please tick the box \u201cSend email on your behalf\u201d, then try again.")
    email = id_token_email(tokens.id_token, client.client_id)
    if email is None:
        _try_revoke(google, tokens.access_token)
        raise GmailFlowError("Google did not tell us your Gmail address. Try again and allow it.")
    if tokens.refresh_token is None:
        raise GmailFlowError("Google did not return a long-lived sign-in. Press Allow Gmail again.")
    _CACHE.put(tokens.refresh_token, tokens.access_token, tokens.expires_in)
    cfg = {
        "mode": MODE,
        "client_id": client.client_id,
        "client_secret": secret or "",
        "refresh_token": tokens.refresh_token,
        "to_addr": email,
        "allowed_at": now.isoformat(),
        "testing": client.publishing_status != "IN_PRODUCTION",
    }
    return pending.user_id, cfg


def _try_revoke(google: oauth.GoogleOAuth, token: str) -> None:
    with contextlib.suppress(YouTubeApiError):
        google.revoke(token)


def revoke(google: oauth.GoogleOAuth, cfg: dict[str, Any]) -> None:
    """Best effort: give the Gmail sign-in back to Google when the owner disconnects e-mail."""
    token = str(cfg.get("refresh_token") or "")
    if token:
        _CACHE.drop(token)
        _try_revoke(google, token)


def expires_hint(cfg: dict[str, Any]) -> datetime | None:
    if not cfg.get("testing"):
        return None
    try:
        return datetime.fromisoformat(str(cfg.get("allowed_at"))) + TESTING_LIFETIME
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------- sending
class _TokenCache:
    """Access tokens in memory only (never stored), keyed by a hash of the refresh token."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tokens: dict[str, tuple[str, float]] = {}

    @staticmethod
    def _key(refresh: str) -> str:
        return hashlib.sha256(refresh.encode()).hexdigest()

    def get(self, refresh: str) -> str | None:
        with self._lock:
            hit = self._tokens.get(self._key(refresh))
        return hit[0] if hit and hit[1] > time.monotonic() + 60 else None

    def put(self, refresh: str, access: str, expires_in: int) -> None:
        with self._lock:
            self._tokens[self._key(refresh)] = (access, time.monotonic() + max(0, expires_in))

    def drop(self, refresh: str) -> None:
        with self._lock:
            self._tokens.pop(self._key(refresh), None)


_CACHE = _TokenCache()


def _reason(data: Any) -> str:
    raw = json.dumps(data) if data is not None else ""
    if "SERVICE_DISABLED" in raw or "accessNotConfigured" in raw:
        return "api_off"
    if "insufficientPermissions" in raw or "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in raw:
        return "scope"
    return ""


def _google_said(status: int, data: Any) -> str:
    """Google's own error words, short and without anything we sent (for the owner to pass on)."""
    parts = [f"HTTP {status}"]
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        if isinstance(err.get("status"), str):
            parts.append(err["status"])
        reasons: list[str] = [
            str(d["reason"])
            for d in [*(err.get("details") or []), *(err.get("errors") or [])]
            if isinstance(d, dict) and isinstance(d.get("reason"), str)
        ]
        if reasons:
            parts.append(reasons[0])
        if isinstance(err.get("message"), str):
            parts.append(err["message"][:200])
    return " · ".join(parts)


class Gmail:
    """Send one plain-text e-mail to the owner's own Gmail address through the Gmail API."""

    def __init__(self, http: GuardedHttp, google: oauth.GoogleOAuth) -> None:
        self._http, self._google = http, google

    def _access(self, cfg: dict[str, Any], *, fresh: bool = False) -> str:
        refresh = str(cfg.get("refresh_token") or "")
        if not refresh:
            raise SendError("Gmail is not allowed yet. Press Allow Gmail.", permanent=True, reauth=True)
        if not fresh and (hit := _CACHE.get(refresh)):
            return hit
        try:
            tokens = self._google.refresh(
                client_id=str(cfg.get("client_id", "")),
                client_secret=str(cfg.get("client_secret") or "") or None,
                refresh_token=refresh,
            )
        except YouTubeApiError as exc:
            if exc.error_class is ErrorClass.AUTH_EXPIRED:
                _CACHE.drop(refresh)
                raise SendError(
                    f"{REAUTH} (Google, renewing the sign-in: {exc.detail})", permanent=True, reauth=True
                ) from exc
            raise SendError(f"Google sign-in did not answer as expected ({exc.detail}).") from exc
        _CACHE.put(refresh, tokens.access_token, tokens.expires_in)
        return tokens.access_token

    def send(self, cfg: dict[str, Any], subject: str, text: str) -> Sent:
        to_addr = str(cfg.get("to_addr") or "")
        if not ADDRESS.match(to_addr):
            raise SendError("No Gmail address is saved. Press Allow Gmail.", permanent=True, reauth=True)
        msg = EmailMessage()
        msg["Subject"] = subject[:200]
        msg["To"] = to_addr  # Gmail fills in From with the signed-in address
        msg.set_content(text)
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        for fresh in (False, True):
            token = self._access(cfg, fresh=fresh)
            status, data, headers = self._http.request(
                "POST",
                SEND_URL,
                body={"raw": raw},
                headers={"Authorization": f"Bearer {token}"},
                what="Gmail",
            )
            if status == 401 and not fresh:
                continue  # the cached token went stale: get a new one once
            break
        if 200 <= status < 300:
            mid = data.get("id") if isinstance(data, dict) else None
            return Sent(str(mid)[:200] if mid is not None else None)
        reason = _reason(data)
        said = _google_said(status, data)
        if reason == "api_off":
            raise SendError(f"{API_OFF} ({said})", permanent=True)
        if status == 401 or reason == "scope":
            raise SendError(
                "Gmail did not accept the sign-in. Press Allow Gmail again and tick every box. "
                f"(Gmail said: {said})",
                permanent=True,
                reauth=True,
            )
        if status == 429:
            value = headers.get("retry-after", "")
            raise SendError(
                "Gmail asked us to slow down (HTTP 429).",
                retry_after=float(value) if value.strip().isdigit() else None,
            )
        if status >= 500:
            raise SendError(f"Gmail had a problem (HTTP {status}); it will be tried again.")
        raise SendError(f"Gmail refused the message ({said}).", permanent=True)
