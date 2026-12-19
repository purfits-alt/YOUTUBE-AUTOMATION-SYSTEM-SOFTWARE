"""Phase 13 step C (A27, ADR-0048): facts measured from the owner's own analytics, retention dips
against the hook and re-hooks, the evidence-required rule, the owner's decision (accepting creates an
idea) and the Growth API. The model is scripted; nothing leaves the machine."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session
from tubeforge_agents.growth import check_items, run_growth

from tests.integration import test_approvals as appr
from tests.integration.conftest import BASE_URL, Env, login
from tests.integration.test_content import ScriptedModel
from tubeforge import growth
from tubeforge.audit import Actor
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AnalyticsSnapshot,
    Channel,
    GrowthSuggestion,
    OAuthConnection,
    Script,
    ScriptVersion,
    SystemSettings,
    VideoIdea,
    VideoProject,
    VideoRetention,
)
from tubeforge.gateway.adapters import TextRequest
from tubeforge.gateway.core import Gateway
from tubeforge.main import create_app
from tubeforge.secrets import MemoryStore, SecretBox
from tubeforge.youtube import oauth

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
LAST = date(2026, 12, 20)
VIDEOS = ("vidHOOK00001", "vidSECOND002", "vidTHIRD0003", "vidOTHER0004")


@dataclass
class World:
    env: Env
    db: Session
    client: TestClient
    headers: dict[str, str]
    channel: Channel
    model: ScriptedModel
    gw: Gateway
    hooked: VideoProject


def _curve() -> list[list[float]]:
    """Falls 0.5 points per 1 %, with a 10.5-point drop at 31 % (just after the re-hook at 30 %)
    and a 6.5-point drop at 62 % (far from any re-hook)."""
    out, watch = [], 1.0
    for i in range(1, 101):
        watch -= 0.005 + (0.1 if i == 31 else 0) + (0.06 if i == 62 else 0)
        out.append([round(i / 100, 2), round(watch, 3), 0.42])
    return out


def _seed(db: Session, channel: Channel) -> VideoProject:
    # 56 channel days: the last 28 have 20 % more views than the 28 before.
    for i in range(56):
        day = LAST - timedelta(days=i)
        views = 120 if i < 28 else 100
        db.add(
            AnalyticsSnapshot(
                channel_id=channel.id, snapshot_date=day, fetched_at=NOW,
                metrics={"views": views, "engagedViews": views // 2, "estimatedMinutesWatched": views * 3,
                         "subscribersGained": 2, "subscribersLost": 1,
                         "trafficSources": {"YT_SEARCH": views * 0.6, "SUBSCRIBER": views * 0.4}},
            )
        )  # fmt: skip
    # Four videos with 10 days each; the first three were made in TubeForge.
    for n, vid in enumerate(VIDEOS):
        for d in range(10):
            db.add(
                AnalyticsSnapshot(
                    channel_id=channel.id, youtube_video_id=vid, snapshot_date=LAST - timedelta(days=d),
                    fetched_at=NOW, metrics={"views": 50 * (n + 1), "averageViewPercentage": 30.0 + 5 * n},
                )
            )  # fmt: skip
    projects = []
    for n, vid in enumerate(VIDEOS[:3]):
        p = VideoProject(
            id=uuid7(), channel_id=channel.id, working_title=f"Local AI video {n + 1}", state="PUBLISHED",
            format="SHORT" if n == 2 else "LONG", target_duration_s=600, render_profile={},
            youtube_video_id=vid,
        )  # fmt: skip
        db.add(p)
        projects.append(p)
    db.flush()
    hooked = projects[0]
    script = Script(id=uuid7(), project_id=hooked.id, channel_id=channel.id)
    db.add(script)
    db.flush()
    body = {
        "hook": {
            "text": "What if your laptop could finish your code?",
            "est_s": 12,
            "technique": ["QUESTION"],
        },
        "re_hooks": [
            {"at_pct": 30, "technique": "OPEN_LOOP", "text": "But there is a catch."},
            {"at_pct": 75, "technique": "PREVIEW", "text": "Next, the fastest setup."},
        ],
    }
    version = ScriptVersion(
        id=uuid7(), script_id=script.id, version=1, author_type="AGENT", author_id="A11", body=body,
        plain_text="x", word_count=1500, est_duration_s=600, content_sha256="0" * 64, locked=True,
    )  # fmt: skip
    db.add(version)
    db.flush()
    hooked.locked_script_version_id = version.id
    db.add(
        VideoRetention(
            channel_id=channel.id,
            youtube_video_id=VIDEOS[0],
            through_date=LAST,
            curve=_curve(),
            fetched_at=NOW,
        )
    )
    db.commit()
    return hooked


@pytest.fixture
def world(env: Env) -> Iterator[World]:
    app = create_app(env.app_settings)
    engine_ = create_engine(env.db_url)
    model = ScriptedModel()
    box = SecretBox(MemoryStore())
    box.ensure_master_key()
    gw = Gateway(box, adapters={"ollama": model})  # type: ignore[dict-item]
    with TestClient(app, base_url=BASE_URL) as client, Session(engine_, expire_on_commit=False) as db:
        channel = Channel(
            id=uuid7(), name="Open Node AI", state="ACTIVE", content_language="en",
            youtube_channel_id="UCopenNodeAI0000000000001",
        )  # fmt: skip
        db.add(channel)
        db.commit()
        appr._connect(db, channel.id)
        conn = db.scalars(select(OAuthConnection).where(OAuthConnection.channel_id == channel.id)).one()
        conn.scopes = [oauth.UPLOAD, oauth.READONLY, oauth.ANALYTICS]
        db.commit()
        yield World(env, db, client, login(client), channel, model, gw, _seed(db, channel))
    engine_.dispose()


def _facts(w: World) -> dict[str, growth.Fact]:
    return {f.metric: f for f in growth.gather_facts(w.db, w.channel.id)}


def test_facts_compare_periods_videos_and_retention_against_the_hooks(world: World) -> None:
    facts = _facts(world)
    views = facts["views, last 28 days"]
    assert (views.value, views.comparison) == ("3,360", "+20% vs the 28 days before (2,800)")
    assert facts["engaged views as a share of views, last 28 days"].value == "50.0%"
    assert facts["share of views from traffic source YT_SEARCH, last 28 days"].value == "60.0%"
    best = facts["average % viewed of 'video vidOTHER0004 (not made in TubeForge)'"]
    assert (best.value, best.comparison) == ("45.0%", "channel median 37.5% across 4 videos")
    assert "median views in the first 7 days of Shorts" in facts
    # Retention: the hook ends at 12 s of 600 s = 2 %; the dip at 31 % comes 1 % after the re-hook.
    hook = facts["viewers still watching at the end of the hook (2% in) of 'Local AI video 1'"]
    assert hook.value == "99.0%" and "relative retention 0.42" in hook.comparison
    assert hook.project_id == str(world.hooked.id)
    dip = facts["audience drop at 31% of 'Local AI video 1'"]
    assert dip.value == "-10.5 points"
    assert dip.comparison.startswith("1% of the video after the re-hook at 30% (OPEN_LOOP)")
    far = facts["audience drop at 62% of 'Local AI video 1'"]
    assert far.comparison.startswith("nearest re-hook at 75% (PREVIEW)")
    ids = [f.id for f in growth.gather_facts(world.db, world.channel.id)]
    assert ids == [f"F{i}" for i in range(1, len(ids) + 1)]


def test_dips_ignore_the_end_screen_and_gentle_slopes() -> None:
    gentle = [[i / 100, 1 - 0.005 * i, 0.5] for i in range(1, 101)]
    assert growth.dips(gentle, 2) == []
    end = [*gentle[:96], [0.97, 0.3, 0.5], [0.98, 0.2, 0.5]]
    assert growth.dips(end, 2) == []


def _reply(items: list[dict[str, Any]]) -> Any:
    def reply(_req: TextRequest, _ids: list[str]) -> dict[str, Any]:
        return {"items": items}

    return reply


def _item(kind: str, text_: str, facts: list[str], idea: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "kind": kind, "suggestion": text_, "evidence": [{"fact_id": f} for f in facts],
        "experiment": "Try it on the next 2 videos and compare the drop.", "idea": idea,
    }  # fmt: skip


def test_evidence_is_required_and_copied_from_the_facts(world: World) -> None:
    facts = growth.gather_facts(world.db, world.channel.id)
    dip = next(f for f in facts if f.metric.startswith("audience drop at 31%"))
    kept, dropped = check_items(
        [
            _item("HOOK", "Make the re-hook at 30% pay off sooner; viewers leave right after it.", [dip.id]),
            _item("TOPIC", "Make more videos about setups; they hold viewers longer.", []),
            _item("TITLE", "Use the word guaranteed in titles to get more views.", [facts[0].id]),
            _item("LENGTH", "Shorter videos may hold viewers better.", ["F99"]),
        ],
        facts,
    )
    assert [k["kind"] for k in kept] == ["HOOK"]
    assert kept[0]["evidence"] == [dip.evidence()] and kept[0]["project_id"] == world.hooked.id
    assert [d.split(": ", 1)[1] for d in dropped] == [
        "cites no measured fact",
        "forbidden phrase 'guaranteed'",
        "cites no measured fact",
    ]


def test_a27_suggestions_are_stored_and_the_owner_decides(world: World) -> None:
    w = world
    facts = growth.gather_facts(w.db, w.channel.id)
    dip = next(f for f in facts if f.metric.startswith("audience drop at 31%"))
    views = next(f for f in facts if f.metric == "views, last 28 days")
    idea = {"title": "Run a code assistant on an old laptop", "angle": "Real timings on 8 GB RAM.",
            "format": "LONG"}  # fmt: skip
    w.model.replies["A27_GROWTH"] = _reply(
        [
            _item(
                "HOOK", "The re-hook at 30% loses viewers; answer the open loop within 20 seconds.", [dip.id]
            ),
            _item("TOPIC", "Setup videos grew your views; try one more setup guide.", [views.id], idea),
            _item("TITLE", "This one cites a fact that does not exist.", ["F99"]),
        ]
    )
    result = run_growth(w.db, w.gw, w.channel.id, now=NOW)
    assert (len(result.suggestions), len(result.dropped), result.skipped) == (2, 1, None)
    [user] = w.model.users("A27_GROWTH")
    assert f"{dip.id}: {dip.metric} = {dip.value}" in user and "<untrusted_source" in user

    resp = w.client.get(f"/api/v1/growth/suggestions?channel_id={w.channel.id}", headers=w.headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["ready"], body["permission"], body["reason"]) == (True, True, None)
    hook, topic = body["items"]
    assert hook["kind"] == "HOOK" and hook["evidence"][0]["value"] == "-10.5 points"
    assert hook["project_id"] == str(w.hooked.id) and topic["idea"]["title"] == idea["title"]

    # Accepting the TOPIC suggestion creates the idea; nothing else happens.
    url = f"/api/v1/growth/suggestions/{topic['id']}/decision"
    ok = w.client.post(
        url, json={"decision": "ACCEPT"}, headers={**w.headers, "Idempotency-Key": str(uuid.uuid4())}
    )
    assert ok.status_code == 200, ok.text
    made = w.db.get_one(VideoIdea, uuid.UUID(ok.json()["idea_id"]))
    assert (made.title, made.state, made.format, made.source) == (idea["title"], "SUGGESTED", "LONG", "AGENT")
    again = w.client.post(
        url, json={"decision": "REJECT"}, headers={**w.headers, "Idempotency-Key": str(uuid.uuid4())}
    )
    assert (again.status_code, again.json()["code"]) == (409, "ALREADY_DECIDED")
    no = w.client.post(
        f"/api/v1/growth/suggestions/{hook['id']}/decision", json={"decision": "REJECT"},
        headers={**w.headers, "Idempotency-Key": str(uuid.uuid4())},
    )  # fmt: skip
    assert no.json()["state"] == "REJECTED" and no.json()["idea_id"] is None
    actions = w.db.execute(
        text("SELECT action FROM audit_log WHERE entity_type = 'growth_suggestion' ORDER BY id")
    ).scalars()
    assert list(actions) == ["growth.suggestion_accepted", "growth.suggestion_rejected"]

    # A new run replaces only the undecided suggestions.
    w.model.replies["A27_GROWTH"] = _reply(
        [_item("FORMAT", "Shorts reach fewer viewers here so far.", [views.id])]
    )
    run_growth(w.db, w.gw, w.channel.id, now=NOW + timedelta(days=7))
    states = w.db.scalars(
        select(GrowthSuggestion.state).where(GrowthSuggestion.channel_id == w.channel.id)
    ).all()
    assert sorted(states) == ["ACCEPTED", "NEW", "REJECTED"]


def test_not_enough_data_permission_and_emergency_stop(world: World) -> None:
    w = world
    w.db.execute(
        text("DELETE FROM analytics_snapshots WHERE youtube_video_id IN ('vidTHIRD0003', 'vidOTHER0004')")
    )
    w.db.commit()
    reason = growth.readiness(w.db, w.channel.id)
    assert reason is not None and "2 so far" in reason
    assert run_growth(w.db, w.gw, w.channel.id, now=NOW).skipped == reason
    url = f"/api/v1/channels/{w.channel.id}/growth/run"
    refused = w.client.post(url, headers=w.headers)
    assert (refused.status_code, refused.json()["code"]) == (409, "NOT_READY")
    body = w.client.get(f"/api/v1/growth/suggestions?channel_id={w.channel.id}", headers=w.headers).json()
    assert (body["ready"], body["reason"], body["items"]) == (False, reason, [])
    _seed_more(w)
    first = w.client.post(url, headers=w.headers)
    assert first.status_code == 202 and first.json()["job_id"] is not None
    assert w.client.post(url, headers=w.headers).json()["job_id"] is None  # already waiting
    w.db.get_one(SystemSettings, 1).emergency_stop = True
    w.db.commit()
    stopped = w.client.post(url, headers=w.headers)
    assert (stopped.status_code, stopped.json()["code"]) == (409, "STOPPED")
    w.db.get_one(SystemSettings, 1).emergency_stop = False
    conn = w.db.scalars(select(OAuthConnection).where(OAuthConnection.channel_id == w.channel.id)).one()
    conn.scopes = [oauth.UPLOAD, oauth.READONLY]
    w.db.commit()
    missing = w.client.post(url, headers=w.headers)
    assert (missing.status_code, missing.json()["code"]) == (409, "NEEDS_PERMISSION")


def _seed_more(w: World) -> None:
    for vid in VIDEOS[2:]:
        for d in range(8):
            w.db.add(
                AnalyticsSnapshot(
                    channel_id=w.channel.id, youtube_video_id=vid, snapshot_date=LAST - timedelta(days=d),
                    fetched_at=NOW, metrics={"views": 10},
                )
            )  # fmt: skip
    w.db.commit()


def test_disconnect_deletion_covers_retention_and_suggestions(world: World) -> None:
    """DP-4: the analytics-derived rows go with the channel's API data."""
    from tubeforge.youtube import retention

    w = world
    w.db.add(
        GrowthSuggestion(
            id=uuid7(), channel_id=w.channel.id, kind="HOOK", suggestion="x" * 12, state="NEW",
            evidence=[{"fact_id": "F1", "metric": "m", "value": "1", "comparison": "c"}],
        )
    )  # fmt: skip
    w.db.commit()
    retention._delete_channel_api_data(w.db, w.channel.id)
    w.db.commit()
    for model in (AnalyticsSnapshot, VideoRetention, GrowthSuggestion):
        n = w.db.scalar(select(func.count()).select_from(model).where(model.channel_id == w.channel.id))
        assert n == 0, model.__tablename__
    assert json.loads(json.dumps(retention.CHANNEL_DATA_TABLES)) == [
        "analytics_snapshots", "video_retention", "growth_suggestions", "comment_suggestions",
    ]  # fmt: skip


def test_decide_without_an_idea_only_marks_the_state(world: World) -> None:
    w = world
    row = GrowthSuggestion(
        id=uuid7(), channel_id=w.channel.id, kind="HOOK", suggestion="Shorten the intro.", state="NEW",
        evidence=[],
    )  # fmt: skip
    w.db.add(row)
    w.db.commit()
    assert growth.decide(w.db, row, "ACCEPT", Actor("OWNER", str(w.env.owner.id))) is None
    assert row.state == "ACCEPTED" and row.idea_id is None
