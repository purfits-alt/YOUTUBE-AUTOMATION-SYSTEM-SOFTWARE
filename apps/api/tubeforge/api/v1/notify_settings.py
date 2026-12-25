"""Notification Center settings (Phase 14 step A): channels, the event matrix, quiet hours, deliveries.

Secrets (bot token, mail password, SEMRS key) are written here and never returned. The SEMRS
channel is the owner-approved, send-only exception of ADR-0051 (cs.semrs.com only).
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tubeforge.api.deps import Db, Principal, authenticated, require
from tubeforge.api.errors import ProblemError
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    GmailAccount,
    Notification,
    NotificationDelivery,
    NotificationPreference,
    OAuthPendingFlow,
    SystemSettings,
)
from tubeforge.notify import dispatch, gmail, rules, targets
from tubeforge.notify.senders import (
    SEMRS_HOSTS,
    TELEGRAM_HOST,
    Email,
    EmailConfig,
    GuardedHttp,
    Semrs,
    SendError,
    Telegram,
    email_problem,
)
from tubeforge.secrets import SecretBox
from tubeforge.youtube.oauth import GoogleOAuth, redirect_uri

router = APIRouter(tags=["notifications"])
Manage = Annotated[Principal, Depends(require("settings.manage"))]
Me = Annotated[Principal, Depends(authenticated)]
ChannelName = Literal["TELEGRAM", "EMAIL", "SEMRS"]
DigestName = Literal["NONE", "DAILY", "WEEKLY"]
HHMM = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", examples=["23:00"])]


class NotifyRouteOut(BaseModel):
    channel: ChannelName
    enabled: bool
    digest: DigestName
    custom: bool = Field(description="You changed this; otherwise it is TubeForge's default.")
    locked: bool = Field(description="CRITICAL events always go out at once and cannot be switched off.")


class NotifyEventOut(BaseModel):
    event_type: str
    group: str
    label: str
    severity: Literal["INFO", "WARNING", "CRITICAL"]
    routes: list[NotifyRouteOut]


class NotifyChannelOut(BaseModel):
    channel: ChannelName
    label: str
    connected: bool
    verified: bool
    summary: str | None = Field(description="What it sends to, without secrets.")
    code: str | None = Field(default=None, description="Telegram: the code to send to your bot.")
    start_link: str | None = Field(
        default=None, description="Telegram: opens the bot with the code filled in."
    )
    push_url: str | None = None
    data_url: str | None = None
    daily_summary: bool | None = None
    last_summary: str | None = Field(
        default=None, description="SEMRS: when the last data summary went, and how."
    )
    email_host: str | None = None
    email_port: int | None = None
    email_username: str | None = None
    email_from: str | None = None
    email_to: str | None = None
    last_problem: str | None = Field(
        default=None, description="Why the last test did not go through (while not working yet)."
    )
    email_mode: Literal["SMTP", "GMAIL"] | None = Field(
        default=None, description="E-mail: your mail server (SMTP) or Gmail sign-in (ADR-0052)."
    )
    email_signin_ends: datetime | None = Field(
        default=None, description="Gmail sign-in in testing mode: about when Google will end it."
    )


class NotifyQuietOut(BaseModel):
    start: str
    end: str
    timezone: str


class NotifySettingsOut(BaseModel):
    quiet_hours: NotifyQuietOut
    digest_time: str
    channels: list[NotifyChannelOut]
    events: list[NotifyEventOut]


class NotifyQuietIn(BaseModel):
    start: HHMM
    end: HHMM


class NotifyPreferenceIn(BaseModel):
    event_type: str = Field(max_length=100)
    channel: ChannelName
    enabled: bool
    digest: DigestName = "NONE"


class NotifyPreferencesIn(BaseModel):
    items: list[NotifyPreferenceIn] = Field(max_length=500)
    reset: bool = Field(default=False, description="Go back to TubeForge's defaults first.")


class NotifyTelegramIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class NotifyEmailIn(BaseModel):
    host: str = Field(max_length=253)
    port: int = Field(ge=1, le=65535)
    username: str = Field(default="", max_length=254)
    password: str | None = Field(default=None, max_length=500, description="Empty keeps the saved one.")
    from_addr: str = Field(max_length=254)
    to_addr: str = Field(max_length=254)


class NotifyGmailStartIn(BaseModel):
    account_id: uuid.UUID | None = Field(
        default=None, description="Reconnect this account (Google opens with its address filled in)."
    )


class NotifyGmailStartOut(BaseModel):
    authorization_url: str
    expires_at: datetime


class NotifyGmailClientIn(BaseModel):
    client_id: str = Field(min_length=20, max_length=200, description="Desktop-app OAuth client ID.")
    client_secret: str | None = Field(
        default=None, max_length=500, description="Write-only. Empty keeps the saved one (same client)."
    )
    gcp_project_id: str | None = Field(default=None, max_length=100, examples=["my-project-id"])
    publishing_status: Literal["TESTING", "IN_PRODUCTION"] = "TESTING"


class NotifyGmailClientOut(BaseModel):
    client_id_masked: str = Field(
        description="The client ID with its middle hidden. The secret is never shown."
    )
    project_number: str | None = Field(description="The digits at the start of the client ID.")
    gcp_project_id: str | None
    publishing_status: Literal["TESTING", "IN_PRODUCTION"]
    has_secret: bool
    updated_at: datetime


class NotifyGmailAccountOut(BaseModel):
    id: uuid.UUID
    email: str
    status: Literal["WORKING", "NOT_TESTED", "RECONNECT", "DISCONNECTED"]
    is_sender: bool
    last_problem: str | None
    connected_at: datetime
    verified_at: datetime | None
    signin_ends: datetime | None = Field(description="Testing mode: about when Google ends the sign-in.")


class NotifyGmailOut(BaseModel):
    client: NotifyGmailClientOut | None = Field(description="The Google client used for Gmail alerts only.")
    youtube_client_separate: bool = Field(
        default=True, description="Gmail alerts never use the YouTube sign-in's client (ADR-0053)."
    )
    accounts: list[NotifyGmailAccountOut]
    scopes: list[str]
    redirect_uri: str


class NotifyGmailResultOut(BaseModel):
    ok: bool
    message: str
    gmail: NotifyGmailOut


class NotifySemrsIn(BaseModel):
    push_url: str = Field(max_length=500)
    data_url: str | None = Field(default=None, max_length=500)
    key: str | None = Field(default=None, max_length=500, description="Empty keeps the saved one.")
    daily_summary: bool = False


class NotifyResultOut(BaseModel):
    ok: bool
    message: str
    channel: NotifyChannelOut


class NotifyDeliveryOut(BaseModel):
    id: uuid.UUID
    channel: str
    state: str
    attempts: int
    last_error: str | None
    sent_at: datetime | None
    next_attempt_at: datetime | None
    title: str
    event_type: str
    severity: str
    created_at: datetime


class NotifyDeliveriesOut(BaseModel):
    items: list[NotifyDeliveryOut]


# ------------------------------------------------------------------------------------- helpers
def _box(request: Request) -> SecretBox:
    box: SecretBox = request.app.state.secret_box
    return box


def _hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def _mask(addr: str) -> str:
    return rules.clean(addr)


def _channel_out(db: Session, box: SecretBox, user_id: uuid.UUID, ch: ChannelName) -> NotifyChannelOut:
    row = targets.get_row(db, user_id, ch)
    out = NotifyChannelOut(
        channel=ch,
        label=rules.CHANNEL_LABELS[ch],
        connected=row is not None,
        verified=bool(row and row.verified_at),
        summary=None,
    )
    if row is None:
        return out
    cfg = targets.load(box, row)
    problem = cfg.get("last_problem")
    out.last_problem = str(problem) if problem and not row.verified_at else None
    if ch == "TELEGRAM":
        bot = str(cfg.get("bot") or "")
        out.summary = f"@{bot}" + (
            " · linked to your chat" if cfg.get("chat_id") else " · waiting for your code"
        )
        if not row.verified_at:
            out.code = str(cfg.get("code") or "")
            out.start_link = f"https://t.me/{bot}?start={out.code}"
    elif ch == "EMAIL" and cfg.get("mode") == gmail.MODE:
        out.email_mode = "GMAIL"
        sender, client = gmail.sender(db, user_id), gmail.active_client(db)
        if sender is None:
            out.summary = "Gmail: no sender chosen yet"
            if not row.verified_at:
                out.last_problem = "Connect a Gmail account below."
        else:
            out.email_to = sender.email
            out.email_signin_ends = gmail.expires_hint(sender, client)
            out.summary = f"Gmail → {_mask(sender.email)}"
            if not row.verified_at:
                out.last_problem = sender.last_problem or (
                    gmail.OTHER_CLIENT
                    if gmail.account_status(sender, client) == "RECONNECT"
                    else "Press Send a test."
                )
    elif ch == "EMAIL":
        out.email_mode = "SMTP"
        out.email_host, out.email_port = str(cfg.get("host", "")), int(cfg.get("port", 587))
        out.email_username = str(cfg.get("username", ""))
        out.email_from, out.email_to = str(cfg.get("from_addr", "")), str(cfg.get("to_addr", ""))
        out.summary = f"{out.email_host}:{out.email_port} → {_mask(out.email_to)}"
    else:
        out.push_url, out.data_url = str(cfg.get("push_url") or ""), cfg.get("data_url") or None
        out.daily_summary = bool(cfg.get("daily_summary"))
        out.summary = out.push_url
        settings = db.get(SystemSettings, 1)
        last = (settings.settings or {}).get("semrs_summary") if settings else None
        if isinstance(last, dict):
            out.last_summary = f"{last.get('day')}: {last.get('outcome')}"
    return out


def _settings_out(db: Session, box: SecretBox, user_id: uuid.UUID) -> NotifySettingsOut:
    q = dispatch.quiet(db)
    prefs = dispatch.preferences(db, user_id)
    events = []
    for e in rules.CATALOGUE:
        routes = []
        for ch in rules.EXTERNAL:
            r = rules.route(e.event_type, e.severity, ch, prefs)
            routes.append(
                NotifyRouteOut(
                    channel=ch,
                    enabled=r.enabled,
                    digest=r.digest,
                    custom=(e.event_type, ch) in prefs,
                    locked=e.severity == "CRITICAL",
                )
            )
        events.append(
            NotifyEventOut(
                event_type=e.event_type, group=e.group, label=e.label, severity=e.severity, routes=routes
            )
        )
    return NotifySettingsOut(
        quiet_hours=NotifyQuietOut(start=_hhmm(q.start), end=_hhmm(q.end), timezone=q.tz),
        digest_time=_hhmm(rules.DIGEST_HOUR),
        channels=[_channel_out(db, box, user_id, ch) for ch in rules.EXTERNAL],
        events=events,
    )


def _audit(
    db: Session, p: Principal, action: str, channel: str, details: dict[str, Any] | None = None
) -> None:
    from tubeforge.audit import record

    record(
        db,
        actor=p.actor,
        action=action,
        entity_type="notification_channel",
        entity_id=channel,
        details=details or {},
    )


class _Closer:
    def __init__(self, *items: GuardedHttp | GoogleOAuth) -> None:
        self._items = items

    def close(self) -> None:
        for item in self._items:
            item.close()


def _senders() -> tuple[GuardedHttp, _Closer, dispatch.Senders]:
    tg, sm, gm = GuardedHttp((TELEGRAM_HOST,)), GuardedHttp(SEMRS_HOSTS), GuardedHttp((gmail.GMAIL_HOST,))
    google = GoogleOAuth()
    senders = dispatch.Senders(Telegram(tg), Email(), Semrs(sm), gmail.Gmail(gm, google))
    return tg, _Closer(sm, gm, google), senders


SENDERS = _senders  # replaced in tests


def _test_send(channel: str, cfg: dict[str, Any]) -> tuple[bool, str]:
    label = rules.CHANNEL_LABELS[channel]  # type: ignore[index]
    text = rules.message(
        "INFO", f"Test message — {label} works", "You will get TubeForge alerts here.", "/notifications"
    )
    payload = {"source": "tubeforge", "kind": "test", "created_at": datetime.now(UTC).isoformat()}
    tg, sm, senders = SENDERS()
    try:
        dispatch.deliver(
            senders, channel, cfg, subject="[TubeForge] Test message", text=text, payload=payload
        )
        return True, f"A test message was sent to {label}."
    except SendError as exc:
        return False, rules.clean(exc.message)
    finally:
        tg.close()
        sm.close()


# ----------------------------------------------------------------------------------- endpoints
@router.get("/notification-settings", response_model=NotifySettingsOut)
def get_settings(request: Request, db: Db, p: Manage) -> NotifySettingsOut:
    return _settings_out(db, _box(request), p.user.id)


@router.put("/notification-settings/quiet-hours", response_model=NotifySettingsOut)
def set_quiet_hours(body: NotifyQuietIn, request: Request, db: Db, p: Manage) -> NotifySettingsOut:
    row = db.get_one(SystemSettings, 1)
    before = {"start": _hhmm(row.quiet_hours_start), "end": _hhmm(row.quiet_hours_end)}
    row.quiet_hours_start = time.fromisoformat(body.start)
    row.quiet_hours_end = time.fromisoformat(body.end)
    from tubeforge.audit import record

    record(
        db,
        actor=p.actor,
        action="settings.quiet_hours",
        entity_type="system_settings",
        entity_id="1",
        before=before,
        after=body.model_dump(),
    )
    db.commit()
    return _settings_out(db, _box(request), p.user.id)


@router.put("/notification-settings/preferences", response_model=NotifySettingsOut)
def set_preferences(body: NotifyPreferencesIn, request: Request, db: Db, p: Manage) -> NotifySettingsOut:
    if body.reset:
        for old in db.scalars(
            select(NotificationPreference).where(NotificationPreference.user_id == p.user.id)
        ):
            db.delete(old)
        db.flush()
    for it in body.items:
        info = rules.EVENTS.get(it.event_type)
        if info is None:
            raise ProblemError(
                422, "NOTIFY_EVENT", "Unknown event", f"{it.event_type} is not a TubeForge event."
            )
        if info.severity == "CRITICAL":
            continue  # always on, at once (NOTIFICATION_SPEC §2)
        row = db.scalar(
            select(NotificationPreference).where(
                NotificationPreference.user_id == p.user.id,
                NotificationPreference.event_type == it.event_type,
                NotificationPreference.channel == it.channel,
            )
        )
        if row is None:
            row = NotificationPreference(
                id=uuid7(),
                user_id=p.user.id,
                event_type=it.event_type,
                channel=it.channel,
                enabled=it.enabled,
            )
            db.add(row)
        row.enabled, row.digest = it.enabled, it.digest
    _audit(db, p, "notify.preferences", "ALL", {"changed": len(body.items), "reset": body.reset})
    db.commit()
    return _settings_out(db, _box(request), p.user.id)


@router.post("/notification-channels/telegram/connect", response_model=NotifyResultOut)
def telegram_connect(body: NotifyTelegramIn, request: Request, db: Db, p: Manage) -> NotifyResultOut:
    """Step 1: check the token with Telegram and show the code to send to the bot."""
    from tubeforge.audit import security_event

    box, token = _box(request), body.token.strip()
    if not Telegram.valid_token(token):
        raise ProblemError(
            422,
            "TELEGRAM_TOKEN",
            "Not a bot token",
            "Paste the token @BotFather gave you; it looks like 123456789:AA…",
        )
    tg, sm, senders = SENDERS()
    try:
        bot = senders.telegram.bot_username(token)
    except SendError as exc:
        raise ProblemError(
            422, "TELEGRAM_TOKEN", "Telegram refused the token", rules.clean(exc.message)
        ) from exc
    finally:
        tg.close()
        sm.close()
    code = "TF" + secrets.token_hex(4).upper()
    targets.save(db, box, p.user.id, "TELEGRAM", {"token": token, "bot": bot, "code": code}, verified_at=None)
    _audit(db, p, "notify.channel_connected", "TELEGRAM", {"bot": bot, "step": "token"})
    security_event(db, "NOTIFY_SECRET_SET", "INFO", user_id=p.user.id, details={"channel": "TELEGRAM"})
    db.commit()
    return NotifyResultOut(
        ok=True,
        message=f"Now open @{bot} in Telegram and send it: /start {code}",
        channel=_channel_out(db, box, p.user.id, "TELEGRAM"),
    )


@router.post("/notification-channels/telegram/verify", response_model=NotifyResultOut)
def telegram_verify(request: Request, db: Db, p: Manage) -> NotifyResultOut:
    """Step 2: find your chat by the code you sent to the bot, then send a welcome message."""
    box = _box(request)
    cfg = targets.read(db, box, p.user.id, "TELEGRAM")
    if cfg is None:
        raise ProblemError(409, "TELEGRAM_NOT_SET", "Bot not added", "Paste your bot token first.")
    tg, sm, senders = SENDERS()
    try:
        chat_id = senders.telegram.find_chat(str(cfg["token"]), str(cfg.get("code", "")))
    except SendError as exc:
        return NotifyResultOut(
            ok=False, message=rules.clean(exc.message), channel=_channel_out(db, box, p.user.id, "TELEGRAM")
        )
    finally:
        tg.close()
        sm.close()
    if chat_id is None:
        return NotifyResultOut(
            ok=False,
            message=f"No message with the code yet. Send /start {cfg.get('code')} to "
            f"@{cfg.get('bot')} in Telegram, then press Check again.",
            channel=_channel_out(db, box, p.user.id, "TELEGRAM"),
        )
    cfg = {**cfg, "chat_id": chat_id}
    targets.save(db, box, p.user.id, "TELEGRAM", cfg, verified_at=datetime.now(UTC))
    _audit(db, p, "notify.channel_verified", "TELEGRAM")
    db.commit()
    ok, msg = _test_send("TELEGRAM", cfg)
    welcome = " Links in messages open TubeForge on this PC only (127.0.0.1)."
    return NotifyResultOut(
        ok=ok,
        message=(f"Telegram is linked. {msg}{welcome}" if ok else msg),
        channel=_channel_out(db, box, p.user.id, "TELEGRAM"),
    )


@router.post("/notification-channels/email", response_model=NotifyResultOut)
def email_save(body: NotifyEmailIn, request: Request, db: Db, p: Manage) -> NotifyResultOut:
    """Save your mail account and send a test e-mail; e-mail is used only after the test works."""
    from tubeforge.audit import security_event

    box = _box(request)
    old = targets.read(db, box, p.user.id, "EMAIL") or {}
    if old.get("mode") == gmail.MODE:
        old = old.get("smtp_inactive") or {}  # back from Gmail: Gmail accounts stay as they are
    password = body.password if body.password else str(old.get("password", ""))
    cfg = {
        "host": body.host.strip(),
        "port": body.port,
        "username": body.username.strip(),
        "password": password,
        "from_addr": body.from_addr.strip(),
        "to_addr": body.to_addr.strip(),
    }
    problem = email_problem(EmailConfig(**cfg))  # type: ignore[arg-type]
    if problem:
        raise ProblemError(422, "EMAIL_SETTINGS", "Check the mail settings", problem)
    targets.save(db, box, p.user.id, "EMAIL", cfg, verified_at=None)
    _audit(db, p, "notify.channel_connected", "EMAIL", {"host": cfg["host"], "port": body.port})
    if body.password:
        security_event(db, "NOTIFY_SECRET_SET", "INFO", user_id=p.user.id, details={"channel": "EMAIL"})
    db.commit()
    return _verify_by_test(db, box, p, "EMAIL", cfg)


# ------------------------------------------------------------------- Gmail (ADR-0052, ADR-0053)
def _gmail_out(db: Session, request: Request, user_id: uuid.UUID) -> NotifyGmailOut:
    client = gmail.active_client(db)
    return NotifyGmailOut(
        client=None
        if client is None
        else NotifyGmailClientOut(
            client_id_masked=gmail.masked(client.client_id),
            project_number=gmail.project_number(client.client_id),
            gcp_project_id=client.gcp_project_id,
            publishing_status=client.publishing_status,
            has_secret=client.client_secret_enc is not None,
            updated_at=client.updated_at,
        ),
        accounts=[
            NotifyGmailAccountOut(
                id=a.id,
                email=a.email,
                status=gmail.account_status(a, client),
                is_sender=a.is_sender,
                last_problem=a.last_problem
                or (gmail.OTHER_CLIENT if gmail.account_status(a, client) == "RECONNECT" else None),
                connected_at=a.connected_at,
                verified_at=a.verified_at,
                signin_ends=gmail.expires_hint(a, client),
            )
            for a in gmail.accounts(db, user_id)
        ],
        scopes=list(gmail.SCOPES),
        redirect_uri=redirect_uri(request.app.state.settings.port),
    )


def _account(db: Session, user_id: uuid.UUID, account_id: uuid.UUID) -> GmailAccount:
    account = db.get(GmailAccount, account_id)
    if account is None or account.user_id != user_id:
        raise ProblemError(404, "NOT_FOUND", "Not found", "That Gmail account is not connected here.")
    return account


def _gmail_test(db: Session, box: SecretBox, account: GmailAccount) -> tuple[bool, str]:
    """Send a test e-mail from (and to) this account; remember the outcome on the account."""
    now = datetime.now(UTC)
    text = rules.message(
        "INFO", "Test message — Gmail works", "You will get TubeForge alerts here.", "/notifications"
    )
    tg, closer, senders = SENDERS()
    try:
        cfg = gmail.config(db, box, account)
        dispatch.deliver(senders, "EMAIL", cfg, subject="[TubeForge] Test message", text=text, payload={})
    except SendError as exc:
        msg = rules.clean(exc.message)
        account.last_problem, account.verified_at, account.updated_at = msg[:1000], None, now
        if exc.reauth and account.status == "ACTIVE":
            account.status = "NEEDS_REAUTH"
        db.flush()
        return False, msg
    finally:
        tg.close()
        closer.close()
    account.last_problem, account.verified_at, account.updated_at = None, now, now
    db.flush()
    return True, f"A test e-mail was sent to {_mask(account.email)}. Check that inbox."


@router.get("/notification-channels/email/gmail", response_model=NotifyGmailOut)
def gmail_get(request: Request, db: Db, p: Manage) -> NotifyGmailOut:
    """The Google client for Gmail alerts (no secret) and each connected Gmail account's status."""
    return _gmail_out(db, request, p.user.id)


