"""Notification rules without I/O (NOTIFICATION_SPEC §2–§3, Phase 14 step A).

Which channels an event goes to, quiet hours, digest times, retry backoff, message text and the
content-safety clean-up. Everything here is pure so it can be tested on its own.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from tubeforge.logging import redact_value

Channel = Literal["TELEGRAM", "EMAIL", "SEMRS"]
Digest = Literal["NONE", "DAILY", "WEEKLY"]
Severity = Literal["INFO", "WARNING", "CRITICAL"]

EXTERNAL: tuple[Channel, ...] = ("TELEGRAM", "EMAIL", "SEMRS")
CHANNEL_LABELS: dict[Channel, str] = {
    "TELEGRAM": "Telegram",
    "EMAIL": "E-mail",
    "SEMRS": "SEMRS push (cs.semrs.com)",
}
MAX_ATTEMPTS = 5
TELEGRAM_SPACING_S = 1.1  # ≤ 1 message per second per chat
DIGEST_HOUR = time(9, 0)
DIGEST_MAX_LINES = 30
MAX_TEXT = 3500  # Telegram allows 4096 characters; keep room for the header and link
LOCAL_BASE = "http://127.0.0.1:8765"


@dataclass(frozen=True)
class EventInfo:
    event_type: str
    group: str
    label: str
    severity: Severity


# Every event TubeForge raises today, grouped for the Notification Center matrix. The severity is
# the usual one; a single event can still be raised with another severity.
CATALOGUE: tuple[EventInfo, ...] = (
    EventInfo("approval.requested", "Approvals", "Approval needed", "INFO"),
    EventInfo("research.ready", "Content", "Research ready", "INFO"),
    EventInfo("research.blueprint_failed", "Content", "Research blueprint failed", "WARNING"),
    EventInfo("script.ready", "Content", "Script ready", "INFO"),
    EventInfo("narration.ready", "Content", "Narration ready", "INFO"),
    EventInfo("narration.record", "Content", "Record your narration", "INFO"),
    EventInfo("visuals.ready", "Content", "Visuals ready", "INFO"),
    EventInfo("content.thumbnails_ready", "Content", "Thumbnails ready", "INFO"),
    EventInfo("content.seo_ready", "Content", "Title and description ready", "INFO"),
    EventInfo("content.captions_ready", "Content", "Captions ready", "INFO"),
    EventInfo("content.packaging_auto_changed", "Content", "Packaging changed automatically", "INFO"),
    EventInfo("external_edit.returned", "Content", "Edited video came back", "INFO"),
    EventInfo("render.ready", "Video", "Video finished", "INFO"),
    EventInfo("render.failed", "Video", "Video failed", "WARNING"),
    EventInfo("render.qc_failed", "Video", "Quality check failed", "WARNING"),
    EventInfo("audit.failed", "Video", "Check blocked a video", "WARNING"),
    EventInfo("media.channel_art_failed", "Video", "Channel art failed", "WARNING"),
    EventInfo("upload.completed", "Uploads", "Upload complete", "INFO"),
    EventInfo("upload.processed", "Uploads", "YouTube finished processing", "INFO"),
    EventInfo("upload.published", "Uploads", "Video published", "INFO"),
    EventInfo("upload.failed", "Uploads", "Upload failed", "WARNING"),
    EventInfo("upload.processing_failed", "Uploads", "YouTube processing failed", "WARNING"),
    EventInfo("upload.refused", "Uploads", "Upload refused", "WARNING"),
    EventInfo("upload.waiting_quota", "Uploads", "Upload waiting for quota", "INFO"),
    EventInfo("upload.missing", "Uploads", "Video missing on YouTube", "WARNING"),
    EventInfo("growth.ready", "Growth", "Growth suggestions ready", "INFO"),
    EventInfo("comments.suggested", "Growth", "Comments to review", "INFO"),
    EventInfo("oauth.expiring", "Channels", "Channel sign-in expiring", "WARNING"),
    EventInfo("oauth.revoked", "Channels", "Channel needs re-authorisation", "CRITICAL"),
    EventInfo("oauth.revoke_failed", "Channels", "Disconnect failed", "WARNING"),
    EventInfo("retention.overdue", "Channels", "Data deletion overdue", "CRITICAL"),
    EventInfo("usage.alert", "Costs", "Free-tier usage high", "INFO"),
    EventInfo("provider.limit", "Costs", "Provider limit reached", "WARNING"),
    EventInfo("provider.reverify", "Costs", "Provider terms to re-check", "INFO"),
    EventInfo("agent.limit", "Costs", "Agent limit reached", "WARNING"),
    EventInfo("agent.refused", "Costs", "Agent refused", "WARNING"),
    EventInfo("cost.cap_reached", "Costs", "Spending cap reached", "CRITICAL"),
    EventInfo("cost.paid_enabled", "Costs", "Paid provider switched on", "CRITICAL"),
    EventInfo("cost.statement_check", "Costs", "Check your provider statement", "WARNING"),
    EventInfo("security.report", "Security", "Security report", "WARNING"),
    EventInfo("system.report", "Security", "System report", "WARNING"),
    EventInfo("notify.signin_needed", "Security", "Alert channel needs sign-in again", "CRITICAL"),
    EventInfo("backup.failed", "Security", "Backup or restore test failed", "WARNING"),
    EventInfo("health.weekly", "Security", "Weekly health report", "INFO"),
    EventInfo("team.reply_waiting", "Approvals", "Team member waiting for their licence", "INFO"),
    EventInfo("team.channel_waiting", "Approvals", "Team member's channel waiting for approval", "INFO"),
)
EVENTS: dict[str, EventInfo] = {e.event_type: e for e in CATALOGUE}

# INFO events worth an immediate phone message; other INFO events go into the daily digest.
IMMEDIATE_INFO = frozenset(
    {
        "approval.requested",
        "team.reply_waiting",
        "team.channel_waiting",
        "script.ready",
        "render.ready",
        "upload.completed",
        "upload.published",
        "narration.record",
        "external_edit.returned",
        "health.weekly",
    }
)
WEEKLY_INFO = frozenset({"provider.reverify"})


@dataclass(frozen=True)
class Route:
    enabled: bool
    digest: Digest


def default_route(event_type: str, severity: str, channel: Channel) -> Route:
    """The built-in choice when the owner has not changed this event and channel."""
    if severity == "CRITICAL":
        return Route(True, "NONE")
    if channel == "EMAIL":
        return Route(severity == "WARNING", "DAILY")
    if severity == "WARNING" or event_type in IMMEDIATE_INFO:
        return Route(True, "NONE")
    if channel == "SEMRS":
        return Route(False, "NONE")
    return Route(True, "WEEKLY" if event_type in WEEKLY_INFO else "DAILY")


def route(
    event_type: str,
    severity: str,
    channel: Channel,
    prefs: Mapping[tuple[str, str], Route],
) -> Route:
    """CRITICAL always goes out at once on every connected channel (it cannot be switched off or
    held for a digest); otherwise the owner's choice wins over the default."""
    if severity == "CRITICAL":
        return Route(True, "NONE")
    return prefs.get((event_type, channel)) or default_route(event_type, severity, channel)


