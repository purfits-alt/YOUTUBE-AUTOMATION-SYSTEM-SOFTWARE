"""The owner's packaging decisions and the packaging checklist (Phase 10 step D, THUMBNAIL_SEO_SPEC §2–3).

- ``POST /projects/{id}/seo/made-for-kids``: the owner's explicit yes or no (``publish.decide``).
- ``GET /projects/{id}/disclosure`` and ``POST /projects/{id}/disclosure/confirm``: TubeForge's AI-label
  recommendation and the owner's value with a reason (``publish.decide``).
- ``GET /projects/{id}/packaging``: what the package still needs, item by item, with a link to fix it.
- ``POST /projects/{id}/packaging/submit``: send the package to the final checks (PACKAGING → QC_AUDIT).
- ``POST /projects/{id}/packaging/reopen``: back to packaging (checks waiting, blocked or passed).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from tubeforge_agents import packaging as pk
from tubeforge_agents import seo as seo_jobs

from tubeforge.api.deps import Db, Principal, require
from tubeforge.api.errors import ProblemError, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.projects import Approve, View, _audit, _project
from tubeforge.api.v1.seo import DisclosureOut, SeoOut, _disclosure_out
from tubeforge.api.v1.seo import _view as seo_view
from tubeforge.content import overrides
from tubeforge.db.models import (
    AuditReport,
    ChannelPublishingRules,
    VideoProject,
)

router = APIRouter(tags=["packaging"])
Decide = Annotated[Principal, Depends(require("publish.decide"))]
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_ALLOWED / EMERGENCY_STOP"),
    422: problem_doc("VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}


class MadeForKidsIn(BaseModel):
    made_for_kids: bool = Field(description="Explicit: true or false. There is no default.")


class DisclosureConfirmIn(BaseModel):
    value: bool = Field(description="containsSyntheticMedia as it will be sent to YouTube.")
    reason: Annotated[str, Field(min_length=1, max_length=pk.REASON_MAX)]


class DisclosureViewOut(BaseModel):
    project_id: uuid.UUID
    disclosure: DisclosureOut | None
    reason_min: int = pk.REASON_MIN
    override_reason_min: int = pk.OVERRIDE_REASON_MIN


class ChecklistItemOut(BaseModel):
    code: Literal[
        "thumbnails", "thumbnail_chosen", "title", "chapters", "captions", "made_for_kids", "ai_label"
    ]
    ok: bool
    detail: str
    link: str


class AuditFindingOut(BaseModel):
    code: str
    severity: Literal["INFO", "WARNING", "CRITICAL"]
    message: str
    remediation: str
    overridable: bool
    evidence: str = ""
    responsible_agent: str = ""
    affected_component: str = ""


class AuditOut(BaseModel):
    id: uuid.UUID
    kind: Literal["CONTENT", "COPYRIGHT", "POLICY", "QUALITY", "THUMBNAIL"]
    result: Literal["PASSED", "WARNING", "FAILED"]
    score: float
    critical: bool
    overridden: bool
    override_reason: str | None = Field(default=None, description="Why the owner accepted it (Phase 11 C).")
    can_override: bool = Field(default=False, description="The owner can accept it with a reason now.")
    why_not_override: str | None = Field(default=None, description="Why it cannot be accepted (failed only).")
    findings: list[AuditFindingOut]
    subject_sha256: str = ""
    created_at: str


def audit_out(db: Session, row: AuditReport, project: VideoProject) -> AuditOut:
    accepted = overrides.acceptance(db, row)
    why = overrides.problem(db, row, project) if row.result == "FAILED" and accepted is None else None
    return AuditOut(
        id=row.id, kind=row.audit_type, result=row.result, score=float(row.score),
        critical=row.critical, overridden=accepted is not None,
        override_reason=accepted.override.reason if accepted else None,
        can_override=row.result == "FAILED" and accepted is None and why is None, why_not_override=why,
        findings=[
            AuditFindingOut(
                code=str(f.get("code")), severity=f.get("severity", "INFO"),
                message=str(f.get("message", "")), remediation=str(f.get("remediation", "")),
                overridable=bool(f.get("overridable")), evidence=str(f.get("evidence", "")),
                responsible_agent=str(f.get("responsible_agent", "")),
                affected_component=str(f.get("affected_component", "")),
            )
            for f in row.findings or []
        ],
        subject_sha256=row.subject_sha256, created_at=row.created_at.isoformat(),
    )  # fmt: skip


class PackagingOut(BaseModel):
    project_id: uuid.UUID
    project_state: str
    items: list[ChecklistItemOut]
    ready: bool = Field(description="Every item is done.")
    can_submit: bool = Field(description="In packaging and ready.")
    can_reopen: bool = Field(
        description="In, blocked by or past the final checks (not yet approved); can go back to packaging."
    )
    note: str | None
    audits: list[AuditOut] = Field(description="The newest report of each final check (Phase 11).")
    originality_score: float | None = Field(
        default=None, description="0–100, measured by the content audit (AUDIT_AND_POLICY_SPEC §2.1)."
    )
    min_originality_score: float = Field(default=70.0, description="The channel's minimum.")


def _audits(db: Session, project: VideoProject) -> list[AuditOut]:
    """The newest report of each kind; for quality, the one about the current final file."""
    return [audit_out(db, row, project) for row in overrides.latest(db, project).values()]


def _packaging_out(db: Session, project: VideoProject) -> PackagingOut:
    found = pk.checklist(db, project)
    rules = db.get(ChannelPublishingRules, project.channel_id)
    note = None
    if project.state == "QC_AUDIT":
        note = (
            "Sent to the final checks: copyright, thumbnail, quality, content and YouTube policy (with an "
            "AI review). This takes a minute; until then you can open it again."
        )
    elif project.state == "BLOCKED":
        note = "The final checks found problems (below). Open it again, fix them, and send it again."
    elif project.state == "READY_FOR_APPROVAL":
        note = (
            "Every final check passed. The video waits for your approval to publish. "
            "To change something, open it again: the checks run again when you send it."
        )
    elif project.state not in ("PACKAGING",):
        note = "The checklist is used while the video is being packaged."
    return PackagingOut(
        project_id=project.id, project_state=project.state,
        items=[ChecklistItemOut(code=i.code, ok=i.ok, detail=i.detail, link=i.link) for i in found.items],
        ready=found.ready, can_submit=project.state == "PACKAGING" and found.ready,
        can_reopen=project.state in ("QC_AUDIT", "BLOCKED", "READY_FOR_APPROVAL"), note=note,
        audits=_audits(db, project),
        originality_score=float(project.originality_score) if project.originality_score is not None else None,
        min_originality_score=float(rules.min_originality_score) if rules else 70.0,
    )  # fmt: skip


def _not_allowed(db: Session, exc: Exception) -> ProblemError:
    db.rollback()
    return ProblemError(409, "NOT_ALLOWED", "Not possible", str(exc))


@router.post("/projects/{project_id}/seo/made-for-kids", response_model=SeoOut, responses=WRITE)
def made_for_kids(project_id: uuid.UUID, body: MadeForKidsIn, request: Request, db: Db, p: Decide) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    try:
        row = pk.decide_made_for_kids(db, project, made_for_kids=body.made_for_kids, user_id=p.user.id)
    except pk.NotAllowedError as exc:
        raise _not_allowed(db, exc) from exc
    _audit(
        request, db, p, "seo.made_for_kids", project, made_for_kids=body.made_for_kids, version=row.version
    )
    out = seo_view(db, project)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


@router.get("/projects/{project_id}/disclosure", response_model=DisclosureViewOut)
def get_disclosure(project_id: uuid.UUID, db: Db, p: View) -> DisclosureViewOut:
    project = _project(db, project_id)
    return DisclosureViewOut(
        project_id=project.id, disclosure=_disclosure_out(seo_jobs.latest_assessment(db, project.id))
    )


@router.post("/projects/{project_id}/disclosure/confirm", response_model=SeoOut, responses=WRITE)
def confirm_disclosure(
    project_id: uuid.UUID, body: DisclosureConfirmIn, request: Request, db: Db, p: Decide
) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    try:
        row = pk.confirm_disclosure(db, project, value=body.value, reason=body.reason, user_id=p.user.id)
    except pk.NotAllowedError as exc:
        raise _not_allowed(db, exc) from exc
    _audit(
        request, db, p, "disclosure.confirmed", project, value=body.value,
        recommended=row.recommended_value, reason=row.owner_reason,
    )  # fmt: skip
    out = seo_view(db, project)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


@router.get("/projects/{project_id}/packaging", response_model=PackagingOut)
def get_packaging(project_id: uuid.UUID, db: Db, p: View) -> PackagingOut:
    return _packaging_out(db, _project(db, project_id))


@router.post("/projects/{project_id}/packaging/submit", response_model=PackagingOut, responses=WRITE)
def submit(project_id: uuid.UUID, request: Request, db: Db, p: Approve) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), "do": "submit"})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    try:
        found = pk.submit(db, project, user_id=p.user.id)
    except pk.NotAllowedError as exc:
        raise _not_allowed(db, exc) from exc
    _audit(
        request,
        db,
        p,
        "packaging.submitted",
        project,
        **{k: v for k, v in found.facts.items() if k != "title"},
    )
    db.refresh(project)
    out = _packaging_out(db, project)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post("/projects/{project_id}/packaging/reopen", response_model=PackagingOut, responses=WRITE)
def reopen(project_id: uuid.UUID, request: Request, db: Db, p: Approve) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), "do": "reopen"})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    try:
        pk.reopen(db, project, actor=p.actor)
    except pk.NotAllowedError as exc:
        raise _not_allowed(db, exc) from exc
    _audit(request, db, p, "packaging.reopened", project)
    db.refresh(project)
    out = _packaging_out(db, project)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out
