"""Growth suggestions from the owner's own analytics (Phase 13 step C, A27; ADR-0048).

The numbers are computed here, in code: channel totals against the previous period, traffic
sources, how each video does against the channel's median, format, length and upload day, and
each TubeForge video's audience retention against its own hook and re-hooks. Every number becomes
a **fact** with an id (``F1``…). A27 only writes suggestions and must cite fact ids; the stored
evidence is copied from the facts, so a suggestion can never carry a number the model made up.

Only the owner's own channel (DP-1). Suggestions need at least 3 videos with 7 days of data.
"""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.audit import Actor, record
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AnalyticsSnapshot,
    GrowthSuggestion,
    ScriptVersion,
    VideoIdea,
    VideoProject,
    VideoRetention,
)

KINDS = ("TOPIC", "HOOK", "LENGTH", "THUMBNAIL", "TITLE", "SCHEDULE", "FORMAT")
MIN_VIDEOS = 3
MIN_VIDEO_DAYS = 7
PERIOD_DAYS = 28
MAX_FACTS = 40
MAX_SUGGESTIONS = 7
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
NOT_READY = (
    "Suggestions need at least {n} of your videos with {d} days of analytics each; "
    "{have} so far. They come with the weekly run once there is enough data."
)


class DecisionError(Exception):
    pass


@dataclass(frozen=True)
class Fact:
    id: str
    metric: str
    value: str
    comparison: str
    project_id: str | None = None

    def evidence(self) -> dict[str, str]:
        return {"fact_id": self.id, "metric": self.metric, "value": self.value, "comparison": self.comparison}


@dataclass
class VideoStats:
    video_id: str
    days: list[date] = field(default_factory=list)
    views: int = 0
    first_week_views: int = 0
    viewed_pct: float | None = None
    project: VideoProject | None = None

    @property
    def title(self) -> str:
        return (
            self.project.working_title if self.project else f"video {self.video_id} (not made in TubeForge)"
        )


def _n(x: float) -> str:
    return f"{round(x):,}"


def _pct(x: float) -> str:
    return f"{x:.1f}%"


def _change(now: float, before: float | None) -> str:
    if not before:
        return "no earlier period stored to compare"
    delta = (now - before) / before * 100
    return f"{delta:+.0f}% vs the 28 days before ({_n(before) if before >= 10 else f'{before:.1f}'})"


def video_stats(db: Session, channel_id: uuid.UUID) -> list[VideoStats]:
    rows = db.scalars(
        select(AnalyticsSnapshot)
        .where(AnalyticsSnapshot.channel_id == channel_id, AnalyticsSnapshot.youtube_video_id.is_not(None))
        .order_by(AnalyticsSnapshot.snapshot_date)
    ).all()
    by_video: dict[str, VideoStats] = {}
    weighted: dict[str, tuple[float, float]] = defaultdict(lambda: (0.0, 0.0))
    for row in rows:
        day, m = row.snapshot_date, row.metrics
        s = by_video.setdefault(str(row.youtube_video_id), VideoStats(str(row.youtube_video_id)))
        views = int(m.get("views") or 0)
        s.days.append(day)
        s.views += views
        if len(s.days) <= MIN_VIDEO_DAYS:
            s.first_week_views += views
        if isinstance(m.get("averageViewPercentage"), int | float) and views:
            pv, w = weighted[s.video_id]
            weighted[s.video_id] = (pv + float(m["averageViewPercentage"]) * views, w + views)
    for vid, (pv, w) in weighted.items():
        by_video[vid].viewed_pct = pv / w if w else None
    projects = db.scalars(
        select(VideoProject).where(
            VideoProject.channel_id == channel_id,
            VideoProject.youtube_video_id.in_(list(by_video)),
            VideoProject.deleted_at.is_(None),
        )
    )
    for p in projects:
        by_video[str(p.youtube_video_id)].project = p
    return [s for s in by_video.values() if len(s.days) >= MIN_VIDEO_DAYS]