# ------------------------------------------------------------------------------------------ time
def _local(now: datetime, tz: str) -> datetime:
    return now.astimezone(ZoneInfo(tz))


def in_quiet_hours(now: datetime, start: time, end: time, tz: str) -> bool:
    if start == end:
        return False
    t = _local(now, tz).time()
    return start <= t < end if start < end else (t >= start or t < end)


def quiet_end(now: datetime, start: time, end: time, tz: str) -> datetime:
    """When the current quiet period ends (``now`` itself when not in quiet hours)."""
    if not in_quiet_hours(now, start, end, tz):
        return now
    local = _local(now, tz)
    at = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if at <= local:
        at += timedelta(days=1)
    return at.astimezone(now.tzinfo)


def next_digest(now: datetime, digest: Digest, tz: str) -> datetime:
    """Daily 09:00 or Monday 09:00 in the owner's time zone, strictly after ``now``."""
    local = _local(now, tz)
    at = local.replace(hour=DIGEST_HOUR.hour, minute=DIGEST_HOUR.minute, second=0, microsecond=0)
    if at <= local:
        at += timedelta(days=1)
    if digest == "WEEKLY":
        at += timedelta(days=(7 - at.weekday()) % 7)
    return at.astimezone(now.tzinfo)


def backoff(attempts: int, retry_after: float | None = None) -> timedelta:
    """2^n × 5 s after the n-th failed attempt, never sooner than the provider's retry_after."""
    wait = float(2**attempts * 5)
    if retry_after is not None:
        wait = max(wait, retry_after)
    return timedelta(seconds=wait)


