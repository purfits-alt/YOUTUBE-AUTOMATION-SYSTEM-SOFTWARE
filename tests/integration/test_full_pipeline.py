"""Phase 15 step C1: one video from an approved idea to a scheduled private upload, through every stage.

The stages run as their workers run them (the same functions), with stand-ins only at the edges: a
scripted model behind the AI Provider Gateway, a fake encyclopaedia for research, a tone instead of the
TTS engine, and Google's upload protocol played by ``FakeYouTube``. FFmpeg renders for real. Every
owner gate goes through the API, as the dashboard does: approve research, approve the script, finish
the narration, approve the cut, the made-for-kids and AI-label decisions, and the final approval with
explicit privacy and a ``publishAt`` at least 15 minutes ahead (IMPLEMENTATION_ROADMAP Phase 15,
task 3; the real run on the test channel is the owner's demo)."""

# ruff: noqa: E501  (table-style model answers)
from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, text
from tubeforge_agents import assembly, captions, narration, rendering, thumbnails
from tubeforge_agents import content as pipe
from tubeforge_agents import seo as seo_jobs
from tubeforge_agents import storyboard as sb
from tubeforge_auditors import a23_quality, preupload
from tubeforge_media import audio
from tubeforge_media.tts import engines, registry

from tests.integration import test_approvals as appr
from tests.integration.conftest import Env
from tests.integration.test_content import ScriptedModel, a10_reply, fetcher, idea_item
from tests.integration.test_publishing import YT_CHANNEL, World, world  # noqa: F401  (fixture)
from tests.integration.test_seo import ANSWER as SEO_ANSWER
from tests.integration.test_thumbnails import GOOD as THUMB
from tests.unit import content_fixtures as fx
from tubeforge.audit import Actor
from tubeforge.content import similarity
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    ApprovalRequest,
    AssetRights,
    AuditReport,
    Channel,
    MediaAsset,
    OAuthConnection,
    OwnerValueAdd,
    RenderJob,
    UploadJob,
    VideoIdea,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.secrets import MemoryStore, SecretBox
from tubeforge.youtube import oauth

pytestmark = pytest.mark.integration
FACT = "A budget is a financial plan for a defined period."


@pytest.fixture(autouse=True)
def stand_ins() -> Iterator[None]:
    """Trigram similarity instead of the local model; one second of tone instead of Kokoro/Piper."""
    similarity.reset_similarity(similarity.TrigramSimilarity())

    def speak(_voice: registry.Voice, _text: str, _speed: float) -> bytes:
        return audio.tone(1.0, rate=24_000)

    engines.use_engine(speak)
    yield
    engines.use_engine(None)
    similarity.reset_similarity()


@pytest.fixture
def model() -> ScriptedModel:
    m = ScriptedModel()
    m.replies["A09_RESEARCH"] = lambda _r, ids: {
        "summary": "A budget plans a period; tracking shows where money goes.",
        "key_points": ["Budgets cover a period", "Tracking shows leaks", "Small costs add up"],
        "claims": [{"id": "c1", "text": FACT, "source_document_ids": [ids[0]], "quote": FACT, "as_of": None}],
        "open_questions": [],
        "suggested_structure": [{"section": "Setup", "purpose": "Stakes"}],
        "hook_ideas": ["9,000 rupees gone in a month"],
    }
    m.replies["A10_FACT_CHECKING"] = a10_reply({})
    m.replies["A11_SCRIPTWRITING"] = lambda _r, _ids: fx.long_script()
    m.replies["A12_STORYBOARD"] = lambda _r, _ids: {"scenes": [
        {"first": "s0", "last": "s2", "visual_instruction": "Bold title", "style": "kinetic_text", "on_screen_text": "9,000 rupees gone"},
        {"first": "s3", "last": "s5", "visual_instruction": "Where it went", "style": "motion_graphics"},
        {"first": "s6", "last": "s7", "visual_instruction": "Steps", "style": "kinetic_text", "pattern_interrupt": True},
        {"first": "s8", "last": "s9", "visual_instruction": "Calm close", "style": "kinetic_text"},
    ]}  # fmt: skip
    m.replies["A13_VISUAL_CREATIVE"] = lambda _r, _ids: {"scenes": [
        {"scene_id": "scene1", "template_id": "number_counter", "params": {"value": "9,000", "label": "rupees a month"}, "chart_claim_ids": ["c1"]},
        {"scene_id": "scene2", "template_id": "bullet_reveal", "params": {"title": "Where it went", "items": ["Tea", "Bus", "Top-ups"]}},
        {"scene_id": "scene3", "template_id": "kinetic_title", "params": {"title": "Track it, cap it"}},
        {"scene_id": "scene4", "template_id": "subscribe_reminder_soft", "params": {"text": "If this helped, subscribing helps the channel."}},
    ]}  # fmt: skip
    m.replies["A18_THUMBNAIL_DESIGN"] = lambda _r, _ids: {"concepts": [
        {**THUMB, "frame_time_s": 0.5},
        {**THUMB, "overlay_text": "Stop the leak", "base": "PROCEDURAL", "frame_time_s": None, "layout": "CENTER"},
    ]}  # fmt: skip
    m.replies["A19_YOUTUBE_SEO"] = lambda _r, _ids: SEO_ANSWER
    m.replies["A22_POLICY_AUDITOR"] = lambda _r, _ids: {"score": 100, "findings": []}
    return m