@router.put("/notification-channels/email/gmail/client", response_model=NotifyGmailResultOut)
def gmail_client_save(body: NotifyGmailClientIn, request: Request, db: Db, p: Manage) -> NotifyGmailResultOut:
    """Save the Google OAuth client used only for Gmail alerts (YouTube's sign-in is not changed).

    A different client ID becomes the active one; Gmail accounts connected with another client
    show "Reconnect required" (kept, not deleted). The secret is stored encrypted and never returned.
    """
    from tubeforge.audit import security_event

    box = _box(request)
    try:
        client, stale = gmail.save_client(
            db,
            box,
            client_id=body.client_id,
            secret=body.client_secret or None,
            gcp_project_id=(body.gcp_project_id or "").strip() or None,
            publishing_status=body.publishing_status,
        )
    except gmail.GmailFlowError as exc:
        raise ProblemError(422, "GMAIL_CLIENT", "Check the Google client", exc.message) from exc
    if targets.read(db, box, p.user.id, "EMAIL") is not None:
        cfg = targets.read(db, box, p.user.id, "EMAIL") or {}
        if cfg.get("mode") == gmail.MODE:
            gmail.sync_target(db, box, p.user.id)
    _audit(
        db,
        p,
        "notify.gmail_client_saved",
        "EMAIL",
        {"project_number": gmail.project_number(client.client_id), "reconnect_needed": stale},
    )
    if body.client_secret:
        security_event(db, "NOTIFY_SECRET_SET", "INFO", user_id=p.user.id, details={"channel": "EMAIL"})
    db.commit()
    msg = f"Saved. Gmail alerts now use project {gmail.project_number(client.client_id) or '?'}."
    if stale:
        msg += f" {stale} Gmail account(s) made with the old client need Reconnect."
    return NotifyGmailResultOut(ok=True, message=msg, gmail=_gmail_out(db, request, p.user.id))


