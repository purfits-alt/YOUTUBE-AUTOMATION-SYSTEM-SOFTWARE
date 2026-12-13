"""Resumable upload engine (YOUTUBE_API_INTEGRATION §6): the Phase 4 private test upload and, since
Phase 12 step A, the real upload of an approved video.

A real upload starts when the owner approves the package (the project enters APPROVED): the
orchestrator runs the safety checks I-1…I-12, creates the job with the owner's explicit choices and
queues it. The body sent to YouTube is built only from the approved package (``metadata.py``).

Protocol (Google resumable uploads, ADR-0026):
1. ``POST /upload/youtube/v3/videos?uploadType=resumable&part=snippet,status`` with the metadata →
   ``Location`` = session URI. This is the one metered ``videos.insert`` call.
2. ``PUT`` the file in chunks (multiples of 256 KiB, default 8 MiB) with ``Content-Range``.
   ``308`` + ``Range: bytes=0-N`` = keep going from N+1; ``200``/``201`` = done (video resource).
3. After a network or 5xx error: ``PUT`` with ``Content-Range: bytes */total`` asks for the offset.

The session URI (encrypted) and the confirmed offset are committed after every step, so a worker
restart resumes where it stopped and a re-run of a finished job never uploads again.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge import channel_lifecycle as lifecycle
from tubeforge.assets import blob_path
from tubeforge.audit import SYSTEM, Actor, record, security_event
from tubeforge.content import upload_package
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    ApprovalRequest,
    AssetRights,
    Channel,
    KillSwitch,
    MediaAsset,
    QuotaReservation,
    SeoPackage,
    SystemSettings,
    UploadJob,
    VideoProject,
)
from tubeforge.notifications import notify_owners
from tubeforge.orchestrator import controls, engine
from tubeforge.orchestrator.machines import PROJECT, UPLOAD
from tubeforge.queue import QUEUE_YOUTUBE, defer_in_transaction
from tubeforge.secrets import SecretBox, aad
from tubeforge.youtube import metadata, oauth, quota
from tubeforge.youtube.client import (
    API_BASE,
    UPLOAD_BASE,
    CallContext,
    PreflightRefused,
    SafeYouTubeClient,
    UploadIntent,
    preflight,
)
from tubeforge.youtube.errors import ErrorClass, YouTubeApiError

CHUNK_SIZE = 8 * 1024 * 1024
CHUNK_ALIGN = 256 * 1024
MAX_RESUMES = 8
TEST_CLIP = Path(__file__).parent / "assets" / "test_clip.mp4"
TEST_TITLE = "TubeForge test upload (private)"
TEST_DESCRIPTION = "Private 5-second connection test made by TubeForge. Safe to delete."
FINAL_STATES = ("COMPLETED", "FAILED", "REJECTED", "PROCESSING_FAILED")
#: Duplicate guard (§6 step 2): how far around the lost session a candidate may have been published,
#: how close its length must be, and how many of the newest uploads are read (one page, 1 unit).
DUPLICATE_WINDOW = timedelta(hours=2)
DUPLICATE_DURATION_S = 1.0
DUPLICATE_PAGE = 25


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def upload_subject_sha256(file_sha256: str, choices: dict[str, Any]) -> str:
    """I-5 binding: the approval covers exactly this file and these choices (SEO/thumbnail in Phase 10)."""
    canonical = json.dumps({"file": file_sha256, "choices": choices}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


# ------------------------------------------------------------------------------------- protocol
@dataclass(frozen=True)
class ChunkResult:
    offset: int  # bytes Google has confirmed
    video: dict[str, Any] | None  # the video resource once the upload is complete


class ResumableUploader:
    def __init__(self, youtube: SafeYouTubeClient) -> None:
        self.youtube = youtube

    def start_session(
        self, ctx: CallContext, body: dict[str, Any], size: int, mime: str, *, notify: bool = False
    ) -> str:
        resp = self.youtube.request(
            ctx,
            "videos.insert",
            "POST",
            f"{UPLOAD_BASE}/videos",
            params={
                "uploadType": "resumable",
                "part": "snippet,status",
                "notifySubscribers": "true" if notify else "false",
            },
            json=body,
            headers={"X-Upload-Content-Length": str(size), "X-Upload-Content-Type": mime},
        )
        location = resp.headers.get("Location")
        if not location:
            raise YouTubeApiError(
                ErrorClass.UNKNOWN, resp.status_code, None, "no upload session URI returned"
            )
        return str(location)

    @staticmethod
    def _result(resp_status: int, headers: Any, body: bytes) -> ChunkResult:
        if resp_status in (200, 201):
            return ChunkResult(offset=-1, video=json.loads(body))
        rng = headers.get("Range")  # "bytes=0-524287"
        return ChunkResult(offset=int(rng.rsplit("-", 1)[1]) + 1 if rng else 0, video=None)

    def put_chunk(self, ctx: CallContext, uri: str, data: bytes, start: int, total: int) -> ChunkResult:
        end = start + len(data) - 1
        resp = self.youtube.request(
            ctx,
            "videos.insert",
            "PUT",
            uri,
            content=data,
            headers={"Content-Range": f"bytes {start}-{end}/{total}", "Content-Type": "video/mp4"},
            metered=False,
            ok_statuses=(308,),
        )
        return self._result(resp.status_code, resp.headers, resp.content)

    def query_offset(self, ctx: CallContext, uri: str, total: int) -> ChunkResult:
        resp = self.youtube.request(
            ctx,
            "videos.insert",
            "PUT",
            uri,
            content=b"",
            headers={"Content-Range": f"bytes */{total}"},
            metered=False,
            ok_statuses=(308,),
        )
        return self._result(resp.status_code, resp.headers, resp.content)


# ------------------------------------------------------------------------------- test uploads
TEST_CHOICES: dict[str, Any] = {
    "privacy_status": "private",
    "made_for_kids": False,
    "contains_synthetic_media": False,
}


def _gcp_project(db: Session, channel: Channel) -> str:
    """Quota project for this channel; without a client the safety checks refuse anyway (I-3)."""
    try:
        return oauth.gcp_project(oauth.client_for(db, channel.id))
    except oauth.OAuthFlowError:
        return quota.DEFAULT_PROJECT


def create_test_upload(
    db: Session, *, channel: Channel, owner: Actor, owner_id: uuid.UUID, now: datetime | None = None
) -> UploadJob:
    """The owner pressed "Test private upload": project + asset + rights + approval + job, then preflight.

    The owner's click is the express consent for this one private insert (DP-6); the approval row
    records it and binds it to the exact file and choices (I-5). Raises PreflightRefused.
    """
    now = now or datetime.now(UTC)
    file_sha, size = sha256_file(TEST_CLIP), TEST_CLIP.stat().st_size
    project = VideoProject(
        id=uuid7(),
        channel_id=channel.id,
        format="LONG",
        state="APPROVED",
        working_title=TEST_TITLE,
        target_duration_s=5,
        render_profile={"width": 640, "height": 360, "fps": 25, "test": True},
        is_test=True,
    )
    asset = MediaAsset(
        id=uuid7(),
        channel_id=channel.id,
        project_id=project.id,
        kind="RENDER_FINAL",
        mime_type="video/mp4",
        size_bytes=size,
        sha256=file_sha,
        width=640,
        height=360,
        duration_s=5,
        origin="PROCEDURAL",
        retention_class="CACHE",
        created_by_type="SYSTEM",
        created_by_id="system",
    )
    db.add(project)
    db.flush()  # media_assets.project_id references the project
    db.add(asset)
    db.flush()
    db.add(
        AssetRights(
            asset_id=asset.id,
            rights_basis="SYSTEM_GENERATED",
            licence_name="TubeForge own test artwork",
            commercial_use_allowed=True,
            lineage={"source": "tubeforge/youtube/assets/test_clip.mp4"},
        )
    )
    subject = upload_subject_sha256(file_sha, TEST_CHOICES)
    approval = ApprovalRequest(
        id=uuid7(),
        channel_id=channel.id,
        subject_type="UPLOAD_PACKAGE",
        subject_id=project.id,
        subject_sha256=subject,
        state="APPROVED",
        requested_by_type=owner.type,
        decided_by=owner_id,
        decided_at=now,
        comment="Owner pressed Test private upload",
        payload=TEST_CHOICES,
        expires_at=now + timedelta(days=1),
    )
    db.add(approval)
    db.flush()
    job_id = uuid7()
    cleared = preflight(
        db,
        UploadIntent(
            channel_id=channel.id,
            project_id=project.id,
            file_sha256=file_sha,
            approval_request_id=approval.id,
            subject_sha256=subject,
            format="LONG",
            privacy_status="private",
            made_for_kids=False,
            contains_synthetic_media=False,
            is_test=True,
            job_id=str(job_id),
        ),
        gcp_project=_gcp_project(db, channel),
        now=now,
        actor=owner,
    )
    if cleared.existing is not None:
        return cleared.existing
    job = UploadJob(
        id=job_id,
        project_id=project.id,
        channel_id=channel.id,
        approval_request_id=approval.id,
        file_asset_id=asset.id,
        file_sha256=file_sha,
        state="PREFLIGHT",
        privacy_status="private",
        made_for_kids=False,
        contains_synthetic_media=False,
        bytes_total=size,
        is_test=True,
        steps={},
        created_at=now,
    )
    db.add(job)
    # The orchestrator moves the (test) project APPROVED → UPLOADING with the approval it checks.
    engine.transition(
        db,
        PROJECT,
        project.id,
        "start_upload",
        actor=Actor("ORCH", "orchestrator"),
        payload={"approval_request_id": str(approval.id), "current_package_sha256": subject},
    )
    record(
        db,
        actor=owner,
        action="upload.test_requested",
        entity_type="upload_job",
        entity_id=str(job.id),
        channel_id=channel.id,
        details={"privacy": "private", "is_test": True, "bytes": size},
    )
    db.flush()
    return job


# ------------------------------------------------------------------------------- real uploads
def approved_request(db: Session, project: VideoProject) -> ApprovalRequest | None:
    """The owner's newest APPROVED upload-package decision for this project."""
    return db.scalars(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.subject_type == upload_package.SUBJECT,
            ApprovalRequest.subject_id == project.id,
            ApprovalRequest.state == "APPROVED",
        )
        .order_by(ApprovalRequest.decided_at.desc().nulls_last())
        .limit(1)
    ).first()