@pytest.fixture
def gw(model: ScriptedModel) -> Gateway:
    box = SecretBox(MemoryStore())
    box.ensure_master_key()
    return Gateway(box, adapters={"ollama": model})  # type: ignore[dict-item]


def command(w: World, project: VideoProject, cmd: str, **body: Any) -> dict[str, Any]:
    """An owner button on the project page, exactly as the dashboard sends it."""
    r = w.client.post(
        f"/api/v1/projects/{project.id}/commands/{cmd}",
        json=body,
        headers={**w.headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code in (200, 202), f"{cmd}: {r.status_code} {r.text}"
    w.db.expire_all()
    out: dict[str, Any] = r.json()
    return out


def state(w: World, project: VideoProject) -> str:
    w.db.expire_all()
    return w.db.get_one(VideoProject, project.id).state


def queued(w: World, task: str) -> list[dict[str, Any]]:
    rows = w.db.execute(
        text("SELECT args FROM procrastinate_jobs WHERE task_name LIKE :t AND status = 'todo' ORDER BY id"),
        {"t": f"%{task}"},
    ).all()
    w.db.commit()
    return [dict(r[0]) for r in rows]


def take(w: World, task: str) -> dict[str, Any]:
    """What a worker does first: take the oldest waiting job of that kind (it is then running)."""
    rows = w.db.execute(
        text(
            "UPDATE procrastinate_jobs SET status = 'doing' WHERE id = (SELECT id FROM procrastinate_jobs"
            " WHERE task_name LIKE :t AND status = 'todo' ORDER BY id LIMIT 1) RETURNING args"
        ),
        {"t": f"%{task}"},
    ).all()
    w.db.commit()
    assert rows, f"no {task} job is waiting"
    return dict(rows[0][0])


def done(w: World, task: str) -> None:
    w.db.execute(
        text(
            "UPDATE procrastinate_jobs SET status = 'succeeded' WHERE task_name LIKE :t AND status = 'doing'"
        ),
        {"t": f"%{task}"},
    )
    w.db.commit()


def test_one_video_from_idea_to_a_scheduled_private_upload(
    world: World,  # noqa: F811  (the fixture imported above)
    gw: Gateway,
    model: ScriptedModel,
    env: Env,
) -> None:
    w, db = world, world.db
    pid: uuid.UUID

    # ---------------------------------------------------------------- idea → project (RESEARCHING)
    ch = Channel(id=uuid7(), name="Purfits Test", state="ACTIVE", content_language="en")
    db.add(ch)
    db.flush()
    item = idea_item("Where my student budget went")
    idea = VideoIdea(id=uuid7(), channel_id=ch.id, state="SHORTLISTED", title=item["title"], angle=item["angle"],
                     format="LONG", source="AGENT", packaging_promise=item["packaging_promise"])  # fmt: skip
    db.add(idea)
    db.commit()
    engine.transition(db, MACHINES["video_idea"], idea.id, "approve", actor=Actor("OWNER", str(env.owner.id)))
    db.commit()
    project = pipe.start_project(db, idea.id)
    pid = project.id
    assert project.state == "RESEARCHING"

    # ---------------------------------------------------------------- research → owner approves
    with fetcher(["Budget", "Poisoned"]) as f:
        pipe.run_research(db, gw, f, pid)
    assert state(w, project) == "RESEARCH_REVIEW"
    db.merge(
        OwnerValueAdd(project_id=pid, own_experience="I logged every purchase for thirty days in a notebook.")
    )
    db.commit()
    command(w, project, "approve-research")
    assert state(w, project) == "SCRIPTING" and queued(w, "content.script")

    # ---------------------------------------------------------------- script → owner approves (locks it)
    take(w, "content.script")
    pipe.run_script(db, gw, pid)
    done(w, "content.script")
    assert state(w, project) == "SCRIPT_REVIEW"
    command(w, project, "approve-script")
    assert state(w, project) == "STORYBOARDING" and queued(w, "content.storyboard")

    # ---------------------------------------------------------------- storyboard → pictures
    take(w, "content.storyboard")
    board = sb.run_storyboard(db, gw, pid)
    done(w, "content.storyboard")
    assert len(sb.scenes_of(db, board.storyboard.id)) == 4
    take(w, "content.visuals")
    sb.run_visuals(db, gw, w.data_dir, pid)
    done(w, "content.visuals")
    assert state(w, project) == "VOICEOVER"

    # ---------------------------------------------------------------- narration → owner moves on
    take(w, "content.narration")
    spoken = narration.run_narration(db, w.data_dir, pid)
    done(w, "content.narration")
    assert spoken.spoken == 4
    command(w, project, "finish-narration")
    assert state(w, project) == "ASSEMBLY" and queued(w, "content.assemble")

    # ---------------------------------------------------------------- assembly → preview → owner approves the cut
    take(w, "content.assemble")
    assembly.run_assembly(db, pid)
    db.commit()
    done(w, "content.assemble")
    preview = take(w, "render.run")
    proxy = rendering.run_render(db, w.data_dir, uuid.UUID(preview["render_id"]))
    done(w, "render.run")
    assert proxy.state == "SUCCEEDED", proxy.message
    assert state(w, project) == "ROUGH_CUT_REVIEW"
    command(w, project, "approve-cut")
    assert state(w, project) == "RENDERING"
    # A long video waits for the night window unless the owner presses "Start now" (they do).
    (waiting,) = queued(w, "render.run")
    now_ = w.client.post(
        f"/api/v1/renders/{waiting['render_id']}/commands/start-now",
        headers={**w.headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert now_.status_code == 200, now_.text

    # ---------------------------------------------------------------- final render → A23 quality check → packaging
    final_job = take(w, "render.run")
    final = rendering.run_render(db, w.data_dir, uuid.UUID(final_job["render_id"]))
    done(w, "render.run")
    assert final.state == "QC_CHECK", final.message
    qc = take(w, "a23.quality_check")
    assert a23_quality.run_quality_check(db, w.data_dir, uuid.UUID(qc["render_id"])).state == "SUCCEEDED"
    done(w, "a23.quality_check")
    after = take(w, "render.after_qc")
    assert rendering.after_quality_check(db, uuid.UUID(after["render_id"])).state == "PACKAGING"
    done(w, "render.after_qc")
    assert state(w, project) == "PACKAGING"
    db.expire_all()
    project = db.get_one(VideoProject, pid)
    render = db.get_one(RenderJob, project.final_render_job_id)
    video = db.get_one(MediaAsset, render.output_asset_id)
    assert video.kind == "RENDER_FINAL" and float(video.duration_s or 0) > 3
    # Nothing without a rights record went into the final video (CLAUDE.md "NEVER").
    inputs = db.get_one(AssetRights, video.id).lineage["inputs"]
    assert len(inputs) >= 8  # 4 pictures + 4 narration takes (+ music, if chosen)
    for item in inputs:
        used = item if isinstance(item, str) else item["asset_id"]
        assert db.get(AssetRights, uuid.UUID(used)) is not None

    # ---------------------------------------------------------------- packaging: thumbnails, title, captions
    shots = thumbnails.run_thumbnails(db, gw, w.data_dir, pid)
    db.commit()
    assert shots.rows
    thumbnails.select_thumbnail(db, project, shots.rows[0])
    seo_jobs.run_seo(db, gw, pid)
    db.commit()
    package = seo_jobs.latest_package(db, pid)
    assert package is not None
    package.selected_title = package.title_options[0]
    db.commit()
    subs = captions.run_captions(db, w.data_dir, pid)
    db.commit()
    assert subs.track is not None

    # The two owner decisions, made explicitly, then the package goes to the final checks.
    made = w.client.post(
        f"/api/v1/projects/{pid}/seo/made-for-kids", json={"made_for_kids": False},
        headers={**w.headers, "Idempotency-Key": str(uuid.uuid4())},
    )  # fmt: skip
    assert made.status_code == 200, made.text
    label = w.client.post(
        f"/api/v1/projects/{pid}/disclosure/confirm",
        json={"value": False, "reason": "Drawn pictures and a TTS voice reading my own script; nothing realistic."},
        headers={**w.headers, "Idempotency-Key": str(uuid.uuid4())},
    )  # fmt: skip
    assert label.status_code == 200, label.text
    value = db.get_one(OwnerValueAdd, pid)
    value.own_opinion = "Small daily buys hurt more than one big purchase."
    value.own_data = "My own receipts: 212 small payments in thirty days."
    value.own_examples = "The tea stall, the bus pass and the phone top-ups."
    value.score = Decimal(80)
    db.commit()
    sent = w.client.post(
        f"/api/v1/projects/{pid}/packaging/submit",
        headers={**w.headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert sent.status_code in (200, 202), sent.text
    assert state(w, project) == "QC_AUDIT"

    # ---------------------------------------------------------------- the five final checks → ready for approval
    take(w, "audit.preupload")
    assert preupload.run(db, pid, gw).state == "READY_FOR_APPROVAL"
    done(w, "audit.preupload")
    results = {
        r.audit_type: r.result for r in db.scalars(select(AuditReport).where(AuditReport.project_id == pid))
    }
    assert results == dict.fromkeys(("CONTENT", "COPYRIGHT", "POLICY", "QUALITY", "THUMBNAIL"), "PASSED")

    # ---------------------------------------------------------------- connect the test channel, approve, upload
    appr._connect(db, ch.id)
    channel = db.get_one(Channel, ch.id)
    channel.youtube_channel_id, channel.private_only_mode = YT_CHANNEL, False
    conn = db.scalars(select(OAuthConnection).where(OAuthConnection.channel_id == ch.id)).one()
    conn.scopes = [oauth.UPLOAD, oauth.FORCE_SSL]
    db.commit()
    publish_at = (datetime.now(UTC) + timedelta(days=2)).replace(microsecond=0)
    row = appr._pending(db, db.get_one(VideoProject, pid))
    appr._reauth(w.client, w.headers)
    decided = appr._decide(
        w.client, w.headers, row.id, row.subject_sha256, decision="APPROVE",
        upload_choices={**appr.PRIVATE, "publish_at": publish_at.isoformat()},
    )  # fmt: skip
    assert decided.status_code == 200, decided.text
    db.expire_all()
    assert db.get_one(ApprovalRequest, row.id).state == "APPROVED"
    job = db.scalars(select(UploadJob).where(UploadJob.project_id == pid)).one()
    (job_id,) = w.queued("yt.upload")
    assert job_id == str(job.id)
    uploaded = w.run_upload(job.id)
    assert uploaded.state in ("UPLOADED", "PROCESSING", "SCHEDULED", "DONE"), uploaded.state
    # Exactly what the owner approved went to YouTube: private, explicit flags, publishAt in the future.
    (meta,) = w.yt.metadata
    assert meta["status"]["privacyStatus"] == "private"
    assert meta["status"]["selfDeclaredMadeForKids"] is False
    assert meta["status"]["containsSyntheticMedia"] is False
    assert meta["status"]["publishAt"].startswith(publish_at.strftime("%Y-%m-%dT%H:%M"))
    assert meta["snippet"]["title"] == package.title_options[0]
    assert len(w.yt.received) == w.yt.total > 0
    for _ in range(3):  # thumbnail, captions, playlist, then the processing poll
        if not w.queued("yt.after_upload"):
            break
        w.run_after(job.id)
    db.expire_all()
    final_job_row = db.get_one(UploadJob, job.id)
    assert w.yt.thumbnails and w.yt.captions
    assert db.get_one(VideoProject, pid).state == "SCHEDULED" and final_job_row.state == "COMPLETED"
    assert final_job_row.youtube_video_id == "vid-9"
