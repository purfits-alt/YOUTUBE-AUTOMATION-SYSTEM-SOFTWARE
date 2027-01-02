"""Projects up to the script gate (BACKEND_SPECIFICATION §4.7, WORKFLOW_STATE_MACHINE §3).

States change only through commands, which call the orchestrator engine; its guards decide. The
facts the guards need (brief claims, contradicted claims, value-add fields, measured duration) are
read from the database here, never taken from the request. Model work (research, scripts, fact
checks) is queued for the workers in the same transaction as the state change.

Commands for later phases (cut review, fix paths) answer 409 ``NOT_AVAILABLE_YET``.
"""

# ruff: noqa: E501  (owner-facing messages read better unwrapped)
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from functools import cache
from typing import Annotated, Any, Literal, cast

import jsonschema_rs
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.api.deps import Db, Principal, client_ip, request_id, require, require_recent_reauth
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.pagination import Limit, Page, clamp_limit
from tubeforge.api.v1.channels import get_channel, if_match, rejected, uuid_cursor
from tubeforge.api.v1.ideas import PackagingPromise, Text
from tubeforge.api.v1.pipeline import JobProgressOut, project_progress
from tubeforge.audit import Actor, record
from tubeforge.content import craft, promise, scripts, value_add
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AgentRun,
    ApprovalRequest,
    FactCheckClaim,
    OwnerValueAdd,
    ResearchBrief,
    Script,
    ScriptVersion,
    SourceDocument,
    VideoProject,
    WorkflowTransition,
)
from tubeforge.db.repository import VersionConflictError, update_versioned
from tubeforge.orchestrator import approvals, engine
from tubeforge.orchestrator.engine import TransitionRejected
from tubeforge.orchestrator.guards import GUARDS, GuardContext
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["content"])
View = Annotated[Principal, Depends(require("content.view"))]
Edit = Annotated[Principal, Depends(require("content.edit"))]
Approve = Annotated[Principal, Depends(require("content.approve"))]
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc(
        "GUARD_FAILED / INVALID_TRANSITION / ACTOR_NOT_ALLOWED / EMERGENCY_STOP / NOT_AVAILABLE_YET / "
        "NOT_EDITABLE / NO_BRIEF / NO_SCRIPT / FACT_CHECK_PENDING / USE_IDEA_APPROVE / REFUSED_* / "
        "WAITING_QUOTA (start-upload)"
    ),
    412: problem_doc("VERSION_CONFLICT: changed elsewhere"),
    422: problem_doc("SCRIPT_INVALID / VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}
ORCH = Actor("ORCH", "orchestrator")
Format = Literal["LONG", "SHORT"]
DEFAULT_DURATION_S = {"LONG": 480, "SHORT": 45}
EDITABLE_STATES = {"IDEA", "RESEARCHING", "RESEARCH_REVIEW", "SCRIPTING", "SCRIPT_REVIEW"}
SCRIPT_EDIT_STATES = {"SCRIPTING", "SCRIPT_REVIEW"}
Command = Literal[
    "start", "retry-research", "retry-script", "retry-storyboard", "retry-visuals", "retry-voice", "retry-assembly", "finish-narration", "reopen-script", "approve-research", "request-research-changes", "approve-script", "request-script-changes", "redo-research",
    "approve-cut", "request-cut-changes", "redo-voice", "retry", "pause", "resume", "cancel", "choose-fix-path",
    "reopen-cut", "start-upload", "reopen",
]  # fmt: skip
LATER: set[str] = set()
# Which command the owner can use in which state (the engine still decides).
COMMANDS_BY_STATE: dict[str, list[str]] = {
    "IDEA": ["start", "cancel"],
    "RESEARCHING": ["retry-research", "pause", "cancel"],
    "RESEARCH_REVIEW": ["approve-research", "request-research-changes", "pause", "cancel"],
    "SCRIPTING": ["retry-script", "redo-research", "pause", "cancel"],
    "SCRIPT_REVIEW": ["approve-script", "request-script-changes", "redo-research", "pause", "cancel"],
    "STORYBOARDING": ["retry-storyboard", "reopen-script", "pause", "cancel"],
    "ASSET_GENERATION": ["retry-visuals", "pause", "cancel"],
    "VOICEOVER": ["finish-narration", "retry-voice", "pause", "cancel"],
    "ASSEMBLY": ["retry-assembly", "pause", "cancel"],
    "ROUGH_CUT_REVIEW": ["approve-cut", "request-cut-changes", "redo-voice", "pause", "cancel"],
    "RENDERING": ["choose-fix-path", "pause", "cancel"],
    "PACKAGING": ["reopen-cut", "cancel"],  # gap G7: back to the cut (a new final follows)
    "APPROVED": ["start-upload", "cancel"],  # Phase 12 A: again, after a safety check held it back
    "PAUSED": ["resume", "cancel"],
    "FAILED": ["retry", "cancel"],
    "CANCELLED": ["reopen"],  # owner request 2027-01-02 (ADR-0056): back as PAUSED; Resume continues
}
#: The job that works on a project in each state, and its queue (Phase 8 B: storyboard, visuals).
JOB_FOR_STATE = {
    "RESEARCHING": ("content.research", "agents"),
    "SCRIPTING": ("content.script", "agents"),
    "STORYBOARDING": ("content.storyboard", "agents"),
    "ASSET_GENERATION": ("content.visuals", "heavy"),
    "VOICEOVER": ("content.narration", "heavy"),
    "ASSEMBLY": ("content.assemble", "heavy"),
}
#: Run a station's job again without a state change: command → the state it is allowed in.
RETRY = {
    "retry-research": "RESEARCHING",
    "retry-script": "SCRIPTING",
    "retry-storyboard": "STORYBOARDING",
    "retry-visuals": "ASSET_GENERATION",
    "retry-voice": "VOICEOVER",
    "retry-assembly": "ASSEMBLY",
}
RETRY_NOT_NOW = {
    "retry-research": "Research can be run again while the project is researching.",
    "retry-script": "The script can be written again while the project is in script writing.",
    "retry-storyboard": "The storyboard can be made again while the project is at the storyboard.",
    "retry-visuals": "The visuals can be made again while the project is at scene visuals.",
    "retry-voice": "The voice-over can be made again while the project is at Voice-over.",
}


# ------------------------------------------------------------------------------------- models
class GuardOut(BaseModel):
    code: str
    ok: bool
    message: str | None


class PackagingSuggestionOut(BaseModel):
    """Wording the research backs, for the owner to use or ignore (A09/A11 v1.2)."""

    working_title: str
    thumbnail_text: str
    promise_statement: str
    write_note: str


class ScriptRefusalOut(BaseModel):
    """The writer's last draft was refused (owner request 2026-12-07)."""

    reason: str
    at: datetime
    changed: bool = Field(
        description="The title, thumbnail text or promise changed, or the research was redone, since the refusal."
    )
    suggestion: PackagingSuggestionOut | None = None


class ProjectOut(BaseModel):
    id: uuid.UUID
    channel_id: uuid.UUID
    idea_id: uuid.UUID | None
    parent_project_id: uuid.UUID | None
    format: Format
    state: str
    resume_to_state: str | None
    working_title: str
    packaging_promise: dict[str, Any] | None
    target_duration_s: int
    render_profile: dict[str, Any]
    locked_script_version_id: uuid.UUID | None
    originality_score: Decimal | None
    is_test: bool
    version: int
    created_at: datetime
    updated_at: datetime
    first: bool = Field(default=False, description="The owner chose Do this video first (0051).")
    allowed_commands: list[str] = Field(default_factory=list)
    checks: list[GuardOut] = Field(
        default_factory=list, description="Guards of the next owner gate, from current data."
    )
    progress: JobProgressOut | None = Field(
        default=None, description="The live job of the current station (ADR-0031), if any."
    )
    script_refusal: ScriptRefusalOut | None = Field(
        default=None,
        description="In script writing: the writer refused the last draft, why, and a suggestion.",
    )


class ProjectCreate(BaseModel):
    channel_id: uuid.UUID
    format: Format = "LONG"
    working_title: Annotated[Text, Field(min_length=5, max_length=100)]
    idea_id: uuid.UUID | None = None
    parent_project_id: uuid.UUID | None = None
    target_duration_s: int | None = Field(default=None, ge=10, le=3600)
    packaging_promise: PackagingPromise | None = None


class ProjectPatch(BaseModel):
    working_title: Annotated[Text, Field(min_length=5, max_length=100)] | None = None
    target_duration_s: int | None = Field(default=None, ge=10, le=3600)
    packaging_promise: PackagingPromise | None = None


class CommandIn(BaseModel):
    note: Annotated[Text, Field(max_length=1000)] | None = None
    override_reason: Annotated[Text, Field(max_length=1000)] | None = None
    target: Literal["cut"] | None = Field(
        default=None, description="choose-fix-path: where to fix the video (Phase 9: the cut)."
    )


class CommandOut(BaseModel):
    project: ProjectOut
    transition_id: int | None
    job_ids: list[int] = Field(default_factory=list)


class TransitionOut(BaseModel):
    id: int
    from_state: str
    to_state: str
    event: str
    actor_type: str
    actor_id: str
    reason: str | None
    occurred_at: datetime


class ValueAddIn(BaseModel):
    own_opinion: Annotated[Text, Field(max_length=4000)] | None = None
    own_experience: Annotated[Text, Field(max_length=4000)] | None = None
    own_data: Annotated[Text, Field(max_length=4000)] | None = None
    own_examples: Annotated[Text, Field(max_length=4000)] | None = None
    owner_voice: Literal["NONE", "RECORDED", "CLONE"] = "NONE"
    owner_footage: bool = False
    owner_photos: bool = False


class ValueAddOut(ValueAddIn):
    score: Decimal
    filled_fields: list[str]
    min_chars: int = value_add.MIN_CHARS
    updated_at: datetime | None


class SourceRef(BaseModel):
    id: uuid.UUID
    url: str
    title: str | None


class BriefOut(BaseModel):
    id: uuid.UUID
    version: int
    status: Literal["DRAFT", "SUBMITTED", "APPROVED", "REJECTED"]
    content: dict[str, Any]
    created_at: datetime


class ClaimOut(BaseModel):
    id: uuid.UUID
    subject_type: Literal["RESEARCH_BRIEF", "SCRIPT_VERSION"]
    subject_id: uuid.UUID
    claim_text: str
    verdict: Literal["SUPPORTED", "UNSUPPORTED", "CONTRADICTED", "OPINION"]
    explanation: str
    sources: list[SourceRef]
    owner_override_reason: str | None
    overridden_at: datetime | None


class OverrideIn(BaseModel):
    reason: Annotated[Text, Field(min_length=20, max_length=1000)]


class FindingOut(BaseModel):
    code: str
    severity: Literal["ERROR", "WARNING"]
    message: str


class VersionSummaryOut(BaseModel):
    id: uuid.UUID
    version: int
    author_type: Literal["AGENT", "OWNER"]
    author_id: str
    word_count: int
    est_duration_s: int
    content_sha256: str
    locked: bool
    fact_check: str
    created_at: datetime


class OwnerSlotOut(BaseModel):
    field: str = Field(description="hook, promise_delivery, sections.N, payoff or cta")
    marker: str = Field(description="The exact [[OWNER: …]] text to replace.")
    prompt: str = Field(description="What TubeForge asks you to tell, in your own words.")


class PartOptionOut(BaseModel):
    kind: Literal["FILL_IN", "QUESTION", "NEUTRAL"] = Field(
        description="FILL_IN: your sentence with ___ blanks · QUESTION: to viewers · NEUTRAL: from the brief"
    )
    text: str


class PartOptionsIn(BaseModel):
    marker: Annotated[str, Field(min_length=10, max_length=320, pattern=r"^\[\[OWNER:")]


class VersionOut(VersionSummaryOut):
    body: dict[str, Any]
    plain_text: str
    findings: list[FindingOut]
    hook_s: float
    owner_slots: list[OwnerSlotOut] = Field(
        default_factory=list, description="[[OWNER: …]] places still waiting for your own words."
    )
    part_options: dict[str, list[PartOptionOut]] = Field(
        default_factory=dict, description="Suggestions per [[OWNER: …]] marker (A11, on request)."
    )


class ScriptVersionIn(BaseModel):
    body: dict[str, Any]
    based_on_version: int = Field(ge=1)


class DiffOut(BaseModel):
    a: int
    b: int
    lines: list[str]


class RegenerateIn(BaseModel):
    instruction: Annotated[Text, Field(min_length=5, max_length=800)]
    section: int | None = Field(default=None, ge=0, le=30)


class QueuedOut(BaseModel):
    job_id: int | None
    transition_id: int | None = None
    status: Literal["QUEUED"] = "QUEUED"


# ------------------------------------------------------------------------------------ helpers
def _project(db: Session, project_id: uuid.UUID, *, lock: bool = False) -> VideoProject:
    row = db.get(VideoProject, project_id, with_for_update=lock)
    if row is None or row.deleted_at is not None:
        raise not_found("No such project.")
    return row


def _audit(request: Request, db: Session, p: Principal, action: str, project: VideoProject, **d: Any) -> None:
    record(
        db,
        actor=p.actor,
        action=action,
        entity_type="video_project",
        entity_id=str(project.id),
        channel_id=project.channel_id,
        details=d or None,
        request_id=request_id(request),
        ip=client_ip(request),
    )


def _latest_brief(db: Session, project_id: uuid.UUID, *statuses: str) -> ResearchBrief | None:
    stmt = select(ResearchBrief).where(ResearchBrief.project_id == project_id)
    if statuses:
        stmt = stmt.where(ResearchBrief.status.in_(statuses))
    return db.scalar(stmt.order_by(ResearchBrief.version.desc()).limit(1))


def _script(db: Session, project_id: uuid.UUID) -> Script | None:
    return db.scalar(select(Script).where(Script.project_id == project_id))


def _latest_version(db: Session, project_id: uuid.UUID) -> ScriptVersion | None:
    script = _script(db, project_id)
    if script is None:
        return None
    return db.scalar(
        select(ScriptVersion)
        .where(ScriptVersion.script_id == script.id)
        .order_by(ScriptVersion.version.desc())
        .limit(1)
    )


def brief_facts(brief: ResearchBrief) -> list[dict[str, Any]]:
    from tubeforge_agents.content import brief_facts as facts

    return facts(brief)


def _contradicted(db: Session, version_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count()).where(
                FactCheckClaim.subject_type == "SCRIPT_VERSION",
                FactCheckClaim.subject_id == version_id,
                FactCheckClaim.verdict == "CONTRADICTED",
                FactCheckClaim.owner_override_reason.is_(None),
            )
        )
        or 0
    )