def _publish_at(choices: dict[str, Any]) -> datetime | None:
    raw = choices.get("publish_at")
    if not raw:
        return None
    moment = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def queue_upload(
    db: Session, project: VideoProject, *, actor: Actor, now: datetime | None = None
) -> UploadJob:
    """An approved video goes to YouTube (Phase 12 step A): safety checks I-1…I-12, the job with the owner's
    explicit choices, project APPROVED → UPLOADING, and the transfer queued (one upload per channel at a
    time). Raises PreflightRefused (recorded and notified by the checks); the project then stays APPROVED.
    Calling it again for the same file returns the job that already exists (I-11)."""
    now = now or datetime.now(UTC)
    approval = approved_request(db, project)
    if approval is None:
        raise PreflightRefused("REFUSED_APPROVAL", "This video has not been approved by the owner.")
    choices = dict(approval.payload.get("upload_choices") or {})
    values = upload_package.contents(db, project)
    final = db.get(MediaAsset, uuid.UUID(values["final_asset_id"])) if values["final_asset_id"] else None
    if final is None:
        raise PreflightRefused("REFUSED_AUDIT", "The final video file is missing.")
    channel = db.get_one(Channel, project.channel_id)
    job_id = uuid7()
    publish_at = _publish_at(choices)
    cleared = preflight(
        db,
        UploadIntent(
            channel_id=channel.id,
            project_id=project.id,
            file_sha256=final.sha256,
            approval_request_id=approval.id,
            subject_sha256=approval.subject_sha256,
            format=project.format,
            privacy_status=choices.get("privacy_status"),
            made_for_kids=choices.get("made_for_kids"),
            contains_synthetic_media=choices.get("contains_synthetic_media"),
            publish_at=publish_at,
            previously_published=bool(project.youtube_video_id),
            job_id=str(job_id),
        ),
        gcp_project=_gcp_project(db, channel),
        now=now,
        actor=actor,
    )
    if cleared.existing is not None:
        return cleared.existing
    job = UploadJob(
        id=job_id,
        project_id=project.id,
        channel_id=channel.id,
        approval_request_id=approval.id,
        file_asset_id=final.id,
        file_sha256=final.sha256,
        state="PREFLIGHT",
        privacy_status=str(choices["privacy_status"]),
        publish_at=publish_at,
        made_for_kids=bool(choices["made_for_kids"]),
        contains_synthetic_media=bool(choices["contains_synthetic_media"]),
        bytes_total=final.size_bytes,
        is_test=False,
        steps={
            "seo_package_id": values["seo_package_id"],
            "thumbnail_id": values["thumbnail_id"],
            "package_sha256": approval.subject_sha256,
            "notify_subscribers": bool(choices.get("notify_subscribers")),
            "playlist_id": choices.get("playlist_id"),
        },
        created_at=now,
    )
    db.add(job)
    db.flush()
    engine.transition(
        db,
        PROJECT,
        project.id,
        "start_upload",
        actor=Actor("ORCH", "orchestrator"),
        payload={
            "approval_request_id": str(approval.id),
            "current_package_sha256": upload_package.package_sha256(db, project),
            "privacy_status": job.privacy_status,
            "publish_at": publish_at.isoformat() if publish_at else None,
        },
    )
    defer_in_transaction(
        db,
        "yt.upload",
        queue=QUEUE_YOUTUBE,
        args={"upload_job_id": str(job.id)},
        queueing_lock=f"upload-job:{job.id}",
        lock=f"upload-channel:{channel.id}",
    )
    record(
        db,
        actor=actor,
        action="upload.queued",
        entity_type="upload_job",
        entity_id=str(job.id),
        channel_id=channel.id,
        details={
            "project_id": str(project.id),
            "privacy": job.privacy_status,
            "publish_at": publish_at.isoformat() if publish_at else None,
            "bytes": job.bytes_total,
        },
    )
    db.flush()
    return job


