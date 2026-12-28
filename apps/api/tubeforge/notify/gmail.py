"""E-mail alerts through the Gmail API with Google sign-in (ADR-0052, ADR-0053).

For owners whose PC or internet provider blocks mail ports 465 and 587. Everything goes over HTTPS:

- **Own Google client** (ADR-0053): Gmail alerts use the client saved in ``gmail_clients``
  (entered in Notifications › Channels › E-mail), never YouTube's client. Exactly one is active.
  Its project number is the digits before the first ``-`` of the client ID.
- **Several Gmail accounts**: each row of ``gmail_accounts`` has its own encrypted refresh token
  and the client it was made with. A token made with another client is not used ("Reconnect
  required") and is kept. One account is the sender; alerts go to that account's own address.
  The one exception: invitations and licences to a team member (Phase 15T T3), sent to that
  person only when the Admin presses Send (``api/v1/invitations.py``).
- **Sign-in**: system browser, loopback ``/oauth/callback``, PKCE S256, single-use 10-minute
  ``state`` (``oauth_pending_flows.purpose = 'NOTIFY_GMAIL'``), ``access_type=offline``,
  ``prompt=consent``.
- **Scopes**: ``gmail.send`` only (cannot read, list or delete mail) plus ``openid email``.
- **Hosts**: ``oauth2.googleapis.com`` (tokens) and ``gmail.googleapis.com`` (send) only.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import re
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from tubeforge.db.ids import uuid7
from tubeforge.db.models import GmailAccount, GmailClient, OAuthPendingFlow
from tubeforge.notify import targets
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
WHERE = "Notifications › Channels › E-mail"

NO_CLIENT = f"Enter the Google client for Gmail first ({WHERE} › Google client for Gmail)."
INVALID_CLIENT = (
    "Google does not accept the Gmail client secret (invalid_client): it does not belong to this client ID, "
    "or it was deleted. In console.cloud.google.com › Google Auth Platform › Clients › your Desktop client, "
    "press Add secret and copy the new secret (it starts with GOCSPX-). Then in "
    f"{WHERE} press Change Google client, paste the same client ID and the new secret, and press Save."
)
ACCESS_DENIED = (
    "Google refused the sign-in (access_denied): Cancel was pressed, or this Gmail account is not "
    "on the test users list (Google Cloud › Google Auth Platform › Audience › Test users)."
)
REAUTH = (
    "This Gmail sign-in has expired or was withdrawn (invalid_grant; apps in testing mode end it "
    f"after about 7 days). Press Reconnect next to the account in {WHERE}."
)
SCOPE_MISSING = "Please tick \u201cSend email on your behalf\u201d on Google's screen, then try again."
OTHER_CLIENT = "Made with another Google client. Reconnect required."


class GmailFlowError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# -------------------------------------------------------------------------------------------- client
def project_number(client_id: str) -> str | None:
    """Google client IDs start with the project number: ``<number>-<id>.apps.googleusercontent.com``."""
    head = client_id.split("-", 1)[0]
    return head if head.isdigit() else None


def masked(client_id: str) -> str:
    """The client ID with its middle hidden (it is not a secret, but there is no need to show it all)."""
    head, _, rest = client_id.partition("-")
    return f"{head}-{rest[:4]}…{rest[-len('.apps.googleusercontent.com') - 4 :]}" if rest else client_id


def active_client(db: Session) -> GmailClient | None:
    return db.scalar(select(GmailClient).where(GmailClient.active.is_(True)))


def require_client(db: Session) -> GmailClient:
    client = active_client(db)
    if client is None:
        raise GmailFlowError(NO_CLIENT)
    return client


def _secret_aad(client: GmailClient) -> bytes:
    return aad("gmail_clients", "client_secret_enc", client.id)


def client_secret(box: SecretBox, client: GmailClient) -> str | None:
    if client.client_secret_enc is None or client.key_id is None:
        return None
    return box.open(
        client.client_secret_enc, key_id=client.key_id, purpose="oauth-client", associated=_secret_aad(client)
    ).decode()


def save_client(
    db: Session,
    box: SecretBox,
    *,
    client_id: str,
    secret: str | None,
    gcp_project_id: str | None,
    publishing_status: str = "TESTING",
    now: datetime | None = None,
) -> tuple[GmailClient, int]:
    """Save the Gmail client and make it the active one.

    The same client ID updates the active row (an empty secret keeps the saved one). A new client ID
    becomes active; Gmail accounts made with any other client get "Reconnect required" (kept).
    Returns (client, accounts that now need reconnecting).
    """
    now = now or datetime.now(UTC)
    client_id = client_id.strip()
    secret = (secret or "").strip() or None  # a space or line break copied with it breaks the sign-in
    if secret is not None:
        if any(c.isspace() for c in secret):
            raise GmailFlowError("The client secret has a space in it. Copy it again, without spaces.")
        if "*" in secret or "…" in secret:
            raise GmailFlowError(
                "That is the hidden form of the secret (with * or …). In Google Auth Platform › Clients › "
                "your Desktop client press Add secret, copy the new secret at once, and paste it here."
            )
    if not oauth.CLIENT_ID_RE.match(client_id):
        raise GmailFlowError(
            "That does not look like a Desktop-app OAuth client ID (…apps.googleusercontent.com)."
        )
    current = active_client(db)
    if current is not None and current.client_id == client_id:
        client = current
    else:
        if not secret:
            raise GmailFlowError("Enter the client secret of this OAuth client too.")
        db.execute(update(GmailClient).where(GmailClient.active.is_(True)).values(active=False))
        db.flush()
        client = GmailClient(id=uuid7(), client_id=client_id, active=True, created_at=now)
        db.add(client)
    client.gcp_project_id = gcp_project_id
    client.publishing_status = publishing_status
    client.updated_at = now
    if secret:
        sealed = box.seal(secret.encode(), purpose="oauth-client", associated=_secret_aad(client))
        client.client_secret_enc, client.key_id = sealed.ciphertext, sealed.key_id
    db.flush()
    stale = list(
        db.scalars(
            select(GmailAccount).where(
                GmailAccount.gmail_client_id != client.id, GmailAccount.status == "ACTIVE"
            )
        )
    )
    for account in stale:  # kept, not deleted: they show "Reconnect required"
        account.status, account.last_problem, account.updated_at = "NEEDS_REAUTH", OTHER_CLIENT, now
        account.verified_at = None
    db.flush()
    return client, len(stale)


# ------------------------------------------------------------------------------------------- sign-in
def start(
    db: Session,
    box: SecretBox,
    *,
    user_id: uuid.UUID,
    redirect: str,
    login_hint: str | None = None,
    now: datetime | None = None,
) -> tuple[str, datetime]:
    """Create a pending Gmail sign-in and return (Google consent URL, expiry)."""
    now = now or datetime.now(UTC)
    client = require_client(db)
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
    if login_hint and ADDRESS.match(login_hint):
        params["login_hint"] = login_hint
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
    return email.lower() if isinstance(email, str) and verified and ADDRESS.match(email) else None


def _token_aad(account: GmailAccount) -> bytes:
    return aad("gmail_accounts", "refresh_token_enc", account.id)


def _exchange_problem(exc: YouTubeApiError) -> str:
    if exc.reason == "invalid_client":
        return INVALID_CLIENT
    if exc.reason == "invalid_grant":
        return "The sign-in code was already used or expired (invalid_grant). Press Connect again."
    return f"Google did not accept the sign-in ({exc.detail}). Try again."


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
) -> GmailAccount:
    """Finish a Gmail sign-in: save (or refresh) that account's token. Consumes the state."""
    now = now or datetime.now(UTC)
    db.delete(pending)  # single use, whatever happens next
    db.flush()
    if pending.expires_at <= now:
        raise GmailFlowError("The sign-in took longer than 10 minutes. Press Connect again.")
    if error == "access_denied":
        raise GmailFlowError(ACCESS_DENIED)
    if error or not code:
        raise GmailFlowError(f"Google sign-in did not finish ({error or 'no code'}). Nothing was changed.")
    if pending.user_id is None:
        raise GmailFlowError("This sign-in link is not valid. Start again from TubeForge.")
    client = require_client(db)
    secret = client_secret(box, client)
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
        raise GmailFlowError(_exchange_problem(exc)) from exc
    if GMAIL_SEND not in tokens.scopes:
        _try_revoke(google, tokens.access_token)
        raise GmailFlowError(SCOPE_MISSING)
    email = id_token_email(tokens.id_token, client.client_id)
    if email is None:
        _try_revoke(google, tokens.access_token)
        raise GmailFlowError("Google did not tell us the Gmail address. Try again and allow it.")
    if tokens.refresh_token is None:
        raise GmailFlowError("Google did not return a long-lived sign-in. Press Connect again.")
    account = db.scalar(
        select(GmailAccount).where(GmailAccount.user_id == pending.user_id, GmailAccount.email == email)
    )
    if account is None:
        has_sender = db.scalar(
            select(GmailAccount.id).where(GmailAccount.user_id == pending.user_id, GmailAccount.is_sender)
        )
        account = GmailAccount(
            id=uuid7(),
            user_id=pending.user_id,
            email=email,
            is_sender=has_sender is None,
            refresh_token_enc=b"",
            key_id="",
            connected_at=now,
        )
        db.add(account)
    elif account.refresh_token_enc:
        _try_revoke(google, _open_token(box, account))  # the old sign-in is replaced
    sealed = box.seal(tokens.refresh_token.encode(), purpose="oauth-token", associated=_token_aad(account))
    account.refresh_token_enc, account.key_id = sealed.ciphertext, sealed.key_id
    account.gmail_client_id, account.status = client.id, "ACTIVE"
    account.connected_at, account.updated_at = now, now
    account.verified_at, account.last_problem = None, None
    db.flush()
    _CACHE.put(tokens.refresh_token, tokens.access_token, tokens.expires_in)
    return account