def _value_fields(db: Session, project_id: uuid.UUID) -> list[str]:
    row = db.get(OwnerValueAdd, project_id)
    return value_add.filled_fields(_value_dict(row)) if row else []


def _value_dict(row: OwnerValueAdd | None) -> dict[str, Any]:
    if row is None:
        return {}
    return {k: getattr(row, k) for k in ValueAddIn.model_fields}


def _script_facts(db: Session, project: VideoProject, version: ScriptVersion) -> dict[str, Any]:
    return {
        "script_version_locked": True,
        "contradicted_claims": _contradicted(db, version.id),
        "value_add_fields": len(_value_fields(db, project.id)),
        "estimated_duration_s": version.est_duration_s,
        "open_owner_slots": len(scripts.open_owner_slots(version.body)),
    }


def _checks(db: Session, project: VideoProject) -> list[GuardOut]:
    """The next owner gate's guards, evaluated now (read-only)."""
    machine = MACHINES["video_project"]
    if project.state == "RESEARCH_REVIEW":
        brief = _latest_brief(db, project.id, "SUBMITTED", "APPROVED")
        payload: dict[str, Any] = {"claims": brief_facts(brief) if brief else []}
        event = "approve_research"
    elif project.state == "SCRIPT_REVIEW":
        version = _latest_version(db, project.id)
        if version is None:
            return [GuardOut(code="script", ok=False, message="No script yet.")]
        payload = _script_facts(db, project, version)
        event = "approve_script"
    else:
        return []
    edge = machine.edge(project.state, event)
    assert edge is not None
    ctx = GuardContext(
        db, machine, project, edge, "OWNER", payload, get_channel(db, project.channel_id), datetime.now(UTC)
    )
    out = []
    for name in edge.guards:
        if name == "script_locked":
            continue  # approving locks the latest version
        message = GUARDS[name](ctx)
        out.append(GuardOut(code=name, ok=message is None, message=message))
    return out


