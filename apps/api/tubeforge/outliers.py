"""Own-channel outliers (Phase 13 step E, US-4.6, ADR-0025 and ADR-0050).

A video is an **outlier** when its views in its first 7 days are at least 2 × the median of the
channel's last 30 other videos of the same format, measured the same way; at least 5 × is a **big
outlier**. Everything comes from the owner's own stored YouTube Analytics (ADR-0047): no YouTube
call is made here, and no other channel is ever ranked or compared (ADR-0015, DP-1).

Day 1 of a video is the first day it appears in the stored analytics. A video that was already
there on the channel's first stored day was published before TubeForge started reading analytics:
its first days are unknown, so it is not ranked (it is listed as "too early to tell").
"""

from __future__ import annotations

import statistics
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.db.models import AnalyticsSnapshot, VideoProject

AGE_DAYS = 7
PEERS = 30
MIN_PEERS = 3
OUTLIER = 2.0
BIG_OUTLIER = 5.0
MONTH_DAYS = 30
MAX_ITEMS = 100
NOT_READY = (
    "Outliers need at least {need} of your videos with {d} days of analytics counted from their "
    "first day; {have} so far. Videos published before TubeForge started reading your analytics "
    "are not counted, because their first days are not known."
)

Level = Literal["BIG_OUTLIER", "OUTLIER", "NORMAL"]


@dataclass
class _Video:
    video_id: str
    first_day: date
    days: dict[date, dict[str, float]] = field(default_factory=dict)


@dataclass(frozen=True)
class Ranked:
    youtube_video_id: str
    title: str | None
    project_id: uuid.UUID | None
    format: str | None
    first_day: date
    age_days: int
    views_7d: int
    views: int
    engaged_views: int | None
    avd_s: float | None
    viewed_pct: float | None
    median_7d: float
    peers: int
    same_format: bool
    multiple: float
    level: Level


@dataclass
class Result:
    ready: bool
    reason: str | None
    items: list[Ranked]
    too_early: int
    last_day: date | None

    @property
    def outliers(self) -> list[Ranked]:
        return [r for r in self.items if r.level != "NORMAL"]


def _num(m: dict[str, float], key: str) -> float | None:
    v = m.get(key)
    return float(v) if isinstance(v, int | float) else None


def _videos(db: Session, channel_id: uuid.UUID) -> tuple[list[_Video], date | None, date | None]:
    first_channel_day = db.scalar(
        select(func.min(AnalyticsSnapshot.snapshot_date)).where(AnalyticsSnapshot.channel_id == channel_id)
    )
    last_day = db.scalar(
        select(func.max(AnalyticsSnapshot.snapshot_date)).where(AnalyticsSnapshot.channel_id == channel_id)
    )
    rows = db.execute(
        select(AnalyticsSnapshot.youtube_video_id, AnalyticsSnapshot.snapshot_date, AnalyticsSnapshot.metrics)
        .where(AnalyticsSnapshot.channel_id == channel_id, AnalyticsSnapshot.youtube_video_id.is_not(None))
        .order_by(AnalyticsSnapshot.snapshot_date)
    ).all()
    by_id: dict[str, _Video] = {}
    for row in rows:
        day: date = row.snapshot_date
        metrics: dict[str, object] = row.metrics or {}
        v = by_id.setdefault(str(row.youtube_video_id), _Video(str(row.youtube_video_id), day))
        v.days[day] = {k: float(x) for k, x in metrics.items() if isinstance(x, int | float)}
    return list(by_id.values()), first_channel_day, last_day


