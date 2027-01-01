"""Phase 10 step D: the made-for-kids decision, the AI-label confirmation with a reason, the packaging
checklist, sending the package to the final checks (PACKAGING → QC_AUDIT) and opening it again."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_agents import packaging as pk
from tubeforge_agents import seo as seo_jobs

from tests.integration.conftest import Env, login
from tests.integration.test_content import NOW, ScriptedModel
from tests.integration.test_seo import ANSWER, packaged
from tests.integration.test_storyboard_api import idem
from tubeforge.audit import Actor
from tubeforge.db.models import (
    AuditLog,
    CaptionTrack,
    DisclosureAssessment,
    RenderJob,
    SeoPackage,
    Thumbnail,
    User,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.secrets import MemoryStore, SecretBox

pytestmark = pytest.mark.integration
PASS = {"status": "PASS", "issues": []}


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def model() -> ScriptedModel:
    m = ScriptedModel()
    m.replies["A19_YOUTUBE_SEO"] = lambda _r, _ids: ANSWER
    return m


@pytest.fixture
def gw(model: ScriptedModel) -> Gateway:
    box = SecretBox(MemoryStore())
    box.ensure_master_key()
    return Gateway(box, adapters={"ollama": model})  # type: ignore[dict-item]


def _owner(db: Session) -> User:
    user = db.scalar(select(User).limit(1))
    if user is None:
        user = User(email="owner@example.test", display_name="Owner", password_hash="x", role="OWNER")
        db.add(user)
        db.flush()
    return user


def with_seo(db: Session, gw: Gateway, data_dir: Path) -> VideoProject:
    project = packaged(db, data_dir)
    seo_jobs.run_seo(db, gw, project.id, now=NOW)
    db.commit()
    return project


def complete(db: Session, project: VideoProject, *, language: str = "en") -> None:
    """Everything except the two owner decisions: 3 passing thumbnails (one chosen), a title, captions."""
    job = db.get_one(RenderJob, project.final_render_job_id)
    thumbs = [
        Thumbnail(
            project_id=project.id, channel_id=project.channel_id, asset_id=job.output_asset_id,
            aspect="16:9", concept=f"c{i}", checks=[], passed_checks=True, batch=1,
        )
        for i in range(3)
    ]  # fmt: skip
    db.add_all(thumbs)
    db.flush()
    project.selected_thumbnail_id = thumbs[0].id
    pkg = seo_jobs.latest_package(db, project.id)
    assert pkg is not None
    pkg.selected_title = pkg.title_options[0]
    db.add(
        CaptionTrack(
            project_id=project.id, channel_id=project.channel_id, language=language, format="SRT",
            asset_id=job.output_asset_id, method="SCRIPT_ALIGNED", sync_check=PASS, version=1,
            render_job_id=job.id, notes={},
        )
    )  # fmt: skip
    db.commit()


def open_items(db: Session, project: VideoProject) -> set[str]:
    return {i.code for i in pk.checklist(db, project).items if not i.ok}


def test_owner_decisions_complete_the_checklist_and_send_it_to_the_final_checks(
    db: Session, gw: Gateway, tmp_path: Path
) -> None:
    project = with_seo(db, gw, tmp_path / "data")
    user = _owner(db)
    assert open_items(db, project) == {
        "thumbnails", "thumbnail_chosen", "title", "captions", "made_for_kids", "ai_label"
    }  # fmt: skip
    complete(db, project)
    assert open_items(db, project) == {"made_for_kids", "ai_label"}
    ai_item = next(i for i in pk.checklist(db, project).items if i.code == "ai_label")
    # Owner request 2027-01-01: the open item shows TubeForge's suggestion and where to confirm it.
    assert "TubeForge suggests:" in ai_item.detail and "Use this suggestion" in ai_item.detail
    with pytest.raises(pk.NotAllowedError, match="made_for_kids, ai_label"):
        pk.submit(db, project, user_id=user.id)

    before = seo_jobs.latest_package(db, project.id)
    assert before is not None
    sha = before.content_sha256
    row = pk.decide_made_for_kids(db, project, made_for_kids=False, user_id=user.id)
    assert row.made_for_kids is False and row.made_for_kids_decided_by == user.id
    assert row.content_sha256 != sha  # the hash covers the decision

    with pytest.raises(pk.NotAllowedError, match="reason"):
        pk.confirm_disclosure(db, project, value=False, reason="  too   short ", user_id=user.id)
    a = pk.confirm_disclosure(
        db, project, value=False, reason="Voice is   TTS and music is stock.", user_id=user.id
    )
    assert a.owner_confirmed_value is False and a.owner_reason == "Voice is TTS and music is stock."
    db.commit()

    found = pk.checklist(db, project)
    assert found.ready and found.facts["made_for_kids"] is False
    pk.submit(db, project, user_id=user.id)
    db.commit()
    db.refresh(project)
    assert project.state == "QC_AUDIT"
    with pytest.raises(pk.NotAllowedError, match="being packaged"):
        pk.decide_made_for_kids(db, project, made_for_kids=True, user_id=user.id)

    pk.reopen(db, project, actor=Actor("OWNER", str(user.id)))
    db.commit()
    db.refresh(project)
    assert project.state == "PACKAGING"
    with pytest.raises(pk.NotAllowedError, match="in or after the final checks"):
        pk.reopen(db, project, actor=Actor("OWNER", str(user.id)))


def test_choosing_no_label_against_realistic_ai_needs_a_longer_reason_and_survives_a_rerun(
    db: Session, gw: Gateway, tmp_path: Path
) -> None:
    project = with_seo(db, gw, tmp_path / "data")
    user = _owner(db)
    a = seo_jobs.latest_assessment(db, project.id)
    assert a is not None
    a.recommended_value = True
    db.commit()
    with pytest.raises(pk.NotAllowedError, match="at least 20"):
        pk.confirm_disclosure(db, project, value=False, reason="It is a cartoon.", user_id=user.id)
    pk.confirm_disclosure(
        db, project, value=False, reason="The skyline is clearly a stylised cartoon.", user_id=user.id
    )
    db.commit()
    a.recommended_value = False  # what a new run finds again for the same files
    db.commit()

    seo_jobs.run_seo(db, gw, project.id, now=NOW)  # same files, same reasons → confirmation carried
    db.commit()
    rows = db.scalars(
        select(DisclosureAssessment)
        .where(DisclosureAssessment.project_id == project.id)
        .order_by(DisclosureAssessment.created_at)
    ).all()
    assert len(rows) == 2
    assert rows[-1].owner_confirmed_value is False and rows[-1].owner_reason
    assert rows[-1].recommended_value is False


def test_stale_or_unread_captions_keep_the_checklist_open(db: Session, gw: Gateway, tmp_path: Path) -> None:
    project = with_seo(db, gw, tmp_path / "data")
    complete(db, project, language="ur")
    item = next(i for i in pk.checklist(db, project).items if i.code == "captions")
    assert not item.ok and "Urdu" in item.detail
    track = db.scalar(select(CaptionTrack).where(CaptionTrack.project_id == project.id))
    assert track is not None
    track.owner_reviewed = True
    track.sync_check = {"status": "FAIL", "issues": []}
    db.commit()
    item = next(i for i in pk.checklist(db, project).items if i.code == "captions")
    assert not item.ok and "off the voice" in item.detail


def test_owner_decides_and_sends_through_the_api(db: Session, env: Env, gw: Gateway) -> None:
    with env.client() as client:
        h = login(client)
        data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
        project = with_seo(db, gw, data_dir)
        complete(db, project)
        base = f"/api/v1/projects/{project.id}"

        view = client.get(f"{base}/packaging", headers=h).json()
        assert not view["ready"] and not view["can_submit"] and not view["can_reopen"]
        assert {i["code"] for i in view["items"] if not i["ok"]} == {"made_for_kids", "ai_label"}
        refused = client.post(f"{base}/packaging/submit", headers=idem(h))
        assert refused.status_code == 409 and refused.json()["code"] == "NOT_ALLOWED"

        missing = client.post(f"{base}/seo/made-for-kids", json={}, headers=idem(h))
        assert missing.status_code == 400  # no default: a missing value is a field error
        kids = client.post(f"{base}/seo/made-for-kids", json={"made_for_kids": False}, headers=idem(h))
        assert kids.status_code == 200, kids.text
        assert kids.json()["package"]["made_for_kids"] is False

        disclosure = client.get(f"{base}/disclosure", headers=h).json()
        assert disclosure["reason_min"] == 10 and disclosure["disclosure"]["recommended_value"] is False
        short = client.post(
            f"{base}/disclosure/confirm", json={"value": False, "reason": "tts"}, headers=idem(h)
        )
        assert short.status_code == 409 and "reason" in short.json()["detail"]
        ok = client.post(
            f"{base}/disclosure/confirm",
            json={"value": False, "reason": "TTS voice and stock music only."},
            headers=idem(h),
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["disclosure"]["owner_confirmed_value"] is False
        assert ok.json()["disclosure"]["owner_reason"] == "TTS voice and stock music only."

        sent = client.post(f"{base}/packaging/submit", headers=idem(h))
        assert sent.status_code == 200, sent.text
        out = sent.json()
        assert out["project_state"] == "QC_AUDIT" and out["can_reopen"] and out["note"]
        back = client.post(f"{base}/packaging/reopen", headers=idem(h))
        assert back.status_code == 200 and back.json()["project_state"] == "PACKAGING"
        assert back.json()["can_submit"]

        db.expire_all()
        actions = set(
            db.scalars(select(AuditLog.action).where(AuditLog.action.like("packaging.%"))).all()
        ) | set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("%made_for_kids"))).all())
        assert {"packaging.submitted", "packaging.reopened", "seo.made_for_kids"} <= actions
        versions = db.scalars(select(SeoPackage.version).where(SeoPackage.project_id == project.id)).all()
        assert list(versions) == [1]  # the decision is stored on the version, not a new one
