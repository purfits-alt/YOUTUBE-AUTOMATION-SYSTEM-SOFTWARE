"""Analytics Dashboard API (Phase 13 steps A–B, FRONTEND_SPECIFICATION Analytics, ADR-0047).

Reads ``analytics_snapshots`` of one own channel (never several channels combined, ADR-0015/DP-1):
totals for the chosen period and the period before it, the daily series, traffic sources and the
top videos. Views and engaged views are labelled separately (YOUTUBE_API_INTEGRATION Y11).
"""

from __future__ import annotations

import statistics
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge import outliers
from tubeforge.api.deps import Db, Principal, client_ip, request_id, require
from tubeforge.api.errors import ProblemError, problem_doc
from tubeforge.api.v1.channels import get_channel
from tubeforge.audit import record
from tubeforge.db.models import AnalyticsSnapshot, VideoProject
from tubeforge.queue import QUEUE_YOUTUBE, defer_in_transaction
from tubeforge.youtube import analytics, oauth

router = APIRouter(tags=["analytics"])
View = Annotated[Principal, Depends(require("analytics.view"))]
Refresh = Annotated[Principal, Depends(require("channel.manage"))]
PERIODS = (7, 28, 90)
TOP = 10


class AnalyticsTotalsOut(BaseModel):
    views: int = 0
    engaged_views: int | None = Field(default=None, description="None when YouTube did not report it.")
    watch_hours: float = 0
    average_view_duration_s: float = 0
    subscribers_gained: int = 0
    subscribers_lost: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0


class AnalyticsDayOut(BaseModel):
    date: date
    views: int
    engaged_views: int | None
    watch_minutes: float
    subscribers_net: int


class TrafficSourceOut(BaseModel):
    source: str
    views: int
    share_pct: float


class AnalyticsVideoOut(BaseModel):
    youtube_video_id: str
    title: str | None = Field(description="The TubeForge project's title; None for a video made elsewhere.")
    project_id: uuid.UUID | None
    views: int
    engaged_views: int | None
    watch_minutes: float
    average_view_duration_s: float
    average_view_pct: float | None
    likes: int
    comments: int


class AnalyticsOut(BaseModel):
    channel_id: uuid.UUID
    connected: bool
    permission: bool = Field(description="The owner allowed TubeForge to read YouTube Analytics.")
    days: int
    start: date | None = Field(description="First day with data in the period.")
    end: date | None = Field(description="Last day with data in the period.")
    last_fetched_at: datetime | None
    totals: AnalyticsTotalsOut
    previous: AnalyticsTotalsOut | None = Field(description="The same number of days just before, if stored.")
    daily: list[AnalyticsDayOut]
    traffic_sources: list[TrafficSourceOut]
    top_videos: list[AnalyticsVideoOut]


class AnalyticsRefreshOut(BaseModel):
    job_id: int | None = Field(description="None when a refresh for this channel is already waiting.")


def _int(m: dict[str, Any], key: str) -> int:
    v = m.get(key)
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _totals(rows: list[AnalyticsSnapshot]) -> AnalyticsTotalsOut:
    views = sum(_int(r.metrics, "views") for r in rows)
    minutes = sum(float(r.metrics.get("estimatedMinutesWatched") or 0) for r in rows)
    engaged = [r.metrics["engagedViews"] for r in rows if "engagedViews" in r.metrics]
    return AnalyticsTotalsOut(
        views=views,
        engaged_views=int(sum(engaged)) if engaged else None,
        watch_hours=round(minutes / 60, 1),
        # Weighted by views: the channel's average, not the average of daily averages.
        average_view_duration_s=round(minutes * 60 / views, 1) if views else 0,
        subscribers_gained=sum(_int(r.metrics, "subscribersGained") for r in rows),
        subscribers_lost=sum(_int(r.metrics, "subscribersLost") for r in rows),
        likes=sum(_int(r.metrics, "likes") for r in rows),
        comments=sum(_int(r.metrics, "comments") for r in rows),
        shares=sum(_int(r.metrics, "shares") for r in rows),
    )


def _channel_days(db: Session, channel_id: uuid.UUID, start: date, end: date) -> list[AnalyticsSnapshot]:
    return list(
        db.scalars(
            select(AnalyticsSnapshot)
            .where(
                AnalyticsSnapshot.channel_id == channel_id,
                AnalyticsSnapshot.youtube_video_id.is_(None),
                AnalyticsSnapshot.snapshot_date >= start,
                AnalyticsSnapshot.snapshot_date <= end,
            )
            .order_by(AnalyticsSnapshot.snapshot_date)
        )
    )


