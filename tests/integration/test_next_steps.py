"""What needs the owner (tubeforge.ps1 status → tubeforge-admin next-steps): read-only, most urgent
first, each line naming where to act (owner request 2027-01-01)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from tests.integration.conftest import Env
from tubeforge import next_steps
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Backup, Channel, SystemSettings, VideoProject

pytestmark = pytest.mark.integration
NOW = datetime.now(UTC)


def _project(db: Session, channel: Channel, state: str, **kw: object) -> VideoProject:
    p = VideoProject(
        id=uuid7(), channel_id=channel.id, format="LONG", state=state, working_title="RAG",
        target_duration_s=600, render_profile={}, **kw,
    )  # fmt: skip
    db.add(p)
    db.flush()
    return p


def test_a_fresh_install_asks_for_a_first_backup_only(env: Env, tmp_path: Path) -> None:
    with Session(create_engine(env.db_url)) as db:
        steps = next_steps.gather(db, tmp_path, now=NOW)
    texts = [s.text for s in steps if "Free space" not in s.text]  # the CI disk may be small
    assert texts == ["No database backup yet: Settings & Integrations › Backups › Back up now."]


def test_urgent_first_and_each_names_where_to_act(env: Env, tmp_path: Path) -> None:
    with Session(create_engine(env.db_url), expire_on_commit=False) as db:
        db.execute(update(SystemSettings).values(emergency_stop=True, publishing_kill_switch=True))
        channel = Channel(name="Tech Explained", state="NEEDS_REAUTH", content_language="en")
        db.add(channel)
        db.flush()
        thumb = uuid7()
        _project(db, channel, "PACKAGING", selected_thumbnail_id=thumb)
        _project(db, channel, "PACKAGING")  # no thumbnail chosen yet: not counted
        _project(db, channel, "BLOCKED")
        db.add(Backup(kind="DB", path="x.dump", status="OK", finished_at=NOW - timedelta(days=5)))
        db.commit()
        steps = next_steps.gather(db, tmp_path, now=NOW)

    levels = [s.level for s in steps]
    assert levels == sorted(levels, key=["CRITICAL", "WARN", "TODO"].index)
    text = "\n".join(s.text for s in steps)
    assert "Emergency Stop is ON" in text and "Clear Emergency Stop" in text
    assert "Tech Explained" in text and "Reconnect with Google" in text
    assert "Uploads are stopped" in text
    assert "1 video has a chosen thumbnail" in text and "Send to the final checks" in text
    assert "A final check found a problem in 1 video" in text
    assert "The last backup is 5 days old" in text
    assert "test-restored" in text


def test_cli_prints_plain_lines(env: Env, capsys: pytest.CaptureFixture[str]) -> None:
    from tubeforge import admin

    code = admin.next_steps()
    out = capsys.readouterr().out
    assert code == 1
    assert "WARN\tNo database backup yet: Settings & Integrations > Backups > Back up now." in out
    assert "›" not in out  # the Windows console may not show it


def test_stuck_videos_say_what_they_wait_for(env: Env, tmp_path: Path) -> None:
    """Owner report 2027-01-02: videos stuck at the voice-over, rendering and editing. Each says what it
    waits for, and jobs no worker took for 15 minutes point at the worker."""
    from sqlalchemy import text

    from tubeforge.queue import defer_in_transaction

    with Session(create_engine(env.db_url), expire_on_commit=False) as db:
        channel = Channel(name="Open Node AI", state="ACTIVE", content_language="en")
        db.add(channel)
        db.flush()
        _project(db, channel, "RENDERING")  # no final render queued
        _project(db, channel, "ROUGH_CUT_REVIEW")
        _project(db, channel, "PAUSED")
        job = defer_in_transaction(db, "content.narration", queue="heavy", args={"project_id": str(uuid7())})
        db.execute(text("UPDATE procrastinate_events SET at = :at WHERE job_id = :j"),
                   {"at": NOW - timedelta(hours=1), "j": job})  # fmt: skip
        db.commit()
        text_ = "\n".join(s.text for s in next_steps.gather(db, tmp_path, now=NOW))
    assert "no final render is running: open Render Manager and press Render again" in text_
    assert "press Approve the cut" in text_
    assert "is paused: open it in Script Studio and press Resume" in text_
    assert "1 job has waited over 15 minutes for the heavy worker" in text_


def test_video_report_shows_stage_renders_and_jobs(env: Env, tmp_path: Path) -> None:
    """tubeforge.ps1 video-report -Title RAG: the owner pastes this when a video is stuck (2027-01-02)."""
    from sqlalchemy import text

    from tubeforge.db.models import RenderJob
    from tubeforge.queue import defer_in_transaction

    with Session(create_engine(env.db_url), expire_on_commit=False) as db:
        channel = Channel(name="Open Node AI", state="ACTIVE", content_language="en")
        db.add(channel)
        db.flush()
        p = _project(db, channel, "RENDERING")
        p.working_title = "Understanding RAG"
        tv = uuid7()
        db.execute(
            text("INSERT INTO timeline_versions (id, project_id, channel_id, version, schema_version,"
                 " timeline, content_sha256, created_by_type, created_by_id) VALUES (:i, :p, :c, 1, '1',"
                 " '{}', :h, 'SYSTEM', 's')"),
            {"i": tv, "p": p.id, "c": channel.id, "h": "a" * 64},
        )  # fmt: skip
        night = "Waiting for the night render window (01:00–07:00). Press Start now."
        db.add(RenderJob(id=uuid7(), project_id=p.id, channel_id=channel.id, timeline_version_id=tv,
                         kind="FINAL", state="WAITING_RESOURCES", preset={}, idempotency_key=str(uuid7()),
                         error_detail=night))  # fmt: skip
        defer_in_transaction(db, "render.run", queue="heavy", args={"project_id": str(p.id)})
        db.commit()
        p.first_at = datetime(2027, 1, 2, 6, 20, tzinfo=UTC)
        db.commit()
        db.execute(text("SET TIME ZONE 'Asia/Karachi'"))  # the owner's PC: times still read in UTC
        db.expire_all()
        lines = "\n".join(next_steps.video_report(db, "rag"))
        assert next_steps.video_report(db, "no such video") == [
            "No video found with “no such video” in its title."
        ]
    assert "“Understanding RAG” (Open Node AI, LONG)" in lines
    assert "stage: RENDERING" in lines
    assert "goes first (Do this video first, since 2027-01-02 06:20 UTC)" in lines
    assert "FINAL WAITING_RESOURCES" in lines and "night render window" in lines
    assert "render.run on heavy: todo, number 1 in the heavy line" in lines


def test_agent_report_names_failing_agents_and_their_last_error(env: Env, tmp_path: Path) -> None:
    """Owner report 2027-01-02: "the AI agents don't do their job". Each agent: on/off, runs, last error."""
    from tubeforge.db.models import AgentRun

    with Session(create_engine(env.db_url), expire_on_commit=False) as db:
        channel = Channel(name="Open Node AI", state="ACTIVE", content_language="en")
        db.add(channel)
        db.flush()
        p = _project(db, channel, "SCRIPTING")

        def run(code: str, status: str, err: str | None, cls: str | None, hours: int) -> AgentRun:
            return AgentRun(id=uuid7(), agent_code=code, project_id=p.id, input_sha256="0" * 64, input={},
                            status=status, error_class=cls, error_detail=err,
                            started_at=NOW - timedelta(hours=hours))  # fmt: skip

        db.add(run("A11_SCRIPTWRITING", "SUCCEEDED", None, None, 1))
        db.add(
            run("A11_SCRIPTWRITING", "FAILED", "The free provider answered 429: rate limit.", "PROVIDER", 1)
        )
        db.add(run("A09_RESEARCH", "FAILED", "No provider is ready.", "UNAVAILABLE", 2))
        db.add(run("A02_NICHE_DISCOVERY", "RUNNING", None, None, 30))  # TubeForge was stopped meanwhile
        db.commit()
        lines = next_steps.agent_report(db, now=NOW)
        video = "\n".join(next_steps.video_report(db, "RAG"))
    text_ = "\n".join(lines)
    assert "A11_SCRIPTWRITING [script] ON: 1 / 1 / 0 / 0" in text_
    assert "last problem: PROVIDER: The free provider answered 429: rate limit." in text_
    assert "A09_RESEARCH [research] ON: 0 / 1 / 0 / 0" in text_ and "No provider is ready." in text_
    assert lines[-1] == "1 agent(s) are off or had no successful run this week."
    assert "A02_NICHE_DISCOVERY ON: 0 / 0 / 0 / 0, last run" in text_ and "left unfinished" in text_
    assert "A15_VOICEOVER [voice-over] ON: no AI, TubeForge's own code does this step" in text_
    assert "A09_RESEARCH FAILED — No provider is ready." in video


def test_a_busy_heavy_worker_names_its_job_the_video_and_how_long(env: Env, tmp_path: Path) -> None:
    """Owner's status 2027-01-02: 13 jobs waited for the heavy worker while it was running. The line says
    what it is busy with (one at a time), or that it looks stuck after 3 hours."""
    from sqlalchemy import text

    from tubeforge.queue import defer_in_transaction

    with Session(create_engine(env.db_url), expire_on_commit=False) as db:
        channel = Channel(name="Open Node AI", state="ACTIVE", content_language="en")
        db.add(channel)
        db.flush()
        p = _project(db, channel, "VOICEOVER")
        waiting = defer_in_transaction(db, "content.assemble", queue="heavy", args={"project_id": str(p.id)})
        busy = defer_in_transaction(db, "content.narration", queue="heavy", args={"project_id": str(p.id)})
        add_worker = "INSERT INTO procrastinate_workers (last_heartbeat) VALUES (:t) RETURNING id"
        worker = db.execute(text(add_worker), {"t": NOW}).scalar_one()
        db.execute(text("UPDATE procrastinate_jobs SET status = 'doing', worker_id = :w WHERE id = :j"),
                   {"w": worker, "j": busy})  # fmt: skip
        db.execute(text("UPDATE procrastinate_events SET at = :at WHERE job_id = :j"),
                   {"at": NOW - timedelta(hours=1), "j": waiting})  # fmt: skip
        db.execute(
            text("DELETE FROM procrastinate_events WHERE job_id = :j AND type = 'started'"), {"j": busy}
        )
        db.execute(text("INSERT INTO procrastinate_events (job_id, type, at) VALUES (:j, 'started', :at)"),
                   {"j": busy, "at": NOW - timedelta(minutes=40)})  # fmt: skip
        db.commit()
        text_ = "\n".join(s.text for s in next_steps.gather(db, tmp_path, now=NOW))
        assert "1 job has waited for the heavy worker (1 × a video cut)" in text_
        assert "busy with a voice-over for “RAG”, for 40 min; the others follow" in text_

        db.execute(text("UPDATE procrastinate_events SET at = :at WHERE job_id = :j AND type = 'started'"),
                   {"j": busy, "at": NOW - timedelta(hours=4)})  # fmt: skip
        db.commit()
        text_ = "\n".join(s.text for s in next_steps.gather(db, tmp_path, now=NOW))
    assert "making a voice-over for “RAG”, for 240 min: that looks stuck" in text_
