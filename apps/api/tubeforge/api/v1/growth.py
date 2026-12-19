"""Growth & Optimization Center API (Phase 13 step C, BACKEND_SPECIFICATION §4.14, ADR-0048).

A27's suggestions for one own channel, each with the measured facts it cites. The owner accepts or
rejects every one; accepting a TOPIC suggestion creates an idea. Nothing is applied to YouTube.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from tubeforge import growth
from tubeforge.api.deps import Db, Principal, client_ip, request_id, require
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.channels import get_channel
from tubeforge.audit import record
from tubeforge.db.models import GrowthSuggestion
from tubeforge.orchestrator.controls import stop_reason
from tubeforge.queue import QUEUE_AGENTS, defer_in_transaction
from tubeforge.youtube import analytics, oauth

router = APIRouter(tags=["growth"])
View = Annotated[Principal, Depends(require("analytics.view"))]
Decide = Annotated[Principal, Depends(require("content.approve"))]
DECIDED_SHOWN = 20


class GrowthEvidenceOut(BaseModel):
    fact_id: str
    metric: str
    value: str
    comparison: str


class GrowthIdeaOut(BaseModel):
    title: str
    angle: str
    format: Literal["LONG", "SHORT"]


class GrowthSuggestionOut(BaseModel):
    id: uuid.UUID
    kind: str
    suggestion: str
    evidence: list[GrowthEvidenceOut]
    experiment: str | None
    idea: GrowthIdeaOut | None = Field(
        description="The next video A27 suggests (TOPIC); accepting creates it."
    )
    idea_id: uuid.UUID | None = Field(description="The idea created when the owner accepted it.")
    project_id: uuid.UUID | None
    state: Literal["NEW", "ACCEPTED", "REJECTED", "APPLIED"]
    created_at: datetime
    decided_at: datetime | None


class GrowthOut(BaseModel):
    channel_id: uuid.UUID
    permission: bool = Field(description="The owner allowed TubeForge to read YouTube Analytics.")
    ready: bool = Field(description="Enough data for suggestions (3 videos with 7 days of analytics).")
    reason: str | None = Field(description="Why there are no suggestions yet, when not ready.")
    last_run_at: datetime | None
    items: list[GrowthSuggestionOut] = Field(description="Undecided first, then the 20 latest decided.")


class GrowthDecisionIn(BaseModel):
    decision: Literal["ACCEPT", "REJECT"]


class GrowthRunOut(BaseModel):
    job_id: int | None = Field(description="None when a run for this channel is already waiting.")


def _out(row: GrowthSuggestion) -> GrowthSuggestionOut:
    return GrowthSuggestionOut(
        id=row.id,
        kind=row.kind,
        suggestion=row.suggestion,
        evidence=[GrowthEvidenceOut.model_validate(e) for e in row.evidence if isinstance(e, dict)],
        experiment=row.experiment,
        idea=GrowthIdeaOut.model_validate(row.idea) if row.idea else None,
        idea_id=row.idea_id,
        project_id=row.project_id,
        state=row.state,
        created_at=row.created_at,
        decided_at=row.decided_at,
    )


@router.get("/growth/suggestions", response_model=GrowthOut)
def list_suggestions(channel_id: Annotated[uuid.UUID, Query()], db: Db, p: View) -> GrowthOut:
    get_channel(db, channel_id)
    new = db.scalars(
        select(GrowthSuggestion)
        .where(GrowthSuggestion.channel_id == channel_id, GrowthSuggestion.state == "NEW")
        .order_by(GrowthSuggestion.created_at, GrowthSuggestion.id)
    ).all()
    decided = db.scalars(
        select(GrowthSuggestion)
        .where(GrowthSuggestion.channel_id == channel_id, GrowthSuggestion.state != "NEW")
        .order_by(GrowthSuggestion.decided_at.desc().nulls_last())
        .limit(DECIDED_SHOWN)
    ).all()
    reason = growth.readiness(db, channel_id)
    return GrowthOut(
        channel_id=channel_id,
        permission=analytics.has_permission(db, channel_id),
        ready=reason is None,
        reason=reason,
        last_run_at=db.scalar(
            select(func.max(GrowthSuggestion.created_at)).where(GrowthSuggestion.channel_id == channel_id)
        ),
        items=[_out(r) for r in (*new, *decided)],
    )


@router.post(
    "/growth/suggestions/{suggestion_id}/decision",
    response_model=GrowthSuggestionOut,
    responses={409: problem_doc("ALREADY_DECIDED")},
)
def decide(suggestion_id: uuid.UUID, body: GrowthDecisionIn, request: Request, db: Db, p: Decide) -> Any:
    idem = Idempotency(db, request, p.user.id, body)
    if (replayed := idem.replay()) is not None:
        return replayed
    row = db.get(GrowthSuggestion, suggestion_id, with_for_update=True)
    if row is None:
        raise not_found("No such growth suggestion.")
    try:
        growth.decide(db, row, body.decision, p.actor)
    except growth.DecisionError as exc:
        raise ProblemError(409, "ALREADY_DECIDED", "Already decided", str(exc)) from exc
    db.flush()
    out = _out(row)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post(
    "/channels/{channel_id}/growth/run",
    response_model=GrowthRunOut,
    status_code=202,
    responses={409: problem_doc("NOT_CONNECTED / NEEDS_PERMISSION / NOT_READY / STOPPED")},
)
def run_now(channel_id: uuid.UUID, request: Request, db: Db, p: Decide) -> GrowthRunOut:
    """Ask A27 for suggestions now (the weekly run does it by itself on Mondays)."""
    get_channel(db, channel_id)
    if oauth.current_connection(db, channel_id) is None:
        raise ProblemError(409, "NOT_CONNECTED", "Not connected", "Connect this channel to YouTube first.")
    if not analytics.has_permission(db, channel_id):
        raise ProblemError(
            409, "NEEDS_PERMISSION", "Analytics permission needed",
            "Allow TubeForge to read YouTube Analytics on the Analytics page first.",
        )  # fmt: skip
    if (reason := growth.readiness(db, channel_id)) is not None:
        raise ProblemError(409, "NOT_READY", "Not enough data yet", reason)
    if stop_reason(db, channel_id=channel_id) is not None:
        raise ProblemError(409, "STOPPED", "Stopped", "Emergency Stop or a kill switch is on.")
    job = defer_in_transaction(
        db, "growth.run", queue=QUEUE_AGENTS, args={"channel_id": str(channel_id)},
        queueing_lock=f"growth:{channel_id}",
    )  # fmt: skip
    record(
        db, actor=p.actor, action="growth.run_requested", entity_type="channel", entity_id=str(channel_id),
        channel_id=channel_id, ip=client_ip(request), request_id=request_id(request),
        details={"job_id": job},
    )  # fmt: skip
    db.commit()
    return GrowthRunOut(job_id=job)