@router.post("/notification-channels/email/gmail", response_model=NotifyGmailStartOut)
def gmail_start(
    request: Request, db: Db, p: Manage, body: NotifyGmailStartIn | None = None
) -> NotifyGmailStartOut:
    """Connect (or reconnect) a Gmail account for e-mail alerts: send only, no mail ports
    (ADR-0052, ADR-0053). Open the returned address; Google sends you back to TubeForge."""
    hint = None
    if body is not None and body.account_id is not None:
        hint = _account(db, p.user.id, body.account_id).email
    try:
        url, expires = gmail.start(
            db,
            _box(request),
            user_id=p.user.id,
            redirect=redirect_uri(request.app.state.settings.port),
            login_hint=hint,
        )
    except gmail.GmailFlowError as exc:
        raise ProblemError(409, "NO_GMAIL_CLIENT", "Google client for Gmail needed", exc.message) from exc
    _audit(db, p, "notify.gmail_signin_started", "EMAIL")
    db.commit()
    return NotifyGmailStartOut(authorization_url=url, expires_at=expires)


def gmail_callback(
    request: Request, db: Session, pending: OAuthPendingFlow, code: str | None, error: str | None
) -> tuple[int, str, str]:
    """Google came back from a Gmail sign-in (called by ``/oauth/callback``): save, then send a test.

    Returns (HTTP status, title, message) for the small page the browser shows.
    """
    from tubeforge.audit import SYSTEM, record, security_event

    box = _box(request)
    try:
        account = gmail.complete(
            db,
            box,
            request.app.state.google_oauth,
            pending,
            code=code,
            error=error,
            redirect=redirect_uri(request.app.state.settings.port),
        )
    except gmail.GmailFlowError as exc:
        db.commit()  # the state is used up either way
        return 400, "Gmail not connected", exc.message
    record(
        db,
        actor=SYSTEM,
        action="notify.gmail_account_connected",
        entity_type="notification_channel",
        entity_id="EMAIL",
        details={"account_id": str(account.id), "user_id": str(account.user_id)},
    )
    security_event(db, "NOTIFY_SECRET_SET", "INFO", user_id=account.user_id, details={"channel": "EMAIL"})
    db.commit()
    ok, msg = _gmail_test(db, box, account)
    gmail.sync_target(db, box, account.user_id)
    db.commit()
    if not ok:
        return 200, "Gmail connected, test not sent", f"{msg} Alerts are not sent from it until a test works."
    return 200, "Gmail connected", msg