def readiness(db: Session, channel_id: uuid.UUID) -> str | None:
    """None when there is enough data for suggestions, else why not (shown to the owner)."""
    have = db.scalar(
        select(func.count()).select_from(
            select(AnalyticsSnapshot.youtube_video_id)
            .where(
                AnalyticsSnapshot.channel_id == channel_id, AnalyticsSnapshot.youtube_video_id.is_not(None)
            )
            .group_by(AnalyticsSnapshot.youtube_video_id)
            .having(func.count(func.distinct(AnalyticsSnapshot.snapshot_date)) >= MIN_VIDEO_DAYS)
            .subquery()
        )
    )
    have = int(have or 0)
    if have >= MIN_VIDEOS:
        return None
    return NOT_READY.format(n=MIN_VIDEOS, d=MIN_VIDEO_DAYS, have=have)


class _Facts:
    def __init__(self) -> None:
        self.items: list[Fact] = []

    def add(self, metric: str, value: str, comparison: str, project: VideoProject | None = None) -> None:
        if len(self.items) < MAX_FACTS:
            pid = str(project.id) if project else None
            self.items.append(
                Fact(f"F{len(self.items) + 1}", metric[:160], value[:60], comparison[:240], pid)
            )


def _channel_facts(db: Session, channel_id: uuid.UUID, out: _Facts) -> None:
    days: dict[date, dict[str, Any]] = {
        r.snapshot_date: r.metrics
        for r in db.scalars(
            select(AnalyticsSnapshot).where(
                AnalyticsSnapshot.channel_id == channel_id, AnalyticsSnapshot.youtube_video_id.is_(None)
            )
        )
    }
    if not days:
        return
    last = max(days)
    cur = [days[d] for d in days if last - timedelta(days=PERIOD_DAYS - 1) <= d <= last]
    prev_start = last - timedelta(days=2 * PERIOD_DAYS - 1)
    prev_end = last - timedelta(days=PERIOD_DAYS)
    prev_days = [d for d in days if prev_start <= d <= prev_end]
    prev = [days[d] for d in prev_days] if len(prev_days) >= PERIOD_DAYS // 2 else []

    def total(rows: list[dict[str, Any]], key: str) -> float:
        return float(sum(float(r.get(key) or 0) for r in rows))

    views, pviews = total(cur, "views"), total(prev, "views")
    out.add("views, last 28 days", _n(views), _change(views, pviews or None))
    if all("engagedViews" in r for r in cur) and views:
        share = total(cur, "engagedViews") / views * 100
        before = total(prev, "engagedViews") / pviews * 100 if prev and pviews else None
        out.add(
            "engaged views as a share of views, last 28 days",
            _pct(share),
            f"{before:.1f}% in the 28 days before" if before is not None else "no earlier period stored",
        )
    minutes, pminutes = total(cur, "estimatedMinutesWatched"), total(prev, "estimatedMinutesWatched")
    out.add(
        "watch time, last 28 days (hours)",
        f"{minutes / 60:.1f}",
        _change(minutes / 60, pminutes / 60 or None),
    )
    if views:
        avd = minutes * 60 / views
        pavd = pminutes * 60 / pviews if pviews else None
        out.add(
            "average view duration, last 28 days (seconds)",
            f"{avd:.0f}",
            f"{pavd:.0f} s in the 28 days before" if pavd else "no earlier period stored",
        )
    net = total(cur, "subscribersGained") - total(cur, "subscribersLost")
    pnet = total(prev, "subscribersGained") - total(prev, "subscribersLost") if prev else None
    out.add(
        "subscribers gained minus lost, last 28 days",
        f"{net:+.0f}",
        f"{pnet:+.0f} in the 28 days before" if pnet is not None else "no earlier period stored",
    )
    sources: dict[str, float] = defaultdict(float)
    psources: dict[str, float] = defaultdict(float)
    for rows, acc in ((cur, sources), (prev, psources)):
        for r in rows:
            for k, v in (r.get("trafficSources") or {}).items():
                acc[str(k)] += float(v or 0)
    s_total, p_total = sum(sources.values()), sum(psources.values())
    for src, v in sorted(sources.items(), key=lambda kv: -kv[1])[:3]:
        if not s_total:
            break
        before = psources.get(src, 0) / p_total * 100 if p_total else None
        out.add(
            f"share of views from traffic source {src}, last 28 days",
            _pct(v / s_total * 100),
            f"{before:.1f}% in the 28 days before" if before is not None else "no earlier period stored",
        )


