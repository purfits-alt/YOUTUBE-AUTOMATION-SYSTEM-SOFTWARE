"""Phase 12 (upload & scheduling): an approved video goes to YouTube with exactly the approved package,
gets its thumbnail, captions and playlist, is scheduled, can be moved, and is tracked until it is public.

Acceptance (IMPLEMENTATION_ROADMAP Phase 12): kill switch blocks upload · idempotency holds after a crash
mid-transfer · implicit privacy impossible · (the real upload on the test channel is the owner's demo)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from tubeforge_auditors import preupload

from tests.integration import test_approvals as appr
from tests.integration import test_preupload_audits as base
from tests.integration.conftest import BASE_URL, Env, login
from tubeforge.assets import Rights, add_asset
from tubeforge.content import upload_package
from tubeforge.db.models import (
    AuditLog,
    Channel,
    KillSwitch,
    OAuthConnection,
    QuotaLedger,
    SystemSettings,
    Thumbnail,
    UploadJob,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.main import create_app
from tubeforge.youtube import oauth, publishing, uploads
from tubeforge.youtube.client import CallContext, SafeYouTubeClient

pytestmark = pytest.mark.integration
ai, gw = base.ai, base.gw  # fixtures
YT_CHANNEL = "UCtubeforgeTEST000000001"
UPLOADS_LIST = "UUtubeforgeTEST000000001"
SESSION = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=p-1"
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6300010000050001"
    "0d0a2db40000000049454e44ae426082"
)


@dataclass
class FakeYouTube:
    """Google's upload protocol and the after-upload methods, with what each received."""

    calls: list[tuple[str, str]] = field(default_factory=list)
    metadata: list[dict[str, Any]] = field(default_factory=list)
    params: list[dict[str, str]] = field(default_factory=list)
    received: bytearray = field(default_factory=bytearray)
    total: int = 0
    sessions: int = 0
    put_faults: list[str] = field(default_factory=list)
    expired: bool = False
    processing: list[str] = field(default_factory=lambda: ["processing", "succeeded"])
    privacy: str = "private"
    uploads: list[dict[str, Any]] = field(default_factory=list)
    captions: list[dict[str, Any]] = field(default_factory=list)
    playlist_items: list[dict[str, Any]] = field(default_factory=list)
    updates: list[dict[str, Any]] = field(default_factory=list)
    thumbnails: list[bytes] = field(default_factory=list)
    caption_403: bool = False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path, verb = req.url.path, req.method
        self.calls.append((verb, path))
        if path == "/upload/youtube/v3/videos" and verb == "POST":
            self.sessions += 1
            self.metadata.append(json.loads(req.content))
            self.params.append(dict(req.url.params))
            self.total = int(req.headers["X-Upload-Content-Length"])
            self.received = bytearray()
            return httpx.Response(200, headers={"Location": SESSION})
        if path == "/upload/youtube/v3/videos" and verb == "PUT":
            return self._put(req)
        if path == "/upload/youtube/v3/thumbnails/set":
            self.thumbnails.append(req.content)
            return httpx.Response(200, json={"items": []})
        if path == "/upload/youtube/v3/captions":
            if self.caption_403:
                return httpx.Response(
                    403, json={"error": {"code": 403, "errors": [{"reason": "insufficientPermissions"}]}}
                )
            self.captions.append({"params": dict(req.url.params), "type": req.headers["Content-Type"]})
            return httpx.Response(200, json={"id": f"cap-{len(self.captions)}"})
        if path == "/youtube/v3/playlistItems" and verb == "POST":
            self.playlist_items.append(json.loads(req.content))
            return httpx.Response(200, json={"id": "pli-1"})
        if path == "/youtube/v3/playlistItems":
            return httpx.Response(200, json={"items": self.uploads})
        if path == "/youtube/v3/channels":
            return httpx.Response(
                200, json={"items": [{"contentDetails": {"relatedPlaylists": {"uploads": UPLOADS_LIST}}}]}
            )
        if path == "/youtube/v3/playlists":
            return httpx.Response(200, json={"items": [
                {"id": "PLsleep", "snippet": {"title": "Sleep"}, "status": {"privacyStatus": "public"},
                 "contentDetails": {"itemCount": 4}},
            ]})  # fmt: skip
        if path == "/youtube/v3/videos" and verb == "PUT":
            self.updates.append(json.loads(req.content))
            return httpx.Response(200, json=json.loads(req.content))
        if path == "/youtube/v3/videos":
            part = req.url.params["part"]
            ids = req.url.params["id"].split(",")
            if "processingDetails" in part:
                state = self.processing.pop(0) if self.processing else "succeeded"
                return httpx.Response(200, json={"items": [{"id": ids[0], "status": {
                    "uploadStatus": "processed" if state == "succeeded" else "uploaded"},
                    "processingDetails": {"processingStatus": state}}]})  # fmt: skip
            if "contentDetails" in part:
                return httpx.Response(200, json={"items": [
                    {"id": i, "contentDetails": {"duration": "PT12S"}} for i in ids]})  # fmt: skip
            return httpx.Response(200, json={"items": [
                {"id": i, "status": {"privacyStatus": self.privacy}} for i in ids]})  # fmt: skip
        return httpx.Response(404, json={"error": {"code": 404, "errors": [{"reason": "notFound"}]}})

    def _put(self, req: httpx.Request) -> httpx.Response:
        rng = req.headers["Content-Range"]
        if rng.startswith("bytes */"):
            if self.expired:
                return httpx.Response(404, json={"error": {"code": 404, "errors": [{"reason": "notFound"}]}})
            return self._status()
        fault = self.put_faults.pop(0) if self.put_faults else None
        if fault == "network":
            raise httpx.ConnectError("connection reset")
        self.received += req.content
        return self._status()

    def _status(self) -> httpx.Response:
        if self.total and len(self.received) == self.total:
            return httpx.Response(201, json={"id": "vid-9", "status": {"uploadStatus": "uploaded"}})
        headers = {"Range": f"bytes=0-{len(self.received) - 1}"} if self.received else {}
        return httpx.Response(308, headers=headers)