@router.post(
    "/notification-channels/email/gmail/accounts/{account_id}/test", response_model=NotifyGmailResultOut
)
def gmail_account_test(account_id: uuid.UUID, request: Request, db: Db, p: Manage) -> NotifyGmailResultOut:
    """Send a test e-mail from this Gmail account to itself."""
    box = _box(request)
    account = _account(db, p.user.id, account_id)
    ok, msg = _gmail_test(db, box, account)
    if account.is_sender:
        gmail.sync_target(db, box, p.user.id)
    db.commit()
    return NotifyGmailResultOut(ok=ok, message=msg, gmail=_gmail_out(db, request, p.user.id))


@router.post(
    "/notification-channels/email/gmail/accounts/{account_id}/sender", response_model=NotifyGmailResultOut
)
def gmail_account_sender(account_id: uuid.UUID, request: Request, db: Db, p: Manage) -> NotifyGmailResultOut:
    """Send e-mail alerts from (and to) this Gmail account."""
    box = _box(request)
    account = _account(db, p.user.id, account_id)
    if account.status == "INACTIVE":
        raise ProblemError(409, "GMAIL_DISCONNECTED", "Disconnected", "Reconnect this account first.")
    gmail.set_sender(db, account)
    gmail.sync_target(db, box, p.user.id)
    _audit(db, p, "notify.gmail_sender_chosen", "EMAIL", {"account_id": str(account.id)})
    db.commit()
    status = gmail.account_status(account, gmail.active_client(db))
    msg = f"Alerts will be sent from {_mask(account.email)}."
    if status != "WORKING":
        msg += " Press Send a test (or Reconnect) first: alerts start after a test works."
    return NotifyGmailResultOut(ok=status == "WORKING", message=msg, gmail=_gmail_out(db, request, p.user.id))