def _open_token(box: SecretBox, account: GmailAccount) -> str:
    return box.open(
        account.refresh_token_enc,
        key_id=account.key_id,
        purpose="oauth-token",
        associated=_token_aad(account),
    ).decode()


def _try_revoke(google: oauth.GoogleOAuth, token: str) -> None:
    with contextlib.suppress(YouTubeApiError):
        google.revoke(token)


# ------------------------------------------------------------------------------------------ accounts
def accounts(db: Session, user_id: uuid.UUID) -> list[GmailAccount]:
    return list(
        db.scalars(select(GmailAccount).where(GmailAccount.user_id == user_id).order_by(GmailAccount.email))
    )


def account_status(account: GmailAccount, client: GmailClient | None) -> str:
    """WORKING · NOT_TESTED · RECONNECT · DISCONNECTED (what the owner sees)."""
    if account.status == "INACTIVE":
        return "DISCONNECTED"
    if account.status != "ACTIVE" or client is None or account.gmail_client_id != client.id:
        return "RECONNECT"
    return "WORKING" if account.verified_at else "NOT_TESTED"


def expires_hint(account: GmailAccount, client: GmailClient | None) -> datetime | None:
    if client is None or client.publishing_status == "IN_PRODUCTION" or account.status != "ACTIVE":
        return None
    return account.connected_at + TESTING_LIFETIME


