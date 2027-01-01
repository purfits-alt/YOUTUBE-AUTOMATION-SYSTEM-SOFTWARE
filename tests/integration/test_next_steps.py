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
