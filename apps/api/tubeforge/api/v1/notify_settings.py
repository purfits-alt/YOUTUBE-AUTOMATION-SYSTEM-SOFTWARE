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


class NotifyGmailStartOut(BaseModel):
    authorization_url: str
    expires_at: datetime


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
        out.email_mode, out.email_to = "GMAIL", str(cfg.get("to_addr", ""))
        out.email_signin_ends = gmail.expires_hint(cfg)
        out.summary = f"Gmail sign-in → {_mask(out.email_to)}"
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
        gmail.revoke(request.app.state.google_oauth, old)  # switching from Gmail sign-in to SMTP
        old = {}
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


@router.post("/notification-channels/email/gmail", response_model=NotifyGmailStartOut)
def gmail_start(request: Request, db: Db, p: Manage) -> NotifyGmailStartOut:
    """Start "Allow Gmail": e-mail alerts through the Gmail API with Google sign-in, no mail ports
    (ADR-0052). Open the returned address; Google sends you back to TubeForge."""
    try:
        url, expires = gmail.start(
            db, _box(request), user_id=p.user.id, redirect=redirect_uri(request.app.state.settings.port)
        )
    except gmail.GmailFlowError as exc:
        raise ProblemError(409, "NO_OAUTH_CLIENT", "Google client needed", exc.message) from exc
    _audit(db, p, "notify.gmail_signin_started", "EMAIL")
    db.commit()
    return NotifyGmailStartOut(authorization_url=url, expires_at=expires)


def gmail_callback(
    request: Request, db: Session, pending: OAuthPendingFlow, code: str | None, error: str | None
) -> tuple[int, str, str]:
    """Google came back from "Allow Gmail" (called by ``/oauth/callback``): save, then send a test.

    Returns (HTTP status, title, message) for the small page the browser shows.
    """
    from tubeforge.audit import SYSTEM, record, security_event

    box = _box(request)
    try:
        user_id, cfg = gmail.complete(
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
    old = targets.read(db, box, user_id, "EMAIL")
    if old and old.get("mode") == gmail.MODE and old.get("refresh_token") != cfg["refresh_token"]:
        gmail.revoke(request.app.state.google_oauth, old)
    targets.save(db, box, user_id, "EMAIL", cfg, verified_at=None)
    record(
        db,
        actor=SYSTEM,
        action="notify.channel_connected",
        entity_type="notification_channel",
        entity_id="EMAIL",
        details={"mode": gmail.MODE, "user_id": str(user_id)},
    )
    security_event(db, "NOTIFY_SECRET_SET", "INFO", user_id=user_id, details={"channel": "EMAIL"})
    db.commit()
    ok, msg = _test_send("EMAIL", cfg)
    if not ok:
        targets.save(db, box, user_id, "EMAIL", {**cfg, "last_problem": msg}, verified_at=None)
        db.commit()
        return 200, "Gmail allowed, test not sent", f"{msg} Messages are not sent until a test works."
    targets.save(db, box, user_id, "EMAIL", cfg, verified_at=datetime.now(UTC))
    record(
        db,
        actor=SYSTEM,
        action="notify.channel_verified",
        entity_type="notification_channel",
        entity_id="EMAIL",
        details={"mode": gmail.MODE},
    )
    db.commit()
    return (
        200,
        "Gmail connected",
        f"A test e-mail was sent to {_mask(str(cfg['to_addr']))}. Check your Gmail.",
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
    return _verify_by_test(db, box, p, channel, cfg)


@router.post("/notification-channels/{channel}/disconnect", status_code=204)
def disconnect(channel: ChannelName, request: Request, db: Db, p: Manage) -> Response:
    """Forget the channel's settings and secrets; messages still waiting for it are cancelled."""
    if channel == "EMAIL":
        old = targets.read(db, _box(request), p.user.id, "EMAIL")
        if old and old.get("mode") == gmail.MODE:
            gmail.revoke(request.app.state.google_oauth, old)  # give the Gmail sign-in back to Google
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