def _same(a: Any, b: Any) -> bool:
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def script_refusal(db: Session, row: VideoProject) -> ScriptRefusalOut | None:
    """The last script draft run of the project, when the writer refused it.

    ``changed`` compares what the writer was given (stored with the run: title, promise, brief claims)
    with the project now; Write again without a note needs a change."""
    if row.state != "SCRIPTING":
        return None
    run = db.scalar(
        select(AgentRun)
        .where(
            AgentRun.project_id == row.id,
            AgentRun.agent_code == "A11_SCRIPTWRITING",
            AgentRun.input.has_key("target_duration_s"),  # a draft, not owner-part suggestions
        )
        .order_by(AgentRun.started_at.desc(), AgentRun.id.desc())
        .limit(1)
    )
    if run is None or run.status != "FAILED" or run.error_class != "REFUSAL":
        return None
    from tubeforge_agents.base import redact  # the stored input is redacted the same way

    given = run.input or {}
    given_promise = given.get("packaging_promise") or {}
    now = promise.current_packaging(row.working_title, row.packaging_promise)
    brief = _latest_brief(db, row.id, "APPROVED")  # the brief the writer works from
    # New research means other facts than the writer had (the claims it is given, as in run_script).
    facts = [
        {"id": c["id"], "text": c["text"]}
        for c in (brief.content.get("claims", []) if brief else [])
        if c.get("verdict") != "CONTRADICTED" or c.get("override_reason")
    ][:40]
    researched = brief is not None and redact(facts) != given.get("claims")
    changed = researched or not (
        _same(given.get("title"), redact(now["working_title"]))
        and _same(given_promise.get("thumbnail_text_idea"), redact(now["thumbnail_text"]))
        and _same(given_promise.get("promise_statement"), redact(now["promise_statement"]))
    )
    refusal = (run.output or {}).get("refusal") or {}
    suggestion = promise.clean_suggestion(refusal.get("suggestion"))
    if suggestion is None:
        check = (brief.content.get("promise_check") if brief else None) or {}
        suggestion = promise.clean_suggestion(check.get("suggestion"))
    return ScriptRefusalOut(
        reason=str(refusal.get("reason") or run.error_detail or "The writer refused this script."),
        at=run.finished_at or run.started_at,
        changed=changed,
        suggestion=PackagingSuggestionOut(**suggestion) if suggestion else None,
    )


def project_out(db: Session, row: VideoProject) -> ProjectOut:
    data = {k: getattr(row, k) for k in ProjectOut.model_fields if hasattr(row, k)}
    commands = COMMANDS_BY_STATE.get(
        row.state, ["cancel"] if row.state not in ("ARCHIVED", "CANCELLED") else []
    )
    if row.state == "FAILED" and row.resume_to_state == "RENDERING":
        commands = ["retry", "choose-fix-path", "cancel"]  # the final failed: render again or edit the cut
    return ProjectOut(
        **data,
        first=row.first_at is not None,
        allowed_commands=commands,
        checks=_checks(db, row),
        progress=project_progress(db, row),
        script_refusal=script_refusal(db, row),
    )


