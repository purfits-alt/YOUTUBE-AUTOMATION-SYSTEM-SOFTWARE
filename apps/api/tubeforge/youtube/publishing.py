"""After the upload (YOUTUBE_API_INTEGRATION §6 steps 6–7; Phase 12 step B).

Job ``yt.after_upload`` walks one upload job through:

1. **Thumbnail** — ``thumbnails.set`` with the approved thumbnail (≤ 50 MiB, JPEG/PNG). For a Short,
   Google applies it only after processing, so it is set at the end.
2. **Captions** — ``captions.insert`` for each caption track of the project (needs ``youtube.force-ssl``:
   without it the step waits for the owner's extra permission, nothing else is held up).
3. **Playlist** — ``playlistItems.insert`` into the playlist the owner chose when approving (if any;
   also ``youtube.force-ssl``).
4. **Processing** — ``videos.list part=processingDetails,status`` with backoff (30 s → 10 min, at most
   6 h). Succeeded → the project is SCHEDULED, PRIVATE_DONE or PUBLISHED; failed or rejected →
   PROCESSING_FAILED.

Each step is recorded in ``upload_jobs.steps`` (``{state, error, at}``), so running the job again only
repeats what is not DONE. A failed side step never undoes the upload: the owner is told and can run the
missing steps again from the Upload Manager. Every call reserves its quota first (I-10).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.assets import blob_path
from tubeforge.audit import SYSTEM, record
from tubeforge.db.models import (
    CaptionTrack,
    Channel,
    MediaAsset,
    Thumbnail,
    UploadJob,
    VideoProject,
)
from tubeforge.notifications import notify_owners
from tubeforge.orchestrator import controls, engine
from tubeforge.orchestrator.machines import PROJECT, UPLOAD
from tubeforge.queue import QUEUE_YOUTUBE, defer_in_transaction
from tubeforge.secrets import SecretBox
from tubeforge.youtube import oauth, quota
from tubeforge.youtube.client import API_BASE, UPLOAD_BASE, CallContext, SafeYouTubeClient
from tubeforge.youtube.errors import ErrorClass, YouTubeApiError
from tubeforge.youtube.metadata import rfc3339

THUMBNAIL_MAX_BYTES = 50 * 1024 * 1024
CAPTION_MAX_BYTES = 20 * 1024 * 1024  # thumbnails.set / captions.insert pages, verified 2026-12-13
POLL_FIRST = timedelta(seconds=30)
POLL_MAX_WAIT = timedelta(minutes=10)
POLL_GIVE_UP = timedelta(hours=6)
STEPS = ("thumbnail", "captions", "playlist")
DONE, FAILED, WAITING_CONSENT, SKIPPED, LATER = "DONE", "FAILED", "WAITING_CONSENT", "SKIPPED", "LATER"
#: The job moves through these states in order (WORKFLOW_STATE_MACHINE §5).
ORDER = ("UPLOADED", "SETTING_THUMBNAIL", "SETTING_CAPTIONS", "SETTING_PLAYLIST", "POLLING_PROCESSING")
STEP_STATE = {
    "thumbnail": "SETTING_THUMBNAIL",
    "captions": "SETTING_CAPTIONS",
    "playlist": "SETTING_PLAYLIST",
}
OPEN = ("UPLOADED", "SETTING_THUMBNAIL", "SETTING_CAPTIONS", "SETTING_PLAYLIST", "POLLING_PROCESSING")
LABEL = {"thumbnail": "thumbnail", "captions": "captions", "playlist": "playlist"}


@dataclass(frozen=True)
class Outcome:
    state: str
    steps: dict[str, Any]


def _now() -> datetime:
    return datetime.now(UTC)


def _step(job: UploadJob, name: str) -> dict[str, Any]:
    value = (job.steps or {}).get(name)
    return dict(value) if isinstance(value, dict) else {}


def _set_step(job: UploadJob, name: str, state: str, error: str | None = None, **extra: Any) -> None:
    attempts = int(_step(job, name).get("attempts") or 0) + (0 if state in (SKIPPED, LATER) else 1)
    job.steps = {
        **(job.steps or {}),
        name: {"state": state, "error": error, "at": _now().isoformat(), "attempts": attempts, **extra},
    }


def _advance(db: Session, job: UploadJob, to_state: str) -> None:
    """Forward only, through the states in between (each move is a recorded transition)."""
    if job.state not in OPEN or to_state not in ORDER:
        return
    while ORDER.index(job.state) < ORDER.index(to_state):
        engine.move(db, UPLOAD, job, ORDER[ORDER.index(job.state) + 1], actor=SYSTEM)


def _reserve(ctx: CallContext, method: str, job: UploadJob) -> None:
    try:
        ctx.reservation = quota.reserve(
            ctx.db, project=ctx.gcp_project, method=method, purpose="publish", job_id=str(job.id)
        )
    except quota.QuotaExhausted as exc:
        raise YouTubeApiError(
            ErrorClass.QUOTA_EXCEEDED,
            None,
            None,
            f"no quota left today; it resets at {exc.resets_at:%H:%M} UTC",
        ) from exc


def _release(ctx: CallContext) -> None:
    res = ctx.reservation
    if res is not None and res.state == "HELD":
        res.state = "RELEASED"
    ctx.reservation = None


def _has_scope(db: Session, job: UploadJob, scope: str) -> bool:
    conn = oauth.current_connection(db, job.channel_id)
    return conn is not None and scope in (conn.scopes or [])


def _multipart(meta: dict[str, Any], media: bytes, mime: str) -> tuple[bytes, str]:
    boundary = f"tubeforge-{uuid.uuid4().hex}"
    head = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
        f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n"
    ).encode()
    return head + media + f"\r\n--{boundary}--\r\n".encode(), f"multipart/related; boundary={boundary}"


# ------------------------------------------------------------------------------------- steps
def set_thumbnail(
    db: Session, youtube: SafeYouTubeClient, ctx: CallContext, job: UploadJob, data_dir: Path
) -> None:
    thumb_id = (job.steps or {}).get("thumbnail_id")
    thumb = db.get(Thumbnail, uuid.UUID(str(thumb_id))) if thumb_id else None
    if thumb is None:
        _set_step(job, "thumbnail", SKIPPED, "no thumbnail was chosen")
        return
    asset = db.get_one(MediaAsset, thumb.asset_id)
    if asset.mime_type not in ("image/jpeg", "image/png") or asset.size_bytes > THUMBNAIL_MAX_BYTES:
        _set_step(job, "thumbnail", FAILED, "the thumbnail must be a JPEG or PNG of at most 50 MiB")
        return
    data = blob_path(data_dir, asset.sha256, asset.mime_type).read_bytes()
    _reserve(ctx, "thumbnails.set", job)
    youtube.request(
        ctx, "thumbnails.set", "POST", f"{UPLOAD_BASE}/thumbnails/set",
        params={"videoId": job.youtube_video_id, "uploadType": "media"},
        content=data, headers={"Content-Type": asset.mime_type},
    )  # fmt: skip
    _set_step(job, "thumbnail", DONE)


def set_captions(
    db: Session, youtube: SafeYouTubeClient, ctx: CallContext, job: UploadJob, data_dir: Path
) -> None:
    tracks = list(db.scalars(select(CaptionTrack).where(CaptionTrack.project_id == job.project_id)))
    if not tracks:
        _set_step(job, "captions", SKIPPED, "the video has no captions")
        return
    if not _has_scope(db, job, oauth.FORCE_SSL):
        _set_step(job, "captions", WAITING_CONSENT, "YouTube needs your permission to add captions")
        return
    done = set(_step(job, "captions").get("languages") or [])
    for track in sorted(tracks, key=lambda t: t.language):
        if track.language in done:
            continue
        asset = db.get_one(MediaAsset, track.asset_id)
        if asset.size_bytes > CAPTION_MAX_BYTES:
            raise YouTubeApiError(ErrorClass.INVALID_REQUEST, None, None, "a caption file is over 20 MiB")
        data = blob_path(data_dir, asset.sha256, asset.mime_type).read_bytes()
        meta = {"snippet": {"videoId": job.youtube_video_id, "language": track.language,
                            "name": "", "isDraft": False}}  # fmt: skip
        body, content_type = _multipart(meta, data, "application/octet-stream")
        _reserve(ctx, "captions.insert", job)
        youtube.request(
            ctx, "captions.insert", "POST", f"{UPLOAD_BASE}/captions",
            params={"part": "snippet", "uploadType": "multipart"},
            content=body, headers={"Content-Type": content_type},
        )  # fmt: skip
        done.add(track.language)
        _set_step(job, "captions", "RUNNING", languages=sorted(done))
        db.commit()
    _set_step(job, "captions", DONE, languages=sorted(done))


def add_to_playlist(db: Session, youtube: SafeYouTubeClient, ctx: CallContext, job: UploadJob) -> None:
    playlist = (job.steps or {}).get("playlist_id")
    if not playlist:
        _set_step(job, "playlist", SKIPPED, "no playlist was chosen")
        return
    if not _has_scope(db, job, oauth.FORCE_SSL):
        _set_step(job, "playlist", WAITING_CONSENT, "YouTube needs your permission to manage playlists")
        return
    _reserve(ctx, "playlistItems.insert", job)
    youtube.request(
        ctx, "playlistItems.insert", "POST", f"{API_BASE}/playlistItems", params={"part": "snippet"},
        json={"snippet": {"playlistId": playlist,
                          "resourceId": {"kind": "youtube#video", "videoId": job.youtube_video_id}}},
    )  # fmt: skip
    _set_step(job, "playlist", DONE)


def _run_step(
    db: Session,
    youtube: SafeYouTubeClient,
    ctx: CallContext,
    job: UploadJob,
    name: str,
    data_dir: Path,
) -> None:
    if _step(job, name).get("state") in (DONE, SKIPPED):
        return
    try:
        if name == "thumbnail":
            set_thumbnail(db, youtube, ctx, job, data_dir)
        elif name == "captions":
            set_captions(db, youtube, ctx, job, data_dir)
        else:
            add_to_playlist(db, youtube, ctx, job)
    except YouTubeApiError as exc:
        _release(ctx)
        consent = exc.error_class is ErrorClass.SCOPE_MISSING
        _set_step(job, name, WAITING_CONSENT if consent else FAILED, f"{exc.error_class}: {exc.detail}"[:300])
        if exc.error_class is ErrorClass.AUTH_EXPIRED:
            raise
    db.commit()


# ---------------------------------------------------------------------------------- processing
def _wait(job: UploadJob) -> timedelta:
    polls = int(_step(job, "processing").get("polls") or 0)
    wait: timedelta = min(POLL_FIRST * 2**polls, POLL_MAX_WAIT)
    return wait


def _project_event(job: UploadJob) -> str:
    if job.publish_at is not None:
        return "processed_scheduled"
    return "processed_public" if job.privacy_status == "public" else "processed_private"


def _poll(db: Session, youtube: SafeYouTubeClient, ctx: CallContext, job: UploadJob) -> str:
    """One look at processing: 'succeeded', 'failed' (with reason) or 'processing'."""
    resp = youtube.request(
        ctx, "videos.list", "GET", f"{API_BASE}/videos",
        params={"part": "processingDetails,status", "id": job.youtube_video_id},
    )  # fmt: skip
    items = resp.json().get("items") or []
    if not items:
        return "failed:the video is no longer on YouTube"
    status = items[0].get("status") or {}
    processing = (items[0].get("processingDetails") or {}).get("processingStatus")
    job.processing_status = processing or status.get("uploadStatus")
    upload = status.get("uploadStatus")
    if upload in ("rejected", "failed", "deleted") or processing in ("failed", "terminated"):
        reason = status.get("rejectionReason") or status.get("failureReason") or processing or upload
        return f"failed:{reason}"
    if processing == "succeeded" or (processing is None and upload == "processed"):
        return "succeeded"
    return "processing"


def _complete(db: Session, job: UploadJob) -> None:
    engine.move(db, UPLOAD, job, "COMPLETED", actor=SYSTEM)
    project = db.get_one(VideoProject, job.project_id)
    if project.state == "PROCESSING":
        engine.transition(db, PROJECT, project.id, _project_event(job), actor=SYSTEM)
    missing = [LABEL[s] for s in STEPS if _step(job, s).get("state") not in (DONE, SKIPPED)]
    when = f" It goes public at {job.publish_at:%Y-%m-%d %H:%M} UTC." if job.publish_at else ""
    notify_owners(
        db,
        event_type="upload.processed",
        severity="WARNING" if missing else "INFO",
        title="Video ready on YouTube" if not missing else "Video ready; some steps still missing",
        body=(
            f"Video {job.youtube_video_id} is {job.privacy_status} on YouTube.{when}"
            + (f" Not done yet: {', '.join(missing)}. Open the Upload Manager." if missing else "")
        ),
        dedup_key=f"upload.processed:{job.id}",
        channel_id=job.channel_id,
        link="/uploads",
        entity_type="upload_job",
        entity_id=job.id,
    )
    record(
        db, actor=SYSTEM, action="upload.processed", entity_type="upload_job", entity_id=str(job.id),
        channel_id=job.channel_id, details={"youtube_video_id": job.youtube_video_id, "missing": missing},
    )  # fmt: skip


def _processing_failed(db: Session, job: UploadJob, reason: str) -> None:
    engine.move(db, UPLOAD, job, "PROCESSING_FAILED", actor=SYSTEM)
    job.error_class, job.error_detail = "POLICY_REJECTED", reason[:1000]
    project = db.get_one(VideoProject, job.project_id)
    if project.state not in ("FAILED", "CANCELLED", "ARCHIVED"):
        engine.transition(
            db, PROJECT, project.id, "fail", actor=SYSTEM, reason=f"YouTube processing: {reason}"
        )
    notify_owners(
        db, event_type="upload.processing_failed", severity="WARNING", title="YouTube refused the video",
        body=f"YouTube says: {reason}. Open YouTube Studio for details.",
        dedup_key=f"upload.processing_failed:{job.id}", channel_id=job.channel_id, link="/uploads",
        entity_type="upload_job", entity_id=job.id,
    )  # fmt: skip


def _again(db: Session, job: UploadJob, after: timedelta) -> None:
    defer_in_transaction(
        db,
        "yt.after_upload",
        queue=QUEUE_YOUTUBE,
        args={"upload_job_id": str(job.id)},
        queueing_lock=f"after-upload:{job.id}",
        schedule_at=_now() + after,
    )


# ----------------------------------------------------------------------------------------- run
def run_after_upload(
    db: Session,
    box: SecretBox,
    google: oauth.GoogleOAuth,
    youtube: SafeYouTubeClient,
    job_id: uuid.UUID,
    *,
    data_dir: Path,
    now: datetime | None = None,
) -> Outcome:
    """Run the steps still open for one uploaded video. Safe to call again at any time."""
    job = db.get_one(UploadJob, job_id, with_for_update=True)
    if (
        job.youtube_video_id is None
        or job.is_test
        or job.state in ("FAILED", "REJECTED", "PROCESSING_FAILED")
    ):
        db.commit()
        return Outcome(job.state, dict(job.steps or {}))
    if controls.stop_reason(db, channel_id=job.channel_id) is not None:
        db.commit()  # Emergency Stop or a channel kill switch: the reconciler runs it again later
        return Outcome(job.state, dict(job.steps or {}))
    project = db.get_one(VideoProject, job.project_id)
    channel = db.get_one(Channel, job.channel_id)
    try:
        ctx = oauth.call_context(db, box, google, channel, job_id=str(job.id))
    except (YouTubeApiError, oauth.OAuthFlowError) as exc:
        detail = exc.detail if isinstance(exc, YouTubeApiError) else exc.message
        job.error_detail = f"after upload: {detail}"[:1000]
        db.commit()
        return Outcome(job.state, dict(job.steps or {}))
    short = project.format == "SHORT"
    try:
        for name in STEPS:
            _advance(db, job, STEP_STATE[name])
            if name == "thumbnail" and short and _step(job, name).get("state") != DONE:
                _set_step(job, name, LATER, "set once YouTube has processed the Short")
                db.commit()
                continue
            _run_step(db, youtube, ctx, job, name, data_dir)
        if job.state in OPEN:
            _advance(db, job, "POLLING_PROCESSING")
            started = _step(job, "processing").get("since")
            since = datetime.fromisoformat(started) if started else (now or _now())
            result = _poll(db, youtube, ctx, job)
            if result == "succeeded":
                if short:
                    _run_step(db, youtube, ctx, job, "thumbnail", data_dir)
                _complete(db, job)
            elif result.startswith("failed:"):
                _processing_failed(db, job, result.split(":", 1)[1])
            elif (now or _now()) - since >= POLL_GIVE_UP:
                _processing_failed(db, job, "processing took longer than 6 hours")
            else:
                wait = _wait(job)
                polls = int(_step(job, "processing").get("polls") or 0) + 1
                job.steps = {**(job.steps or {}),
                             "processing": {"since": since.isoformat(), "polls": polls}}  # fmt: skip
                _again(db, job, wait)
    except YouTubeApiError as exc:
        _release(ctx)
        job.error_detail = f"after upload: {exc.error_class}: {exc.detail}"[:1000]
        if exc.retryable:
            _again(db, job, POLL_MAX_WAIT)
    db.commit()
    return Outcome(job.state, dict(job.steps or {}))


def retry_steps(db: Session, job: UploadJob) -> bool:
    """The owner asks to run the missing steps again (e.g. after granting the captions permission).
    Failed or waiting steps start over; returns False when nothing is left to do."""
    open_steps = [s for s in STEPS if _step(job, s).get("state") in (FAILED, WAITING_CONSENT)]
    if not open_steps or job.youtube_video_id is None:
        return False
    for name in open_steps:
        job.steps = {**(job.steps or {}), name: {**_step(job, name), "state": "RETRY"}}
    _again(db, job, timedelta(0))
    return True


# ------------------------------------------------------------------------- schedule (step C)
class ScheduleRefused(Exception):  # noqa: N818 - stable codes like the preflight's
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def schedule_problem(
    db: Session, job: UploadJob, publish_at: datetime, now: datetime
) -> ScheduleRefused | None:
    """The rules a new publish time must meet (I-1, I-2, I-7, I-8 and Y14), before any call."""
    from tubeforge.db.models import KillSwitch, SystemSettings

    project = db.get_one(VideoProject, job.project_id)
    channel = db.get_one(Channel, job.channel_id)
    settings = db.get(SystemSettings, 1)
    if settings is None or settings.emergency_stop:
        return ScheduleRefused("REFUSED_EMERGENCY_STOP", "Emergency Stop is on. Nothing is sent to YouTube.")
    switch = db.scalar(
        select(KillSwitch.id).where(
            KillSwitch.active.is_(True),
            KillSwitch.scope.in_(("CHANNEL", "PUBLISHING_CHANNEL")),
            KillSwitch.target_id == str(channel.id),
        )
    )
    if switch is not None or settings.publishing_kill_switch:
        return ScheduleRefused(
            "REFUSED_KILL_SWITCH", "A kill switch is on for this channel or for publishing."
        )
    if job.is_test or job.youtube_video_id is None or project.state != "SCHEDULED":
        return ScheduleRefused(
            "REFUSED_SCHEDULE", "Only a video that is scheduled and not yet public can move."
        )
    if channel.private_only_mode:
        return ScheduleRefused("REFUSED_PRIVATE_ONLY", "Private-only mode is on for this channel.")
    if publish_at < now + timedelta(minutes=15):
        return ScheduleRefused("REFUSED_SCHEDULE", "The new time must be at least 15 minutes ahead.")
    if not _has_scope(db, job, oauth.FORCE_SSL):
        return ScheduleRefused(
            "SCOPE_MISSING", "YouTube needs your permission to change videos: renew the channel connection."
        )
    return None


def reschedule(
    db: Session,
    youtube: SafeYouTubeClient,
    ctx: CallContext,
    job: UploadJob,
    publish_at: datetime,
    *,
    now: datetime | None = None,
) -> UploadJob:
    """Move the publish time of a scheduled video (videos.update part=status, 50 units). The video stays
    private until then (Y14: ``privacyStatus=private`` is sent with it), and the three status fields are
    sent explicitly again (ADR-0016). Raises ScheduleRefused or YouTubeApiError."""
    now = now or _now()
    refused = schedule_problem(db, job, publish_at, now)
    if refused is not None:
        raise refused
    old = job.publish_at
    _reserve(ctx, "videos.update", job)
    youtube.request(
        ctx, "videos.update", "PUT", f"{API_BASE}/videos", params={"part": "status"},
        json={"id": job.youtube_video_id, "status": {
            "privacyStatus": "private", "publishAt": rfc3339(publish_at),
            "selfDeclaredMadeForKids": job.made_for_kids,
            "containsSyntheticMedia": job.contains_synthetic_media,
        }},
    )  # fmt: skip
    job.publish_at = publish_at
    record(
        db, actor=SYSTEM, action="upload.rescheduled", entity_type="upload_job", entity_id=str(job.id),
        channel_id=job.channel_id, before={"publish_at": old.isoformat() if old else None},
        after={"publish_at": publish_at.isoformat()},
    )  # fmt: skip
    return job


# ------------------------------------------------------------------- publication tracking (C)
@dataclass
class TrackResult:
    checked: int = 0
    published: int = 0
    missing: int = 0
    errors: int = 0


def track_publications(
    db: Session, box: SecretBox, google: oauth.GoogleOAuth, youtube: SafeYouTubeClient
) -> TrackResult:
    """§6 step 8: for scheduled and private videos, ``videos.list part=status`` (1 unit per 50 videos)
    finds the ones that went public → the project is PUBLISHED. A video gone from YouTube is reported."""
    result = TrackResult()
    if controls.stop_reason(db) is not None:
        return result
    rows = db.execute(
        select(UploadJob, VideoProject)
        .join(VideoProject, VideoProject.id == UploadJob.project_id)
        .where(
            UploadJob.is_test.is_(False),
            UploadJob.state == "COMPLETED",
            UploadJob.youtube_video_id.is_not(None),
            VideoProject.state.in_(("SCHEDULED", "PRIVATE_DONE")),
        )
    ).all()
    by_channel: dict[uuid.UUID, list[tuple[UploadJob, VideoProject]]] = {}
    for job, project in rows:
        by_channel.setdefault(job.channel_id, []).append((job, project))
    for channel_id, pairs in by_channel.items():
        channel = db.get_one(Channel, channel_id)
        try:
            ctx = oauth.call_context(db, box, google, channel)
        except (YouTubeApiError, oauth.OAuthFlowError):
            result.errors += 1
            continue
        for start in range(0, len(pairs), 50):
            chunk = pairs[start : start + 50]
            try:
                items = youtube.request(
                    ctx, "videos.list", "GET", f"{API_BASE}/videos",
                    params={"part": "status", "id": ",".join(str(j.youtube_video_id) for j, _ in chunk)},
                ).json().get("items") or []  # fmt: skip
            except YouTubeApiError:
                result.errors += 1
                continue
            status = {str(i.get("id")): i.get("status") or {} for i in items}
            for job, project in chunk:
                result.checked += 1
                seen = status.get(str(job.youtube_video_id))
                if seen is None:
                    result.missing += 1
                    notify_owners(
                        db, event_type="upload.missing", severity="WARNING", title="A video left YouTube",
                        body=f"“{project.working_title}” ({job.youtube_video_id}) is gone from the channel.",
                        dedup_key=f"upload.missing:{job.id}", channel_id=job.channel_id, link="/schedule",
                        entity_type="upload_job", entity_id=job.id,
                    )  # fmt: skip
                    continue
                if seen.get("privacyStatus") == "public":
                    engine.transition(db, PROJECT, project.id, "publish_detected", actor=SYSTEM)
                    result.published += 1
                    notify_owners(
                        db, event_type="upload.published", severity="INFO", title="Your video is public",
                        body=f"“{project.working_title}” is now public on YouTube.",
                        dedup_key=f"upload.published:{job.id}", channel_id=job.channel_id, link="/schedule",
                        entity_type="upload_job", entity_id=job.id,
                    )  # fmt: skip
        db.commit()
    db.commit()
    return result
