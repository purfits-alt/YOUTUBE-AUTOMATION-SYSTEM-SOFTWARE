"""Owner Approval Center (BACKEND_SPECIFICATION §4.12, FRONTEND_SPECIFICATION §22) — Phase 11 step F.

- ``GET /approvals``: approval requests, newest first (default: waiting for a decision).
- ``GET /approvals/{id}``: one request; for an upload package, exactly what would go to YouTube (final
  video, title, description, thumbnail, the two owner decisions), the final checks and whether the package
  changed since the request (``stale``).
- ``POST /approvals/{id}/decision``: approve, request changes or reject. For an upload package the owner
  chooses the privacy explicitly (no default for made-for-kids; the AI label must match the package),
  re-enters the password to approve, and names the package hash they saw; if the package changed meanwhile
  the request expires (422 ``APPROVAL_STALE``) and a new one is opened. Approving re-checks every final
  check independently. Other subjects (a cut) are decided on their own page.

Approving does not upload: uploads arrive in Phase 12, and every upload path checks the approval again.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, select

from tubeforge.api.deps import Db, Principal, require, require_recent_reauth
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.pagination import Limit, clamp_limit
from tubeforge.api.v1.channels import rejected, uuid_cursor
from tubeforge.api.v1.packaging import AuditOut, audit_out
from tubeforge.api.v1.projects import _audit
from tubeforge.audit import SYSTEM
from tubeforge.content import overrides, upload_package
from tubeforge.db.models import (
    ApprovalRequest,
    Channel,
    DisclosureAssessment,
    MediaAsset,
    SeoPackage,
    Thumbnail,
    VideoProject,
)
from tubeforge.orchestrator import approvals, engine
from tubeforge.orchestrator.machines import MACHINES

router = APIRouter(tags=["approvals"])
ApprovalView = Annotated[Principal, Depends(require("approval.view"))]
PublishDecide = Annotated[Principal, Depends(require("publish.decide"))]
PROJECT = MACHINES["video_project"]
State = Literal["PENDING", "APPROVED", "CHANGES_REQUESTED", "REJECTED", "EXPIRED", "INVALIDATED"]
Subject = Annotated[str | None, Query(pattern=r"^[A-Z_]{2,40}$")]
ApprovalCursor = Annotated[str | None, Query(pattern=r"^c[0-9]{1,40}$", description="Pass back next_cursor.")]
WRITE: dict[int | str, dict[str, Any]] = {
    403: problem_doc("REAUTH_REQUIRED"),
    409: problem_doc("NOT_ALLOWED / NOT_PENDING / INVALID_TRANSITION / GUARD_FAILED"),
    400: problem_doc("VALIDATION_ERROR"),
    422: problem_doc("APPROVAL_STALE / IDEMPOTENCY_MISMATCH"),
}
SUBJECT_LABELS = {
    "UPLOAD_PACKAGE": "Publish to YouTube",
    "ROUGH_CUT": "Rough cut",
    "SCRIPT": "Script",
    "RESEARCH_BRIEF": "Research brief",
}


class ApprovalRowOut(BaseModel):
    id: uuid.UUID
    subject_type: str
    subject_label: str
    subject_id: uuid.UUID
    title: str
    channel_id: uuid.UUID | None
    channel_name: str
    state: State
    requested_at: datetime
    expires_at: datetime
    decided_at: datetime | None
    comment: str | None


class ApprovalPageOut(BaseModel):
    items: list[ApprovalRowOut]
    next_cursor: str | None
    pending: int = Field(description="Requests waiting for a decision (all subjects).")


class UploadPackageOut(BaseModel):
    format: str
    title: str
    description: str
    tags: list[str]
    final_asset_id: uuid.UUID | None
    final_url: str | None
    duration_s: float | None
    thumbnail_id: uuid.UUID | None
    thumbnail_url: str | None
    made_for_kids: bool | None
    contains_synthetic_media: bool | None
    synthetic_reason: str


class UploadChoicesOut(BaseModel):
    privacy_status: Literal["private", "unlisted", "public"]
    publish_at: datetime | None
    made_for_kids: bool
    contains_synthetic_media: bool
    notify_subscribers: bool
    playlist_id: str | None = None


class ApprovalDetailOut(BaseModel):
    approval: ApprovalRowOut
    subject_sha256: str = Field(description="Send it back with the decision.")
    project_state: str | None
    package: UploadPackageOut | None = Field(description="For an upload package: what would go to YouTube.")
    audits: list[AuditOut]
    stale: bool = Field(description="The package changed since this request; reload for the new one.")
    can_decide: bool
    why_not: str | None = Field(description="Why the owner cannot decide here now.")
    decide_href: str | None = Field(description="Where other subjects (a cut) are decided.")
    private_only: bool = Field(description="The channel allows private uploads only, never scheduled.")
    choices: UploadChoicesOut | None = Field(default=None, description="What the owner chose when approving.")


class UploadChoicesIn(BaseModel):
    privacy_status: Literal["private", "unlisted", "public"]
    publish_at: datetime | None = None
    made_for_kids: bool
    contains_synthetic_media: bool
    notify_subscribers: bool = False
    playlist_id: str | None = Field(
        default=None, pattern=r"^[A-Za-z0-9_-]{2,64}$", description="Add the video to this own playlist."
    )


class ApprovalDecisionIn(BaseModel):
    decision: Literal["APPROVE", "REQUEST_CHANGES", "REJECT"]
    comment: str | None = Field(default=None, max_length=1000)
    subject_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    upload_choices: UploadChoicesIn | None = None

    @model_validator(mode="after")
    def _comment_when_not_approving(self) -> ApprovalDecisionIn:
        if self.decision != "APPROVE" and not (self.comment or "").strip():
            raise ValueError("Say what to change or why (a comment is required).")
        return self


def _row_out(db: Db, row: ApprovalRequest) -> ApprovalRowOut:
    channel = db.get(Channel, row.channel_id) if row.channel_id else None
    project = db.get(VideoProject, row.subject_id)
    title = project.working_title if project else str(row.payload.get("title") or "")
    return ApprovalRowOut(
        id=row.id, subject_type=row.subject_type,
        subject_label=SUBJECT_LABELS.get(row.subject_type, row.subject_type.replace("_", " ").title()),
        subject_id=row.subject_id, title=title, channel_id=row.channel_id,
        channel_name=channel.name if channel else "", state=row.state, requested_at=row.requested_at,
        expires_at=row.expires_at, decided_at=row.decided_at, comment=row.comment,
    )  # fmt: skip


def _approval(db: Db, approval_id: uuid.UUID) -> ApprovalRequest:
    row = db.get(ApprovalRequest, approval_id)
    if row is None:
        raise not_found("No such approval request.")
    return row


@router.get("/approvals", response_model=ApprovalPageOut)
def list_approvals(
    db: Db,
    _: ApprovalView,
    limit: Limit = None,
    cursor: ApprovalCursor = None,
    state: State | Literal["ALL"] = "PENDING",
    subject_type: Subject = None,
    channel_id: uuid.UUID | None = None,
) -> ApprovalPageOut:
    n = clamp_limit(limit)
    stmt = select(ApprovalRequest).order_by(ApprovalRequest.id.desc()).limit(n + 1)
    if state != "ALL":
        stmt = stmt.where(ApprovalRequest.state == state)
    if subject_type:
        stmt = stmt.where(ApprovalRequest.subject_type == subject_type)
    # The channel picked in the top bar (owner, 2026-12-28): its approvals, plus those that belong to
    # no channel yet (e.g. a blueprint before its channel exists), which the owner must still see.
    in_channel = or_(ApprovalRequest.channel_id == channel_id, ApprovalRequest.channel_id.is_(None))
    if channel_id:
        stmt = stmt.where(in_channel)
    after = uuid_cursor(cursor)
    if after is not None:
        stmt = stmt.where(ApprovalRequest.id < after)
    rows = list(db.scalars(stmt))
    more = len(rows) > n
    rows = rows[:n]
    waiting = select(ApprovalRequest.id).where(ApprovalRequest.state == "PENDING")
    pending = len(db.scalars(waiting.where(in_channel) if channel_id else waiting).all())
    return ApprovalPageOut(
        items=[_row_out(db, r) for r in rows],
        next_cursor=f"c{rows[-1].id.int}" if more and rows else None,
        pending=pending,
    )


def _package_out(db: Db, project: VideoProject, values: dict[str, Any]) -> UploadPackageOut:
    seo = db.get(SeoPackage, uuid.UUID(values["seo_package_id"])) if values.get("seo_package_id") else None
    final = db.get(MediaAsset, uuid.UUID(values["final_asset_id"])) if values.get("final_asset_id") else None
    thumb = db.get(Thumbnail, uuid.UUID(values["thumbnail_id"])) if values.get("thumbnail_id") else None
    assessment = db.scalar(
        select(DisclosureAssessment)
        .where(DisclosureAssessment.project_id == project.id)
        .order_by(DisclosureAssessment.created_at.desc(), DisclosureAssessment.id.desc())
        .limit(1)
    )
    return UploadPackageOut(
        format=project.format, title=values.get("title") or "", description=seo.description if seo else "",
        tags=list(seo.tags or []) if seo else [],
        final_asset_id=final.id if final else None,
        final_url=f"/api/v1/assets/{final.id}/download" if final else None,
        duration_s=float(final.duration_s) if final and final.duration_s is not None else None,
        thumbnail_id=thumb.id if thumb else None,
        thumbnail_url=f"/api/v1/assets/{thumb.asset_id}/download" if thumb else None,
        made_for_kids=values.get("made_for_kids"),
        contains_synthetic_media=values.get("contains_synthetic_media"),
        synthetic_reason=(getattr(assessment, "owner_reason", None) or "") if assessment else "",
    )  # fmt: skip


def _detail(db: Db, row: ApprovalRequest) -> ApprovalDetailOut:
    project = db.get(VideoProject, row.subject_id)
    channel = db.get(Channel, row.channel_id) if row.channel_id else None
    out = ApprovalDetailOut(
        approval=_row_out(db, row), subject_sha256=row.subject_sha256,
        project_state=project.state if project else None, package=None, audits=[], stale=False,
        can_decide=False, why_not=None, decide_href=f"/projects/{row.subject_id}/studio" if project else None,
        private_only=bool(channel and channel.private_only_mode),
    )  # fmt: skip
    if row.subject_type != upload_package.SUBJECT or project is None:
        out.why_not = "Decide this on its own page." if row.state == "PENDING" else None
        return out
    out.decide_href = None
    out.audits = [audit_out(db, r, project) for r in overrides.latest(db, project).values()]
    if row.state == "PENDING":
        values = upload_package.contents(db, project)
        out.package = _package_out(db, project, values)
        out.stale = upload_package.digest(values) != row.subject_sha256
        if out.stale:
            out.why_not = "The package changed since this request; reload to see the new one."
        elif project.state != "READY_FOR_APPROVAL":
            out.why_not = f"The video is {project.state.replace('_', ' ').lower()}, not waiting for approval."
        else:
            out.why_not = upload_package.audits_problem(db, project)
        out.can_decide = out.why_not is None
    else:
        stored = row.payload.get("package")
        out.package = _package_out(db, project, stored) if isinstance(stored, dict) else None
        choices = row.payload.get("upload_choices")
        out.choices = UploadChoicesOut.model_validate(choices) if isinstance(choices, dict) else None
    return out


@router.get("/approvals/{approval_id}", response_model=ApprovalDetailOut)
def get_approval(approval_id: uuid.UUID, db: Db, _: ApprovalView) -> ApprovalDetailOut:
    return _detail(db, _approval(db, approval_id))


def _refuse(db: Db, code: str, detail: str, status: int = 409) -> ProblemError:
    db.rollback()
    return ProblemError(status, code, "Not possible", detail)


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalDetailOut, responses=WRITE)
def decide(
    approval_id: uuid.UUID, body: ApprovalDecisionIn, request: Request, db: Db, p: PublishDecide
) -> Any:
    if body.decision == "APPROVE":
        require_recent_reauth(p)
    idem = Idempotency(db, request, p.user.id, {"approval": str(approval_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    row = db.get(ApprovalRequest, approval_id, with_for_update=True)
    if row is None:
        raise not_found("No such approval request.")
    if row.state != "PENDING":
        raise _refuse(db, "NOT_PENDING", f"This request is already {row.state.lower().replace('_', ' ')}.")
    if row.subject_type != upload_package.SUBJECT:
        raise _refuse(db, "NOT_ALLOWED", "Decide this on its own page (for a cut: the cut review).")
    project = db.get(VideoProject, row.subject_id, with_for_update=True)
    if project is None or project.state != "READY_FOR_APPROVAL":
        state = project.state.replace("_", " ").lower() if project else "gone"
        raise _refuse(db, "INVALID_TRANSITION", f"The video is {state}, not waiting for approval.")

    values = upload_package.contents(db, project)
    current = upload_package.digest(values)
    if body.subject_sha256 != row.subject_sha256 or current != row.subject_sha256:
        # The owner saw other content: this request expires, and one for the current package opens.
        engine.transition(db, MACHINES["approval_request"], row.id, "expire", actor=SYSTEM,
                          reason="the package changed before the decision")  # fmt: skip
        upload_package.request_approval(db, project, actor=p.actor)
        db.commit()
        raise ProblemError(
            422, "APPROVAL_STALE", "Content changed",
            "The package changed since this request — reload to see the new one.",
        )  # fmt: skip

    comment = (body.comment or "").strip() or None
    if body.decision == "APPROVE":
        choices = body.upload_choices
        if choices is None:
            raise _refuse(db, "VALIDATION_ERROR", "Choose privacy, made for kids and the AI label.", 400)
        why = upload_package.audits_problem(db, project)
        if why:
            raise _refuse(db, "NOT_ALLOWED", why)
        if choices.made_for_kids != values["made_for_kids"]:
            raise _refuse(
                db, "NOT_ALLOWED", "Made for kids differs from the package; change it in packaging."
            )
        if choices.contains_synthetic_media != values["contains_synthetic_media"]:
            raise _refuse(db, "NOT_ALLOWED", "The AI label differs from the package; change it in packaging.")
        approvals.decide(
            db, row.id, "APPROVE", actor=p.actor, actor_user_id=p.user.id, subject_sha256=row.subject_sha256,
            comment=comment,
        )  # fmt: skip
        chosen = choices.model_dump(mode="json")
        # Stored before the transition: entering APPROVED starts the upload with these choices.
        row.payload = {**row.payload, "upload_choices": chosen}
        try:
            engine.transition(
                db, PROJECT, project.id, "approve_publish", actor=p.actor,
                payload={
                    **chosen, "thumbnail_id": values["thumbnail_id"],
                    "title": values["title"], "approval_request_id": str(row.id),
                    "package_sha256": row.subject_sha256,
                },
                reason=comment,
            )  # fmt: skip
        except engine.TransitionRejected as exc:
            db.rollback()
            raise rejected(exc) from exc
        db.refresh(row)
    else:
        approvals.decide(
            db, row.id, body.decision, actor=p.actor, actor_user_id=p.user.id,
            subject_sha256=row.subject_sha256, comment=comment,
        )  # fmt: skip
        # Changes or a refusal both send the video back to packaging; nothing is published.
        engine.transition(db, PROJECT, project.id, "request_changes", actor=p.actor, reason=comment)
    _audit(
        request, db, p, f"approval.{body.decision.lower()}", project,
        approval_id=str(row.id), package_sha256=row.subject_sha256,
        choices=row.payload.get("upload_choices"),
    )  # fmt: skip
    db.flush()
    db.refresh(row)
    out = _detail(db, row)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out