@router.post(
    "/notification-channels/email/gmail/accounts/{account_id}/disconnect", response_model=NotifyGmailResultOut
)
def gmail_account_disconnect(
    account_id: uuid.UUID, request: Request, db: Db, p: Manage
) -> NotifyGmailResultOut:
    """Give this account's sign-in back to Google and stop using it (it stays listed as Disconnected)."""
    box = _box(request)
    account = _account(db, p.user.id, account_id)
    gmail.disconnect(db, box, request.app.state.google_oauth, account)
    cfg = targets.read(db, box, p.user.id, "EMAIL") or {}
    if cfg.get("mode") == gmail.MODE:
        gmail.sync_target(db, box, p.user.id)
    _audit(db, p, "notify.gmail_account_disconnected", "EMAIL", {"account_id": str(account.id)})
    db.commit()
    return NotifyGmailResultOut(
        ok=True,
        message=f"{_mask(account.email)} is disconnected.",
        gmail=_gmail_out(db, request, p.user.id),
    )


@router.post("/notification-channels/semrs", response_model=NotifyResultOut)
def semrs_save(body: NotifySemrsIn, request: Request, db: Db, p: Manage) -> NotifyResultOut:
    """Save the SEMRS push address (cs.semrs.com only, ADR-0051) and send a test push."""
    from tubeforge.audit import security_event

    box = _box(request)
    for url in (body.push_url, body.data_url):
        problem = Semrs.url_problem(url.strip()) if url else None
        if problem:
            raise ProblemError(422, "SEMRS_URL", "Address not allowed", problem)
    if body.daily_summary and not body.data_url:
        raise ProblemError(
            422,
            "SEMRS_URL",
            "Data center address needed",
            "Paste the data center address to send the daily summary numbers.",
        )
    old = targets.read(db, box, p.user.id, "SEMRS") or {}
    cfg = {
        "push_url": body.push_url.strip(),
        "data_url": (body.data_url or "").strip() or None,
        "key": body.key if body.key else str(old.get("key", "")),
        "daily_summary": body.daily_summary,
    }
    targets.save(db, box, p.user.id, "SEMRS", cfg, verified_at=None)
    _audit(
        db,
        p,
        "notify.channel_connected",
        "SEMRS",
        {"push_url": cfg["push_url"], "data_url": cfg["data_url"], "daily_summary": body.daily_summary},
    )
    if body.key:
        security_event(db, "NOTIFY_SECRET_SET", "INFO", user_id=p.user.id, details={"channel": "SEMRS"})
    db.commit()
    return _verify_by_test(db, box, p, "SEMRS", cfg)


