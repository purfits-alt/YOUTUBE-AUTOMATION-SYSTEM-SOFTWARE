"""Upload jobs, the publishing schedule, own playlists and quota status (BACKEND_SPECIFICATION §4.13).

Phase 12: the Upload Manager lists every upload with its after-upload steps and can run the missing ones
again; the Publishing Scheduler lists scheduled and published videos and moves a publish time (step-up
password, the same rules as the upload checks); the Approval Center reads the channel's own playlists.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from tubeforge.api.deps import Db, Principal, client_ip, request_id, require, require_recent_reauth
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.pagination import Cursor, Limit, Page, clamp_limit
from tubeforge.api.v1.channels import UploadJobOut, get_channel, upload_out, uuid_cursor
from tubeforge.audit import record
from tubeforge.db.models import OAuthClient, QuotaConfig, UploadJob, VideoProject
from tubeforge.orchestrator.controls import stop_reason
from tubeforge.youtube import oauth, publishing, quota
from tubeforge.youtube.client import API_BASE
from tubeforge.youtube.errors import ErrorClass, YouTubeApiError

router = APIRouter(tags=["uploads"])
UploadView = Annotated[Principal, Depends(require("upload.view"))]
UploadExecute = Annotated[Principal, Depends(require("upload.execute"))]
PublishDecide = Annotated[Principal, Depends(require("publish.decide"))]
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOTHING_TO_RETRY / REFUSED_* / SCOPE_MISSING / NOT_CONNECTED / WAITING_QUOTA"),
    403: problem_doc("REAUTH_REQUIRED: type your password again"),
}


class PlaylistOut(BaseModel):
    id: str
    title: str
    privacy_status: str
    item_count: int


class ScheduleRowOut(BaseModel):
    upload_id: uuid.UUID
    project_id: uuid.UUID
    channel_id: uuid.UUID
    title: str
    project_state: str
    privacy_status: str
    publish_at: datetime | None
    youtube_video_id: str | None
    upload_state: str
    can_reschedule: bool


class RescheduleIn(BaseModel):
    publish_at: datetime = Field(description="New publish time (≥ now + 15 min); the video stays private.")


class BucketOut(BaseModel):
    bucket: str
    daily_limit: int
    usable: int
    used: int
    held: int
    available: int
    resets_at: datetime
    resets_at_pkt: str


class ForecastOut(BaseModel):
    day: date
    planned_uploads: int
    upload_calls_left: int
    default_units_needed: int
    default_units_usable: int
    ok: bool


class ProjectQuotaOut(BaseModel):
    gcp_project: str
    buckets: list[BucketOut]
    forecast: list[ForecastOut]


@router.get("/uploads", response_model=Page[UploadJobOut])
def list_uploads(
    db: Db,
    _: UploadView,
    limit: Limit = None,
    cursor: Cursor = None,
    channel_id: uuid.UUID | None = None,
) -> Page[UploadJobOut]:
    n = clamp_limit(limit)
    stmt = select(UploadJob).order_by(UploadJob.id.desc()).limit(n + 1)
    if channel_id is not None:
        stmt = stmt.where(UploadJob.channel_id == channel_id)
    after = uuid_cursor(cursor)
    if after is not None:
        stmt = stmt.where(UploadJob.id < after)
    rows = list(db.scalars(stmt))
    more = len(rows) > n
    rows = rows[:n]
    return Page[UploadJobOut](
        items=[upload_out(r, _title(db, r)) for r in rows],
        next_cursor=f"c{rows[-1].id.int}" if more and rows else None,
    )


def _title(db: Db, job: UploadJob) -> str:
    project = db.get(VideoProject, job.project_id)
    return project.working_title if project else ""


def _job(db: Db, upload_id: uuid.UUID, *, lock: bool = False) -> UploadJob:
    job = db.get(UploadJob, upload_id, with_for_update=lock)
    if job is None:
        raise not_found("No such upload.")
    return job


@router.get("/uploads/{upload_id}", response_model=UploadJobOut)
def read_upload(upload_id: uuid.UUID, db: Db, _: UploadView) -> UploadJobOut:
    job = _job(db, upload_id)
    return upload_out(job, _title(db, job))


def _audit(request: Request, db: Db, p: Principal, action: str, job: UploadJob, **details: Any) -> None:
    record(
        db, actor=p.actor, action=action, entity_type="upload_job", entity_id=str(job.id),
        channel_id=job.channel_id, details=details or None, request_id=request_id(request),
        ip=client_ip(request),
    )  # fmt: skip


@router.post(
    "/uploads/{upload_id}/retry-steps", response_model=UploadJobOut, status_code=202, responses=WRITE
)
def retry_steps(upload_id: uuid.UUID, request: Request, db: Db, p: UploadExecute) -> Any:
    """Run the after-upload steps that failed or waited for a permission again (Phase 12 step B)."""
    idem = Idempotency(db, request, p.user.id, {"upload": str(upload_id), "cmd": "retry-steps"})
    if (replayed := idem.replay()) is not None:
        return replayed
    job = _job(db, upload_id, lock=True)
    if not publishing.retry_steps(db, job):
        raise ProblemError(409, "NOTHING_TO_RETRY", "Nothing to do", "Every step is done or not needed.")
    _audit(request, db, p, "upload.retry_steps", job)
    out = upload_out(job, _title(db, job))
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


# ------------------------------------------------------------------------------------ schedule
@router.get("/schedule", response_model=list[ScheduleRowOut])
def schedule(db: Db, _: UploadView, channel_id: uuid.UUID | None = None) -> list[ScheduleRowOut]:
    """Real uploads that are scheduled, private, published or on their way (newest publish time first)."""
    stmt = (
        select(UploadJob, VideoProject)
        .join(VideoProject, VideoProject.id == UploadJob.project_id)
        .where(UploadJob.is_test.is_(False), UploadJob.state.not_in(("FAILED", "REJECTED")))
        .order_by(UploadJob.publish_at.desc().nulls_last(), UploadJob.created_at.desc())
        .limit(200)
    )
    if channel_id is not None:
        stmt = stmt.where(UploadJob.channel_id == channel_id)
    return [
        ScheduleRowOut(
            upload_id=job.id,
            project_id=project.id,
            channel_id=job.channel_id,
            title=project.working_title,
            project_state=project.state,
            privacy_status=job.privacy_status,
            publish_at=job.publish_at,
            youtube_video_id=job.youtube_video_id,
            upload_state=job.state,
            can_reschedule=project.state == "SCHEDULED" and job.youtube_video_id is not None,
        )
        for job, project in db.execute(stmt).all()
    ]


def _youtube_problem(db: Db, exc: Exception) -> ProblemError:
    db.commit()  # keep the quota ledger: Google counts a failed call too
    if isinstance(exc, oauth.OAuthFlowError):
        return ProblemError(409, "NOT_CONNECTED", "Not connected", exc.message)
    assert isinstance(exc, YouTubeApiError)
    if exc.error_class is ErrorClass.SCOPE_MISSING:
        return ProblemError(409, "SCOPE_MISSING", "Permission needed", "Renew the channel connection.")
    if exc.error_class is ErrorClass.QUOTA_EXCEEDED:
        return ProblemError(409, "WAITING_QUOTA", "No quota left", exc.detail)
    return ProblemError(502, "YOUTUBE_ERROR", "YouTube refused", f"{exc.error_class}: {exc.detail}")


@router.post("/uploads/{upload_id}/reschedule", response_model=ScheduleRowOut, responses=WRITE)
def reschedule(upload_id: uuid.UUID, body: RescheduleIn, request: Request, db: Db, p: PublishDecide) -> Any:
    """Move a scheduled video's publish time (step-up password; videos.update, 50 units)."""
    require_recent_reauth(p)
    idem = Idempotency(db, request, p.user.id, {"upload": str(upload_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    job = _job(db, upload_id, lock=True)
    when = body.publish_at if body.publish_at.tzinfo else body.publish_at.replace(tzinfo=UTC)
    refused = publishing.schedule_problem(db, job, when, datetime.now(UTC))
    if refused is not None:
        raise ProblemError(409, refused.code, "Not possible", refused.message)
    channel = get_channel(db, job.channel_id)
    try:
        ctx = oauth.call_context(db, request.app.state.secret_box, request.app.state.google_oauth, channel)
        publishing.reschedule(db, request.app.state.youtube, ctx, job, when)
    except publishing.ScheduleRefused as exc:
        raise ProblemError(409, exc.code, "Not possible", exc.message) from exc
    except (oauth.OAuthFlowError, YouTubeApiError) as exc:
        raise _youtube_problem(db, exc) from exc
    _audit(request, db, p, "upload.reschedule", job, publish_at=when.isoformat())
    project = db.get_one(VideoProject, job.project_id)
    out = ScheduleRowOut(
        upload_id=job.id, project_id=project.id, channel_id=job.channel_id, title=project.working_title,
        project_state=project.state, privacy_status=job.privacy_status, publish_at=job.publish_at,
        youtube_video_id=job.youtube_video_id, upload_state=job.state, can_reschedule=True,
    )  # fmt: skip
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


# ------------------------------------------------------------------------------------ playlists
@router.get("/channels/{channel_id}/playlists", response_model=list[PlaylistOut], responses=WRITE)
def playlists(channel_id: uuid.UUID, request: Request, db: Db, _: UploadView) -> list[PlaylistOut]:
    """The channel's own playlists, to choose one when approving (playlists.list mine=true, 1 unit)."""
    if stop_reason(db) is not None:
        raise ProblemError(409, "REFUSED_EMERGENCY_STOP", "Emergency Stop is on", "Clear it first.")
    channel = get_channel(db, channel_id)
    try:
        ctx = oauth.call_context(db, request.app.state.secret_box, request.app.state.google_oauth, channel)
        items = request.app.state.youtube.request(
            ctx, "playlists.list", "GET", f"{API_BASE}/playlists",
            params={"part": "snippet,status,contentDetails", "mine": "true", "maxResults": 50},
        ).json().get("items") or []  # fmt: skip
    except (oauth.OAuthFlowError, YouTubeApiError) as exc:
        raise _youtube_problem(db, exc) from exc
    db.commit()
    return [
        PlaylistOut(
            id=str(i["id"]),
            title=str((i.get("snippet") or {}).get("title") or ""),
            privacy_status=str((i.get("status") or {}).get("privacyStatus") or ""),
            item_count=int((i.get("contentDetails") or {}).get("itemCount") or 0),
        )
        for i in items
        if i.get("id")
    ]


@router.get("/quota", response_model=list[ProjectQuotaOut])
def quota_status(db: Db, _: UploadView) -> list[ProjectQuotaOut]:
    """Per Cloud project: today's buckets (PT day, reset shown in PKT) and the 7-day forecast."""
    now = datetime.now(UTC)
    projects = sorted(
        {c.gcp_project_id for c in db.scalars(select(OAuthClient)) if c.gcp_project_id}
        or {quota.DEFAULT_PROJECT}
    )
    today = quota.pt_day(now)
    days = [today + timedelta(days=i) for i in range(7)]
    planned = {
        d: int(
            db.scalar(
                select(func.count())
                .select_from(UploadJob)
                .where(
                    UploadJob.is_test.is_(False),
                    UploadJob.publish_at.is_not(None),
                    func.date(func.timezone("America/Los_Angeles", UploadJob.publish_at)) == d,
                )
            )
            or 0
        )
        for d in days
    }
    has_config = db.scalar(select(func.count()).select_from(QuotaConfig)) or 0
    out = []
    for project in projects:
        buckets = [BucketOut(**b.__dict__) for b in quota.status(db, project, now=now)]
        forecast = (
            [ForecastOut(**f.__dict__) for f in quota.forecast(db, project, planned)] if has_config else []
        )
        out.append(ProjectQuotaOut(gcp_project=project, buckets=buckets, forecast=forecast))
    return out
