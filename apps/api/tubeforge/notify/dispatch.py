"""A29 Notification Dispatcher (NOTIFICATION_SPEC, WORKFLOW_STATE_MACHINE §6, Phase 14 step A).

1. :func:`plan` runs in the same transaction as each new in-app notification. It writes one
   delivery row per channel: IN_APP (SENT at once) and one per connected outside channel, whose
   state follows the rules: QUEUED, DEFERRED (quiet hours) or DIGEST_PENDING. A channel the owner
   switched off for this event gets no row.
2. :func:`dispatch_due` (every minute, notify queue) sends what is due, one Telegram message per
   1.1 s, and retries 429/5xx with backoff up to 5 attempts; then FAILED (the in-app copy stays).
3. :func:`send_digests` sends one summary per channel when the digest time comes.
4. :func:`semrs_daily_summary` sends the day's summary numbers to the SEMRS data center (ADR-0051).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AnalyticsSnapshot,
    ApprovalRequest,
    Channel,
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationTarget,
    SystemSettings,
    UploadJob,
)
from tubeforge.logging import get_logger
from tubeforge.notify import gmail, rules, targets
from tubeforge.notify.gmail import Gmail
from tubeforge.notify.senders import Email, EmailConfig, Semrs, SendError, Sent, Telegram
from tubeforge.secrets import SecretBox

log = get_logger("tubeforge.notify")
DUE_STATES = ("QUEUED", "RETRYING", "DEFERRED")
BATCH = 100


@dataclass(frozen=True)
class Quiet:
    start: Any
    end: Any
    tz: str


def quiet(db: Session) -> Quiet:
    row = db.get(SystemSettings, 1)
    if row is None:  # pragma: no cover - seeded by migration 0001
        from datetime import time as t

        return Quiet(t(23, 0), t(8, 0), "Asia/Karachi")
    return Quiet(row.quiet_hours_start, row.quiet_hours_end, row.owner_timezone)


def preferences(db: Session, user_id: uuid.UUID) -> dict[tuple[str, str], rules.Route]:
    rows = db.scalars(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
    return {(r.event_type, r.channel): rules.Route(r.enabled, r.digest) for r in rows}  # type: ignore[arg-type]


def plan(db: Session, n: Notification, now: datetime) -> list[NotificationDelivery]:
    """Delivery rows for one new notification (flushed with it)."""
    rows = [
        NotificationDelivery(id=uuid7(), notification_id=n.id, channel="IN_APP", state="SENT", sent_at=now)
    ]
    connected = targets.verified_channels(db, n.user_id)
    if connected:
        prefs, q = preferences(db, n.user_id), quiet(db)
        for ch in rules.EXTERNAL:
            if ch not in connected:
                continue
            r = rules.route(n.event_type, n.severity, ch, prefs)
            if not r.enabled:
                continue
            if r.digest != "NONE":
                state, at = "DIGEST_PENDING", rules.next_digest(now, r.digest, q.tz)
            elif n.severity != "CRITICAL" and rules.in_quiet_hours(now, q.start, q.end, q.tz):
                state, at = "DEFERRED", rules.quiet_end(now, q.start, q.end, q.tz)
            else:
                state, at = "QUEUED", now
            rows.append(
                NotificationDelivery(
                    id=uuid7(), notification_id=n.id, channel=ch, state=state, next_attempt_at=at
                )
            )
    db.add_all(rows)
    return rows


# --------------------------------------------------------------------------------------- sending
@dataclass
class Senders:
    telegram: Telegram
    email: Email
    semrs: Semrs
    gmail: Gmail | None = None
    sleep: Callable[[float], None] = time.sleep
    _last_telegram: float | None = field(default=None, init=False)

    def pace_telegram(self) -> None:
        now = time.monotonic()
        if self._last_telegram is not None:
            gap = now - self._last_telegram
            if gap < rules.TELEGRAM_SPACING_S:
                self.sleep(rules.TELEGRAM_SPACING_S - gap)
        self._last_telegram = time.monotonic()


def deliver(
    senders: Senders, channel: str, cfg: dict[str, Any], *, subject: str, text: str, payload: dict[str, Any]
) -> Sent:
    """Send one message on one channel. Raises SendError."""
    if channel == "TELEGRAM":
        chat_id = cfg.get("chat_id")
        if not isinstance(chat_id, int):
            raise SendError("Telegram is not linked to your chat yet.", permanent=True)
        senders.pace_telegram()
        return senders.telegram.send(str(cfg.get("token", "")), chat_id, text)
    if channel == "EMAIL" and cfg.get("mode") == gmail.MODE:
        if senders.gmail is None:
            raise SendError("Gmail sending is not available here.")
        return senders.gmail.send(cfg, subject, text)
    if channel == "EMAIL":
        return senders.email.send(email_config(cfg), subject, text)
    if channel == "SEMRS":
        url = str(cfg.get("push_url") or "")
        if not url:
            raise SendError("No SEMRS push address is saved.", permanent=True)
        return senders.semrs.post(url, str(cfg.get("key") or ""), {**payload, "text": text})
    raise SendError(f"Unknown channel {channel}.", permanent=True)


def email_config(cfg: dict[str, Any]) -> EmailConfig:
    return EmailConfig(
        host=str(cfg.get("host", "")),
        port=int(cfg.get("port", 587)),
        username=str(cfg.get("username", "")),
        password=str(cfg.get("password", "")),
        from_addr=str(cfg.get("from_addr", "")),
        to_addr=str(cfg.get("to_addr", "")),
    )


def _payload(n: Notification) -> dict[str, Any]:
    return {
        "source": "tubeforge",
        "kind": "notification",
        "event_type": n.event_type,
        "severity": n.severity,
        "title": rules.clean(n.title),
        "link": rules.link_for(n.link),
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


def _fail(d: NotificationDelivery, exc: SendError, now: datetime) -> str:
    d.attempts += 1
    d.last_error = rules.clean(exc.message)[:500]
    if exc.permanent or d.attempts >= rules.MAX_ATTEMPTS:
        d.state, d.next_attempt_at = "FAILED", None
        return "failed"
    d.state, d.next_attempt_at = "RETRYING", now + rules.backoff(d.attempts, exc.retry_after)
    return "retrying"


class _Configs:
    def __init__(self, db: Session, box: SecretBox) -> None:
        self._db, self._box = db, box
        self._cache: dict[tuple[uuid.UUID, str], dict[str, Any] | None] = {}

    def get(self, user_id: uuid.UUID, channel: str) -> dict[str, Any]:
        """The channel's settings. Raises SendError when it is not set up or must be reconnected."""
        key = (user_id, channel)
        if key not in self._cache:
            row = targets.get_row(self._db, user_id, channel)
            self._cache[key] = targets.load(self._box, row) if row and row.verified_at else None
        cfg = self._cache[key]
        if cfg is None:
            raise SendError("This channel is no longer set up.", permanent=True)
        if channel == "EMAIL" and cfg.get("mode") == gmail.MODE:
            # ADR-0053: send from the chosen Gmail account, with the Gmail client (never YouTube's).
            account = gmail.sender(self._db, user_id)
            if account is None:
                raise SendError("No Gmail account is chosen to send alerts.", permanent=True, reauth=True)
            cfg = gmail.config(self._db, self._box, account)
        return cfg

    def needs_signin(self, user_id: uuid.UUID, channel: str, now: datetime, problem: str) -> None:
        """Google ended the sign-in: stop using the channel and tell the owner in the app."""
        self._cache[(user_id, channel)] = None
        if channel == "EMAIL" and (account := gmail.sender(self._db, user_id)) is not None:
            gmail.mark_reconnect(self._db, account.id, problem, now)
        row = targets.get_row(self._db, user_id, channel)
        if row is None or row.verified_at is None:
            return
        row.verified_at = None
        self._db.flush()
        from tubeforge.notifications import notify_owners

        notify_owners(
            self._db,
            event_type="notify.signin_needed",
            severity="CRITICAL",
            title="E-mail alerts stopped: reconnect Gmail",
            body=rules.clean(problem)[:500],
            dedup_key=f"notify.signin_needed:{user_id}:{channel}",
            dedup_window=timedelta(hours=12),
            link="/notifications?tab=channels",
            now=now,
        )