def config(db: Session, box: SecretBox, account: GmailAccount) -> dict[str, Any]:
    """What the Gmail sender needs. Raises SendError when the account must be reconnected."""
    client = active_client(db)
    if client is None:
        raise SendError(NO_CLIENT, permanent=True)
    if account.status == "INACTIVE":
        raise SendError("This Gmail account is disconnected.", permanent=True)
    if account.gmail_client_id != client.id:
        raise SendError(f"{account.email}: {OTHER_CLIENT}", permanent=True, reauth=True)
    if account.status != "ACTIVE":
        raise SendError(account.last_problem or REAUTH, permanent=True, reauth=True)
    return {
        "mode": MODE,
        "account_id": str(account.id),
        "client_id": client.client_id,
        "client_secret": client_secret(box, client) or "",
        "project_number": project_number(client.client_id) or "",
        "refresh_token": _open_token(box, account),
        "to_addr": account.email,
    }


def sender(db: Session, user_id: uuid.UUID) -> GmailAccount | None:
    return db.scalar(select(GmailAccount).where(GmailAccount.user_id == user_id, GmailAccount.is_sender))


def ready_sender(db: Session, user_id: uuid.UUID) -> GmailAccount | None:
    """The sender account, if it is working (tested, same client, active)."""
    account = sender(db, user_id)
    client = active_client(db)
    return account if account is not None and account_status(account, client) == "WORKING" else None


def set_sender(db: Session, account: GmailAccount) -> None:
    db.execute(
        update(GmailAccount)
        .where(GmailAccount.user_id == account.user_id, GmailAccount.id != account.id)
        .values(is_sender=False)
    )
    db.flush()
    account.is_sender = True
    db.flush()


def mark_reconnect(db: Session, account_id: uuid.UUID, problem: str, now: datetime | None = None) -> None:
    account = db.get(GmailAccount, account_id)
    if account is not None and account.status == "ACTIVE":
        account.status, account.last_problem = "NEEDS_REAUTH", problem[:500]
        account.updated_at = now or datetime.now(UTC)
        db.flush()


def disconnect(db: Session, box: SecretBox, google: oauth.GoogleOAuth, account: GmailAccount) -> None:
    """Give the sign-in back to Google and stop using the account (the row is kept)."""
    if account.refresh_token_enc:
        token = _open_token(box, account)
        _CACHE.drop(token)
        _try_revoke(google, token)
    was_sender = account.is_sender
    account.status, account.is_sender = "INACTIVE", False
    account.verified_at, account.updated_at = None, datetime.now(UTC)
    db.flush()
    if was_sender:
        client = active_client(db)
        other = next(
            (a for a in accounts(db, account.user_id) if account_status(a, client) == "WORKING"), None
        )
        if other is not None:
            set_sender(db, other)