def _search_words(note: str | None) -> list[str]:
    """The owner's extra search words for research: comma- or line-separated, at most 5."""
    return [w.strip() for w in (note or "").replace("\n", ",").split(",") if w.strip()][:5]


def _queue(
    db: Session,
    state: str,
    project: VideoProject,
    instruction: str = "",
    extra_queries: list[str] | None = None,
    *,
    redo: bool = False,
) -> list[int]:
    if state == "RENDERING":  # the final video of the approved cut (Phase 9 step B)
        from tubeforge_agents.rendering import request_render

        # the cut cannot change after approval (edits are only possible before), so it is the latest
        render, final = request_render(db, project, "FINAL")
        if final is None and render.state == "SUCCEEDED":  # this cut's final already passed: use it
            from tubeforge_agents.rendering import reuse_final

            reuse_final(db, project, render)
        return [final] if final is not None else []
    if state not in JOB_FOR_STATE:
        return []
    name, queue = JOB_FOR_STATE[state]
    args: dict[str, Any] = {"project_id": str(project.id)}
    if name == "content.script" and instruction:
        args["instruction"] = instruction
    if name == "content.research" and extra_queries:
        args["extra_queries"] = extra_queries
    if name == "content.narration" and redo:
        args["redo"] = True
    job = defer_in_transaction(db, name, queue=queue, args=args)
    return [job] if job is not None else []


@cache
def _script_validator() -> Any:
    from tubeforge_agents.prompting import PROMPTS

    schema = json.loads((PROMPTS / "A11_SCRIPTWRITING" / "schema.json").read_text(encoding="utf-8"))
    return jsonschema_rs.validator_for(schema)


def _findings(project: VideoProject, body: dict[str, Any], db: Session) -> list[craft.Finding]:
    brief = _latest_brief(db, project.id, "APPROVED")
    ids = {str(c.get("id")) for c in brief.content.get("claims", [])} if brief else None
    return craft.check_script(
        body,
        fmt=cast(craft.Format, project.format),
        target_duration_s=project.target_duration_s,
        claim_ids=ids,
    )


def _summary(v: ScriptVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "version": v.version,
        "author_type": v.author_type,
        "author_id": v.author_id,
        "word_count": v.word_count,
        "est_duration_s": v.est_duration_s,
        "content_sha256": v.content_sha256,
        "locked": v.locked,
        "fact_check": str(v.body.get("_fact_check", "PENDING")),
        "created_at": v.created_at,
    }


def _version_out(db: Session, project: VideoProject, v: ScriptVersion) -> VersionOut:
    body = scripts.content(v.body)
    hook = str(body.get("hook", {}).get("text", ""))
    return VersionOut(
        **_summary(v),
        body=body,
        plain_text=v.plain_text,
        findings=[
            FindingOut(code=f.code, severity=f.severity, message=f.message)
            for f in _findings(project, body, db)
        ],
        hook_s=craft.seconds(craft.words(hook)),
        owner_slots=[OwnerSlotOut(**slot) for slot in scripts.open_owner_slots(body)],
        part_options={
            marker: [PartOptionOut(**o) for o in options]
            for marker, options in (v.body.get("_part_options") or {}).items()
            if marker in {slot["marker"] for slot in scripts.open_owner_slots(body)}
        },
    )


# ------------------------------------------------------------------------------------ projects
@router.get("/projects", response_model=Page[ProjectOut])
def list_projects(
    db: Db,
    p: View,
    channel_id: uuid.UUID | None = None,
    state: str | None = Query(default=None, max_length=30, pattern=r"^[A-Z_]{1,30}$"),
    format: Format | None = None,
    include_tests: bool = False,
    limit: Limit = None,
    cursor: Annotated[str | None, Query(pattern=r"^c[0-9]{1,40}$")] = None,
) -> Page[ProjectOut]:
    n = clamp_limit(limit)
    stmt = select(VideoProject).where(VideoProject.deleted_at.is_(None)).order_by(VideoProject.id.desc())
    if channel_id:
        stmt = stmt.where(VideoProject.channel_id == channel_id)
    if state:
        stmt = stmt.where(VideoProject.state == state)
    if format:
        stmt = stmt.where(VideoProject.format == format)
    if not include_tests:
        stmt = stmt.where(VideoProject.is_test.is_(False))
    after = uuid_cursor(cursor)
    if after is not None:
        stmt = stmt.where(VideoProject.id < after)
    rows = list(db.scalars(stmt.limit(n + 1)))
    more = len(rows) > n
    rows = rows[:n]
    return Page[ProjectOut](
        items=[project_out(db, r) for r in rows], next_cursor=f"c{rows[-1].id.int}" if more and rows else None
    )


@router.post("/projects", response_model=ProjectOut, status_code=201, responses=WRITE)
def create_project(body: ProjectCreate, request: Request, db: Db, p: Edit) -> Any:
    """A project without an idea (the owner's own topic). Projects from ideas are made by approving
    the idea (``POST /ideas/{id}/commands/approve``)."""
    idem = Idempotency(db, request, p.user.id, body)
    if (replayed := idem.replay()) is not None:
        return replayed
    get_channel(db, body.channel_id)
    if body.idea_id is not None:
        raise ProblemError(
            409, "USE_IDEA_APPROVE", "Approve the idea", "Approve the idea to start its project."
        )
    if body.parent_project_id is not None:
        parent = _project(db, body.parent_project_id)
        if parent.channel_id != body.channel_id:
            raise not_found("No such parent project on this channel.")
    row = VideoProject(
        id=uuid7(),
        channel_id=body.channel_id,
        parent_project_id=body.parent_project_id,
        format=body.format,
        state="IDEA",
        working_title=body.working_title.strip(),
        packaging_promise=body.packaging_promise.model_dump() if body.packaging_promise else None,
        target_duration_s=body.target_duration_s or DEFAULT_DURATION_S[body.format],
        render_profile={"profile": "LONG_1080" if body.format == "LONG" else "SHORT_1080"},
    )
    db.add(row)
    db.flush()
    db.add(OwnerValueAdd(project_id=row.id))
    db.flush()
    db.refresh(row)
    _audit(request, db, p, "project.created", row, title=row.working_title)
    out = project_out(db, row)
    idem.store(201, out.model_dump(mode="json"))
    db.commit()
    return out


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, db: Db, p: View, response: Response) -> ProjectOut:
    row = _project(db, project_id)
    response.headers["ETag"] = f'"{row.version}"'
    return project_out(db, row)


