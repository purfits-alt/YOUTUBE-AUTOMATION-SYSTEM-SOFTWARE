"""Phase 10 step B: title, description, tags and chapters from A19, checked in code; the AI-disclosure
assessment from the files in the final video; the owner's edits through the API."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import rendering
from tubeforge_agents import seo as seo_jobs

from tests.integration.conftest import Env, login
from tests.integration.test_content import NOW, ScriptedModel
from tests.integration.test_storyboard_api import idem, jobs, project_with_storyboard
from tests.integration.test_thumbnails import PROMISE, QC_PASSED, SYSTEM
from tubeforge.assets import Rights, add_asset
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    DisclosureAssessment,
    FactCheckClaim,
    Notification,
    RenderJob,
    ResearchSource,
    SeoPackage,
    SourceDocument,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.secrets import MemoryStore, SecretBox

pytestmark = pytest.mark.integration
MUSIC = Rights(
    basis="CC_BY",
    licence_name="CC BY 4.0",
    commercial_use_allowed=True,
    attribution_required=True,
    attribution_text="Music: Night Walk by A. Composer (CC BY 4.0)",
)
ANSWER: dict[str, Any] = {
    "title_options": [
        "Where my 9,000 rupees went in one month",
        "You won't believe where my money went",
        "The leak in my student budget",
    ],
    "summary": "A student follows every rupee for a month.\nWhere the money went, and how to stop the leak.",
    "body": "We start with the bank statement, then food, transport and the subscriptions nobody used.",
    "tags": ["student budget", "money tips", "budgeting"],
    "hashtags": ["#budget", "#StudentLife"],
    "chapters": [
        {"scene": 1, "title": "The missing money"},
        {"scene": 2, "title": "Where it went"},
        {"scene": 3, "title": "How to stop it"},
    ],
    "category_hint": "Education",
    "made_for_kids_hint": {"value": False, "reason": "Made for students and adults."},
}


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def model() -> ScriptedModel:
    return ScriptedModel()


@pytest.fixture
def gw(model: ScriptedModel) -> Gateway:
    box = SecretBox(MemoryStore())
    box.ensure_master_key()
    return Gateway(box, adapters={"ollama": model})  # type: ignore[dict-item]


def packaged(db: Session, data_dir: Path, *, state: str = "PACKAGING", voice: str = "TTS") -> VideoProject:
    """A 90-second final video (3 scenes of 30 s) with TTS narration, CC BY music and one fact source."""
    project, scenes = project_with_storyboard(db, state=state)
    project.packaging_promise = dict(PROMISE)
    scenes[0].narration = "Last month 9,000 rupees vanished from my account."
    kw: dict[str, Any] = {
        "channel_id": project.channel_id,
        "project_id": project.id,
        "created_by": ("SYSTEM", "t"),
    }
    video = add_asset(
        db,
        data_dir,
        b"final-" + uuid.uuid4().bytes,
        mime_type="video/mp4",
        kind="RENDER_FINAL",
        origin="RENDER",
        rights=SYSTEM,
        width=1920,
        height=1080,
        duration_s=90,
        **kw,
    )
    still = add_asset(
        db,
        data_dir,
        b"still-" + uuid.uuid4().bytes,
        mime_type="image/png",
        kind="IMAGE",
        origin="PROCEDURAL",
        rights=SYSTEM,
        width=1920,
        height=1080,
        **kw,
    )
    speech = add_asset(
        db,
        data_dir,
        b"speech-" + uuid.uuid4().bytes,
        mime_type="audio/wav",
        kind="AUDIO_NARRATION",
        origin=voice,
        rights=SYSTEM,
        duration_s=90,
        **kw,
    )
    music = add_asset(
        db,
        data_dir,
        b"music-" + uuid.uuid4().bytes,
        mime_type="audio/wav",
        kind="AUDIO_MUSIC",
        origin="STOCK_FREE_API",
        rights=MUSIC,
        duration_s=90,
        **kw,
    )
    tl = tlm.empty("LONG")
    for i, s in enumerate(scenes):
        tl.video.clips.append(
            tlm.VideoClip(
                id=f"s{i + 1}",
                scene_id=str(s.id),
                asset_id=still.id,
                still=True,
                out_s=30,
                start_s=30 * i,
                duration_s=30,
            )
        )
    tl.narration.clips.append(tlm.AudioClip(id="n1", asset_id=speech.id, out_s=90, duration_s=90))
    tl.music.clips.append(tlm.AudioClip(id="m1", asset_id=music.id, out_s=90, duration_s=90))
    tl.duration_s = 90
    version, _ = tlm.save(db, project, tl, by=("SYSTEM", "test"))
    job = RenderJob(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        timeline_version_id=version.id,
        kind="FINAL",
        state="SUCCEEDED",
        preset={"width": 1920, "height": 1080},
        output_asset_id=video.id,
        qc_report=QC_PASSED,
        idempotency_key=f"test:{uuid.uuid4()}",
    )
    src = ResearchSource(
        code=f"WEB:{uuid.uuid4().hex[:8]}", kind="RSS", approval_status="APPROVED", enabled=True
    )
    db.add_all([job, src])
    db.flush()
    doc = SourceDocument(
        source_id=src.id,
        url="https://example.org/student-spending",
        title="Student spending survey",
        fetched_at=NOW,
        content_sha256="a" * 64,
        content_text="Students spend…",
        expires_at=NOW + timedelta(days=90),
    )
    db.add(doc)
    db.flush()
    db.add(
        FactCheckClaim(
            project_id=project.id,
            channel_id=project.channel_id,
            subject_type="SCRIPT_VERSION",
            subject_id=project.id,
            claim_text="Students spend most on food.",
            verdict="SUPPORTED",
            source_document_ids=[doc.id],
            explanation="The survey says so.",
        )
    )
    if state == "PACKAGING":
        project.final_render_job_id = job.id
    db.commit()
    return project


def test_a19_package_checked_in_code_with_sources_credits_chapters_and_disclosure(
    db: Session, gw: Gateway, model: ScriptedModel, tmp_path: Path
) -> None:
    project = packaged(db, tmp_path / "data")
    model.replies["A19_YOUTUBE_SEO"] = lambda _r, _ids: ANSWER
    result = seo_jobs.run_seo(db, gw, project.id, now=NOW)
    row = result.package
    assert result.by == "AGENT+CODE"  # one title was dropped, so the promise filled it up
    assert row.version == 1 and row.selected_title is None and row.created_by_type == "AGENT"
    assert row.title_options == [
        "Where my 9,000 rupees went in one month",
        "The leak in my student budget",
        "Where my 9,000 rupees went",
    ]
    assert any("Title 2" in d for d in row.notes["dropped"])  # the bait title
    assert row.chapters == [
        {"start_s": 0, "title": "The missing money"},
        {"start_s": 30, "title": "Where it went"},
        {"start_s": 60, "title": "How to stop it"},
    ]
    d = row.description
    assert d.startswith("A student follows every rupee")
    assert "Chapters\n0:00 The missing money\n0:30 Where it went\n1:00 How to stop it" in d
    assert "Sources\n- Student spending survey: https://example.org/student-spending" in d
    assert "Credits\n- Music: Night Walk by A. Composer (CC BY 4.0)" in d
    assert d.rstrip().endswith("#budget #StudentLife")
    assert {i["code"] for i in row.misleading_check or []} == {
        "NOT_CHOSEN",
        "COUNT",
    }  # warnings only: choose a title; 3 tags
    assert row.default_language == "en" and row.made_for_kids is None
    assert row.notes["category_hint"] == "Education" and row.notes["made_for_kids_hint"]["value"] is False
    assert len(row.content_sha256) == 64
    a = result.assessment
    assert a.recommended_value is False and a.owner_confirmed_value is None
    assert {r["element"] for r in a.reasons} >= {"Narration by a text-to-speech voice", "Background music"}
    note = db.scalar(select(Notification).where(Notification.event_type == "content.seo_ready"))
    assert note is not None and note.link == f"/projects/{project.id}/seo"
    user = model.users("A19_YOUTUBE_SEO")[0]
    assert "9,000 rupees" in user and "Students spend most on food" not in user  # claims come from the brief


def test_realistic_ai_from_another_app_recommends_the_label_and_no_model_answer_still_gives_a_package(
    db: Session, gw: Gateway, model: ScriptedModel, tmp_path: Path
) -> None:
    from tubeforge.db.models import ExternalEditor, ExternalEditSession

    project = packaged(db, tmp_path / "data", voice="VOICE_CLONE")
    job = db.get_one(RenderJob, project.final_render_job_id)
    editor = db.scalar(select(ExternalEditor).limit(1))
    assert editor is not None
    db.add(
        ExternalEditSession(
            project_id=project.id,
            channel_id=project.channel_id,
            subject="VIDEO",
            editor_code=editor.code,
            handoff_path="x",
            state="RETURNED",
            returned_asset_id=job.output_asset_id,
            declaration={
                "app": "CapCut",
                "plan": "FREE",
                "assets": [],
                "ai_content": "REALISTIC",
                "ai_note": "AI city skyline",
                "confirm": True,
            },
        )
    )
    db.commit()

    def broken(_r: object, _ids: object) -> dict[str, Any]:
        return {"nonsense": True}

    model.replies["A19_YOUTUBE_SEO"] = broken
    result = seo_jobs.run_seo(db, gw, project.id, now=NOW)
    assert result.by == "CODE"
    assert result.package.title_options == ["Where my 9,000 rupees went", "What a late dinner does to sleep"]
    assert result.package.description.startswith(PROMISE["promise_statement"])
    a = result.assessment
    assert a.recommended_value is True
    clone = next(r for r in a.reasons if r["element"] == "Narration in your own cloned voice")
    assert clone["trigger"] is False
    assert any(r["trigger"] and "AI city skyline" in r["element"] for r in a.reasons)


def test_a_passed_final_video_queues_the_title_and_description(db: Session, env: Env, tmp_path: Path) -> None:
    project = packaged(db, tmp_path / "data", state="RENDERING")
    job = db.scalar(select(RenderJob).where(RenderJob.project_id == project.id))
    assert job is not None
    assert rendering.after_quality_check(db, job.id).state == "PACKAGING"
    assert {"project_id": str(project.id)} in jobs(env, "content.seo")
    assert {"project_id": str(project.id)} in jobs(env, "content.thumbnails")


def test_owner_edits_the_package_through_the_api(
    db: Session, env: Env, gw: Gateway, model: ScriptedModel
) -> None:
    with env.client() as client:
        h = login(client)
        data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
        project = packaged(db, data_dir)
        url = f"/api/v1/projects/{project.id}/seo"
        empty = client.get(url, headers=h).json()
        assert empty["package"] is None and empty["can_generate"] and not empty["editable"]
        assert empty["limits"]["description_max_bytes"] == 5000
        queued = client.post(f"{url}/generate", json={"instruction": "mention the survey"}, headers=idem(h))
        assert queued.status_code == 202, queued.text
        assert {"project_id": str(project.id), "instruction": "mention the survey"} in jobs(
            env, "content.seo"
        )
        model.replies["A19_YOUTUBE_SEO"] = lambda _r, _ids: ANSWER
        seo_jobs.run_seo(db, gw, project.id, now=NOW)
        view = client.get(url, headers=h).json()
        pkg = view["package"]
        assert view["editable"] and view["versions"] == 1 and view["duration_s"] == 90
        assert pkg["made_by"] == "AGENT+CODE" and pkg["tags_chars"] == (14 + 2) + 1 + (10 + 2) + 1 + 9
        assert view["disclosure"]["recommended_value"] is False
        body = {
            "base_version": 1,
            "title_options": pkg["title_options"],
            "selected_title": pkg["title_options"][0],
            "description": pkg["description"],
            "tags": pkg["tags"],
            "hashtags": pkg["hashtags"],
            "chapters": pkg["chapters"],
        }

        bad = client.put(
            url,
            json={**body, "selected_title": "x" * 101, "chapters": [{"start_s": 5, "title": "Late start"}]},
            headers=idem(h),
        )
        assert bad.status_code == 422 and bad.json()["code"] == "SEO_RULES"
        assert {e["field"] for e in bad.json()["errors"]} == {"title", "chapters"}
        too_big = client.put(url, json={**body, "description": "ب" * 2501}, headers=idem(h))
        assert too_big.status_code == 422 and too_big.json()["errors"][0]["code"] == "TOO_LONG"
        numbers = client.put(url, json={**body, "selected_title": "7 ways I lost money"}, headers=idem(h))
        assert numbers.json()["errors"][0]["code"] == "NUMBER_NOT_IN_VIDEO"

        saved = client.put(url, json={**body, "tags": ["student budget", "a,b"]}, headers=idem(h))
        assert saved.status_code == 201, saved.text
        out = saved.json()["package"]
        assert out["version"] == 2 and out["created_by_type"] == "OWNER" and out["made_by"] == "OWNER"
        assert out["selected_title"] == "Where my 9,000 rupees went in one month"
        assert out["tags"] == ["student budget", "a b"]
        assert {i["code"] for i in out["issues"]} == {"COUNT"}  # 2 tags: a warning, not an error
        stale = client.put(url, json=body, headers=idem(h))
        assert stale.status_code == 409 and "newer version" in stale.json()["detail"]
        db.expire_all()
        assert db.scalar(
            select(SeoPackage).where(SeoPackage.project_id == project.id, SeoPackage.version == 2)
        )
        assert db.scalar(select(DisclosureAssessment).where(DisclosureAssessment.project_id == project.id))

        project.state = "UPLOADING"
        db.commit()
        locked = client.put(url, json={**body, "base_version": 2}, headers=idem(h))
        assert locked.status_code == 409
        assert client.post(f"{url}/generate", json={}, headers=idem(h)).json()["code"] == "NOT_NOW"