@dataclass
class World:
    env: Env
    client: TestClient
    headers: dict[str, str]
    yt: FakeYouTube
    app: Any
    db: Session

    @property
    def data_dir(self) -> Path:
        return self.app.state.settings.resolved_data_dir  # type: ignore[no-any-return]

    def run_upload(self, job_id: uuid.UUID, **kw: Any) -> UploadJob:
        return uploads.run_upload_job(
            self.db, self.app.state.secret_box, self.app.state.google_oauth, self.app.state.youtube, job_id,
            data_dir=self.data_dir, sleep=kw.pop("sleep", lambda _s: None), **kw,
        )  # fmt: skip

    def run_after(self, job_id: uuid.UUID) -> publishing.Outcome:
        return publishing.run_after_upload(
            self.db, self.app.state.secret_box, self.app.state.google_oauth, self.app.state.youtube, job_id,
            data_dir=self.data_dir,
        )  # fmt: skip

    def queued(self, task: str) -> list[str]:
        rows = self.db.execute(
            text(
                "SELECT args->>'upload_job_id' FROM procrastinate_jobs WHERE task_name LIKE :t"
                " AND status = 'todo' ORDER BY id"
            ),
            {"t": f"%{task}"},
        ).all()
        self.db.commit()
        return [str(r[0]) for r in rows]