# ------------------------------------------------------------------------------------- content
_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_USER_PATH = re.compile(r"(?i)\b([A-Z]:\\Users\\)[^\\\s]+|(/home/|/Users/)[^/\s]+")
_SECRET_WORDS = re.compile(
    r"(?i)\b(token|secret|password|api[_-]?key|refresh[_-]?token|access[_-]?token)\s*[:=]\s*\S+"
)


def clean(text: str) -> str:
    """Content safety (NOTIFICATION_SPEC §3): no tokens, keys, full e-mail addresses or user-name
    paths ever leave the PC in a message."""
    out = str(redact_value(text))
    out = _SECRET_WORDS.sub(lambda m: f"{m.group(1)}: [redacted]", out)
    out = _EMAIL.sub(lambda m: f"{m.group(1)}…@{m.group(2)}", out)
    return _USER_PATH.sub(lambda m: (m.group(1) or m.group(2)) + "…", out)


_ICON = {"INFO": "ℹ️", "WARNING": "⚠️", "CRITICAL": "🔴"}


def link_for(link: str | None) -> str | None:
    if not link:
        return None
    return link if link.startswith("http") else LOCAL_BASE + (link if link.startswith("/") else "/" + link)


def message(severity: str, title: str, body: str, link: str | None) -> str:
    """One notification as plain text (Telegram, e-mail body and SEMRS push)."""
    parts = [f"[TubeForge] {_ICON.get(severity, '')} {title}".replace("  ", " ").strip()]
    if body:
        parts.append(body)
    url = link_for(link)
    if url:
        parts.append(f"Open: {url}")
    text = clean("\n".join(parts))
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


@dataclass(frozen=True)
class DigestItem:
    group: str  # the channel name, or "General"
    title: str


def digest_lines(items: Iterable[DigestItem], max_lines: int = DIGEST_MAX_LINES) -> list[str]:
    """Group by channel, at most ``max_lines`` lines; the last one says "+N more" when cut."""
    by_group: dict[str, list[str]] = {}
    for it in items:
        by_group.setdefault(it.group, []).append(it.title)
    lines: list[str] = []
    for group in sorted(by_group, key=lambda g: (g == "General", g.lower())):
        lines.append(f"{group}:")
        lines.extend(f"• {t}" for t in by_group[group])
    if len(lines) <= max_lines:
        return lines
    kept = lines[: max_lines - 1]
    hidden = sum(1 for line in lines[max_lines - 1 :] if line.startswith("• "))
    return [*kept, f"+{hidden} more in the Notification Center"]


def digest_message(items: list[DigestItem]) -> str:
    lines = digest_lines(items)
    head = f"[TubeForge] Summary: {len(items)} update(s) while you were away or in your digest"
    return clean("\n".join([head, *lines, f"Open: {LOCAL_BASE}/notifications"]))