def _top_videos(db: Session, channel_id: uuid.UUID, start: date, end: date) -> list[AnalyticsVideoOut]:
    rows = db.scalars(
        select(AnalyticsSnapshot).where(
            AnalyticsSnapshot.channel_id == channel_id,
            AnalyticsSnapshot.youtube_video_id.is_not(None),
            AnalyticsSnapshot.snapshot_date >= start,
            AnalyticsSnapshot.snapshot_date <= end,
        )
    )
    per: dict[str, list[AnalyticsSnapshot]] = {}
    for r in rows:
        per.setdefault(str(r.youtube_video_id), []).append(r)
    ranked = sorted(per.items(), key=lambda kv: -sum(_int(r.metrics, "views") for r in kv[1]))[:TOP]
    ids = [vid for vid, _ in ranked]
    projects = {
        str(p.youtube_video_id): p
        for p in db.scalars(
            select(VideoProject).where(
                VideoProject.channel_id == channel_id, VideoProject.youtube_video_id.in_(ids)
            )
        )
    }
    out: list[AnalyticsVideoOut] = []
    for vid, snaps in ranked:
        t = _totals(snaps)
        pcts = [
            (float(r.metrics["averageViewPercentage"]), _int(r.metrics, "views"))
            for r in snaps
            if isinstance(r.metrics.get("averageViewPercentage"), (int, float))
        ]
        weight = sum(v for _, v in pcts)
        project = projects.get(vid)
        out.append(
            AnalyticsVideoOut(
                youtube_video_id=vid,
                title=project.working_title if project else None,
                project_id=project.id if project else None,
                views=t.views,
                engaged_views=t.engaged_views,
                watch_minutes=round(t.watch_hours * 60, 1),
                average_view_duration_s=t.average_view_duration_s,
                average_view_pct=round(sum(p * v for p, v in pcts) / weight, 1) if weight else None,
                likes=t.likes,
                comments=t.comments,
            )
        )
    return out


@router.get(
    "/channels/{channel_id}/analytics",
    response_model=AnalyticsOut,
    responses={400: problem_doc("VALIDATION_ERROR: days must be 7, 28 or 90")},
)
def channel_analytics(
    channel_id: uuid.UUID,
    db: Db,
    p: View,
    days: Annotated[int, Query(description="7, 28 or 90", json_schema_extra={"enum": list(PERIODS)})] = 28,
) -> AnalyticsOut:
    """The Analytics Dashboard of one own channel: the last ``days`` days that have data."""
    if days not in PERIODS:
        raise ProblemError(400, "VALIDATION_ERROR", "Invalid request", "days must be 7, 28 or 90.")
    get_channel(db, channel_id)
    last_day = db.scalar(
        select(func.max(AnalyticsSnapshot.snapshot_date)).where(
            AnalyticsSnapshot.channel_id == channel_id, AnalyticsSnapshot.youtube_video_id.is_(None)
        )
    )
    fetched = db.scalar(
        select(func.max(AnalyticsSnapshot.fetched_at)).where(AnalyticsSnapshot.channel_id == channel_id)
    )
    connected = oauth.current_connection(db, channel_id) is not None
    out = AnalyticsOut(
        channel_id=channel_id, connected=connected, permission=analytics.has_permission(db, channel_id),
        days=days, start=None, end=None, last_fetched_at=fetched, totals=AnalyticsTotalsOut(), previous=None,
        daily=[], traffic_sources=[], top_videos=[],
    )  # fmt: skip
    if last_day is None:
        return out
    start = last_day - timedelta(days=days - 1)
    rows = _channel_days(db, channel_id, start, last_day)
    before = _channel_days(db, channel_id, start - timedelta(days=days), start - timedelta(days=1))
    sources: dict[str, int] = {}
    for r in rows:
        for name, views in (r.metrics.get("trafficSources") or {}).items():
            sources[str(name)] = sources.get(str(name), 0) + int(views or 0)
    total_sources = sum(sources.values())
    out.start = rows[0].snapshot_date if rows else None
    out.end = last_day
    out.totals = _totals(rows)
    out.previous = _totals(before) if len(before) == days else None
    out.daily = [
        AnalyticsDayOut(
            date=r.snapshot_date,
            views=_int(r.metrics, "views"),
            engaged_views=_int(r.metrics, "engagedViews") if "engagedViews" in r.metrics else None,
            watch_minutes=round(float(r.metrics.get("estimatedMinutesWatched") or 0), 1),
            subscribers_net=_int(r.metrics, "subscribersGained") - _int(r.metrics, "subscribersLost"),
        )
        for r in rows
    ]
    out.traffic_sources = [
        TrafficSourceOut(source=k, views=v, share_pct=round(100 * v / total_sources, 1))
        for k, v in sorted(sources.items(), key=lambda kv: -kv[1])
        if total_sources
    ]
    out.top_videos = _top_videos(db, channel_id, start, last_day)
    return out