def sync_target(db: Session, box: SecretBox, user_id: uuid.UUID, *, now: datetime | None = None) -> None:
    """Point the E-mail channel at Gmail; it counts as working only while the sender account works.

    A sign-in saved by the earlier one-account version (ADR-0052) is kept, encrypted and unused,
    under ``legacy_inactive`` (owner rule 2026-12-25: mark old tokens inactive, do not delete them).
    """
    old = targets.read(db, box, user_id, "EMAIL") or {}
    cfg: dict[str, Any] = {"mode": MODE}
    if old.get("mode") == MODE and old.get("refresh_token"):
        cfg["legacy_inactive"] = {k: v for k, v in old.items() if k != "mode"}
    elif old.get("legacy_inactive"):
        cfg["legacy_inactive"] = old["legacy_inactive"]
    if old.get("mode") != MODE and old.get("host"):
        cfg["smtp_inactive"] = {k: v for k, v in old.items() if k != "last_problem"}
    elif old.get("smtp_inactive"):
        cfg["smtp_inactive"] = old["smtp_inactive"]
    ready = ready_sender(db, user_id)
    targets.save(db, box, user_id, "EMAIL", cfg, verified_at=(now or datetime.now(UTC)) if ready else None)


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
PROJECT_IN_MESSAGE = re.compile(r"project (\d+)")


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


def api_off_message(said: str, expected: str) -> str:
    """SERVICE_DISABLED: name the project Google means, and warn when it is not the Gmail client's."""
    found = PROJECT_IN_MESSAGE.search(said)
    project = found.group(1) if found else None
    where = f"project {project}" if project else "your Google Cloud project"
    msg = (
        f"The Gmail API is turned off in {where} (SERVICE_DISABLED). In console.cloud.google.com open "
        f"that project › APIs & Services › Library › Gmail API › Enable, wait a few minutes, then press "
        "Send a test."
    )
    if project and expected and project != expected:
        msg += (
            f" Warning: {project} is not the project of your Gmail client ({expected}). "
            f"Check the client ID in {WHERE} › Google client for Gmail."
        )
    return f"{msg} ({said})"


class Gmail:
    """Send one plain-text e-mail to the sender account's own address through the Gmail API."""

    def __init__(self, http: GuardedHttp, google: oauth.GoogleOAuth) -> None:
        self._http, self._google = http, google

    def _access(self, cfg: dict[str, Any], *, fresh: bool = False) -> str:
        refresh = str(cfg.get("refresh_token") or "")
        if not refresh:
            raise SendError("This Gmail account is not connected yet.", permanent=True, reauth=True)
        if not fresh and (hit := _CACHE.get(refresh)):
            return hit
        try:
            tokens = self._google.refresh(
                client_id=str(cfg.get("client_id", "")),
                client_secret=str(cfg.get("client_secret") or "") or None,
                refresh_token=refresh,
            )
        except YouTubeApiError as exc:
            _CACHE.drop(refresh)
            if exc.reason == "invalid_client":
                raise SendError(f"{INVALID_CLIENT} ({exc.detail})", permanent=True) from exc
            if exc.error_class is ErrorClass.AUTH_EXPIRED:
                raise SendError(f"{REAUTH} ({exc.detail})", permanent=True, reauth=True) from exc
            raise SendError(f"Google sign-in did not answer as expected ({exc.detail}).") from exc
        _CACHE.put(refresh, tokens.access_token, tokens.expires_in)
        return tokens.access_token

    def send(self, cfg: dict[str, Any], subject: str, text: str) -> Sent:
        to_addr = str(cfg.get("to_addr") or "")
        if not ADDRESS.match(to_addr):
            raise SendError("No Gmail address is saved for this account.", permanent=True, reauth=True)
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
            raise SendError(api_off_message(said, str(cfg.get("project_number") or "")), permanent=True)
        if reason == "scope":
            raise SendError(
                f"{SCOPE_MISSING} Press Reconnect. (Gmail said: {said})", permanent=True, reauth=True
            )
        if status == 401:
            raise SendError(f"{REAUTH} (Gmail said: {said})", permanent=True, reauth=True)
        if status == 429:
            value = headers.get("retry-after", "")
            raise SendError(
                "Gmail asked us to slow down (HTTP 429).",
                retry_after=float(value) if value.strip().isdigit() else None,
            )
        if status >= 500:
            raise SendError(f"Gmail had a problem (HTTP {status}); it will be tried again.")
        raise SendError(f"Gmail refused the message ({said}).", permanent=True)