def _verify_by_test(
    db: Session, box: SecretBox, p: Principal, ch: ChannelName, cfg: dict[str, Any]
) -> NotifyResultOut:
    ok, msg = _test_send(ch, cfg)
    row = targets.get_row(db, p.user.id, ch)
    if ok:
        cfg.pop("last_problem", None)
        targets.save(db, box, p.user.id, ch, cfg, verified_at=datetime.now(UTC))
        _audit(db, p, "notify.channel_verified", ch)
        db.commit()
    else:
        # Keep the reason on the card, so it can be read after the pop-up message is gone.
        targets.save(
            db, box, p.user.id, ch, {**cfg, "last_problem": msg}, verified_at=row.verified_at if row else None
        )
        db.commit()
        msg = f"Saved, but the test did not go through: {msg} Messages are not sent until a test works."
    return NotifyResultOut(ok=ok, message=msg, channel=_channel_out(db, box, p.user.id, ch))


@router.post("/notification-channels/{channel}/test", response_model=NotifyResultOut)
def test_channel(channel: ChannelName, request: Request, db: Db, p: Manage) -> NotifyResultOut:
    box = _box(request)
    cfg = targets.read(db, box, p.user.id, channel)
    if cfg is None:
        raise ProblemError(
            409, "NOTIFY_NOT_SET", "Not set up", f"Set up {rules.CHANNEL_LABELS[channel]} first."
        )
    if channel == "TELEGRAM" and not cfg.get("chat_id"):
        raise ProblemError(
            409, "TELEGRAM_NOT_LINKED", "Not linked yet", "Send the code to your bot, then Check."
        )
    if channel == "TELEGRAM":
        ok, msg = _test_send(channel, cfg)
        return NotifyResultOut(ok=ok, message=msg, channel=_channel_out(db, box, p.user.id, channel))
    if channel == "EMAIL" and cfg.get("mode") == gmail.MODE:
        sender = gmail.sender(db, p.user.id)
        if sender is None:
            raise ProblemError(409, "NOTIFY_NOT_SET", "No sender", "Connect a Gmail account first.")
        ok, msg = _gmail_test(db, box, sender)
        gmail.sync_target(db, box, p.user.id)
        db.commit()
        return NotifyResultOut(ok=ok, message=msg, channel=_channel_out(db, box, p.user.id, channel))
    return _verify_by_test(db, box, p, channel, cfg)