@router.patch("/projects/{project_id}", response_model=ProjectOut, responses=WRITE)
def edit_project(
    project_id: uuid.UUID,
    body: ProjectPatch,
    request: Request,
    db: Db,
    p: Edit,
    if_match_header: Annotated[str | None, Header(alias="If-Match")] = None,
) -> ProjectOut:
    expected = if_match(if_match_header)
    row = _project(db, project_id)
    if row.state not in EDITABLE_STATES:
        raise ProblemError(
            409, "NOT_EDITABLE", "Not editable", f"A project that is {row.state} cannot be edited here."
        )
    values = body.model_dump(exclude_unset=True, mode="json")
    if not values:
        return project_out(db, row)
    if "working_title" in values:
        values["working_title"] = str(values["working_title"]).strip()
    try:
        update_versioned(db, VideoProject, project_id, expected, values)
    except VersionConflictError as exc:
        raise ProblemError(
            412, "VERSION_CONFLICT", "Changed elsewhere", "Reload and try again.", current_version=exc.current
        ) from exc
    db.refresh(row)
    _audit(request, db, p, "project.edited", row, fields=sorted(values))
    db.commit()
    return project_out(db, row)


class FirstIn(BaseModel):
    first: bool = True


class FirstOut(BaseModel):
    project: ProjectOut
    jobs_first: int = Field(description="Waiting jobs of this video now at the front of the line.")


#: Stages after which the video has nothing left for the workers to make.
NOT_FIRST = {"READY_FOR_APPROVAL", "APPROVED", "UPLOADING", "PROCESSING", "SCHEDULED", "PRIVATE_DONE",
             "PUBLISHED", "ANALYZING", "ARCHIVED", "CANCELLED"}  # fmt: skip


@router.post("/projects/{project_id}/first", response_model=FirstOut, responses=WRITE)
def do_first(project_id: uuid.UUID, body: FirstIn, request: Request, db: Db, p: Edit) -> FirstOut:
    """*Do this video first* (owner request 2027-01-02): this video's waiting jobs go to the front of
    the workers' line; the heavy worker still makes one at a time. ``first: false`` = normal order."""
    from tubeforge.queue import set_first

    row = _project(db, project_id)
    if body.first and row.state in NOT_FIRST:
        raise ProblemError(409, "NOTHING_TO_MAKE", "Nothing to make",
                           "This video has nothing left for TubeForge to make.")  # fmt: skip
    moved = set_first(db, row.id, body.first)
    _audit(request, db, p, "project.first" if body.first else "project.first_off", row)
    db.commit()
    db.refresh(row)
    return FirstOut(project=project_out(db, row), jobs_first=moved if body.first else 0)