def _video_facts(stats: list[VideoStats], out: _Facts) -> None:
    pcts = [s for s in stats if s.viewed_pct is not None]
    if len(pcts) >= MIN_VIDEOS:
        med = statistics.median(s.viewed_pct or 0 for s in pcts)
        ranked = sorted(pcts, key=lambda s: s.viewed_pct or 0)
        for s in (ranked[-1], ranked[0]):
            out.add(
                f"average % viewed of '{s.title}'",
                _pct(s.viewed_pct or 0),
                f"channel median {med:.1f}% across {len(pcts)} videos",
                s.project,
            )
    if len(stats) >= MIN_VIDEOS:
        med_views = statistics.median(s.first_week_views for s in stats)
        ranked = sorted(stats, key=lambda s: s.first_week_views)
        for s in (ranked[-1], ranked[0]):
            out.add(
                f"views in the first 7 days of '{s.title}'",
                _n(s.first_week_views),
                f"channel median {_n(med_views)} across {len(stats)} videos",
                s.project,
            )
    made = [s for s in stats if s.project is not None]
    by_format: dict[str, list[int]] = defaultdict(list)
    for s in made:
        assert s.project is not None
        by_format[s.project.format].append(s.first_week_views)
    if len(by_format.get("LONG", [])) >= 1 and len(by_format.get("SHORT", [])) >= 1:
        out.add(
            "median views in the first 7 days of Shorts",
            _n(statistics.median(by_format["SHORT"])),
            f"long videos: {_n(statistics.median(by_format['LONG']))} "
            f"({len(by_format['SHORT'])} Shorts, {len(by_format['LONG'])} long videos)",
        )
    longs = [s for s in made if s.project and s.project.format == "LONG" and s.viewed_pct is not None]
    if len(longs) >= 4:
        cut = statistics.median(s.project.target_duration_s for s in longs if s.project)
        shorter = [s.viewed_pct or 0 for s in longs if s.project and s.project.target_duration_s <= cut]
        longer = [s.viewed_pct or 0 for s in longs if s.project and s.project.target_duration_s > cut]
        if shorter and longer:
            out.add(
                f"average % viewed of long videos up to {cut / 60:.0f} min",
                _pct(statistics.mean(shorter)),
                f"{statistics.mean(longer):.1f}% for longer ones ({len(shorter)} vs {len(longer)} videos)",
            )
    if len(stats) >= 4:
        by_day: dict[int, list[int]] = defaultdict(list)
        for s in stats:
            by_day[s.days[0].weekday()].append(s.first_week_views)
        if len(by_day) >= 2:
            best = max(by_day, key=lambda d: statistics.median(by_day[d]))
            out.add(
                f"median views in the first 7 days of videos first seen on a {WEEKDAYS[best]}",
                _n(statistics.median(by_day[best])),
                f"all videos: {_n(statistics.median(s.first_week_views for s in stats))}"
                f" ({len(by_day[best])} of {len(stats)} videos)",
            )


def _point(curve: list[list[float]], pct: float) -> list[float] | None:
    return next((p for p in curve if p[0] * 100 >= pct - 1e-9), curve[-1] if curve else None)


def dips(curve: list[list[float]], after_pct: float) -> list[tuple[float, float, float]]:
    """The sharpest falls after the hook: (position %, drop in points, typical drop per step).

    A dip is a fall of at least 3 × the curve's median step (and ≥ 3 points); the last 5 % (end
    screen) is ignored. The two biggest are returned, by position."""
    steps = [
        (curve[i][0] * 100, (curve[i - 1][1] - curve[i][1]) * 100)
        for i in range(1, len(curve))
        if after_pct < curve[i][0] * 100 < 95
    ]
    falls = [d for _, d in steps if d > 0]
    if not falls:
        return []
    typical = statistics.median(falls)
    big = [(pos, d) for pos, d in steps if d >= max(3 * typical, 3.0)]
    return sorted((pos, d, typical) for pos, d in sorted(big, key=lambda x: -x[1])[:2])


