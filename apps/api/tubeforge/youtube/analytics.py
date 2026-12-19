"""Own-channel YouTube Analytics (Phase 13 step A, A26; YOUTUBE_API_INTEGRATION §9, ADR-0047).

Daily, for every connected channel whose owner allowed the analytics permission
(``yt-analytics.readonly``), ``reports.query`` on ``youtubeanalytics.googleapis.com/v2/reports``:

1. **Channel days:** ``dimensions=day`` with views, engaged views, watch time, average view
   duration, subscribers gained and lost, likes, comments and shares.
2. **Traffic sources:** ``dimensions=day,insightTrafficSourceType`` (views per source per day).
3. **Video days:** ``dimensions=video`` for one day at a time (top 200 by views, the API's limit).

Rows go to ``analytics_snapshots`` (authorised data of the owner's own channel, DP-1/DP-3): video
NULL for the channel, else the video ID. The first fetch goes back 28 days; later fetches add the
new days and fetch the last 3 again, because YouTube fills recent days in late. The API leaves out
days that are not ready yet. Thumbnail impressions and click-through rate are not in this API, so
TubeForge does not show them. Only the owner's own channels: never another channel (ADR-0015).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from tubeforge.db.models import AnalyticsSnapshot, Channel
from tubeforge.orchestrator import controls
from tubeforge.secrets import SecretBox
from tubeforge.youtube import oauth, quota
from tubeforge.youtube.client import CallContext, SafeYouTubeClient
from tubeforge.youtube.errors import YouTubeApiError

REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
METHOD = "youtubeAnalytics.reports.query"
CHANNEL_METRICS = (
    "views", "engagedViews", "estimatedMinutesWatched", "averageViewDuration",
    "subscribersGained", "subscribersLost", "likes", "comments", "shares",
)  # fmt: skip
VIDEO_METRICS = (*CHANNEL_METRICS, "averageViewPercentage")
BACKFILL_DAYS = 28
REFETCH_DAYS = 3
TOP_VIDEOS = 200  # the API's limit for the top-videos report


@dataclass
class ChannelFetch:
    channel_id: uuid.UUID
    start: date | None = None
    end: date | None = None
    calls: int = 0
    channel_days: int = 0
    video_rows: int = 0
    skipped: str | None = None


@dataclass
class FetchRun:
    channels: list[ChannelFetch] = field(default_factory=list)
    needs_permission: int = 0
    errors: int = 0
    stopped: bool = False


def has_permission(db: Session, channel_id: uuid.UUID) -> bool:
    conn = oauth.current_connection(db, channel_id)
    return conn is not None and oauth.ANALYTICS in (conn.scopes or [])


def window(db: Session, channel_id: uuid.UUID, now: datetime) -> tuple[date, date]:
    """Days to fetch: from 28 days back (first time) or the last stored day minus 3, to yesterday
    in Pacific time (Analytics days run midnight to midnight PT)."""
    end = quota.pt_day(now) - timedelta(days=1)
    last = db.scalar(
        select(func.max(AnalyticsSnapshot.snapshot_date)).where(
            AnalyticsSnapshot.channel_id == channel_id, AnalyticsSnapshot.youtube_video_id.is_(None)
        )
    )
    start = end - timedelta(days=BACKFILL_DAYS - 1)
    if last is not None:
        start = max(start, last - timedelta(days=REFETCH_DAYS - 1))
    return start, end


def _query(
    youtube: SafeYouTubeClient, ctx: CallContext, params: dict[str, str]
) -> tuple[list[str], list[list[Any]]]:
    """One reports.query; quota is held first and the call is metered (ANALYTICS bucket)."""
    held = quota.reserve(ctx.db, project=ctx.gcp_project, method=METHOD, purpose="analytics")
    resp = youtube.request(replace(ctx, reservation=held), METHOD, "GET", REPORTS_URL, params=params)
    body = resp.json()
    names = [str(h.get("name")) for h in body.get("columnHeaders") or []]
    return names, list(body.get("rows") or [])


def _query_metrics(
    youtube: SafeYouTubeClient, ctx: CallContext, params: dict[str, str], metrics: tuple[str, ...]
) -> tuple[list[str], list[list[Any]], int]:
    """Query with ``metrics``; if YouTube refuses the combination (400), once more without
    engagedViews (newer metric, not offered by every report)."""
    try:
        names, rows = _query(youtube, ctx, {**params, "metrics": ",".join(metrics)})
        return names, rows, 1
    except YouTubeApiError as exc:
        if exc.status != 400 or "engagedViews" not in metrics:  # "The query is not supported."
            raise
    fewer = tuple(m for m in metrics if m != "engagedViews")
    names, rows = _query(youtube, ctx, {**params, "metrics": ",".join(fewer)})
    return names, rows, 2


def _num(value: Any) -> float | int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return value
    try:
        f = float(value)
    except (TypeError, ValueError):
        return 0
    return int(f) if f.is_integer() else round(f, 4)


def fetch_channel(
    db: Session,
    box: SecretBox,
    google: oauth.GoogleOAuth,
    youtube: SafeYouTubeClient,
    channel: Channel,
    *,
    now: datetime | None = None,
) -> ChannelFetch:
    now = now or datetime.now(UTC)
    out = ChannelFetch(channel.id)
    start, end = window(db, channel.id, now)
    out.start, out.end = start, end
    if start > end:
        out.skipped = "up to date"
        return out
    ctx = oauth.call_context(db, box, google, channel, job_id="yt.analytics_fetch", now=now)
    span = {"ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat()}

    days: dict[date, dict[str, Any]] = {}
    names, rows, calls = _query_metrics(
        youtube, ctx, {**span, "dimensions": "day", "sort": "day"}, CHANNEL_METRICS
    )
    out.calls += calls
    for row in rows:
        values = dict(zip(names, row, strict=False))
        day = date.fromisoformat(str(values.pop("day")))
        days[day] = {k: _num(v) for k, v in values.items()} | {"trafficSources": {}}

    names, rows = _query(
        youtube, ctx,
        {**span, "dimensions": "day,insightTrafficSourceType", "metrics": "views", "sort": "day"},
    )  # fmt: skip
    out.calls += 1
    for row in rows:
        values = dict(zip(names, row, strict=False))
        day = date.fromisoformat(str(values["day"]))
        sources = days.setdefault(day, {"trafficSources": {}})["trafficSources"]
        sources[str(values["insightTrafficSourceType"])] = _num(values.get("views"))

    videos: list[tuple[date, str, dict[str, Any]]] = []
    for day in sorted(days):
        one = {"ids": "channel==MINE", "startDate": day.isoformat(), "endDate": day.isoformat()}
        params = {**one, "dimensions": "video", "sort": "-views", "maxResults": str(TOP_VIDEOS)}
        names, rows, calls = _query_metrics(youtube, ctx, params, VIDEO_METRICS)
        out.calls += calls
        for row in rows:
            values = dict(zip(names, row, strict=False))
            video_id = str(values.pop("video"))
            videos.append((day, video_id, {k: _num(v) for k, v in values.items()}))

    # Replace the fetched days: YouTube revises recent days, and NULL video IDs defeat ON CONFLICT.
    db.execute(
        delete(AnalyticsSnapshot).where(
            AnalyticsSnapshot.channel_id == channel.id,
            AnalyticsSnapshot.snapshot_date >= start,
            AnalyticsSnapshot.snapshot_date <= end,
        )
    )
    for day, metrics in sorted(days.items()):
        db.add(AnalyticsSnapshot(channel_id=channel.id, snapshot_date=day, metrics=metrics, fetched_at=now))
    for day, video_id, metrics in videos:
        db.add(
            AnalyticsSnapshot(
                channel_id=channel.id, youtube_video_id=video_id, snapshot_date=day, metrics=metrics,
                fetched_at=now,
            )
        )  # fmt: skip
    db.flush()
    out.channel_days, out.video_rows = len(days), len(videos)
    return out


def fetch_all(
    db: Session,
    box: SecretBox,
    google: oauth.GoogleOAuth,
    youtube: SafeYouTubeClient,
    *,
    channel_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> FetchRun:
    """The daily job (and the owner's Refresh for one channel). Emergency Stop and the YouTube
    kill switches stop it; a channel without the analytics permission is counted, not fetched."""
    run = FetchRun()
    if controls.stop_reason(db) is not None:
        run.stopped = True
        return run
    stmt = select(Channel).where(Channel.deleted_at.is_(None), Channel.youtube_channel_id.is_not(None))
    if channel_id is not None:
        stmt = stmt.where(Channel.id == channel_id)
    for channel in db.scalars(stmt).all():
        if oauth.current_connection(db, channel.id) is None:
            continue
        if controls.stop_reason(db, channel_id=channel.id) is not None:
            run.channels.append(ChannelFetch(channel.id, skipped="stopped by a kill switch"))
            continue
        if not has_permission(db, channel.id):
            run.needs_permission += 1
            run.channels.append(ChannelFetch(channel.id, skipped="needs the analytics permission"))
            continue
        # No savepoint: the quota ledger must keep the calls that reached Google even when a later
        # call fails; snapshots are written only after every call of the channel succeeded.
        try:
            run.channels.append(fetch_channel(db, box, google, youtube, channel, now=now))
        except (YouTubeApiError, oauth.OAuthFlowError, quota.QuotaExhausted) as exc:
            run.errors += 1
            run.channels.append(ChannelFetch(channel.id, skipped=f"not fetched: {exc}"[:300]))
        db.commit()
    return run