@router.post("/notification-channels/{channel}/disconnect", status_code=204)
def disconnect(channel: ChannelName, request: Request, db: Db, p: Manage) -> Response:
    """Forget the channel's settings and secrets; messages still waiting for it are cancelled."""
    if channel == "EMAIL":
        box = _box(request)
        old = targets.read(db, box, p.user.id, "EMAIL")
        if old and old.get("mode") == gmail.MODE:
            # Give every Gmail sign-in back to Google; the accounts stay listed as Disconnected.
            for account in gmail.accounts(db, p.user.id):
                if account.status != "INACTIVE":
                    gmail.disconnect(db, box, request.app.state.google_oauth, account)
    if targets.remove(db, p.user.id, channel):
        mine = select(Notification.id).where(Notification.user_id == p.user.id)
        db.execute(
            update(NotificationDelivery)
            .where(
                NotificationDelivery.channel == channel,
                NotificationDelivery.state.in_((*dispatch.DUE_STATES, "DIGEST_PENDING")),
                NotificationDelivery.notification_id.in_(mine),
            )
            .values(state="FAILED", next_attempt_at=None, last_error="Channel disconnected.")
        )
        _audit(db, p, "notify.channel_disconnected", channel)
        db.commit()
    return Response(status_code=204)


@router.get("/notification-deliveries", response_model=NotifyDeliveriesOut)
def deliveries(db: Db, p: Me, limit: int = 50, channel: ChannelName | None = None) -> NotifyDeliveriesOut:
    """Recent outside deliveries (Telegram, e-mail, SEMRS) with their state and last error."""
    stmt = (
        select(NotificationDelivery, Notification)
        .join(Notification, Notification.id == NotificationDelivery.notification_id)
        .where(Notification.user_id == p.user.id, NotificationDelivery.channel != "IN_APP")
        .order_by(NotificationDelivery.id.desc())
        .limit(max(1, min(limit, 200)))
    )
    if channel:
        stmt = stmt.where(NotificationDelivery.channel == channel)
    items = [
        NotifyDeliveryOut(
            id=d.id,
            channel=d.channel,
            state=d.state,
            attempts=d.attempts,
            last_error=d.last_error,
            sent_at=d.sent_at,
            next_attempt_at=d.next_attempt_at,
            title=n.title,
            event_type=n.event_type,
            severity=n.severity,
            created_at=n.created_at,
        )
        for d, n in db.execute(stmt)
    ]
    return NotifyDeliveriesOut(items=items)
