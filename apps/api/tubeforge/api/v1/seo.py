"""YouTube SEO Studio (page 17, Phase 10 step B, THUMBNAIL_SEO_SPEC §2–3).

- ``GET /projects/{id}/seo``: the newest title, description, tags, hashtags and chapters version, its
  rule check, the limits, A19's hints and the AI-disclosure assessment.
- ``POST /projects/{id}/seo/generate``: write a new version (A19 + code checks), optionally with a wish.
- ``PUT /projects/{id}/seo``: the owner's edit, checked the same way: a broken rule answers 422 with
  the field and the reason; otherwise a new version (warnings are returned with it).

Made-for-kids and the confirmation of the AI label are the owner's decisions (step D); they are shown
here read-only. Nothing is sent to YouTube until the upload (Phase 12).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tubeforge_agents import seo as seo_jobs

from tubeforge.api.deps import Db
from tubeforge.api.errors import ProblemError, problem_doc
from tubeforge.api.idempotency import Idempotency
from tubeforge.api.v1.pipeline import JobProgressOut
from tubeforge.api.v1.projects import Edit, QueuedOut, View, _audit, _project
from tubeforge.api.v1.thumbnails import _why_not
from tubeforge.api.v1.voice import _recent_job
from tubeforge.content import seo as rules
from tubeforge.db.models import DisclosureAssessment, JobProgress, SeoPackage, VideoProject
from tubeforge.orchestrator import engine
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["seo"])
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("NOT_NOW / NOT_ALLOWED / EMERGENCY_STOP"),
    422: problem_doc("SEO_RULES (errors[] names each field) / VALIDATION_ERROR / IDEMPOTENCY_MISMATCH"),
}


class IssueOut(BaseModel):
    field: str = Field(description="title, title_options.N, description, tags, hashtags or chapters")
    level: Literal["ERROR", "WARN"]
    code: str
    message: str


class ChapterIO(BaseModel):
    start_s: Annotated[int, Field(ge=0, le=86_400)]
    title: Annotated[str, Field(max_length=200)]


class ReasonOut(BaseModel):
    element: str
    realistic: bool = Field(description="Realistic synthetic or altered content.")
    trigger: bool = Field(description="Needs YouTube's altered or synthetic content label.")
    rule_ref: str


class DisclosureOut(BaseModel):
    recommended_value: bool
    reasons: list[ReasonOut]
    owner_confirmed_value: bool | None
    owner_reason: str | None = Field(default=None, description="Why the owner chose this value.")
    confirmed_at: datetime | None
    created_at: datetime


class KidsHintOut(BaseModel):
    value: bool
    reason: str


class PackageOut(BaseModel):
    id: uuid.UUID
    version: int
    created_by_type: Literal["AGENT", "OWNER"]
    made_by: str = Field(description="AGENT, AGENT+CODE, CODE (no model answer) or OWNER.")
    title_options: list[str]
    selected_title: str | None
    description: str
    description_bytes: int
    tags: list[str]
    tags_chars: int = Field(description="Counted YouTube's way (commas, quotes around tags with spaces).")
    hashtags: list[str]
    chapters: list[ChapterIO]
    playlist_suggestions: list[str]
    category_hint: str
    made_for_kids_hint: KidsHintOut | None
    made_for_kids: bool | None
    default_language: str
    issues: list[IssueOut]
    dropped: list[str] = Field(description="What code left out of A19's answer, and why.")
    created_at: datetime


class LimitsOut(BaseModel):
    title_max: int = rules.TITLE_MAX
    title_good: int = rules.TITLE_GOOD
    description_max_bytes: int = rules.DESCRIPTION_MAX_BYTES
    tags_max_chars: int = rules.TAGS_MAX_CHARS
    hashtags_good: int = rules.HASHTAGS_GOOD
    hashtags_max: int = rules.HASHTAGS_MAX
    chapters_min: int = rules.CHAPTERS_MIN
    chapter_min_s: int = rules.CHAPTER_MIN_S


class SeoOut(BaseModel):
    project_id: uuid.UUID
    project_state: str
    format: str
    working_title: str
    duration_s: float | None
    can_generate: bool
    why_not: str | None
    editable: bool
    package: PackageOut | None
    versions: int
    disclosure: DisclosureOut | None
    limits: LimitsOut
    job: JobProgressOut | None


class GenerateIn(BaseModel):
    instruction: str = Field(default="", max_length=300, description="A wish for this version.")


class SeoIn(BaseModel):
    base_version: int = Field(ge=1, description="The version you edited; a newer one answers 409.")
    title_options: Annotated[list[Annotated[str, Field(max_length=150)]], Field(max_length=5)]
    selected_title: Annotated[str | None, Field(max_length=150)] = None
    description: Annotated[str, Field(max_length=6000)]
    tags: Annotated[list[Annotated[str, Field(max_length=150)]], Field(max_length=60)] = []
    hashtags: Annotated[list[Annotated[str, Field(max_length=60)]], Field(max_length=20)] = []
    chapters: Annotated[list[ChapterIO], Field(max_length=50)] = []


def _issues(raw: list[dict[str, Any]] | None) -> list[IssueOut]:
    return [IssueOut(**i) for i in raw or []]


def package_out(row: SeoPackage) -> PackageOut:
    notes = row.notes or {}
    hint = notes.get("made_for_kids_hint") or None
    return PackageOut(
        id=row.id, version=row.version,
        created_by_type="OWNER" if row.created_by_type == "OWNER" else "AGENT",
        made_by=str(notes.get("by") or row.created_by_type),
        title_options=list(row.title_options), selected_title=row.selected_title,
        description=row.description, description_bytes=rules.byte_len(row.description),
        tags=list(row.tags), tags_chars=rules.tags_length(list(row.tags)), hashtags=list(row.hashtags),
        chapters=[ChapterIO(**c) for c in row.chapters],
        playlist_suggestions=[str(x) for x in row.playlist_suggestions],
        category_hint=str(notes.get("category_hint") or ""),
        made_for_kids_hint=KidsHintOut(**hint) if isinstance(hint, dict) and "value" in hint else None,
        made_for_kids=row.made_for_kids, default_language=row.default_language,
        issues=_issues(row.misleading_check), dropped=[str(x) for x in notes.get("dropped", [])],
        created_at=row.created_at,
    )  # fmt: skip


def _disclosure_out(row: DisclosureAssessment | None) -> DisclosureOut | None:
    if row is None:
        return None
    return DisclosureOut(
        recommended_value=row.recommended_value,
        reasons=[ReasonOut(**r) for r in row.reasons],
        owner_confirmed_value=row.owner_confirmed_value,
        owner_reason=row.owner_reason,
        confirmed_at=row.confirmed_at,
        created_at=row.created_at,
    )


def _view(db: Session, project: VideoProject) -> SeoOut:
    why = _why_not(project)
    row = seo_jobs.latest_package(db, project.id)
    count = db.scalar(select(func.count()).select_from(SeoPackage).where(SeoPackage.project_id == project.id))
    duration = (row.notes or {}).get("duration_s") if row else None
    return SeoOut(
        project_id=project.id, project_state=project.state, format=project.format,
        working_title=project.working_title,
        duration_s=float(duration) if isinstance(duration, (int, float)) else None,
        can_generate=why is None, why_not=why,
        editable=row is not None and project.state in ("PACKAGING", "BLOCKED"),
        package=package_out(row) if row else None, versions=int(count or 0),
        disclosure=_disclosure_out(seo_jobs.latest_assessment(db, project.id)), limits=LimitsOut(),
        job=_recent_job(db, JobProgress.entity_id == project.id, (seo_jobs.JOB,)),
    )  # fmt: skip


@router.get("/projects/{project_id}/seo", response_model=SeoOut)
def get_seo(project_id: uuid.UUID, db: Db, p: View) -> SeoOut:
    return _view(db, _project(db, project_id))


@router.post(
    "/projects/{project_id}/seo/generate", response_model=QueuedOut, status_code=202, responses=WRITE
)
def generate(project_id: uuid.UUID, body: GenerateIn, request: Request, db: Db, p: Edit) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    why = _why_not(project)
    if why:
        raise ProblemError(409, "NOT_NOW", "Not now", why)
    if engine.emergency_stop_active(db):
        raise ProblemError(409, "EMERGENCY_STOP", "Emergency Stop is on", "Clear Emergency Stop first.")
    args: dict[str, Any] = {"project_id": str(project.id)}
    if body.instruction.strip():
        args["instruction"] = body.instruction.strip()
    job = defer_in_transaction(db, seo_jobs.JOB, queue="agents", args=args)
    _audit(request, db, p, "seo.requested", project, instruction=body.instruction.strip()[:300])
    out = QueuedOut(job_id=job)
    idem.store(202, out.model_dump(mode="json"))
    db.commit()
    return out


@router.put("/projects/{project_id}/seo", response_model=SeoOut, status_code=201, responses=WRITE)
def save(project_id: uuid.UUID, body: SeoIn, request: Request, db: Db, p: Edit) -> Any:
    idem = Idempotency(db, request, p.user.id, {"project": str(project_id), **body.model_dump(mode="json")})
    if (replayed := idem.replay()) is not None:
        return replayed
    project = _project(db, project_id, lock=True)
    try:
        row, _warnings = seo_jobs.save_package(
            db, project, base_version=body.base_version, title_options=body.title_options,
            selected_title=body.selected_title, description=body.description, tags=body.tags,
            hashtags=body.hashtags,
            chapters=[rules.Chapter(c.start_s, c.title) for c in body.chapters], user_id=p.user.id,
        )  # fmt: skip
    except seo_jobs.InvalidPackageError as exc:
        db.rollback()
        errors = [i for i in exc.issues if i.level == "ERROR"]
        raise ProblemError(
            422, "SEO_RULES", "Fix these first", errors[0].message if len(errors) == 1 else
            f"{len(errors)} fields break a rule; each is marked.",
            errors=[{"field": i.field, "code": i.code, "message": i.message} for i in errors],
        ) from exc  # fmt: skip
    except seo_jobs.NotAllowedError as exc:
        db.rollback()
        raise ProblemError(409, "NOT_ALLOWED", "Not possible", str(exc)) from exc
    _audit(
        request, db, p, "seo.saved", project, version=row.version,
        selected_title=row.selected_title, sha256=row.content_sha256,
    )  # fmt: skip
    out = _view(db, project)
    idem.store(201, out.model_dump(mode="json"))
    db.commit()
    return out
