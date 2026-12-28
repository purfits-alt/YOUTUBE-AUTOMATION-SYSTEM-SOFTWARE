"""Phase 13 step A (A26): own-channel YouTube Analytics into snapshots, the dashboard API, the 30-day
check covering every stored video, and the quota row (ADR-0047). Google is faked; nothing leaves."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.orm import Session

from tests.integration import test_approvals as appr
from tests.integration.conftest import BASE_URL, Env, login
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AnalyticsSnapshot,
    Channel,
    OAuthConnection,
    QuotaLedger,
    SystemSettings,
    VideoProject,
    VideoRetention,
)
from tubeforge.main import create_app
from tubeforge.youtube import analytics, oauth, retention
from tubeforge.youtube.client import CallContext, SafeYouTubeClient

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)  # 04:00 PT: yesterday in PT is 2026-12-18
VIDEOS = ("vidOURS00001", "vidOTHER0002")
RETENTION_METRICS = ["audienceWatchRatio", "relativeRetentionPerformance"]


@dataclass
class FakeAnalytics:
    """reports.query: one row per day; traffic sources; two videos per day."""

    params: list[dict[str, str]] = field(default_factory=list)
    refuse_engaged: bool = False
    last_day: date | None = None  # the API leaves out days that are not ready yet
    refuse_revenue: bool = False  # a channel outside the YouTube Partner Program (T5)

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.host != "youtubeanalytics.googleapis.com":
            return httpx.Response(404)
        p = dict(req.url.params)
        self.params.append(p)
        metrics = p["metrics"].split(",")
        if self.refuse_engaged and "engagedViews" in metrics:
            return httpx.Response(
                400, json={"error": {"code": 400, "errors": [{"reason": "badRequest"}],
                                     "message": "The query is not supported."}},
            )  # fmt: skip
        if self.refuse_revenue and "estimatedRevenue" in metrics:
            return httpx.Response(
                403, json={"error": {"code": 403, "errors": [{"reason": "forbidden"}], "message": "No"}}
            )
        start, end = date.fromisoformat(p["startDate"]), date.fromisoformat(p["endDate"])
        if self.last_day is not None:
            end = min(end, self.last_day)
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        dims = p.get("dimensions", "").split(",")
        headers = [{"name": d, "columnType": "DIMENSION"} for d in dims] + [
            {"name": m, "columnType": "METRIC"} for m in metrics
        ]

        def values(n: int) -> list[Any]:
            base = {"views": 100 + n, "engagedViews": 90 + n, "estimatedMinutesWatched": 300.0,
                    "averageViewDuration": 180, "subscribersGained": 3, "subscribersLost": 1, "likes": 9,
                    "comments": 2, "shares": 1, "averageViewPercentage": 42.5,
                    "estimatedRevenue": 1.5}  # fmt: skip
            return [base[m] for m in metrics]

        rows: list[list[Any]] = []
        if dims == ["elapsedVideoTimeRatio"]:
            assert p["filters"].startswith("video==") and metrics == RETENTION_METRICS
            # 100 points: falls from 1.0 to 0.5, with a sharp drop just after 30 % (a re-hook dip).
            for i in range(1, 101):
                watch = 1.0 - 0.005 * i - (0.1 if i > 30 else 0)
                rows.append([round(i / 100, 2), round(watch, 3), 0.5])
            return httpx.Response(200, json={"columnHeaders": headers, "rows": rows})
        if dims == ["day"]:
            rows = [[d.isoformat(), *values(i)] for i, d in enumerate(days)]
        elif dims == ["day", "insightTrafficSourceType"]:
            for d in days:
                rows += [[d.isoformat(), "YT_SEARCH", 60], [d.isoformat(), "SUBSCRIBER", 40]]
        elif dims == ["video"]:
            assert p["startDate"] == p["endDate"] and p["sort"] == "-views" and p["maxResults"] == "200"
            rows = [[VIDEOS[0], *values(10)], [VIDEOS[1], *values(0)]]
        body: dict[str, Any] = {"kind": "youtubeAnalytics#resultTable", "columnHeaders": headers}
        if rows:
            body["rows"] = rows
        return httpx.Response(200, json=body)


@dataclass
class World:
    env: Env
    client: TestClient
    headers: dict[str, str]
    yt: FakeAnalytics
    app: Any
    db: Session
    channel: Channel

    def fetch(self, now: datetime = NOW, **kw: Any) -> analytics.FetchRun:
        run = analytics.fetch_all(
            self.db, self.app.state.secret_box, self.app.state.google_oauth, self.app.state.youtube,
            now=now, **kw,
        )  # fmt: skip
        self.db.commit()
        return run


@pytest.fixture
def world(env: Env, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    yt = FakeAnalytics()
    app = create_app(env.app_settings)
    app.state.youtube = SafeYouTubeClient(transport=httpx.MockTransport(yt))

    def context(db: Session, _box: object, _google: object, channel: Channel, **kw: Any) -> CallContext:
        return CallContext(db=db, gcp_project="default", access_token="t", channel_id=channel.id,
                           job_id=kw.get("job_id"))  # fmt: skip

    monkeypatch.setattr(oauth, "call_context", context)
    engine_ = create_engine(env.db_url)
    with TestClient(app, base_url=BASE_URL) as client, Session(engine_, expire_on_commit=False) as db:
        channel = Channel(
            id=uuid7(), name="Open Node AI", state="ACTIVE", content_language="en",
            youtube_channel_id="UCopenNodeAI0000000000001",
        )  # fmt: skip
        db.add(channel)
        db.commit()
        appr._connect(db, channel.id)
        _scopes(db, channel, (oauth.UPLOAD, oauth.READONLY, oauth.ANALYTICS))
        yield World(env, client, login(client), yt, app, db, channel)
    engine_.dispose()


def _scopes(db: Session, channel: Channel, scopes: tuple[str, ...]) -> None:
    conn = db.scalars(select(OAuthConnection).where(OAuthConnection.channel_id == channel.id)).one()
    conn.scopes = list(scopes)
    db.commit()


def _rows(w: World, *, video: bool) -> list[AnalyticsSnapshot]:
    cond = (
        AnalyticsSnapshot.youtube_video_id.is_not(None)
        if video
        else AnalyticsSnapshot.youtube_video_id.is_(None)
    )
    return list(
        w.db.scalars(
            select(AnalyticsSnapshot)
            .where(AnalyticsSnapshot.channel_id == w.channel.id, cond)
            .order_by(AnalyticsSnapshot.snapshot_date, AnalyticsSnapshot.youtube_video_id)
        )
    )


def test_first_fetch_backfills_28_days_then_adds_new_days_and_refetches_the_last_3(world: World) -> None:
    w = world
    run = w.fetch()
    [one] = run.channels
    assert (one.start, one.end) == (date(2026, 11, 21), date(2026, 12, 18))
    assert (one.channel_days, one.video_rows, one.calls) == (28, 56, 30)
    days = _rows(w, video=False)
    assert len(days) == 28 and days[0].metrics["views"] == 100
    assert days[0].metrics["trafficSources"] == {"YT_SEARCH": 60, "SUBSCRIBER": 40}
    assert days[0].metrics["engagedViews"] == 90 and days[0].metrics["averageViewDuration"] == 180
    video = _rows(w, video=True)[0]
    assert video.youtube_video_id in VIDEOS and video.metrics["averageViewPercentage"] == 42.5
    channel_query = w.yt.params[0]
    assert channel_query["ids"] == "channel==MINE" and channel_query["dimensions"] == "day"
    # Every call is metered in the ANALYTICS bucket at TubeForge's own cost of 1 (migration 0033).
    ledger = w.db.scalars(select(QuotaLedger).where(QuotaLedger.channel_id == w.channel.id)).all()
    assert len(ledger) == 30 and {(r.bucket, r.method, r.units) for r in ledger} == {
        ("ANALYTICS", "youtubeAnalytics.reports.query", 1)
    }

    # A day later: the 3 last stored days again (YouTube revises them) plus the new day.
    w.yt.params.clear()
    [two] = w.fetch(NOW + timedelta(days=1)).channels
    assert (two.start, two.end, two.calls) == (date(2026, 12, 16), date(2026, 12, 19), 2 + 4)
    assert len(_rows(w, video=False)) == 29 and len(_rows(w, video=True)) == 58  # replaced, not doubled
    # Same day again: nothing new, but the last 3 days are refreshed.
    assert w.fetch(NOW + timedelta(days=1)).channels[0].start == date(2026, 12, 17)


def test_days_not_ready_are_left_out_and_engaged_views_fall_back(world: World) -> None:
    w = world
    w.yt.last_day = date(2026, 12, 16)
    w.yt.refuse_engaged = True
    [one] = w.fetch().channels
    assert one.channel_days == 26 and _rows(w, video=False)[-1].snapshot_date == date(2026, 12, 16)
    assert "engagedViews" not in _rows(w, video=False)[0].metrics
    # Each refused query is asked again once without engagedViews (2 calls), traffic sources once.
    assert one.calls == 2 + 1 + 2 * 26


def test_earnings_only_with_the_earnings_permission_and_for_partner_channels(world: World) -> None:
    """T5: estimated earnings are asked for only when the owner allowed the read-only monetary
    permission; a channel outside the Partner Program answers 403 and simply has none."""
    w = world
    [plain] = w.fetch().channels
    assert plain.calls == 30 and "estimatedRevenue" not in _rows(w, video=False)[0].metrics
    assert not any("estimatedRevenue" in p["metrics"] for p in w.yt.params)

    w.db.execute(delete(AnalyticsSnapshot))
    w.db.commit()
    _scopes(w.db, w.channel, (oauth.UPLOAD, oauth.READONLY, oauth.ANALYTICS, oauth.MONETARY))
    w.yt.refuse_revenue = True
    [refused] = w.fetch().channels
    assert refused.calls == 31 and "estimatedRevenue" not in _rows(w, video=False)[0].metrics

    w.db.execute(delete(AnalyticsSnapshot))
    w.db.commit()
    w.yt.refuse_revenue = False
    [paid] = w.fetch().channels
    days = _rows(w, video=False)
    assert paid.calls == 31 and len(days) == 28 and all(d.metrics["estimatedRevenue"] == 1.5 for d in days)


def test_no_permission_emergency_stop_and_kill_switch(world: World) -> None:
    w = world
    _scopes(w.db, w.channel, (oauth.UPLOAD, oauth.READONLY))
    run = w.fetch()
    assert run.needs_permission == 1 and run.channels[0].skipped == "needs the analytics permission"
    assert w.yt.params == []
    _scopes(w.db, w.channel, (oauth.UPLOAD, oauth.READONLY, oauth.ANALYTICS))
    w.db.get_one(SystemSettings, 1).emergency_stop = True
    w.db.commit()
    assert w.fetch().stopped and w.yt.params == []
    w.db.get_one(SystemSettings, 1).emergency_stop = False
    w.db.commit()
    assert w.fetch().channels[0].channel_days == 28


def test_dashboard_api_totals_series_sources_and_top_videos(world: World) -> None:
    w = world
    cid = w.channel.id
    empty = w.client.get(f"/api/v1/channels/{cid}/analytics", headers=w.headers).json()
    assert (empty["connected"], empty["permission"], empty["end"], empty["daily"]) == (True, True, None, [])
    project = _project(w, VIDEOS[0])
    w.fetch()
    resp = w.client.get(f"/api/v1/channels/{cid}/analytics?days=7", headers=w.headers)
    assert resp.status_code == 200, resp.text
    week = resp.json()
    assert (week["start"], week["end"], len(week["daily"])) == ("2026-12-12", "2026-12-18", 7)
    totals = week["totals"]
    # Days 21..27 of the fake: views 121..127.
    assert totals["views"] == sum(range(121, 128)) and totals["engaged_views"] == sum(range(111, 118))
    assert totals["watch_hours"] == 35.0 and totals["subscribers_gained"] == 21
    assert totals["average_view_duration_s"] == round(7 * 300 * 60 / totals["views"], 1)
    assert week["previous"]["views"] == sum(range(114, 121))
    assert week["daily"][0] == {
        "date": "2026-12-12", "views": 121, "engaged_views": 111, "watch_minutes": 300.0,
        "subscribers_net": 2,
    }  # fmt: skip
    assert week["traffic_sources"] == [
        {"source": "YT_SEARCH", "views": 420, "share_pct": 60.0},
        {"source": "SUBSCRIBER", "views": 280, "share_pct": 40.0},
    ]
    top = week["top_videos"]
    assert [v["youtube_video_id"] for v in top] == list(VIDEOS)
    assert (top[0]["title"], top[0]["project_id"]) == (project.working_title, str(project.id))
    assert (top[1]["title"], top[0]["views"], top[0]["average_view_pct"]) == (None, 7 * 110, 42.5)
    month = w.client.get(f"/api/v1/channels/{cid}/analytics?days=28", headers=w.headers).json()
    assert len(month["daily"]) == 28 and month["previous"] is None  # nothing stored before
    assert w.client.get(f"/api/v1/channels/{cid}/analytics?days=5", headers=w.headers).status_code == 400


def _project(w: World, video_id: str, title: str = "Local code completion explained") -> VideoProject:
    project = VideoProject(
        id=uuid7(), channel_id=w.channel.id, working_title=title, state="PUBLISHED", format="LONG",
        target_duration_s=600, render_profile={}, youtube_video_id=video_id,
    )  # fmt: skip
    w.db.add(project)
    w.db.commit()
    return project


def test_retention_of_tubeforge_videos_is_fetched_weekly(world: World) -> None:
    """Phase 13 C (ADR-0048): one retention call per TubeForge video, at most once a week; a video
    made elsewhere gets none."""
    w = world
    _project(w, VIDEOS[0])
    [one] = w.fetch().channels
    assert (one.calls, one.retention) == (30 + 1, 1)
    query = next(p for p in w.yt.params if p.get("dimensions") == "elapsedVideoTimeRatio")
    assert query["filters"] == f"video=={VIDEOS[0]}" and query["startDate"] == "2026-11-21"
    stored = w.db.scalars(select(VideoRetention).where(VideoRetention.channel_id == w.channel.id)).all()
    assert [r.youtube_video_id for r in stored] == [VIDEOS[0]] and len(stored[0].curve) == 100
    assert stored[0].curve[0] == [0.01, 0.995, 0.5] and stored[0].through_date == date(2026, 12, 18)
    assert w.fetch(NOW + timedelta(days=1)).channels[0].retention == 0  # fetched this week
    assert w.fetch(NOW + timedelta(days=8)).channels[0].retention == 1


def test_refresh_queues_one_job_and_needs_the_permission(world: World) -> None:
    w = world
    url = f"/api/v1/channels/{w.channel.id}/analytics/refresh"
    first = w.client.post(url, headers=w.headers)
    assert first.status_code == 202 and first.json()["job_id"] is not None
    assert w.client.post(url, headers=w.headers).json()["job_id"] is None  # already waiting
    n = w.db.scalar(
        text("SELECT count(*) FROM procrastinate_jobs WHERE task_name LIKE '%yt.analytics_refresh'")
    )
    assert n == 1
    _scopes(w.db, w.channel, (oauth.UPLOAD, oauth.READONLY))
    refused = w.client.post(url, headers=w.headers)
    assert (refused.status_code, refused.json()["code"]) == (409, "NEEDS_PERMISSION")


def test_the_30_day_check_covers_videos_known_only_from_analytics(world: World) -> None:
    """DP-3: the analytics of a video removed from YouTube are deleted, even one not made in TubeForge."""
    w = world
    _project(w, VIDEOS[1], "Made in TubeForge, later removed from YouTube")
    w.fetch()
    assert w.db.scalar(select(func.count()).select_from(VideoRetention)) == 1
    seen: list[str] = []

    def videos(req: httpx.Request) -> httpx.Response:
        ids = req.url.params["id"].split(",")
        seen.extend(ids)
        return httpx.Response(200, json={"items": [{"id": VIDEOS[0]}]})

    yt = SafeYouTubeClient(transport=httpx.MockTransport(videos))
    gone = retention._missing_videos(
        w.db, w.app.state.secret_box, w.app.state.google_oauth, yt, w.channel, now=NOW
    )
    assert sorted(seen) == sorted(VIDEOS) and gone == [VIDEOS[1]]
    retention._delete_channel_api_data(w.db, w.channel.id, gone)
    w.db.commit()
    left = w.db.scalar(
        select(func.count())
        .select_from(AnalyticsSnapshot)
        .where(AnalyticsSnapshot.youtube_video_id == VIDEOS[1])
    )
    assert left == 0 and len(_rows(w, video=True)) == 28
    assert w.db.scalar(select(func.count()).select_from(VideoRetention)) == 0  # its retention too


def test_the_analytics_quota_row_keeps_an_owner_row(world: World) -> None:
    row = world.db.execute(
        text(
            "SELECT daily_limit, method_costs FROM quota_config"
            " WHERE gcp_project = 'default' AND bucket = 'ANALYTICS'"
        )
    ).one()
    assert row == (1000, {"youtubeAnalytics.reports.query": 1})