def dispatch_due(
    db: Session, box: SecretBox, senders: Senders, now: datetime | None = None
) -> dict[str, int]:
    """Send every delivery whose time has come. Commits after each message so a crash never
    sends the same message twice."""
    now = now or datetime.now(UTC)
    counts = {"sent": 0, "retrying": 0, "failed": 0}
    configs = _Configs(db, box)
    due = db.scalars(
        select(NotificationDelivery)
        .where(
            NotificationDelivery.state.in_(DUE_STATES),
            NotificationDelivery.channel.in_(rules.EXTERNAL),
            NotificationDelivery.next_attempt_at <= now,
        )
        .order_by(NotificationDelivery.next_attempt_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    ).all()
    for d in due:
        n = db.get_one(Notification, d.notification_id)
        try:
            cfg = configs.get(n.user_id, d.channel)
            text = rules.message(n.severity, n.title, n.body, n.link)
            sent = deliver(
                senders,
                d.channel,
                cfg,
                subject=f"[TubeForge] {rules.clean(n.title)}",
                text=text,
                payload=_payload(n),
            )
            d.state, d.sent_at, d.next_attempt_at = "SENT", now, None
            d.attempts += 1
            d.provider_message_id, d.last_error = sent.provider_message_id, None
            counts["sent"] += 1
        except SendError as exc:
            counts[_fail(d, exc, now)] += 1
            if exc.reauth:
                configs.needs_signin(n.user_id, d.channel, now, exc.message)
        db.commit()
    return counts


def _channel_names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {
        cid: name for cid, name in db.execute(select(Channel.id, Channel.name).where(Channel.id.in_(ids)))
    }


def send_digests(
    db: Session, box: SecretBox, senders: Senders, now: datetime | None = None
) -> dict[str, int]:
    """One summary message per user and channel for every digest item that is due."""
    now = now or datetime.now(UTC)
    rows = db.execute(
        select(NotificationDelivery, Notification)
        .join(Notification, Notification.id == NotificationDelivery.notification_id)
        .where(NotificationDelivery.state == "DIGEST_PENDING", NotificationDelivery.next_attempt_at <= now)
        .order_by(Notification.created_at)
        .with_for_update(of=NotificationDelivery, skip_locked=True)
    ).all()
    groups: dict[tuple[uuid.UUID, str], list[tuple[NotificationDelivery, Notification]]] = {}
    for d, n in rows:
        groups.setdefault((n.user_id, d.channel), []).append((d, n))
    names = _channel_names(db, {n.channel_id for _, n in rows if n.channel_id})
    configs = _Configs(db, box)
    counts = {"digests": 0, "items": 0, "failed": 0}
    for (user_id, channel), items in groups.items():
        digest_items = [
            rules.DigestItem(names.get(n.channel_id, "General") if n.channel_id else "General", n.title)
            for _, n in items
        ]
        text = rules.digest_message(digest_items)
        try:
            cfg = configs.get(user_id, channel)
            payload = {
                "source": "tubeforge",
                "kind": "digest",
                "count": len(items),
                "created_at": now.isoformat(),
            }
            sent = deliver(senders, channel, cfg, subject="[TubeForge] Summary", text=text, payload=payload)
            for d, _ in items:
                d.state, d.sent_at, d.next_attempt_at = "SENT", now, None
                d.provider_message_id, d.last_error = sent.provider_message_id, None
            counts["digests"] += 1
            counts["items"] += len(items)
        except SendError as exc:
            for d, _ in items:
                d.attempts += 1
                d.last_error = rules.clean(exc.message)[:500]
                if exc.permanent or d.attempts >= rules.MAX_ATTEMPTS:
                    d.state, d.next_attempt_at = "FAILED", None
                else:
                    d.next_attempt_at = now + rules.backoff(d.attempts, exc.retry_after)
            if exc.reauth:
                configs.needs_signin(user_id, channel, now, exc.message)
            counts["failed"] += 1
        db.commit()
    return counts


# ----------------------------------------------------------------------- SEMRS data center summary
def summary_numbers(db: Session, day: date, tz: str) -> dict[str, Any]:
    """Summary numbers only (owner decision 2026-12-21, ADR-0051): no tokens, keys, scripts,
    comments, e-mail addresses or anything from other channels."""
    zone = ZoneInfo(tz)
    start = datetime(day.year, day.month, day.day, tzinfo=zone)
    end = start + timedelta(days=1)
    channels: list[dict[str, Any]] = []
    for ch in db.scalars(
        select(Channel).where(Channel.youtube_channel_id.is_not(None)).order_by(Channel.name)
    ):
        snap = db.execute(
            select(AnalyticsSnapshot.snapshot_date, AnalyticsSnapshot.metrics)
            .where(AnalyticsSnapshot.channel_id == ch.id, AnalyticsSnapshot.youtube_video_id.is_(None))
            .order_by(AnalyticsSnapshot.snapshot_date.desc())
            .limit(1)
        ).first()
        m: dict[str, Any] = dict(snap.metrics) if snap else {}
        channels.append(
            {
                "name": ch.name,
                "is_test_channel": ch.is_test_channel,
                "analytics_day": snap.snapshot_date.isoformat() if snap else None,
                "views": m.get("views"),
                "watch_minutes": m.get("estimatedMinutesWatched"),
                "subscribers_gained": m.get("subscribersGained"),
                "subscribers_lost": m.get("subscribersLost"),
            }
        )
    uploads = int(
        db.scalar(
            select(func.count())
            .select_from(UploadJob)
            .where(
                UploadJob.youtube_video_id.is_not(None),
                UploadJob.created_at >= start,
                UploadJob.created_at < end,
            )
        )
        or 0
    )
    pending = int(
        db.scalar(select(func.count()).select_from(ApprovalRequest).where(ApprovalRequest.state == "PENDING"))
        or 0
    )
    notes = int(
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.created_at >= start, Notification.created_at < end)
        )
        or 0
    )
    return {
        "source": "tubeforge",
        "kind": "daily_summary",
        "day": day.isoformat(),
        "channels": channels,
        "uploads": uploads,
        "approvals_pending": pending,
        "notifications": notes,
    }