@pytest.fixture
def world(env: Env, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    yt = FakeYouTube()
    app = create_app(env.app_settings)
    app.state.youtube = SafeYouTubeClient(transport=httpx.MockTransport(yt))

    def context(db: Session, _box: object, _google: object, channel: Channel, **kw: Any) -> CallContext:
        conn = oauth.current_connection(db, channel.id)
        if conn is None:
            raise oauth.OAuthFlowError("NOT_CONNECTED", "not connected")
        return CallContext(db=db, gcp_project=uploads._gcp_project(db, channel), access_token="t",
                           channel_id=channel.id, job_id=kw.get("job_id"))  # fmt: skip

    monkeypatch.setattr(oauth, "call_context", context)
    engine_ = create_engine(env.db_url)
    with TestClient(app, base_url=BASE_URL) as client, Session(engine_, expire_on_commit=False) as db:
        yield World(env, client, login(client), yt, app, db)
    engine_.dispose()


def _ready(
    w: World, gw: Gateway, *, scopes: tuple[str, ...] = (oauth.UPLOAD, oauth.FORCE_SSL)
) -> VideoProject:
    """A package that passed every final check, with a PNG thumbnail, on an active, connected channel."""
    db = w.db
    project = base.sent(db, gw, w.data_dir)
    thumb = db.get_one(Thumbnail, project.selected_thumbnail_id)
    png = add_asset(
        db, w.data_dir, PNG, mime_type="image/png", kind="THUMBNAIL", origin="PROCEDURAL",
        rights=Rights(basis="SYSTEM_GENERATED", licence_name="test", commercial_use_allowed=True),
        created_by=("AGENT", "A18"), channel_id=project.channel_id, project_id=project.id,
    )  # fmt: skip
    thumb.asset_id = png.id
    db.commit()
    assert preupload.run(db, project.id, gw).state == "READY_FOR_APPROVAL"
    appr._connect(db, project.channel_id)
    channel = db.get_one(Channel, project.channel_id)
    channel.youtube_channel_id = YT_CHANNEL
    channel.private_only_mode = False
    conn = db.scalars(select(OAuthConnection).where(OAuthConnection.channel_id == channel.id)).one()
    conn.scopes = list(scopes)
    db.commit()
    db.refresh(project)
    return project


def _approve(w: World, project: VideoProject, **choices: Any) -> Any:
    row = appr._pending(w.db, project)
    appr._reauth(w.client, w.headers)
    body = {**appr.PRIVATE, **choices}
    return appr._decide(
        w.client, w.headers, row.id, row.subject_sha256, decision="APPROVE", upload_choices=body
    )


def _job(w: World, project: VideoProject) -> UploadJob:
    w.db.expire_all()
    return w.db.scalars(select(UploadJob).where(UploadJob.project_id == project.id)).one()


def test_approving_uploads_exactly_the_package_then_thumbnail_captions_playlist_schedule(
    world: World, gw: Gateway
) -> None:
    w = world
    project = _ready(w, gw)
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
    out = _approve(w, project, publish_at=tomorrow.isoformat(), playlist_id="PLsleep")
    assert out.status_code == 200, out.text
    assert out.json()["project_state"] == "UPLOADING"  # the upload starts on approval
    job = _job(w, project)
    assert (job.state, job.privacy_status, job.publish_at) == ("PREFLIGHT", "private", tomorrow)
    assert w.queued("yt.upload") == [str(job.id)]

    done = w.run_upload(job.id)
    assert done.state == "UPLOADED" and done.youtube_video_id == "vid-9"
    [meta] = w.yt.metadata
    seo = upload_package.contents(w.db, project)
    assert meta["snippet"]["title"] == seo["title"] and meta["snippet"]["defaultLanguage"] == "en"
    assert meta["status"] == {
        "privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False,
        "publishAt": tomorrow.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }  # fmt: skip
    assert w.yt.params[0]["notifySubscribers"] == "false"
    final = w.db.get_one(UploadJob, job.id)
    assert bytes(w.yt.received) == uploads.file_for(w.data_dir, w.db, final).read_bytes()
    assert w.db.get_one(VideoProject, project.id).state == "PROCESSING"
    assert w.queued("yt.after_upload") == [str(job.id)]
    # Running the transfer again never uploads again.
    w.run_upload(job.id)
    assert w.yt.sessions == 1

    first = w.run_after(job.id)
    assert first.state == "POLLING_PROCESSING"  # YouTube still processing: checked again later
    assert {k: first.steps[k]["state"] for k in publishing.STEPS} == {
        "thumbnail": "DONE", "captions": "DONE", "playlist": "DONE",
    }  # fmt: skip
    assert w.yt.thumbnails == [PNG]
    assert w.yt.captions[0]["type"].startswith("multipart/related")
    assert w.yt.playlist_items[0]["snippet"] == {
        "playlistId": "PLsleep", "resourceId": {"kind": "youtube#video", "videoId": "vid-9"},
    }  # fmt: skip
    second = w.run_after(job.id)
    assert second.state == "COMPLETED"
    assert w.db.get_one(VideoProject, project.id).state == "SCHEDULED"
    w.run_after(job.id)  # nothing is sent twice
    assert len(w.yt.thumbnails) == 1 and len(w.yt.captions) == 1 and len(w.yt.playlist_items) == 1
    methods = w.db.scalars(select(QuotaLedger.method)).all()
    assert methods.count("videos.insert") == 1 and methods.count("captions.insert") == 1

    # The Publishing Scheduler lists it, and the owner moves it (password again; private is sent too).
    rows = w.client.get("/api/v1/schedule", headers=w.headers).json()
    mine = [r for r in rows if r["upload_id"] == str(job.id)]
    assert mine and mine[0]["can_reschedule"] and mine[0]["project_state"] == "SCHEDULED"
    later = (tomorrow + timedelta(days=1)).isoformat()
    too_soon = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    h = {**w.headers, "Idempotency-Key": str(uuid.uuid4())}
    soon = w.client.post(f"/api/v1/uploads/{job.id}/reschedule", json={"publish_at": too_soon}, headers=h)
    assert soon.status_code == 409 and soon.json()["code"] == "REFUSED_SCHEDULE"
    h = {**w.headers, "Idempotency-Key": str(uuid.uuid4())}
    moved = w.client.post(f"/api/v1/uploads/{job.id}/reschedule", json={"publish_at": later}, headers=h)
    assert moved.status_code == 200, moved.text
    assert w.yt.updates[-1]["status"]["privacyStatus"] == "private"
    assert w.yt.updates[-1]["status"]["selfDeclaredMadeForKids"] is False

    # Publication tracking: once YouTube shows it public, the project is PUBLISHED.
    w.yt.privacy = "public"
    tracked = publishing.track_publications(
        w.db, w.app.state.secret_box, w.app.state.google_oauth, w.app.state.youtube
    )
    assert tracked.published == 1
    w.db.expire_all()
    assert w.db.get_one(VideoProject, project.id).state == "PUBLISHED"
    uploads_page = w.client.get(f"/api/v1/uploads/{job.id}", headers=w.headers).json()
    assert uploads_page["project_title"] and [s["state"] for s in uploads_page["steps"]] == ["DONE"] * 3
    playlists = w.client.get(f"/api/v1/channels/{project.channel_id}/playlists", headers=w.headers).json()
    assert playlists == [{"id": "PLsleep", "title": "Sleep", "privacy_status": "public", "item_count": 4}]


def test_kill_switch_and_private_only_hold_the_upload_until_the_owner_starts_it_again(
    world: World, gw: Gateway
) -> None:
    w = world
    project = _ready(w, gw)
    settings = w.db.get_one(SystemSettings, 1)
    settings.publishing_kill_switch = True
    w.db.commit()
    publish = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    out = _approve(w, project, publish_at=publish)
    assert out.status_code == 200 and out.json()["project_state"] == "APPROVED"  # held, not uploaded
    assert not w.db.scalars(select(UploadJob).where(UploadJob.project_id == project.id)).all()
    refused = w.db.scalar(
        select(AuditLog).where(
            AuditLog.action == "youtube.preflight_refused", AuditLog.entity_id == str(project.id)
        )
    )
    assert refused is not None and refused.details["code"] == "REFUSED_KILL_SWITCH"

    # Private-only mode on: a scheduled upload is refused too, with its own reason.
    settings.publishing_kill_switch = False
    w.db.get_one(Channel, project.channel_id).private_only_mode = True
    w.db.commit()
    h = {**w.headers, "Idempotency-Key": str(uuid.uuid4())}
    again = w.client.post(f"/api/v1/projects/{project.id}/commands/start-upload", json={}, headers=h)
    assert again.status_code == 409 and again.json()["code"] == "REFUSED_PRIVATE_ONLY"

    w.db.get_one(Channel, project.channel_id).private_only_mode = False
    w.db.commit()
    h = {**w.headers, "Idempotency-Key": str(uuid.uuid4())}
    started = w.client.post(f"/api/v1/projects/{project.id}/commands/start-upload", json={}, headers=h)
    assert started.status_code == 202, started.text
    assert started.json()["project"]["state"] == "UPLOADING"
    job = _job(w, project)

    # A channel kill switch turned on after it was queued: the transfer stops before the first byte.
    w.db.add(KillSwitch(scope="CHANNEL", target_id=str(project.channel_id), active=True, reason="test",
                        set_by=w.env.owner.id))  # fmt: skip
    w.db.commit()
    stopped = w.run_upload(job.id)
    assert stopped.state == "PREFLIGHT" and w.yt.sessions == 0
    w.db.execute(text("UPDATE kill_switches SET active = false"))
    w.db.commit()
    assert w.run_upload(job.id).state == "UPLOADED"


def test_a_crash_mid_transfer_resumes_and_an_expired_session_adopts_the_video_already_there(
    world: World, gw: Gateway
) -> None:
    w = world
    project = _ready(w, gw)
    assert _approve(w, project).status_code == 200
    job = _job(w, project)
    assert job.publish_at is None and job.privacy_status == "private"

    class DiedError(Exception):
        pass

    def die(_s: float) -> None:
        raise DiedError

    w.yt.put_faults = ["network"]
    with pytest.raises(DiedError):
        w.run_upload(job.id, sleep=die)
    w.db.rollback()
    assert _job(w, project).state == "RESUMING" and _job(w, project).session_uri_enc is not None

    # The worker comes back after Google dropped the session, but the video did arrive: it is adopted.
    w.yt.expired = True
    started = _job(w, project).session_started_at or datetime.now(UTC)
    w.yt.uploads = [{
        "snippet": {"title": upload_package.contents(w.db, project)["title"],
                    "resourceId": {"videoId": "vid-adopted"}},
        "contentDetails": {"videoPublishedAt": started.isoformat().replace("+00:00", "Z")},
    }]  # fmt: skip
    asset = w.db.get_one(UploadJob, job.id).file_asset_id
    w.db.execute(text("UPDATE media_assets SET duration_s = 12 WHERE id = :i"), {"i": asset})
    w.db.commit()
    adopted = w.run_upload(job.id)
    assert adopted.state == "UPLOADED" and adopted.youtube_video_id == "vid-adopted"
    assert w.yt.sessions == 1  # never uploaded twice
    assert adopted.steps.get("adopted_after_expired_session") is True


def test_an_expired_session_without_a_copy_starts_over(world: World, gw: Gateway) -> None:
    w = world
    project = _ready(w, gw)
    assert _approve(w, project).status_code == 200
    job = _job(w, project)
    w.yt.put_faults = ["network"]

    def die(_s: float) -> None:
        raise RuntimeError("worker died")

    with pytest.raises(RuntimeError):
        w.run_upload(job.id, sleep=die)
    w.db.rollback()
    w.yt.expired, w.yt.uploads = True, []
    w.yt.received = bytearray()
    result = w.run_upload(job.id)
    w.yt.expired = False
    assert w.yt.sessions == 2 and result.state == "UPLOADED"
    log = w.db.scalar(select(AuditLog).where(AuditLog.action == "upload.new_session"))
    assert log is not None


def test_captions_wait_for_permission_and_a_rejected_video_fails(world: World, gw: Gateway) -> None:
    w = world
    project = _ready(w, gw, scopes=(oauth.UPLOAD,))
    assert _approve(w, project, playlist_id="PLsleep").status_code == 200
    job = _job(w, project)
    w.run_upload(job.id)
    w.yt.processing = ["processing"]
    out = w.run_after(job.id)
    assert out.steps["captions"]["state"] == "WAITING_CONSENT"
    assert out.steps["playlist"]["state"] == "WAITING_CONSENT" and out.steps["thumbnail"]["state"] == "DONE"
    row = w.client.get(f"/api/v1/uploads/{job.id}", headers=w.headers).json()
    assert row["can_retry_steps"] is True

    # The owner renews the connection with the extra permission and runs the missing steps again.
    conn = w.db.scalars(select(OAuthConnection).where(OAuthConnection.channel_id == project.channel_id)).one()
    conn.scopes = [oauth.UPLOAD, oauth.FORCE_SSL]
    w.db.commit()
    h = {**w.headers, "Idempotency-Key": str(uuid.uuid4())}
    assert w.client.post(f"/api/v1/uploads/{job.id}/retry-steps", headers=h).status_code == 202
    w.yt.processing = ["failed"]
    final = w.run_after(job.id)
    assert final.steps["captions"]["state"] == "DONE" and final.steps["playlist"]["state"] == "DONE"
    assert final.state == "PROCESSING_FAILED"
    w.db.expire_all()
    assert w.db.get_one(VideoProject, project.id).state == "FAILED"
    h = {**w.headers, "Idempotency-Key": str(uuid.uuid4())}
    nothing = w.client.post(f"/api/v1/uploads/{job.id}/retry-steps", headers=h)
    assert nothing.status_code == 409 and nothing.json()["code"] == "NOTHING_TO_RETRY"