def compute(db: Session, channel_id: uuid.UUID) -> Result:
    """Rank the channel's own videos by their first-7-day views against the channel's median."""
    videos, first_channel_day, last_day = _videos(db, channel_id)
    projects = {
        str(p.youtube_video_id): p
        for p in db.scalars(
            select(VideoProject).where(
                VideoProject.channel_id == channel_id,
                VideoProject.youtube_video_id.in_([v.video_id for v in videos]),
                VideoProject.deleted_at.is_(None),
            )
        )
    }
    counted: list[tuple[_Video, int]] = []
    too_early = 0
    for v in videos:
        if v.first_day == first_channel_day:
            too_early += 1  # already published when the analytics started: day 1 unknown
            continue
        if last_day is None or (last_day - v.first_day).days + 1 < AGE_DAYS:
            continue  # younger than 7 days of data
        end = v.first_day + timedelta(days=AGE_DAYS - 1)
        views_7d = sum(int(m.get("views") or 0) for d, m in v.days.items() if d <= end)
        counted.append((v, views_7d))

    need = MIN_PEERS + 1
    if len(counted) < need:
        reason = NOT_READY.format(need=need, d=AGE_DAYS, have=len(counted))
        return Result(False, reason, [], too_early, last_day)

    def fmt_of(v: _Video) -> str | None:
        p = projects.get(v.video_id)
        return p.format if p else None

    counted.sort(key=lambda c: c[0].first_day, reverse=True)  # newest first: "the last 30 videos"
    items: list[Ranked] = []
    for v, views_7d in counted:
        fmt = fmt_of(v)
        others = [(o, n) for o, n in counted if o is not v]
        same = [n for o, n in others if fmt_of(o) == fmt][:PEERS]
        same_format = len(same) >= MIN_PEERS
        peers = same if same_format else [n for _, n in others][:PEERS]
        median = float(statistics.median(peers))
        multiple = views_7d / max(median, 1.0)
        level: Level = (
            "BIG_OUTLIER" if multiple >= BIG_OUTLIER else "OUTLIER" if multiple >= OUTLIER else "NORMAL"
        )
        days = v.days.values()
        views = sum(int(m.get("views") or 0) for m in days)
        engaged = [x for m in days if (x := _num(m, "engagedViews")) is not None]
        weights = [(m.get("views") or 0, _num(m, "averageViewDuration")) for m in days]
        avd_w = sum(float(w) for w, a in weights if a is not None)
        pct_w = [(m.get("views") or 0, _num(m, "averageViewPercentage")) for m in days]
        pct_total = sum(float(w) for w, a in pct_w if a is not None)
        p = projects.get(v.video_id)
        items.append(
            Ranked(
                youtube_video_id=v.video_id,
                title=p.working_title if p else None,
                project_id=p.id if p else None,
                format=fmt,
                first_day=v.first_day,
                age_days=(last_day - v.first_day).days + 1 if last_day else 0,
                views_7d=views_7d,
                views=views,
                engaged_views=round(sum(engaged)) if engaged else None,
                avd_s=sum(float(w) * a for w, a in weights if a is not None) / avd_w if avd_w else None,
                viewed_pct=sum(float(w) * a for w, a in pct_w if a is not None) / pct_total
                if pct_total
                else None,
                median_7d=median,
                peers=len(peers),
                same_format=same_format,
                multiple=round(multiple, 2),
                level=level,
            )
        )
    items.sort(key=lambda r: (-r.multiple, r.youtube_video_id))
    return Result(True, None, items[:MAX_ITEMS], too_early, last_day)


def month_outliers(result: Result) -> int:
    """Outliers whose first day is within the 30 days before the last stored day."""
    if result.last_day is None:
        return 0
    since = result.last_day - timedelta(days=MONTH_DAYS - 1)
    return sum(1 for r in result.outliers if r.first_day >= since)


def by_video(result: Result) -> dict[str, Ranked]:
    return {r.youtube_video_id: r for r in result.items}


def patterns(result: Result, limit: int = 5) -> list[dict[str, str]]:
    """The channel's best own outliers, for A08's idea generation (titles of TubeForge videos only:
    a video not made here has no stored title)."""
    out: list[dict[str, str]] = []
    for r in result.outliers:
        if r.title:
            out.append({"title": r.title[:200], "format": r.format or "", "multiple": f"{r.multiple:.1f}x"})
        if len(out) >= limit:
            break
    return out
