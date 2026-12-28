"""Page speed with a busy owner's data (Phase 15 step E, NFR-PERF-03: pages load in < 2 s).

The database is filled the way about a year of use fills it, then every list the dashboard pages read
is timed through the real API. First measurement (2026-12-27): /pipeline took 189 ms on the build
machine and 0.87 s on GitHub's Windows machine (one query per video); after batching it is 58 ms.
The limit here is 0.6 s per request, so an 8 GB PC about 3x slower than the build machine still
stays under the 2 s target; the slowest are printed (pytest -s)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from tests.integration.conftest import Env, login
from tubeforge.audit import SYSTEM, record
from tubeforge.db.ids import uuid7
from tubeforge.db.models import AgentRun, Channel, Notification, VideoProject
from tubeforge.db.session import get_engine

pytestmark = pytest.mark.integration

CHANNELS, PROJECTS, AUDIT, NOTIFICATIONS, RUNS = 6, 600, 4000, 3000, 4000
STATES = ["IDEA", "SCRIPTING", "VOICEOVER", "ROUGH_CUT_REVIEW", "PACKAGING", "SCHEDULED", "PUBLISHED"]
PAGES = [
    "/api/v1/channels",
    "/api/v1/projects",
    "/api/v1/pipeline",
    "/api/v1/calendar",
    "/api/v1/schedule",
    "/api/v1/approvals",
    "/api/v1/audits",
    "/api/v1/audit-log",
    "/api/v1/agent-runs",
    "/api/v1/agents",
    "/api/v1/notifications",
    "/api/v1/notifications/summary",
    "/api/v1/notification-deliveries",
    "/api/v1/usage",
    "/api/v1/costs/summary",
    "/api/v1/budgets",
    "/api/v1/providers",
    "/api/v1/quota",
    "/api/v1/renders",
    "/api/v1/uploads",
    "/api/v1/assets",
    "/api/v1/growth/suggestions",
    "/api/v1/security/posture",
    "/api/v1/security-events",
    "/api/v1/system/controls",
    "/api/v1/system/backups",
    "/api/v1/settings",
    "/api/v1/voice-profiles",
    "/api/v1/music",
    "/api/v1/trends",
    "/api/v1/niches/reports",
    "/api/v1/auth/me",
]
LIMIT_S = 0.6


def _fill(env: Env) -> None:
    now = datetime.now(UTC)
    with Session(get_engine(env.db_url), expire_on_commit=False) as db:
        agent = db.execute(text("SELECT agent_code FROM agent_configurations LIMIT 1")).scalar_one()
        channels = [
            Channel(
                id=uuid7(),
                name=f"Channel {i}",
                state="ACTIVE",
                content_language="en",
                youtube_channel_id=f"UCspeed{i:017d}",
            )
            for i in range(CHANNELS)
        ]
        db.add_all(channels)
        db.flush()
        projects = [
            VideoProject(
                id=uuid7(),
                channel_id=channels[i % CHANNELS].id,
                working_title=f"Video {i}",
                state=STATES[i % len(STATES)],
                format="LONG" if i % 3 else "SHORT",
                target_duration_s=600,
                render_profile={},
            )
            for i in range(PROJECTS)
        ]
        db.add_all(projects)
        db.flush()
        db.add_all(
            AgentRun(
                id=uuid7(),
                agent_code=agent,
                channel_id=channels[i % CHANNELS].id,
                project_id=projects[i % PROJECTS].id,
                input_sha256="0" * 64,
                input={"n": i},
                output={"ok": True},
                status="SUCCEEDED",
                provider_code="gemini",
                model="m",
                tokens_in=900,
                tokens_out=400,
                duration_ms=1200,
                started_at=now - timedelta(minutes=i),
                finished_at=now - timedelta(minutes=i) + timedelta(seconds=2),
            )
            for i in range(RUNS)
        )
        owner = db.execute(text("SELECT id FROM users LIMIT 1")).scalar_one()
        db.add_all(
            Notification(
                id=uuid7(),
                user_id=owner,
                channel_id=channels[i % CHANNELS].id,
                event_type="render.done",
                severity="INFO",
                title=f"Render {i} finished",
                body="Ready to check.",
                link=None,
                entity_type="project",
                entity_id=projects[i % PROJECTS].id,
                dedup_key=f"speed-{i}",
                read_at=now if i % 2 else None,
            )
            for i in range(NOTIFICATIONS)
        )
        db.commit()
        for i in range(AUDIT):
            record(db, actor=SYSTEM, action="project.advanced", entity_type="project",
                   entity_id=str(projects[i % PROJECTS].id), channel_id=channels[i % CHANNELS].id,
                   details={"n": i})  # fmt: skip
        db.commit()
        assert db.scalar(select(VideoProject.id).limit(1)) is not None


def test_every_dashboard_list_answers_quickly_with_a_busy_database(env: Env) -> None:
    _fill(env)
    client = env.client()
    headers = login(client)
    slow: list[str] = []
    timings: list[tuple[float, str, int]] = []
    for page in PAGES:
        client.get(page, headers=headers)  # warm: the first call loads code, not data
        # Best of two timed calls: GitHub's Windows runners now and then stall one request for
        # about a second, on a different page each time (approvals, then assets; 2026-12-28).
        # A page whose query is slow is slow both times, so it still fails.
        took = float("inf")
        for _ in range(2):
            began = time.perf_counter()
            response = client.get(page, headers=headers)
            took = min(took, time.perf_counter() - began)
        timings.append((took, page, response.status_code))
        assert response.status_code < 500, (page, response.text[:300])
        if took >= LIMIT_S:
            slow.append(f"{page} {took:.2f}s")
    for took, page, status in sorted(timings, reverse=True)[:8]:
        print(f"{took * 1000:7.0f} ms  {status}  {page}")
    assert not slow, slow