def semrs_daily_summary(db: Session, box: SecretBox, senders: Senders, now: datetime | None = None) -> str:
    """Send yesterday's summary numbers to the SEMRS data center, if the owner switched it on."""
    now = now or datetime.now(UTC)
    settings = db.get(SystemSettings, 1)
    tz = settings.owner_timezone if settings else "Asia/Karachi"
    day = now.astimezone(ZoneInfo(tz)).date() - timedelta(days=1)
    outcome = "off"
    for row in db.scalars(
        select(NotificationTarget).where(
            NotificationTarget.channel == "SEMRS", NotificationTarget.verified_at.is_not(None)
        )
    ):
        cfg = targets.load(box, row)
        url = str(cfg.get("data_url") or "")
        if not cfg.get("daily_summary") or not url:
            continue
        try:
            senders.semrs.post(url, str(cfg.get("key") or ""), summary_numbers(db, day, tz))
            outcome = "sent"
        except SendError as exc:
            outcome = "failed: " + rules.clean(exc.message)[:300]
    if settings is not None and outcome != "off":
        settings.settings = {
            **(settings.settings or {}),
            "semrs_summary": {"day": day.isoformat(), "at": now.isoformat(), "outcome": outcome},
        }
    db.commit()
    log.info("notify.semrs_summary", day=day.isoformat(), outcome=outcome.split(":")[0])
    return outcome