def _retention_facts(db: Session, channel_id: uuid.UUID, out: _Facts) -> None:
    rows = db.execute(
        select(VideoRetention, VideoProject, ScriptVersion)
        .join(
            VideoProject,
            (VideoProject.youtube_video_id == VideoRetention.youtube_video_id)
            & (VideoProject.channel_id == VideoRetention.channel_id),
        )
        .outerjoin(ScriptVersion, ScriptVersion.id == VideoProject.locked_script_version_id)
        .where(VideoRetention.channel_id == channel_id, VideoProject.deleted_at.is_(None))
        .order_by(VideoRetention.through_date.desc())
    ).all()
    hooks: list[tuple[VideoProject, float, list[float]]] = []
    for ret, project, version in rows:
        curve = [[float(x) for x in p] for p in ret.curve if isinstance(p, list) and len(p) == 3]
        if len(curve) < 10:
            continue
        body = version.body if version else {}
        duration = float((version.est_duration_s if version else 0) or project.target_duration_s or 0)
        hook_s = float((body.get("hook") or {}).get("est_s") or 0)
        hook_pct = min(max(hook_s / duration * 100, 1.0), 20.0) if hook_s and duration else 5.0
        point = _point(curve, hook_pct)
        if point is not None:
            hooks.append((project, hook_pct, point))
        rehooks = sorted(
            (float(r.get("at_pct", -1)), str(r.get("technique", "")))
            for r in body.get("re_hooks", [])
            if isinstance(r, dict)
        )
        for pos, drop, typical in dips(curve, hook_pct):
            before = [r for r in rehooks if r[0] <= pos]
            if before and pos - before[-1][0] <= 5:
                at, technique = before[-1]
                where = f"{pos - at:.0f}% of the video after the re-hook at {at:.0f}% ({technique})"
            elif rehooks:
                near = min(rehooks, key=lambda r: abs(r[0] - pos))
                where = f"nearest re-hook at {near[0]:.0f}% ({near[1]})"
            else:
                where = "the script has no re-hooks"
            out.add(
                f"audience drop at {pos:.0f}% of '{project.working_title}'",
                f"-{drop:.1f} points",
                f"{where}; a typical step on this video loses {typical:.1f} points",
                project,
            )
    if not hooks:
        return
    kept = [p[1] * 100 for _, _, p in hooks]
    med = statistics.median(kept) if len(kept) >= 2 else None
    for project, hook_pct, point in hooks[:5]:
        rel = point[2]
        out.add(
            f"viewers still watching at the end of the hook ({hook_pct:.0f}% in)"
            f" of '{project.working_title}'",
            _pct(point[1] * 100),
            (f"channel median {med:.1f}%; " if med is not None else "")
            + f"YouTube relative retention {rel:.2f} (0.5 = typical for videos of this length)",
            project,
        )


def gather_facts(db: Session, channel_id: uuid.UUID) -> list[Fact]:
    out = _Facts()
    _retention_facts(db, channel_id, out)  # first: the hook evidence is the point of this step
    _channel_facts(db, channel_id, out)
    _video_facts(video_stats(db, channel_id), out)
    return out.items


# ----------------------------------------------------------------------------------- decisions
def decide(
    db: Session, suggestion: GrowthSuggestion, decision: str, actor: Actor, *, now: datetime | None = None
) -> VideoIdea | None:
    """ACCEPT or REJECT a NEW suggestion. Accepting one that carries an idea creates that idea
    (Ideas, state SUGGESTED); nothing is ever applied to YouTube."""
    if suggestion.state != "NEW":
        raise DecisionError(f"This suggestion was already decided ({suggestion.state.lower()}).")
    now = now or datetime.now(UTC)
    before = {"state": suggestion.state}
    idea: VideoIdea | None = None
    if decision == "ACCEPT":
        suggestion.state = "ACCEPTED"
        spec = suggestion.idea or {}
        if spec.get("title"):
            idea = VideoIdea(
                id=uuid7(),
                channel_id=suggestion.channel_id,
                state="SUGGESTED",
                title=str(spec["title"])[:100],
                angle=str(spec.get("angle") or suggestion.suggestion)[:500],
                format=spec.get("format") if spec.get("format") in ("LONG", "SHORT") else "LONG",
                originality_notes=f"From a growth suggestion: {suggestion.suggestion}"[:300],
                source="AGENT",
            )
            db.add(idea)
            db.flush()
            suggestion.idea_id = idea.id
    else:
        suggestion.state = "REJECTED"
    suggestion.decided_at = now
    suggestion.decided_by = uuid.UUID(actor.id) if actor.type == "USER" else None
    record(
        db,
        actor=actor,
        action=f"growth.suggestion_{suggestion.state.lower()}",
        entity_type="growth_suggestion",
        entity_id=str(suggestion.id),
        channel_id=suggestion.channel_id,
        before=before,
        after={"state": suggestion.state, "idea_id": str(idea.id) if idea else None},
    )
    return idea