def start_after_approval(db: Session, project: VideoProject) -> UploadJob | None:
    """on_enter(APPROVED): start the upload. A refusal is already recorded and notified by the checks;
    the video stays APPROVED and the owner can press *Start the upload* again once it is fixed."""
    if project.is_test:
        return None
    try:
        return queue_upload(db, project, actor=Actor("ORCH", "orchestrator"))
    except PreflightRefused as exc:
        if exc.code == "WAITING_QUOTA":  # not recorded by the checks themselves
            notify_owners(
                db,
                event_type="upload.waiting_quota",
                severity="INFO",
                title="Upload waits for YouTube quota",
                body=f"{exc.message} Press Start the upload in the Upload Manager then.",
                dedup_key=f"upload.waiting_quota:{project.id}",
                channel_id=project.channel_id,
                link="/uploads",
                entity_type="video_project",
                entity_id=project.id,
            )
        return None


def file_for(data_dir: Path, db: Session, job: UploadJob) -> Path:
    """Where the approved final video lies (content-addressed blob store)."""
    asset = db.get_one(MediaAsset, job.file_asset_id)
    return blob_path(data_dir, asset.sha256, asset.mime_type)


# ----------------------------------------------------------------------------- duplicate guard
_ISO_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$")


def iso_seconds(text: str) -> float | None:
    """``PT6M30S`` → 390.0 (YouTube's contentDetails.duration)."""
    m = _ISO_DURATION.match(text or "")
    if not m or text in ("P", "PT"):
        return None
    d, h, mi, sec = m.groups()
    return int(d or 0) * 86400 + int(h or 0) * 3600 + int(mi or 0) * 60 + float(sec or 0)


