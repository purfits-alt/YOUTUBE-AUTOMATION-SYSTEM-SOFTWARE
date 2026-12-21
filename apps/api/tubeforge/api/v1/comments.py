"""Comment moderation assistant API (Phase 13 step D, BACKEND_SPECIFICATION §4.14, ADR-0049).

Off by default per channel. A28 only suggests; each action on YouTube (post a reply, hold for
review, remove as spam) runs here when the owner approves that one suggestion, through
SafeYouTubeClient, after the Emergency Stop and kill-switch checks. Every decision is audited.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from tubeforge.api.deps import Db, Principal, client_ip, request_id, require
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.channels import get_channel
from tubeforge.audit import record
from tubeforge.db.models import Channel, CommentSuggestion, SystemSettings, VideoProject
from tubeforge.orchestrator.controls import stop_reason
from tubeforge.queue import QUEUE_AGENTS, defer_in_transaction
from tubeforge.youtube import comments, oauth
from tubeforge.youtube.errors import ErrorClass, YouTubeApiError
from tubeforge.youtube.quota import QuotaExhausted

router = APIRouter(tags=["comments"])
Moderate = Annotated[Principal, Depends(require("comments.moderate"))]
DECIDED_SHOWN = 30
AUDIT_ACTION = {
    "REPLY": "comments.reply_posted",
    "HOLD_FOR_REVIEW": "comments.held_for_review",
    "MARK_SPAM": "comments.removed_as_spam",
}

CommentAction = Literal["REPLY", "HOLD_FOR_REVIEW", "MARK_SPAM"]


class CommentSuggestionOut(BaseModel):
    id: uuid.UUID
    youtube_comment_id: str
    youtube_video_id: str | None
    video_title: str | None = Field(description="Title of the video when TubeForge made it.")
    author: str
    text: str = Field(description="The comment as fetched (untrusted text; show it as plain text).")
    published_at: str | None
    like_count: int
    comment_kind: Literal["QUESTION", "PRAISE", "CRITICISM", "SPAM", "ABUSE", "OTHER"] | None
    suggestion_kind: Literal["REPLY", "HOLD_FOR_REVIEW", "MARK_SPAM", "NONE"]
    suggested_reply: str | None
    reason: str | None
    state: Literal["NEW", "APPROVED", "REJECTED", "EXECUTED"]
    executed_action: CommentAction | None
    executed_reply: str | None
    last_error: str | None
    fetched_at: datetime
    expires_at: datetime
    decided_at: datetime | None


class CommentsOut(BaseModel):
    channel_id: uuid.UUID
    enabled: bool = Field(description="The owner switched the comment assistant on for this channel.")
    connected: bool
    permission: bool = Field(description="The connection has the youtube.force-ssl scope.")
    last_fetched_at: datetime | None
    items: list[CommentSuggestionOut] = Field(description="Undecided first, then the 30 latest decided.")


class CommentAssistantIn(BaseModel):
    enabled: bool


class CommentAssistantOut(BaseModel):
    enabled: bool
    permission: bool


class CommentDecisionIn(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    action: CommentAction | None = Field(
        default=None, description="What to do on YouTube; defaults to A28's suggestion."
    )
    reply: str | None = Field(
        default=None, max_length=comments.OWNER_REPLY_MAX, description="The owner's edited reply."
    )


class CommentsRunOut(BaseModel):
    job_id: int | None = Field(description="None when a check for this channel is already waiting.")


def _titles(db: Db, channel_id: uuid.UUID, rows: list[CommentSuggestion]) -> dict[str, str]:
    ids = {r.youtube_video_id for r in rows if r.youtube_video_id}
    if not ids:
        return {}
    return {
        str(p.youtube_video_id): p.working_title
        for p in db.scalars(
            select(VideoProject).where(
                VideoProject.channel_id == channel_id, VideoProject.youtube_video_id.in_(ids)
            )
        )
    }


def _out(row: CommentSuggestion, titles: dict[str, str]) -> CommentSuggestionOut:
    snap = row.comment_snapshot or {}
    return CommentSuggestionOut(
        id=row.id,
        youtube_comment_id=row.youtube_comment_id,
        youtube_video_id=row.youtube_video_id,
        video_title=titles.get(row.youtube_video_id or ""),
        author=str(snap.get("author") or ""),
        text=str(snap.get("text") or ""),
        published_at=snap.get("published_at"),
        like_count=int(snap.get("like_count") or 0),
        comment_kind=row.comment_kind,
        suggestion_kind=row.suggestion_kind,
        suggested_reply=row.suggested_reply,
        reason=row.reason,
        state=row.state,
        executed_action=row.executed_action,
        executed_reply=row.executed_reply,
        last_error=row.last_error,
        fetched_at=row.fetched_at,
        expires_at=row.expires_at,
        decided_at=row.decided_at,
    )


def _ready(db: Db, channel: Channel) -> None:
    """The assistant may touch YouTube for this channel: switched on, connected, scope granted."""
    if not channel.comment_assistant_enabled:
        raise ProblemError(
            409, "NOT_ENABLED", "Comment assistant is off", "Switch it on for this channel first."
        )
    if oauth.current_connection(db, channel.id) is None:
        raise ProblemError(409, "NOT_CONNECTED", "Not connected", "Connect this channel to YouTube first.")
    if not comments.has_permission(db, channel.id):
        raise ProblemError(
            409, "NEEDS_PERMISSION", "Comments permission needed",
            "Allow TubeForge to manage comments (Google asks once) first.",
        )  # fmt: skip


@router.get("/channels/{channel_id}/comment-suggestions", response_model=CommentsOut)
def list_comments(channel_id: uuid.UUID, db: Db, p: Moderate) -> CommentsOut:
    channel = get_channel(db, channel_id)
    new = list(
        db.scalars(
            select(CommentSuggestion)
            .where(CommentSuggestion.channel_id == channel_id, CommentSuggestion.state == "NEW")
            .order_by(CommentSuggestion.fetched_at.desc(), CommentSuggestion.id)
        )
    )
    decided = list(
        db.scalars(
            select(CommentSuggestion)
            .where(CommentSuggestion.channel_id == channel_id, CommentSuggestion.state != "NEW")
            .order_by(CommentSuggestion.decided_at.desc().nulls_last())
            .limit(DECIDED_SHOWN)
        )
    )
    titles = _titles(db, channel_id, new + decided)
    return CommentsOut(
        channel_id=channel_id,
        enabled=channel.comment_assistant_enabled,
        connected=oauth.current_connection(db, channel_id) is not None,
        permission=comments.has_permission(db, channel_id),
        last_fetched_at=db.scalar(
            select(func.max(CommentSuggestion.fetched_at)).where(CommentSuggestion.channel_id == channel_id)
        ),
        items=[_out(r, titles) for r in (*new, *decided)],
    )


@router.put("/channels/{channel_id}/comment-assistant", response_model=CommentAssistantOut)
def set_assistant(
    channel_id: uuid.UUID, body: CommentAssistantIn, request: Request, db: Db, p: Moderate
) -> CommentAssistantOut:
    """Switch the assistant on or off. Off also deletes the suggestions not decided yet."""
    channel = get_channel(db, channel_id)
    removed = 0
    if channel.comment_assistant_enabled != body.enabled:
        channel.comment_assistant_enabled = body.enabled
        if not body.enabled:
            result = db.execute(
                delete(CommentSuggestion).where(
                    CommentSuggestion.channel_id == channel_id, CommentSuggestion.state == "NEW"
                )
            )
            removed = int(getattr(result, "rowcount", 0) or 0)
        record(
            db, actor=p.actor, action="comments.assistant_" + ("enabled" if body.enabled else "disabled"),
            entity_type="channel", entity_id=str(channel_id), channel_id=channel_id,
            ip=client_ip(request), request_id=request_id(request), details={"removed": removed},
        )  # fmt: skip
    db.commit()
    return CommentAssistantOut(enabled=body.enabled, permission=comments.has_permission(db, channel_id))


@router.post(
    "/channels/{channel_id}/comments/run",
    response_model=CommentsRunOut,
    status_code=202,
    responses={409: problem_doc("NOT_ENABLED / NOT_CONNECTED / NEEDS_PERMISSION / STOPPED")},
)
def run_now(channel_id: uuid.UUID, request: Request, db: Db, p: Moderate) -> CommentsRunOut:
    """Check for new comments now (the daily run does it by itself)."""
    channel = get_channel(db, channel_id)
    _ready(db, channel)
    if stop_reason(db, channel_id=channel_id, agent_code="A28_COMMENT_MODERATION") is not None:
        raise ProblemError(409, "STOPPED", "Stopped", "Emergency Stop or a kill switch is on.")
    job = defer_in_transaction(
        db, "comments.run", queue=QUEUE_AGENTS, args={"channel_id": str(channel_id)},
        queueing_lock=f"comments:{channel_id}",
    )  # fmt: skip
    record(
        db, actor=p.actor, action="comments.run_requested", entity_type="channel", entity_id=str(channel_id),
        channel_id=channel_id, ip=client_ip(request), request_id=request_id(request), details={"job_id": job},
    )  # fmt: skip
    db.commit()
    return CommentsRunOut(job_id=job)


def _youtube_problem(db: Db, row: CommentSuggestion, exc: Exception) -> ProblemError:
    """Keep the quota ledger and the error on the suggestion; the suggestion stays undecided."""
    if isinstance(exc, QuotaExhausted):
        problem = ProblemError(409, "WAITING_QUOTA", "No quota left", str(exc))
    elif isinstance(exc, oauth.OAuthFlowError):
        problem = ProblemError(409, "NOT_CONNECTED", "Not connected", exc.message)
    else:
        assert isinstance(exc, YouTubeApiError)
        if exc.error_class is ErrorClass.SCOPE_MISSING:
            problem = ProblemError(
                409, "NEEDS_PERMISSION", "Permission needed", "Allow comment moderation again."
            )
        elif exc.error_class is ErrorClass.QUOTA_EXCEEDED:
            problem = ProblemError(409, "WAITING_QUOTA", "No quota left", exc.detail or "")
        else:
            problem = ProblemError(
                502, "YOUTUBE_ERROR", "YouTube refused", f"{exc.error_class}: {exc.detail}"
            )
    row.last_error = (problem.detail or problem.title)[:500]
    db.commit()
    return problem


@router.post(
    "/comment-suggestions/{suggestion_id}/decision",
    response_model=CommentSuggestionOut,
    responses={
        409: problem_doc(
            "ALREADY_DECIDED / NOTHING_TO_DO / INVALID_REPLY / NOT_ENABLED / NOT_CONNECTED /"
            " NEEDS_PERMISSION / STOPPED / PUBLISHING_STOPPED / WAITING_QUOTA"
        ),
        502: problem_doc("YOUTUBE_ERROR"),
    },
)
def decide(suggestion_id: uuid.UUID, body: CommentDecisionIn, request: Request, db: Db, p: Moderate) -> Any:
    """Approve (the action runs on YouTube now) or reject one suggestion."""
    idem = Idempotency(
        db, request, p.user.id, {"suggestion": str(suggestion_id), **body.model_dump(mode="json")}
    )
    if (replayed := idem.replay()) is not None:
        return replayed
    row = db.get(CommentSuggestion, suggestion_id, with_for_update=True)
    if row is None:
        raise not_found("No such comment suggestion.")
    if row.state != "NEW":
        raise ProblemError(409, "ALREADY_DECIDED", "Already decided", f"This suggestion is {row.state}.")
    now = datetime.now(UTC)
    details: dict[str, Any] = {"youtube_comment_id": row.youtube_comment_id}
    if body.decision == "REJECT":
        row.state = "REJECTED"
        audit = "comments.suggestion_rejected"
    else:
        action = body.action or (row.suggestion_kind if row.suggestion_kind != "NONE" else None)
        if action is None:
            raise ProblemError(
                409, "NOTHING_TO_DO", "Nothing to do",
                "A28 suggested no action. Choose reply, hold for review or remove as spam, or reject it.",
            )  # fmt: skip
        reply = (body.reply if body.reply is not None else row.suggested_reply) if action == "REPLY" else None
        if action == "REPLY" and (problem := comments.reply_problem(reply or "", from_agent=False)):
            raise ProblemError(
                409, "INVALID_REPLY", "Reply not possible", problem[0].upper() + problem[1:] + "."
            )
        channel = get_channel(db, row.channel_id)
        _ready(db, channel)
        if stop_reason(db, channel_id=channel.id, agent_code="A28_COMMENT_MODERATION") is not None:
            raise ProblemError(409, "STOPPED", "Stopped", "Emergency Stop or a kill switch is on.")
        settings = db.get(SystemSettings, 1)
        if action == "REPLY" and settings is not None and settings.publishing_kill_switch:
            raise ProblemError(
                409, "PUBLISHING_STOPPED", "Publishing is stopped",
                "The publishing kill switch is on, so no reply is posted.",
            )  # fmt: skip
        try:
            ctx = oauth.call_context(
                db,
                request.app.state.secret_box,
                request.app.state.google_oauth,
                channel,
                job_id="comments.decide",
            )
            comments.execute(db, request.app.state.youtube, ctx, row, action, reply)
        except comments.ActionRefused as exc:
            raise ProblemError(409, exc.code, "Not possible", exc.message) from exc
        except (QuotaExhausted, oauth.OAuthFlowError, YouTubeApiError) as exc:
            raise _youtube_problem(db, row, exc) from exc
        row.state = "EXECUTED"
        audit = AUDIT_ACTION[action]
        details |= {"action": action, "edited": action == "REPLY" and reply != row.suggested_reply}
    row.decided_at = now
    row.decided_by = p.user.id
    record(
        db, actor=p.actor, action=audit, entity_type="comment_suggestion", entity_id=str(row.id),
        channel_id=row.channel_id, ip=client_ip(request), request_id=request_id(request), details=details,
    )  # fmt: skip
    db.flush()
    out = _out(row, _titles(db, row.channel_id, [row]))
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out
