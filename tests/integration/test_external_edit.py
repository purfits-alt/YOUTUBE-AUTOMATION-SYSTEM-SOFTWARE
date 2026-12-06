"""External editors (ADR-0021, Phase 9 step E): hand-off, re-import with declaration, the same
quality check, licence guard rails, cancel and the built-in final kept."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_agents import external_edit as ext
from tubeforge_agents import rendering
from tubeforge_auditors import a23_quality
from tubeforge_media.render.profiles import preset_for

from tests.integration.conftest import OWNER_PASSWORD, Env
from tests.integration.test_render import (
    NOON,
    api,  # noqa: F401 - fixture
    assembled,
    db,  # noqa: F401 - fixture
    final_rendered,
    renders,
    run,
)
from tubeforge.assets import blob_path
from tubeforge.db.models import (
    AssetRights,
    Channel,
    ExternalEditor,
    ExternalEditSession,
    MediaAsset,
    Notification,
    RenderJob,
    VideoProject,
)

pytestmark = pytest.mark.integration

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
DECLARATION: dict[str, Any] = {
    "app": "x",
    "plan": "PAID",
    "assets": [],
    "ai_content": "NONE",
    "confirm": True,
}


def _key(h: dict[str, str]) -> dict[str, str]:
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def _reauth(client: TestClient, h: dict[str, str]) -> None:
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204


def _enable(client: TestClient, h: dict[str, str], code: str, **extra: Any) -> dict[str, Any]:
    r = client.patch(f"/api/v1/external-editors/{code}", json={"enabled": True, **extra}, headers=h)
    assert r.status_code == 200, r.text
    return dict(r.json())


def _prepare(db: Session, data_dir: Path, session_id: str) -> list[tuple[str, Path]]:  # noqa: F811
    launched: list[tuple[str, Path]] = []
    session = db.get_one(ExternalEditSession, uuid.UUID(session_id))
    render_id = session.source_asset_ids[0]
    job = db.scalar(select(RenderJob).where(RenderJob.output_asset_id == render_id))
    assert job is not None

    def launcher(editor: ExternalEditor, folder: Path) -> bool:
        launched.append((editor.code, folder))
        return True

    out = ext.prepare_handoff(db, data_dir, session.id, job.id, launcher=launcher)
    assert out.state == "HANDED_OFF", out
    return launched


def _file(db: Session, data_dir: Path, job: RenderJob) -> Path:  # noqa: F811
    asset = db.get_one(MediaAsset, job.output_asset_id)
    return blob_path(data_dir, asset.sha256, asset.mime_type)


def test_edit_the_cut_in_another_app_and_bring_it_back(
    api: tuple[TestClient, dict[str, str]],  # noqa: F811
    db: Session,  # noqa: F811
    env: Env,
    tmp_path: Path,
) -> None:
    client, h = api
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, proxy = assembled(db, data_dir, tmp_path)
    assert run(env, db, data_dir, proxy.id, now=lambda: NOON).state == "SUCCEEDED"
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "ROUGH_CUT_REVIEW"

    # Every editor is off until the owner enables it (Settings, password again).
    editors = {e["code"]: e for e in client.get("/api/v1/external-editors", headers=h).json()}
    assert {"canva", "capcut", "inshot", "filmora", "davinci", "kdenlive"} <= set(editors)
    assert not any(e["enabled"] for e in editors.values())
    assert editors["capcut"]["flagged_library"]["MUSIC"] == "CapCut library music"
    assert editors["filmora"]["watermark_on_free_plan"] is True
    start = f"/api/v1/projects/{project.id}/external-edit"
    off = client.post(start, json={"editor_code": "kdenlive"}, headers=_key(h))
    assert off.status_code == 409 and "Enable it in Settings" in off.json()["detail"]
    url = "/api/v1/external-editors/kdenlive"
    assert client.patch(url, json={"enabled": True}, headers=h).json()["code"] == "REAUTH_REQUIRED"
    _reauth(client, h)
    bad = client.patch(url, json={"exe_path": "kdenlive.exe"}, headers=h)
    assert bad.status_code == 400 and "full path" in bad.json()["detail"]
    assert client.patch(url, json={"exe_path": str(tmp_path / "missing.exe")}, headers=h).status_code == 400
    exe = tmp_path / "kdenlive.exe"
    exe.write_bytes(b"MZ")
    assert _enable(client, h, "kdenlive", exe_path=str(exe))["exe_path"] == str(exe)

    # Hand-off: the project waits for the edit; a worker prepares and opens the folder.
    started = client.post(start, json={"editor_code": "kdenlive"}, headers=_key(h))
    assert started.status_code == 202, started.text
    session = started.json()
    assert (
        session["state"] == "HANDED_OFF" and not session["ready"] and session["editor"]["name"] == "Kdenlive"
    )
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "EXTERNAL_EDITING"
    assert env.sql(
        "SELECT count(*) FROM procrastinate_jobs WHERE task_name LIKE '%external_edit.handoff'"
    )[0][0] == 1  # fmt: skip
    launched = _prepare(db, data_dir, session["id"])
    folder = Path(session["handoff_path"])
    assert launched == [("kdenlive", folder)]
    names = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert "README.txt" in names and "01-video-preview-540p.mp4" in names
    assert any(n.startswith("scenes/scene-01.") for n in names) and any(
        n.startswith("narration/") for n in names
    )
    readme = (folder / "README.txt").read_text(encoding="utf-8")
    p = preset_for("FINAL", project.render_profile, project.format)
    assert f"{p.width}x{p.height}" in readme and "'return' folder" in readme and "-14 LUFS" in readme
    got = client.get(f"/api/v1/external-edit-sessions/{session['id']}", headers=h).json()
    assert got["ready"] and got["files"] == []

    # The export comes back through the browser into the return folder; only plain names there.
    data = (folder / "01-video-preview-540p.mp4").read_bytes()
    bad_type = client.put(
        f"/api/v1/external-edit-sessions/{session['id']}/upload?name=edit.exe", content=data, headers=h
    )
    assert bad_type.status_code == 400
    up = client.put(
        f"/api/v1/external-edit-sessions/{session['id']}/upload?name=..%2F..%2Fmy%20edit.mp4",
        content=data,
        headers={**h, "Content-Type": "video/mp4"},
    )
    assert up.status_code == 200, up.text
    assert [f["name"] for f in up.json()["files"]] == ["my edit.mp4"]
    assert (folder / "return" / "my edit.mp4").is_file()

    back = f"/api/v1/external-edit-sessions/{session['id']}/return"
    escape = client.post(
        back, json={"file_name": "../README.txt", "declaration": DECLARATION}, headers=_key(h)
    )
    assert escape.status_code == 409
    no_confirm = {**DECLARATION, "confirm": False}
    assert (
        client.post(
            back, json={"file_name": "my edit.mp4", "declaration": no_confirm}, headers=_key(h)
        ).status_code
        == 400
    )
    decl = {**DECLARATION, "app": "Kdenlive", "plan": "FREE"}
    r = client.post(back, json={"file_name": "my edit.mp4", "declaration": decl}, headers=_key(h))
    assert r.status_code == 202, r.text
    out = r.json()
    assert out["state"] == "QC_CHECK" and out["editor_name"] == "Kdenlive" and out["allowed_commands"] == []
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "RENDERING"
    job = db.get_one(RenderJob, uuid.UUID(out["id"]))
    asset = db.get_one(MediaAsset, job.output_asset_id)
    rights = db.get_one(AssetRights, asset.id)
    assert asset.origin == "EXTERNAL_EDIT" and asset.kind == "RENDER_FINAL"
    assert rights.rights_basis == "OWNER_CREATED" and rights.commercial_use_allowed
    assert rights.lineage["declaration"]["plan"] == "FREE" and rights.lineage["editor"] == "kdenlive"
    assert (folder / "return" / "my edit.mp4").is_file()  # copied, never moved
    s = db.get_one(ExternalEditSession, uuid.UUID(session["id"]))
    assert (
        s.state == "RETURNED" and s.returned_asset_id == asset.id and s.declaration == {**decl, "ai_note": ""}
    )

    # The same quality check as TubeForge's own render: the 540p preview is the wrong size; the owner
    # fixes it in the app (nothing is re-rendered automatically) or accepts it.
    assert a23_quality.run_quality_check(db, data_dir, job.id).state == "QC_FAILED"
    findings = {f["code"]: f for f in a23_report(db, job)}
    assert "RESOLUTION_WRONG" in findings and not findings["RESOLUTION_WRONG"]["auto_fixable"]
    assert "Kdenlive" in findings["RESOLUTION_WRONG"]["remediation"]
    assert rendering.after_quality_check(db, job.id).state == "FAILED"
    assert len(renders(db, project.id, "FINAL")) == 1  # no automatic re-render of an external edit


def a23_report(db: Session, job: RenderJob) -> list[dict[str, Any]]:  # noqa: F811
    report = rendering.quality_report(db, db.get_one(RenderJob, job.id))
    assert report is not None
    return list(report.findings)


def in_packaging(
    api: tuple[TestClient, dict[str, str]],  # noqa: F811
    db: Session,  # noqa: F811
    env: Env,
    tmp: Path,
) -> tuple[Path, VideoProject, RenderJob]:
    data_dir, project, final = final_rendered(api, db, env, tmp)
    assert a23_quality.run_quality_check(db, data_dir, final.id).state == "SUCCEEDED"
    assert rendering.after_quality_check(db, final.id).state == "PACKAGING"
    db.expire_all()
    project = db.get_one(VideoProject, project.id)
    assert project.final_render_job_id == final.id
    return data_dir, project, final


def test_library_music_needs_proof_and_the_built_in_final_is_kept(
    api: tuple[TestClient, dict[str, str]],  # noqa: F811
    db: Session,  # noqa: F811
    env: Env,
    tmp_path: Path,
) -> None:
    client, h = api
    data_dir, project, built_in = in_packaging(api, db, env, tmp_path)
    db.get_one(Channel, project.channel_id).is_monetised = True
    db.commit()
    _reauth(client, h)
    _enable(client, h, "capcut")
    session = client.post(
        f"/api/v1/projects/{project.id}/external-edit", json={"editor_code": "capcut"}, headers=_key(h)
    ).json()
    _prepare(db, data_dir, session["id"])
    folder = Path(session["handoff_path"])
    assert (folder / "01-video-final.mp4").is_file()  # from packaging: the full-quality final
    shutil.copyfile(_file(db, data_dir, built_in), folder / "return" / "capcut-export.mp4")

    back = f"/api/v1/external-edit-sessions/{session['id']}/return"
    decl = {
        "app": "CapCut", "plan": "FREE", "ai_content": "NONE", "confirm": True,
        "assets": [{"kind": "MUSIC", "name": "Happy beat", "licence": "CapCut library"}],
    }  # fmt: skip
    blocked = client.post(back, json={"file_name": "capcut-export.mp4", "declaration": decl}, headers=_key(h))
    assert blocked.status_code == 409 and blocked.json()["code"] == "BLOCKED_LIBRARY_ITEM"
    assert "CapCut library music: Happy beat" in blocked.json()["detail"]
    db.expire_all()
    assert db.get_one(VideoProject, project.id).state == "EXTERNAL_EDITING"

    not_proof = client.put(
        f"/api/v1/external-edit-sessions/{session['id']}/proof", content=b"hello", headers=h
    )
    assert not_proof.status_code == 415
    proof = client.put(f"/api/v1/external-edit-sessions/{session['id']}/proof", content=PNG, headers=h)
    assert proof.status_code == 200 and proof.json()["has_proof"]
    r = client.post(back, json={"file_name": "capcut-export.mp4", "declaration": decl}, headers=_key(h))
    assert r.status_code == 202, r.text
    external = db.get_one(RenderJob, uuid.UUID(r.json()["id"]))
    rights = db.get_one(AssetRights, external.output_asset_id)
    assert rights.commercial_use_allowed and rights.proof_asset_id is not None
    assert rights.lineage["flagged_items"] == ["CapCut library music: Happy beat"]

    # The same file passes the same check and becomes the project's video ...
    assert a23_quality.run_quality_check(db, data_dir, external.id).state == "SUCCEEDED"
    assert rendering.after_quality_check(db, external.id).state == "PACKAGING"
    db.expire_all()
    assert db.get_one(VideoProject, project.id).final_render_job_id == external.id
    listed = {x["id"]: x for x in client.get(f"/api/v1/projects/{project.id}/renders", headers=h).json()}
    assert listed[str(external.id)]["is_master"] and not listed[str(built_in.id)]["is_master"]

    # ... and the owner can switch back to TubeForge's own final at any time.
    restored = client.post(f"/api/v1/projects/{project.id}/use-built-in-final", headers=h)
    assert restored.status_code == 200 and restored.json()["id"] == str(built_in.id)
    assert restored.json()["is_master"]
    db.expire_all()
    assert db.get_one(VideoProject, project.id).final_render_job_id == built_in.id


def test_cancel_goes_back_and_the_watcher_tells_the_owner(
    api: tuple[TestClient, dict[str, str]],  # noqa: F811
    db: Session,  # noqa: F811
    env: Env,
    tmp_path: Path,
) -> None:
    client, h = api
    data_dir, project, built_in = in_packaging(api, db, env, tmp_path)
    _reauth(client, h)
    _enable(client, h, "inshot")
    custom = client.post(
        "/api/v1/external-editors",
        json={"name": "My Editor", "kind": "WEB", "launch_type": "URL", "url": "http://example.com"},
        headers=h,
    )
    assert custom.status_code == 400  # https only
    custom = client.post(
        "/api/v1/external-editors",
        json={"name": "My Editor", "kind": "WEB", "launch_type": "URL", "url": "https://editor.example.com/"},
        headers=h,
    )
    assert (
        custom.status_code == 201 and custom.json()["code"] == "custom:my-editor" and custom.json()["enabled"]
    )

    session = client.post(
        f"/api/v1/projects/{project.id}/external-edit", json={"editor_code": "inshot"}, headers=_key(h)
    ).json()
    _prepare(db, data_dir, session["id"])
    shutil.copyfile(_file(db, data_dir, built_in), Path(session["return_path"]) / "phone.mp4")
    later = rendering_now_plus(60)
    assert ext.watch_returns(db, now=later) == 1
    assert ext.watch_returns(db, now=later) == 0  # told once per file
    (note,) = db.scalars(select(Notification).where(Notification.event_type == "external_edit.returned"))
    assert "phone.mp4" in note.body and note.link == f"/projects/{project.id}/studio"

    cancelled = client.post(f"/api/v1/external-edit-sessions/{session['id']}/cancel", headers=h)
    assert cancelled.status_code == 200 and cancelled.json()["state"] == "CANCELLED"
    db.expire_all()
    p = db.get_one(VideoProject, project.id)
    assert p.state == "PACKAGING" and p.final_render_job_id == built_in.id  # started in packaging
    again = client.post(f"/api/v1/external-edit-sessions/{session['id']}/cancel", headers=h)
    assert again.status_code == 409


def rendering_now_plus(seconds: int) -> Any:
    from datetime import UTC, datetime, timedelta

    return datetime.now(UTC) + timedelta(seconds=seconds)