def _when(text: str | None) -> datetime | None:
    if not text:
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def find_duplicate(
    db: Session, youtube: SafeYouTubeClient, ctx: CallContext, job: UploadJob, project: VideoProject
) -> dict[str, Any] | None:
    """§6 step 2 (gap G4): after a session expired before a video ID came back, look among the channel's
    newest uploads (uploads playlist, not search) for this very upload: same title, published within
    ±2 h of the session, same length (±1 s). Returns the video resource to adopt, or None. ~3 units."""
    channel = db.get_one(Channel, job.channel_id)
    if not channel.youtube_channel_id:
        raise YouTubeApiError(ErrorClass.INVALID_REQUEST, None, None, "the channel's YouTube ID is unknown")
    found = youtube.request(
        ctx, "channels.list", "GET", f"{API_BASE}/channels",
        params={"part": "contentDetails", "id": channel.youtube_channel_id},
    ).json().get("items") or []  # fmt: skip
    uploads_list = ((found[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
    if not uploads_list:
        return None
    items = youtube.request(
        ctx, "playlistItems.list", "GET", f"{API_BASE}/playlistItems",
        params={"part": "snippet,contentDetails", "playlistId": uploads_list, "maxResults": DUPLICATE_PAGE},
    ).json().get("items") or []  # fmt: skip
    title = _title_sent(db, job, project)
    started = job.session_started_at or job.created_at
    ids: list[str] = []
    for item in items:
        snippet = item.get("snippet") or {}
        when = _when((item.get("contentDetails") or {}).get("videoPublishedAt") or snippet.get("publishedAt"))
        vid = (snippet.get("resourceId") or {}).get("videoId") or (item.get("contentDetails") or {}).get(
            "videoId"
        )
        if vid and snippet.get("title") == title and when and abs(when - started) <= DUPLICATE_WINDOW:
            ids.append(str(vid))
    if not ids:
        return None
    asset = db.get_one(MediaAsset, job.file_asset_id)
    length = float(asset.duration_s) if asset.duration_s is not None else None
    videos = youtube.request(
        ctx, "videos.list", "GET", f"{API_BASE}/videos",
        params={"part": "contentDetails,status", "id": ",".join(ids)},
    ).json().get("items") or []  # fmt: skip
    for video in videos:
        seconds = iso_seconds(str((video.get("contentDetails") or {}).get("duration") or ""))
        if length is None or (seconds is not None and abs(seconds - length) <= DUPLICATE_DURATION_S):
            return dict(video)
    return None


# ------------------------------------------------------------------------------------- runner
def _metadata(db: Session, job: UploadJob, project: VideoProject) -> dict[str, Any]:
    """ADR-0016: the three status fields are always sent explicitly, from the approved job row.
    A real upload takes its title, description, tags and languages from the approved SEO package."""
    if job.is_test:
        return {
            "snippet": {"title": project.working_title, "description": TEST_DESCRIPTION, "categoryId": "22"},
            "status": metadata.status_body(job),
        }
    seo_id = (job.steps or {}).get("seo_package_id")
    seo = db.get(SeoPackage, uuid.UUID(str(seo_id))) if seo_id else None
    if seo is None:
        raise metadata.MetadataError("the approved title and description are missing")
    return metadata.video_body(job, seo)


def _title_sent(db: Session, job: UploadJob, project: VideoProject) -> str:
    return str(_metadata(db, job, project)["snippet"]["title"])


def _seal_uri(box: SecretBox, job: UploadJob, uri: str) -> None:
    sealed = box.seal(
        uri.encode(), purpose="upload-session", associated=aad("upload_jobs", "session_uri_enc", job.id)
    )
    job.session_uri_enc, job.key_id = sealed.ciphertext, sealed.key_id


def _open_uri(box: SecretBox, job: UploadJob) -> str:
    assert job.session_uri_enc is not None and job.key_id is not None
    return box.open(
        job.session_uri_enc,
        key_id=job.key_id,
        purpose="upload-session",
        associated=aad("upload_jobs", "session_uri_enc", job.id),
    ).decode()


def _move(db: Session, job: UploadJob, to_state: str, event: str | None = None) -> None:
    """Upload states change only through the orchestrator (workflow_transitions + audit)."""
    if job.state != to_state:
        engine.move(db, UPLOAD, job, to_state, actor=SYSTEM, event_hint=event)


def _publishing_stopped(db: Session, job: UploadJob) -> str | None:
    """A public, unlisted or scheduled upload also stops for a publishing kill switch (I-2)."""
    if job.privacy_status == "private" and job.publish_at is None:
        return None
    settings = db.get(SystemSettings, 1, populate_existing=True)
    if settings is not None and settings.publishing_kill_switch:
        return "KILL_SWITCH_PUBLISHING"
    hit = db.scalar(
        select(KillSwitch.id).where(
            KillSwitch.active.is_(True),
            KillSwitch.scope == "PUBLISHING_CHANNEL",
            KillSwitch.target_id == str(job.channel_id),
        )
    )
    return None if hit is None else "KILL_SWITCH_PUBLISHING_CHANNEL"


def _stopped(db: Session, job: UploadJob) -> bool:
    """Checkpoint: Emergency Stop / channel kill switch → stop here; the reconciler resumes later."""
    db.commit()
    reason = controls.stop_reason(db, channel_id=job.channel_id) or _publishing_stopped(db, job)
    if reason is None:
        return False
    record(
        db,
        actor=SYSTEM,
        action="upload.stopped_at_checkpoint",
        entity_type="upload_job",
        entity_id=str(job.id),
        channel_id=job.channel_id,
        details={"reason": reason, "bytes_confirmed": job.bytes_confirmed},
    )
    db.commit()
    return True


def _fail(
    db: Session, job: UploadJob, cls: ErrorClass | str, detail: str, *, fail_project: bool = True
) -> UploadJob:
    if job.state not in FINAL_STATES:
        _move(db, job, "FAILED")
    job.error_class = str(cls)
    job.error_detail = detail[:1000]
    job.session_uri_enc = None
    project = db.get(VideoProject, job.project_id)
    if fail_project and project is not None and project.state not in ("FAILED", "CANCELLED", "ARCHIVED"):
        engine.transition(db, PROJECT, project.id, "fail", actor=SYSTEM, reason=f"upload failed: {cls}")
    for res in db.scalars(
        select(QuotaReservation).where(
            QuotaReservation.job_id == str(job.id), QuotaReservation.state == "HELD"
        )
    ):
        res.state = "RELEASED"
    record(
        db,
        actor=SYSTEM,
        action="upload.failed",
        entity_type="upload_job",
        entity_id=str(job.id),
        channel_id=job.channel_id,
        details={"error_class": str(cls), "detail": detail[:200]},
    )
    notify_owners(
        db,
        event_type="upload.failed",
        severity="WARNING",
        title="Test upload failed" if job.is_test else "Upload failed",
        body=f"{cls}: {detail[:200]}",
        dedup_key=f"upload.failed:{job.id}",
        channel_id=job.channel_id,
        link=f"/channels/{job.channel_id}",
        entity_type="upload_job",
        entity_id=job.id,
    )
    db.commit()
    return job


def _finish(db: Session, job: UploadJob, video: dict[str, Any], *, adopted: bool = False) -> UploadJob:
    video_id = str(video["id"])
    job.youtube_video_id = video_id
    job.processing_status = (video.get("status") or {}).get("uploadStatus")
    job.bytes_confirmed = job.bytes_total
    job.session_uri_enc = None
    if adopted:
        job.steps = {**(job.steps or {}), "adopted_after_expired_session": True}
    _move(db, job, "UPLOADED")
    project = db.get_one(VideoProject, job.project_id)
    project.youtube_video_id = video_id
    engine.transition(db, PROJECT, project.id, "video_id_received", actor=SYSTEM)
    channel = db.get_one(Channel, job.channel_id)
    if job.is_test:
        _move(db, job, "COMPLETED")  # a test upload has no thumbnail/caption/playlist steps
        engine.transition(db, PROJECT, project.id, "processed_private", actor=SYSTEM)
        channel.successful_private_test_uploads += 1
        lifecycle.mark_step(db, channel.id, "TEST_UPLOAD")
        lifecycle.maybe_activate(db, channel, actor=SYSTEM)
    else:
        # Thumbnail, captions, playlist and the processing check follow as their own job (step B).
        defer_in_transaction(
            db,
            "yt.after_upload",
            queue=QUEUE_YOUTUBE,
            args={"upload_job_id": str(job.id)},
            queueing_lock=f"after-upload:{job.id}",
            lock=f"upload-channel:{channel.id}",
        )
    record(
        db,
        actor=SYSTEM,
        action="upload.completed" if job.is_test else "upload.transferred",
        entity_type="upload_job",
        entity_id=str(job.id),
        channel_id=channel.id,
        details={
            "youtube_video_id": video_id,
            "privacy": job.privacy_status,
            "is_test": job.is_test,
            "adopted": adopted,
        },
    )
    notify_owners(
        db,
        event_type="upload.completed",
        severity="INFO",
        title="Private test upload done" if job.is_test else "Video uploaded",
        body=(
            f"Video {video_id} is on YouTube as {job.privacy_status}. Check it in YouTube Studio."
            if job.is_test
            else f"Video {video_id} is on YouTube ({job.privacy_status}). TubeForge now sets the thumbnail, "
            "the captions and the playlist."
        ),
        dedup_key=f"upload.completed:{job.id}",
        channel_id=channel.id,
        link=f"/channels/{channel.id}" if job.is_test else "/uploads",
        entity_type="upload_job",
        entity_id=job.id,
    )
    db.commit()
    return job


def _new_session(
    db: Session, uploader: ResumableUploader, ctx: CallContext, job: UploadJob, body: dict[str, Any]
) -> str:
    """A second ``videos.insert`` after an expired session (no duplicate found): it needs its own quota."""
    try:
        ctx.reservation = quota.reserve(
            db, project=ctx.gcp_project, method="videos.insert", purpose="upload", job_id=str(job.id)
        )
    except quota.QuotaExhausted as exc:
        raise YouTubeApiError(ErrorClass.QUOTA_EXCEEDED, None, None, "no upload quota left today") from exc
    return uploader.start_session(ctx, body, job.bytes_total, "video/mp4", notify=_notify(job))


def _notify(job: UploadJob) -> bool:
    """notifySubscribers: the owner's choice, and only for a video that goes public at once (§6 step 3)."""
    wanted = bool((job.steps or {}).get("notify_subscribers", True))
    return wanted and job.privacy_status == "public" and job.publish_at is None


def run_upload_job(
    db: Session,
    box: SecretBox,
    google: oauth.GoogleOAuth,
    youtube: SafeYouTubeClient,
    job_id: uuid.UUID,
    *,
    file_path: Path | None = None,
    data_dir: Path | None = None,
    chunk_size: int = CHUNK_SIZE,
    sleep: Callable[[float], None] = time.sleep,
    max_resumes: int = MAX_RESUMES,
) -> UploadJob:
    """Run (or resume) one upload job to the end. Safe to call again: finished jobs return at once."""
    if chunk_size % CHUNK_ALIGN:
        raise ValueError("chunk size must be a multiple of 256 KiB")
    job = db.get_one(UploadJob, job_id, with_for_update=True)
    if job.state in FINAL_STATES or job.youtube_video_id is not None:
        db.commit()
        return job
    if file_path is not None:
        path = file_path
    elif job.is_test:
        path = TEST_CLIP
    elif data_dir is not None:
        path = file_for(data_dir, db, job)
    else:
        return _fail(db, job, ErrorClass.INVALID_REQUEST, "the data folder is not known")
    if not path.is_file():
        return _fail(db, job, ErrorClass.INVALID_REQUEST, "the approved video file is missing")
    if sha256_file(path) != job.file_sha256 or path.stat().st_size != job.bytes_total:
        return _fail(db, job, ErrorClass.INVALID_REQUEST, "the file changed after approval")
    channel = db.get_one(Channel, job.channel_id)
    project = db.get_one(VideoProject, job.project_id)
    # Checked again before any byte leaves: a project blocked, changed or re-opened since it was queued
    # never reaches YouTube (Phase 11 step F, invariant I-4).
    why = (
        "a test upload can only send a TubeForge test project"
        if project.is_test != job.is_test
        else upload_package.release_problem(db, project, db.get(ApprovalRequest, job.approval_request_id))
    )
    if why is not None:
        # Refused, not failed: the project keeps its state (e.g. BLOCKED) and the owner sees why.
        security_event(db, "YOUTUBE_PREFLIGHT_REFUSED", "WARNING", channel_id=job.channel_id,
                       details={"code": "REFUSED_AUDIT", "upload_job_id": str(job.id)})  # fmt: skip
        return _fail(db, job, "POLICY", why, fail_project=False)
    try:
        body = _metadata(db, job, project)
    except metadata.MetadataError as exc:
        return _fail(db, job, ErrorClass.INVALID_REQUEST, str(exc))
    uploader = ResumableUploader(youtube)
    if _stopped(db, job):
        return job
    try:
        ctx = oauth.call_context(db, box, google, channel, job_id=str(job.id))
    except (YouTubeApiError, oauth.OAuthFlowError) as exc:
        detail = exc.detail if isinstance(exc, YouTubeApiError) else exc.message
        return _fail(db, job, ErrorClass.AUTH_EXPIRED, detail)
    ctx.reservation = db.scalar(
        select(QuotaReservation).where(
            QuotaReservation.job_id == str(job.id),
            QuotaReservation.bucket == "VIDEO_UPLOADS",
            QuotaReservation.state == "HELD",
        )
    )
    job.attempt += 1

    if job.session_uri_enc is None:
        try:
            uri = uploader.start_session(ctx, body, job.bytes_total, "video/mp4", notify=_notify(job))
        except YouTubeApiError as exc:
            return _fail(db, job, exc.error_class, exc.detail)
        _seal_uri(box, job, uri)
        job.session_started_at = datetime.now(UTC)
        _move(db, job, "SESSION_STARTED")
        db.commit()
    else:
        uri = _open_uri(box, job)
        _move(db, job, "RESUMING")
        db.commit()
        try:
            status = uploader.query_offset(ctx, uri, job.bytes_total)
        except YouTubeApiError as exc:
            if exc.status not in (404, 410):
                return _fail(db, job, exc.error_class, exc.detail)
            # The session expired before a video ID came back. The upload may have finished anyway:
            # adopt it if it is on the channel, otherwise start again from the first byte (gap G4).
            try:
                same = find_duplicate(db, youtube, ctx, job, project)
                if same is not None:
                    return _finish(db, job, same, adopted=True)
                uri = _new_session(db, uploader, ctx, job, body)
            except YouTubeApiError as again:
                return _fail(db, job, again.error_class, again.detail)
            _seal_uri(box, job, uri)
            job.session_started_at = datetime.now(UTC)
            job.bytes_confirmed = 0
            _move(db, job, "SESSION_STARTED", "new_session")
            record(db, actor=SYSTEM, action="upload.new_session", entity_type="upload_job",
                   entity_id=str(job.id), channel_id=job.channel_id,
                   details={"reason": "session expired, no copy found on the channel"})  # fmt: skip
            db.commit()
        else:
            if status.video is not None:
                return _finish(db, job, status.video)
            job.bytes_confirmed = status.offset
            db.commit()

    resumes = 0
    with path.open("rb") as f:
        while True:
            start = job.bytes_confirmed
            f.seek(start)
            data = f.read(chunk_size)
            if _stopped(db, job):
                return job
            _move(db, job, "TRANSFERRING")
            try:
                result = uploader.put_chunk(ctx, uri, data, start, job.bytes_total)
            except YouTubeApiError as exc:
                if not exc.retryable or resumes >= max_resumes:
                    return _fail(db, job, exc.error_class, exc.detail)
                resumes += 1
                _move(db, job, "RESUMING")
                db.commit()
                sleep(5.0 * 2**resumes)
                try:
                    result = uploader.query_offset(ctx, uri, job.bytes_total)
                except YouTubeApiError as again:
                    if not again.retryable:
                        return _fail(db, job, again.error_class, again.detail)
                    continue  # count it as another resume on the next round
            if result.video is not None:
                return _finish(db, job, result.video)
            job.bytes_confirmed = result.offset
            db.commit()