@router.post("/projects/{project_id}/commands/{cmd}", response_model=CommandOut, responses=WRITE)
def project_command(
    project_id: uuid.UUID,
    cmd: Command,
    request: Request,
    response: Response,
    db: Db,
    p: Edit,
    body: CommandIn | None = None,
) -> Any:
    """``approve-*`` need ``content.approve``; ``cancel`` and ``reopen`` need ``project.cancel`` (``reopen``
    also the password within the last 5 minutes)."""
    body = body or CommandIn()
    if cmd.startswith("approve-") and not p.has("content.approve"):
        raise ProblemError(403, "FORBIDDEN", "Not allowed", "You may not approve this gate.")
    if cmd in ("cancel", "reopen") and not p.has("project.cancel"):
        raise ProblemError(403, "FORBIDDEN", "Not allowed", "You may not cancel or reopen projects.")
    if cmd == "reopen":
        require_recent_reauth(p)  # bringing back a cancelled video needs the password again
    if cmd in LATER:
        raise ProblemError(
            409, "NOT_AVAILABLE_YET", "Coming later", "This step arrives with video assembly (Phase 9)."
        )
    idem = Idempotency(db, request, p.user.id, {"cmd": cmd, **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    if cmd in ("choose-fix-path", "reopen-cut"):
        return _fix_path(db, project_id, request, response, p, idem, reopen=cmd == "reopen-cut")
    if cmd == "start-upload":
        return _start_upload(db, project_id, request, response, p, idem)
    project = _project(db, project_id, lock=True)
    if cmd in RETRY:
        # The job found too little, was refused or stopped: run it again. No state change: the
        # project stays where it is (research optionally with the owner's extra search words, the
        # script optionally with the owner's instruction; storyboard and visuals as they are).
        state, (name, queue) = RETRY[cmd], JOB_FOR_STATE[RETRY[cmd]]
        if project.state != state:
            raise ProblemError(409, "INVALID_TRANSITION", "Not now", RETRY_NOT_NOW[cmd])
        args: dict[str, Any] = {"project_id": str(project.id)}
        details: dict[str, Any] = {}
        if cmd == "retry-research":
            extra = _search_words(body.note)
            args["extra_queries"] = extra
            details = {"extra_queries": extra}
        elif cmd == "retry-voice":
            args["redo"] = True  # TubeForge's takes are spoken again; your own recordings stay
        elif cmd == "retry-script":
            refused = script_refusal(db, project)
            if refused is not None and not refused.changed and not (body.note and body.note.strip()):
                # The same title, promise and research would be refused again (owner request 2026-12-07).
                raise ProblemError(
                    409,
                    "SCRIPT_REFUSED_UNCHANGED",
                    "Change something first",
                    f"The writer refused the last draft: {refused.reason} Change the title and promise "
                    "(a suggestion is shown), press Research again, or type a note, then press Write again.",
                )
            if body.note and body.note.strip():
                args["instruction"] = body.note.strip()
            details = {"instruction": bool(body.note and body.note.strip())}
        job = defer_in_transaction(db, name, queue=queue, args=args)
        _audit(request, db, p, f"project.{cmd}", project, **details)
        out = CommandOut(project=project_out(db, project), transition_id=None, job_ids=[job] if job else [])
        response.status_code = 202
        idem.store(202, out.model_dump(mode="json"))
        db.commit()
        return out
    machine = MACHINES["video_project"]
    actor: Actor = p.actor
    payload: dict[str, Any] = {}
    if body.override_reason:
        payload["override_reason"] = body.override_reason
    instruction = ""
    extra_queries: list[str] = []
    brief: ResearchBrief | None = None
    version: ScriptVersion | None = None
    if cmd == "start":
        event, actor = "start_research", ORCH  # the orchestrator starts research on the owner's request
    elif cmd == "approve-research":
        brief = _latest_brief(db, project.id, "SUBMITTED")
        if brief is None:
            raise ProblemError(409, "NO_BRIEF", "No brief", "There is no research brief waiting for review.")
        event, payload["claims"] = "approve_research", brief_facts(brief)
    elif cmd == "request-research-changes":
        brief = _latest_brief(db, project.id, "SUBMITTED")
        event = "request_changes"
    elif cmd == "approve-script":
        version = _latest_version(db, project.id)
        if version is None:
            raise ProblemError(409, "NO_SCRIPT", "No script", "There is no script to approve yet.")
        if version.body.get("_fact_check") not in ("DONE", "NO_SOURCES"):
            raise ProblemError(
                409,
                "FACT_CHECK_PENDING",
                "Still checking",
                "The latest version is still being fact-checked. Try again in a minute.",
            )
        event = "approve_script"
        payload.update(_script_facts(db, project, version))
    elif cmd == "reopen-script":
        event = "reopen_script"
    elif cmd == "redo-research":
        event, extra_queries = "redo_research", _search_words(body.note)
    elif cmd == "finish-narration":
        from tubeforge_agents.narration import facts

        event, actor = "narration_ready", ORCH  # the orchestrator moves it on at the owner's request
        payload.update(facts(db, project))
    elif cmd == "request-script-changes":
        event, instruction = "request_changes", (body.note or "")
    elif cmd == "approve-cut":
        event, payload["timeline_sha256"] = "approve_cut", _approve_cut(db, project, p, body.note)
    elif cmd == "request-cut-changes":
        event = "request_changes"
    elif cmd == "redo-voice":
        event = "redo_voice"  # back to the voice-over; TubeForge's takes are spoken again in the chosen voice
    else:
        event = cmd  # pause, resume, cancel, retry (universal events)
    try:
        result = engine.transition(
            db,
            machine,
            project.id,
            event,
            actor=actor,
            payload=payload,
            reason=body.note or body.override_reason,
        )
    except TransitionRejected as exc:
        db.rollback()
        raise rejected(exc) from exc
    if brief is not None:
        brief.status = "APPROVED" if cmd == "approve-research" else "REJECTED"
    if version is not None:
        version.locked = True
        project.locked_script_version_id = version.id
    if cmd == "reopen-script":
        project.locked_script_version_id = None  # back to review: the next approval locks a version again
    db.flush()
    db.refresh(project)
    jobs: list[int] = []
    if result.from_state != result.to_state and cmd not in ("pause", "reopen"):
        jobs = _queue(db, project.state, project, instruction, extra_queries, redo=cmd == "redo-voice")
    _audit(
        request, db, p, f"project.{cmd}", project, from_state=result.from_state, to_state=result.to_state,
        **({"extra_queries": extra_queries} if extra_queries else {}),
    )  # fmt: skip
    out = CommandOut(project=project_out(db, project), transition_id=result.transition_id, job_ids=jobs)
    status = 202 if jobs else 200
    response.status_code = status
    idem.store(status, out.model_dump(mode="json"))
    db.commit()
    return out


def _fix_path(
    db: Session,
    project_id: uuid.UUID,
    request: Request,
    response: Response,
    p: Any,
    idem: Idempotency,
    *,
    reopen: bool = False,
) -> CommandOut:
    """After a failed final, or from packaging (``reopen``): back to editing the cut (its preview is
    shown again; you approve the cut again and a new final follows)."""
    from tubeforge_agents.rendering import NotAllowedError, fix_cut, reopen_cut

    project = _project(db, project_id, lock=True)
    before = project.state
    try:
        proxy = (reopen_cut if reopen else fix_cut)(db, project, actor=p.actor)
    except NotAllowedError as exc:
        db.rollback()
        raise ProblemError(409, "INVALID_TRANSITION", "Not now", str(exc)) from exc
    except TransitionRejected as exc:
        db.rollback()
        raise rejected(exc) from exc
    db.flush()
    db.refresh(project)
    name = "project.reopen-cut" if reopen else "project.choose-fix-path"
    _audit(request, db, p, name, project, from_state=before, to_state=project.state)
    out = CommandOut(project=project_out(db, project), transition_id=None, job_ids=[proxy] if proxy else [])
    response.status_code = 202 if proxy else 200
    idem.store(response.status_code, out.model_dump(mode="json"))
    db.commit()
    return out


def _start_upload(
    db: Session, project_id: uuid.UUID, request: Request, response: Response, p: Any, idem: Idempotency
) -> CommandOut:
    """Start the upload of an approved video again (Phase 12 step A), e.g. after the quota reset or a kill
    switch was turned off. The same safety checks run; a refusal is recorded and explained."""
    from tubeforge.youtube.client import PreflightRefused
    from tubeforge.youtube.uploads import queue_upload

    if not p.has("upload.execute"):
        raise ProblemError(403, "FORBIDDEN", "Not allowed", "You may not start uploads.")
    project = _project(db, project_id, lock=True)
    if project.state != "APPROVED":
        raise ProblemError(409, "INVALID_TRANSITION", "Not now", "Only an approved video can be uploaded.")
    try:
        job = queue_upload(db, project, actor=p.actor)
    except PreflightRefused as exc:
        db.commit()  # the refusal stays recorded (audit log, security event, notification)
        raise ProblemError(409, exc.code, "Not now", exc.message) from exc
    except TransitionRejected as exc:
        db.rollback()
        raise rejected(exc) from exc
    db.flush()
    db.refresh(project)
    _audit(request, db, p, "project.start-upload", project, upload_job_id=str(job.id))
    out = CommandOut(project=project_out(db, project), transition_id=None, job_ids=[])
    response.status_code = 202
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


def _approve_cut(db: Session, project: VideoProject, p: Any, note: str | None) -> str:
    """Record the owner's approval of exactly the latest cut (its SHA-256) before ``approve_cut``."""
    from tubeforge.content import timeline as tlm

    if project.state != "ROUGH_CUT_REVIEW":
        raise ProblemError(409, "INVALID_TRANSITION", "Not now", "There is no cut waiting for your review.")
    cut = tlm.latest(db, project.id)
    if cut is None:
        raise ProblemError(409, "NO_TIMELINE", "No cut yet", "Assemble the video first.")
    row = approvals.request(
        db, subject_type="ROUGH_CUT", subject_id=project.id, subject_sha256=cut.content_sha256,
        channel_id=project.channel_id, actor=ORCH, payload={"version": cut.version},
    ) if not _cut_approval(db, project.id, cut.content_sha256) else None  # fmt: skip
    if row is not None:
        approvals.decide(
            db, row.id, "APPROVE", actor=p.actor, actor_user_id=p.user.id, subject_sha256=cut.content_sha256,
            comment=note,
        )  # fmt: skip
    return cut.content_sha256


def _cut_approval(db: Session, project_id: uuid.UUID, sha: str) -> bool:
    return db.scalar(
        select(ApprovalRequest.id).where(
            ApprovalRequest.subject_type == "ROUGH_CUT", ApprovalRequest.subject_id == project_id,
            ApprovalRequest.state == "APPROVED", ApprovalRequest.subject_sha256 == sha,
        )
    ) is not None  # fmt: skip


@router.get("/projects/{project_id}/timeline-history", response_model=list[TransitionOut])
def timeline_history(project_id: uuid.UUID, db: Db, p: View) -> list[TransitionOut]:
    _project(db, project_id)
    rows = db.scalars(
        select(WorkflowTransition)
        .where(WorkflowTransition.entity_type == "video_project", WorkflowTransition.entity_id == project_id)
        .order_by(WorkflowTransition.id)
    )
    return [TransitionOut.model_validate(r, from_attributes=True) for r in rows]


# ----------------------------------------------------------------------------------- value add
def _value_out(row: OwnerValueAdd | None) -> ValueAddOut:
    values = _value_dict(row)
    return ValueAddOut(
        **{k: v for k, v in values.items() if v is not None},
        score=value_add.score(values),
        filled_fields=value_add.filled_fields(values),
        updated_at=row.updated_at if row else None,
    )


@router.get("/projects/{project_id}/value-add", response_model=ValueAddOut)
def get_value_add(project_id: uuid.UUID, db: Db, p: View) -> ValueAddOut:
    _project(db, project_id)
    return _value_out(db.get(OwnerValueAdd, project_id))


@router.put("/projects/{project_id}/value-add", response_model=ValueAddOut, responses=WRITE)
def put_value_add(project_id: uuid.UUID, body: ValueAddIn, request: Request, db: Db, p: Edit) -> ValueAddOut:
    project = _project(db, project_id)
    row = db.get(OwnerValueAdd, project_id, with_for_update=True)
    if row is None:
        row = OwnerValueAdd(project_id=project_id)
        db.add(row)
    for k, v in body.model_dump().items():
        setattr(
            row, k, v.strip() if isinstance(v, str) and v.strip() else (None if isinstance(v, str) else v)
        )
    row.score = value_add.score(_value_dict(row))
    row.updated_at = datetime.now(UTC)
    _audit(request, db, p, "project.value_add_saved", project, score=str(row.score))
    db.commit()
    return _value_out(row)


# ----------------------------------------------------------------------------- research, claims
def _brief_out(row: ResearchBrief) -> BriefOut:
    return BriefOut(
        id=row.id, version=row.version, status=row.status, content=row.content, created_at=row.created_at
    )


@router.get("/projects/{project_id}/research", response_model=list[BriefOut])
def list_briefs(project_id: uuid.UUID, db: Db, p: View) -> list[BriefOut]:
    _project(db, project_id)
    rows = db.scalars(
        select(ResearchBrief)
        .where(ResearchBrief.project_id == project_id)
        .order_by(ResearchBrief.version.desc())
    )
    return [_brief_out(r) for r in rows]


@router.get("/projects/{project_id}/research/{version}", response_model=BriefOut)
def get_brief(project_id: uuid.UUID, version: int, db: Db, p: View) -> BriefOut:
    _project(db, project_id)
    row = db.scalar(
        select(ResearchBrief).where(ResearchBrief.project_id == project_id, ResearchBrief.version == version)
    )
    if row is None:
        raise not_found("No such research brief version.")
    return _brief_out(row)


def _claim_out(db: Session, c: FactCheckClaim) -> ClaimOut:
    docs = (
        db.scalars(select(SourceDocument).where(SourceDocument.id.in_(c.source_document_ids))).all()
        if c.source_document_ids
        else []
    )
    return ClaimOut(
        id=c.id, subject_type=c.subject_type, subject_id=c.subject_id, claim_text=c.claim_text,
        verdict=c.verdict, explanation=c.explanation, owner_override_reason=c.owner_override_reason,
        overridden_at=c.overridden_at, sources=[SourceRef(id=d.id, url=d.url, title=d.title) for d in docs],
    )  # fmt: skip


@router.get("/projects/{project_id}/claims", response_model=list[ClaimOut])
def list_claims(
    project_id: uuid.UUID,
    db: Db,
    p: View,
    subject: Literal["RESEARCH_BRIEF", "SCRIPT_VERSION"] | None = None,
    subject_id: uuid.UUID | None = None,
) -> list[ClaimOut]:
    _project(db, project_id)
    stmt = select(FactCheckClaim).where(FactCheckClaim.project_id == project_id)
    if subject:
        stmt = stmt.where(FactCheckClaim.subject_type == subject)
    if subject_id:
        stmt = stmt.where(FactCheckClaim.subject_id == subject_id)
    return [_claim_out(db, c) for c in db.scalars(stmt.order_by(FactCheckClaim.id))]


@router.post("/claims/{claim_id}/override", response_model=ClaimOut, responses=WRITE)
def override_claim(claim_id: uuid.UUID, body: OverrideIn, request: Request, db: Db, p: Approve) -> Any:
    """The owner accepts a contradicted or unsupported claim with a written reason (≥ 20 characters)."""
    idem = Idempotency(db, request, p.user.id, body)
    if (replayed := idem.replay()) is not None:
        return replayed
    claim = db.get(FactCheckClaim, claim_id, with_for_update=True)
    if claim is None:
        raise not_found("No such claim.")
    project = _project(db, claim.project_id)
    claim.owner_override_reason = body.reason.strip()
    claim.overridden_by = p.user.id
    claim.overridden_at = datetime.now(UTC)
    if claim.subject_type == "RESEARCH_BRIEF":
        brief = db.get(ResearchBrief, claim.subject_id, with_for_update=True)
        prefix = claim.claim_text.split(":", 1)[0].strip()
        if brief is not None:
            brief.content = {
                **brief.content,
                "claims": [
                    {**c, "override_reason": claim.owner_override_reason} if str(c.get("id")) == prefix else c
                    for c in brief.content.get("claims", [])
                ],
            }
    _audit(request, db, p, "claim.overridden", project, claim_id=str(claim.id), verdict=claim.verdict)
    out = _claim_out(db, claim)
    idem.store(200, out.model_dump(mode="json"))
    db.commit()
    return out


# ------------------------------------------------------------------------------------- scripts
def _versions(db: Session, project_id: uuid.UUID) -> list[ScriptVersion]:
    script = _script(db, project_id)
    if script is None:
        return []
    return list(
        db.scalars(
            select(ScriptVersion)
            .where(ScriptVersion.script_id == script.id)
            .order_by(ScriptVersion.version.desc())
        )
    )


def _version(db: Session, project_id: uuid.UUID, number: int) -> ScriptVersion:
    found = next((v for v in _versions(db, project_id) if v.version == number), None)
    if found is None:
        raise not_found("No such script version.")
    return found


@router.get("/projects/{project_id}/script/versions", response_model=list[VersionSummaryOut])
def list_versions(project_id: uuid.UUID, db: Db, p: View) -> list[VersionSummaryOut]:
    _project(db, project_id)
    return [VersionSummaryOut(**_summary(v)) for v in _versions(db, project_id)]


@router.get("/projects/{project_id}/script/versions/{number}", response_model=VersionOut)
def get_version(project_id: uuid.UUID, number: int, db: Db, p: View) -> VersionOut:
    project = _project(db, project_id)
    return _version_out(db, project, _version(db, project_id, number))


@router.get("/projects/{project_id}/script/diff", response_model=DiffOut)
def diff_versions(project_id: uuid.UUID, a: int, b: int, db: Db, p: View) -> DiffOut:
    _project(db, project_id)
    va, vb = _version(db, project_id, a), _version(db, project_id, b)
    return DiffOut(
        a=a, b=b, lines=scripts.diff(scripts.content(va.body), scripts.content(vb.body), f"v{a}", f"v{b}")
    )


@router.post(
    "/projects/{project_id}/script/versions", response_model=VersionOut, status_code=201, responses=WRITE
)
def save_version(project_id: uuid.UUID, body: ScriptVersionIn, request: Request, db: Db, p: Edit) -> Any:
    """The owner's edit becomes a new version. Craft findings are returned, not enforced; the new
    text is fact-checked by a queued job before the script can be approved."""
    idem = Idempotency(db, request, p.user.id, body)
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    if project.state not in SCRIPT_EDIT_STATES:
        raise ProblemError(
            409,
            "NOT_EDITABLE",
            "Not editable",
            f"The script cannot be edited while the project is {project.state}.",
        )
    script = _script(db, project_id)
    latest = _latest_version(db, project_id)
    if script is None or latest is None:
        raise ProblemError(409, "NO_SCRIPT", "No script", "Wait for the first draft before editing.")
    if body.based_on_version != latest.version:
        raise ProblemError(
            412,
            "VERSION_CONFLICT",
            "Changed elsewhere",
            f"Version {latest.version} is the latest; reload it first.",
            current_version=latest.version,
        )
    content = scripts.content(body.body)
    errors = [f"{e.instance_path or '/'}: {e.message}" for e in _script_validator().iter_errors(content)]
    if errors:
        raise ProblemError(422, "SCRIPT_INVALID", "Script not valid", "; ".join(errors[:5]))
    words, est = craft.measure(content)
    content = {**content, "word_count": words, "est_duration_s": est}
    info = scripts.summary(content)
    if info["content_sha256"] == latest.content_sha256:
        out = _version_out(db, project, latest)
        idem.store(201, out.model_dump(mode="json"))
        db.commit()
        return out
    version = ScriptVersion(
        id=uuid7(), script_id=script.id, version=latest.version + 1, author_type="OWNER", author_id=str(p.user.id),
        body={**content, "_fact_check": "PENDING"}, plain_text=info["plain_text"], word_count=info["word_count"],
        est_duration_s=info["est_duration_s"], content_sha256=info["content_sha256"],
    )  # fmt: skip
    db.add(version)
    db.flush()
    defer_in_transaction(db, "content.fact_check", queue="agents", args={"version_id": str(version.id)})
    db.refresh(version)
    _audit(request, db, p, "script.version_saved", project, version=version.version)
    out = _version_out(db, project, version)
    idem.store(201, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post(
    "/projects/{project_id}/script/versions/{number}/part-options",
    response_model=QueuedOut,
    status_code=202,
    responses=WRITE,
)
def part_options(
    project_id: uuid.UUID, number: int, body: PartOptionsIn, request: Request, db: Db, p: Edit
) -> Any:
    """Ask A11 for 3 suggestions for one [[OWNER: …]] part of this version (owner request 2026-11-27):
    a fill-in with ___ blanks for your real details, a question to viewers, a neutral line from the
    brief. They appear on the version; you pick, edit and decide."""
    idem = Idempotency(db, request, p.user.id, {"number": number, **body.model_dump()})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id)
    if project.state not in SCRIPT_EDIT_STATES:
        raise ProblemError(
            409, "NOT_EDITABLE", "Not now", "Suggestions are for a script in writing or in review."
        )
    version = _version(db, project_id, number)
    if body.marker not in {s["marker"] for s in scripts.open_owner_slots(version.body)}:
        raise ProblemError(409, "NOT_EDITABLE", "Already filled", "That part is not empty in this version.")
    job = defer_in_transaction(
        db,
        "content.part_options",
        queue="agents",
        args={"version_id": str(version.id), "marker": body.marker},
    )
    _audit(request, db, p, "script.part_options_requested", project, version=number)
    out = QueuedOut(job_id=job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.post(
    "/projects/{project_id}/script/regenerate", response_model=QueuedOut, status_code=202, responses=WRITE
)
def regenerate(project_id: uuid.UUID, body: RegenerateIn, request: Request, db: Db, p: Edit) -> Any:
    """A new draft with the owner's instruction. From SCRIPT_REVIEW the project goes back to SCRIPTING."""
    idem = Idempotency(db, request, p.user.id, body)
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    if project.state != "SCRIPT_REVIEW":
        raise ProblemError(
            409, "NOT_EDITABLE", "Not now", "A new draft can be asked for while the script is in review."
        )
    instruction = body.instruction.strip()
    if body.section is not None:
        instruction = f"Rewrite section {body.section} (0-based) as follows and keep the rest close to the current draft: {instruction}"
    try:
        result = engine.transition(
            db,
            MACHINES["video_project"],
            project.id,
            "request_changes",
            actor=p.actor,
            reason=instruction[:300],
        )
    except TransitionRejected as exc:
        db.rollback()
        raise rejected(exc) from exc
    jobs = _queue(db, "SCRIPTING", project, instruction)
    _audit(request, db, p, "script.regenerate_requested", project, section=body.section)
    out = QueuedOut(job_id=jobs[0] if jobs else None, transition_id=result.transition_id)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out
