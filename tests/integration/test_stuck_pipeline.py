"""Owner report 2026-12-27: "the video stays in editing, it does not move on".

Every way a video could wait for ever between editing and packaging, and what moves it on now:
the same cut assembled again (its preview already exists), a render or a check whose worker stopped
(the PC restarted mid-render), and a render, check or after-check step whose job was lost.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import assembly, rendering
from tubeforge_auditors import a23_quality

from tests.integration.conftest import Env, login
from tests.integration.test_render import NOON, assembled, final_rendered, renders, run
from tubeforge.db.models import ApprovalRequest, RenderJob, SystemSettings, VideoProject
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES

pytestmark = pytest.mark.integration


def later() -> datetime:
    """Ten minutes from now, read when used: a full test run is longer than ten minutes."""
    return datetime.now(UTC) + timedelta(minutes=10)


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def api(env: Env) -> Iterator[tuple[TestClient, dict[str, str]]]:
    with env.client() as client:
        yield client, login(client)


def _state(db: Session, project_id: uuid.UUID) -> str:
    db.expire_all()
    return db.get_one(VideoProject, project_id).state


def _jobs(env: Env, task: str, render_id: uuid.UUID) -> list[str]:
    return [
        str(r[0])
        for r in env.sql(
            "SELECT status FROM procrastinate_jobs WHERE task_name LIKE :t AND args->>'render_id' = :r",
            t=f"%{task}",
            r=str(render_id),
        )
    ]


def _request_changes(client: TestClient, h: dict[str, str], project_id: uuid.UUID) -> None:
    r = client.post(
        f"/api/v1/projects/{project_id}/commands/request-cut-changes",
        json={"note": "Please look again"},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code == 202, r.text


def test_the_same_cut_assembled_again_goes_straight_back_to_review(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp_path)
    assert run(env, db, data_dir, proxy.id, now=lambda: NOON).state == "SUCCEEDED"
    assert _state(db, project.id) == "ROUGH_CUT_REVIEW"

    _request_changes(client, h, project.id)
    assert _state(db, project.id) == "ASSEMBLY"
    assembly.run_assembly(db, project.id)  # the cut comes out the same: its preview is there already
    db.commit()
    assert _state(db, project.id) == "ROUGH_CUT_REVIEW"  # before the fix: stuck at editing for ever
    assert [r.state for r in renders(db, project.id, "PROXY")] == ["SUCCEEDED"]  # nothing rendered twice
    pending = db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.subject_id == project.id, ApprovalRequest.state == "PENDING"
        )
    ).all()
    assert len(pending) == 1
    approved = client.post(
        f"/api/v1/projects/{project.id}/commands/approve-cut",
        json={},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert approved.status_code == 202, approved.text


def test_a_video_already_stuck_at_editing_moves_on_by_itself(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    """Videos stuck before this fix: the reconciler (every 2 minutes) sends them to the review."""
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp_path)
    assert run(env, db, data_dir, proxy.id, now=lambda: NOON).state == "SUCCEEDED"
    _request_changes(client, h, project.id)
    env.sql("DELETE FROM procrastinate_jobs WHERE task_name LIKE '%content.assemble'")  # it ran before

    assert rendering.recover(db, now=datetime.now(UTC)).to_review == []  # just moved: not yet
    db.commit()
    found = rendering.recover(db, now=later())
    db.commit()
    assert found.to_review == [str(project.id)]
    assert _state(db, project.id) == "ROUGH_CUT_REVIEW"
    assert rendering.recover(db, now=later()).to_review == []  # once only


def test_a_render_whose_worker_stopped_runs_again(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    """The PC restarted mid-render: the job stays 'doing' with no worker, the render RUNNING."""
    client, _h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp_path)
    engine.transition(db, MACHINES["render_job"], proxy.id, "start", actor=rendering.RENDERER)
    db.commit()
    env.sql(
        "UPDATE procrastinate_jobs SET status = 'doing', worker_id = NULL WHERE task_name LIKE '%render.run'"
        " AND args->>'render_id' = :r",
        r=str(proxy.id),
    )
    found = rendering.recover(db, now=later())
    db.commit()
    assert len(found.restarted) == 1 and found.restarted[0].startswith("render.run:")
    db.expire_all()
    job = db.get_one(RenderJob, proxy.id)
    assert (job.state, job.attempt) == ("QUEUED", 0)  # not counted as a failed attempt
    assert job.error_detail == rendering.CRASHED
    assert _jobs(env, "render.run", proxy.id) == ["todo"]
    assert run(env, db, data_dir, proxy.id, now=lambda: NOON).state == "SUCCEEDED"
    assert _state(db, project.id) == "ROUGH_CUT_REVIEW"


def test_a_render_whose_job_was_lost_is_queued_again(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, _h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp_path)
    env.sql("DELETE FROM procrastinate_jobs WHERE task_name LIKE '%render.run'")
    assert rendering.recover(db, now=datetime.now(UTC)).requeued == []  # just queued: give it time
    found = rendering.recover(db, now=later())
    db.commit()
    assert found.requeued == [f"render.run:{proxy.id}"]
    assert _jobs(env, "render.run", proxy.id) == ["todo"]
    assert rendering.recover(db, now=later()).requeued == []  # it has its job now
    assert run(env, db, data_dir, proxy.id, now=lambda: NOON).state == "SUCCEEDED"
    assert _state(db, project.id) == "ROUGH_CUT_REVIEW"


def test_a_lost_quality_check_and_a_lost_after_check_step_are_queued_again(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    """The final video is rendered but the project waits at rendering: its next job was lost."""
    data_dir, project, final = final_rendered(api, db, env, tmp_path)
    env.sql("DELETE FROM procrastinate_jobs WHERE task_name LIKE '%a23.quality_check'")
    found = rendering.recover(db, now=later())
    db.commit()
    assert found.requeued == [f"a23.quality_check:{final.id}"]
    assert _jobs(env, "a23.quality_check", final.id) == ["todo"]

    assert a23_quality.run_quality_check(db, data_dir, final.id).state == "SUCCEEDED"
    env.sql("DELETE FROM procrastinate_jobs WHERE task_name LIKE '%render.after_qc'")
    assert _state(db, project.id) == "RENDERING"
    found = rendering.recover(db, now=later())
    db.commit()
    assert found.requeued == [f"render.after_qc:{final.id}"]
    assert rendering.after_quality_check(db, final.id).state == "PACKAGING"
    assert _state(db, project.id) == "PACKAGING"


def test_nothing_moves_while_emergency_stop_is_on(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env, tmp_path: Path
) -> None:
    client, _h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    _project, _proxy = assembled(db, data_dir, tmp_path)
    env.sql("DELETE FROM procrastinate_jobs WHERE task_name LIKE '%render.run'")
    db.get_one(SystemSettings, 1).emergency_stop = True
    db.commit()
    assert rendering.recover(db, now=later()) == rendering.Recovered([], [], [])


def test_the_two_minute_reconcile_job_moves_stuck_videos_on_and_logs_it(
    api: tuple[TestClient, dict[str, str]],
    db: Session,
    env: Env,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tubeforge.config import get_settings
    from tubeforge_workers import maintenance

    client, _h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp_path)
    engine.transition(db, MACHINES["render_job"], proxy.id, "start", actor=rendering.RENDERER)
    db.commit()
    env.sql(
        "UPDATE procrastinate_jobs SET status = 'doing', worker_id = NULL WHERE task_name LIKE '%render.run'"
    )
    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", env.db_url)
    monkeypatch.setenv("TUBEFORGE_HOME", str(env.app_settings.home_dir))
    monkeypatch.setenv("TUBEFORGE_ENV", "test")
    get_settings.cache_clear()
    try:
        out = maintenance.reconcile(0)
    finally:
        get_settings.cache_clear()
    assert len(out["renders"]["restarted"]) == 1
    assert env.sql("SELECT count(*) FROM audit_log WHERE action = 'orch.recovered'") == [(1,)]
    assert _jobs(env, "render.run", proxy.id) == ["todo"]
    assert _state(db, project.id) == "ASSEMBLY"  # the render runs again; then the review follows