@router.post(
    "/channels/{channel_id}/analytics/refresh",
    response_model=AnalyticsRefreshOut,
    status_code=202,
    responses={409: problem_doc("NOT_CONNECTED / NEEDS_PERMISSION")},
)
def refresh_analytics(channel_id: uuid.UUID, request: Request, db: Db, p: Refresh) -> AnalyticsRefreshOut:
    """Fetch this channel's analytics now (the daily job does it by itself at 15:40 PKT)."""
    get_channel(db, channel_id)
    if oauth.current_connection(db, channel_id) is None:
        raise ProblemError(409, "NOT_CONNECTED", "Not connected", "Connect this channel to YouTube first.")
    if not analytics.has_permission(db, channel_id):
        raise ProblemError(
            409, "NEEDS_PERMISSION", "Analytics permission needed",
            "Allow TubeForge to read YouTube Analytics for this channel first (channel settings).",
        )  # fmt: skip
    job = defer_in_transaction(
        db, "yt.analytics_refresh", queue=QUEUE_YOUTUBE, args={"channel_id": str(channel_id)},
        queueing_lock=f"analytics:{channel_id}",
    )  # fmt: skip
    record(
        db, actor=p.actor, action="analytics.refresh_requested", entity_type="channel",
        entity_id=str(channel_id), channel_id=channel_id, ip=client_ip(request),
        request_id=request_id(request),
        details={"job_id": job, "at": datetime.now(UTC).isoformat()},
    )  # fmt: skip
    db.commit()
    return AnalyticsRefreshOut(job_id=job)


# ---------------------------------------------------------------------------- own outliers
class OutlierOut(BaseModel):
    """One own video ranked by its first-7-day views against the channel's median (US-4.6)."""

    youtube_video_id: str
    title: str | None = Field(description="The TubeForge project's title; None for a video made elsewhere.")
    project_id: uuid.UUID | None
    format: str | None = Field(description="LONG or SHORT for a TubeForge video; None when not known.")
    first_day: date = Field(description="Day 1: the first day the video appears in the analytics.")
    age_days: int
    views_7d: int = Field(description="Views in the first 7 days.")
    views: int = Field(description="Views on all stored days.")
    engaged_views: int | None
    average_view_duration_s: float | None
    average_view_pct: float | None
    median_7d: float = Field(description="Median first-7-day views of the videos it is compared with.")
    compared_with: int = Field(description="How many of the channel's own videos it is compared with.")
    same_format: bool = Field(description="False: too few videos of its format, compared with all formats.")
    multiple: float
    level: outliers.Level


class OutliersOut(BaseModel):
    channel_id: uuid.UUID
    connected: bool
    permission: bool
    ready: bool
    reason: str | None
    last_day: date | None
    outliers_this_month: int
    best_multiple: float | None
    median_views_7d: float | None
    too_early: int = Field(description="Videos published before TubeForge started reading analytics.")
    items: list[OutlierOut] = Field(description="Ranked by multiple, highest first (up to 100).")


def outlier_out(r: outliers.Ranked) -> OutlierOut:
    return OutlierOut(
        youtube_video_id=r.youtube_video_id, title=r.title, project_id=r.project_id, format=r.format,
        first_day=r.first_day, age_days=r.age_days, views_7d=r.views_7d, views=r.views,
        engaged_views=r.engaged_views,
        average_view_duration_s=round(r.avd_s, 1) if r.avd_s is not None else None,
        average_view_pct=round(r.viewed_pct, 1) if r.viewed_pct is not None else None,
        median_7d=r.median_7d, compared_with=r.peers, same_format=r.same_format, multiple=r.multiple,
        level=r.level,
    )  # fmt: skip


@router.get("/channels/{channel_id}/outliers", response_model=OutliersOut)
def get_outliers(channel_id: uuid.UUID, db: Db, p: View) -> OutliersOut:
    """Channel Trending › Outliers: the channel's own videos ranked by their first-7-day views
    against the median of its last 30 other videos of the same format (ADR-0025, ADR-0050). Only
    this channel's own stored analytics; no YouTube call and no other channel."""
    get_channel(db, channel_id)
    result = outliers.compute(db, channel_id)
    items = [outlier_out(r) for r in result.items]
    first_week = [r.views_7d for r in result.items]
    return OutliersOut(
        channel_id=channel_id, connected=oauth.current_connection(db, channel_id) is not None,
        permission=analytics.has_permission(db, channel_id), ready=result.ready, reason=result.reason,
        last_day=result.last_day, outliers_this_month=outliers.month_outliers(result),
        best_multiple=max((r.multiple for r in result.outliers), default=None),
        median_views_7d=float(statistics.median(first_week)) if first_week else None,
        too_early=result.too_early, items=items,
    )  # fmt: skip
