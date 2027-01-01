"""The owner's packaging decisions and the packaging checklist — Phase 10 step D.

- **Made for kids** (:func:`decide_made_for_kids`): always the owner's explicit yes or no, stored on the
  newest SEO version (``seo_packages.made_for_kids``, who and when). A19 only gives a hint; there is no
  default, and the upload refuses a missing decision (I-6, Phase 12).
- **AI label** (:func:`confirm_disclosure`): the owner confirms or changes TubeForge's recommendation
  for ``containsSyntheticMedia``, always with a reason. Choosing *no* while realistic AI content was
  found needs a longer reason and is flagged again by the Policy Auditor (Phase 11, DISCLOSURE_MISSING).
- **Checklist** (:func:`checklist`): what ``package_ready`` (PACKAGING → QC_AUDIT) needs, item by item:
  3 thumbnails that passed, one chosen, a title ≤ 100 characters, valid chapters, captions in time with
  the voice (and read by the owner for Urdu), the made-for-kids decision, the AI-label decision with a
  reason. :func:`submit` sends the package to the final checks with those facts as the guard payload;
  :func:`reopen` brings it back to packaging while the checks have not started (Phase 11 runs them).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.audit import Actor
from tubeforge.content import seo as rules
from tubeforge.db.models import DisclosureAssessment, SeoPackage, Thumbnail, VideoProject
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.queue import QUEUE_AGENTS, defer_in_transaction
from tubeforge_agents import captions as cap_jobs
from tubeforge_agents import seo as seo_jobs

PROJECT = MACHINES["video_project"]
ORCH = Actor("ORCH", "orchestrator")
REASON_MIN = 10
OVERRIDE_REASON_MIN = 20  # choosing "no label" against TubeForge's "label needed"
REASON_MAX = 500
THUMBNAILS_NEEDED = 3
AUDIT_JOB = "audit.preupload"


class NotAllowedError(ValueError):
    """The owner's request cannot be done; the message says why."""


@dataclass(frozen=True)
class Item:
    code: str
    ok: bool
    detail: str
    link: str


@dataclass(frozen=True)
class Checklist:
    items: list[Item]
    facts: dict[str, Any]

    @property
    def ready(self) -> bool:
        return all(i.ok for i in self.items)


def _decidable(project: VideoProject) -> None:
    if project.state not in ("PACKAGING", "BLOCKED"):
        raise NotAllowedError("These decisions are made while the video is being packaged.")


# ------------------------------------------------------------------------------- decisions
def decide_made_for_kids(
    db: Session, project: VideoProject, *, made_for_kids: bool, user_id: uuid.UUID
) -> SeoPackage:
    _decidable(project)
    row = seo_jobs.latest_package(db, project.id)
    if row is None:
        raise NotAllowedError("Make the title and description first; the decision is stored with them.")
    row.made_for_kids = made_for_kids
    row.made_for_kids_decided_by = user_id
    row.made_for_kids_decided_at = datetime.now(UTC)
    row.content_sha256 = seo_jobs._sha(row)
    db.flush()
    return row


def confirm_disclosure(
    db: Session, project: VideoProject, *, value: bool, reason: str, user_id: uuid.UUID
) -> DisclosureAssessment:
    _decidable(project)
    row = seo_jobs.latest_assessment(db, project.id)
    if row is None:
        raise NotAllowedError("TubeForge has not checked the video for AI content yet; make the SEO first.")
    why = " ".join(reason.split())
    if len(why) < REASON_MIN:
        raise NotAllowedError(f"Write a short reason (at least {REASON_MIN} characters).")
    if row.recommended_value and not value and len(why) < OVERRIDE_REASON_MIN:
        raise NotAllowedError(
            f"TubeForge found realistic AI content. To choose no label, explain why in at least "
            f"{OVERRIDE_REASON_MIN} characters; the Policy Auditor will check it again."
        )
    row.owner_confirmed_value = value
    row.owner_reason = why[:REASON_MAX]
    row.confirmed_by = user_id
    row.confirmed_at = datetime.now(UTC)
    db.flush()
    return row


# ------------------------------------------------------------------------------- checklist
def _passing_thumbnails(db: Session, project_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Thumbnail)
            .where(Thumbnail.project_id == project_id, Thumbnail.passed_checks.is_(True))
        )
        or 0
    )


def _kids_text(kids: bool | None) -> str:
    if kids is None:
        return "Not decided yet."
    return "Yes, made for kids." if kids else "No, not made for kids."


def _ai_todo(assessment: object | None) -> str:
    """The open AI-label item: TubeForge's suggestion and where to confirm it (never set for the owner)."""
    if assessment is None:
        return (
            "Not confirmed yet. Make the title and description first; TubeForge then checks for AI content."
        )
    label = "show the label" if getattr(assessment, "recommended_value", False) else "no label"
    return (
        f"Not confirmed yet. TubeForge suggests: {label}. In the “AI-content label” card below, "
        "press Use this suggestion (or choose yourself), then Confirm."
    )


def checklist(db: Session, project: VideoProject) -> Checklist:
    pid = project.id
    base = f"/projects/{pid}"
    passing = _passing_thumbnails(db, pid)
    chosen = db.get(Thumbnail, project.selected_thumbnail_id) if project.selected_thumbnail_id else None
    pkg = seo_jobs.latest_package(db, pid)
    title = (pkg.selected_title or "") if pkg else ""
    found = (pkg.misleading_check or []) if pkg else []
    chapter_errors = [i for i in found if i.get("level") == "ERROR" and i.get("field") == "chapters"]
    chapters_valid = pkg is not None and not chapter_errors
    tracks = cap_jobs.tracks_of(db, pid)
    track = tracks[0] if tracks else None
    sync = (track.sync_check or {}).get("status") if track else None
    stale = bool(track and project.final_render_job_id and track.render_job_id != project.final_render_job_id)
    must_read = bool(track and cap_jobs.needs_review(track.language) and not track.owner_reviewed)
    captions_synced = track is not None and sync == "PASS" and not stale and not must_read
    assessment = seo_jobs.latest_assessment(db, pid)
    ai = assessment.owner_confirmed_value if assessment else None
    ai_reason = (getattr(assessment, "owner_reason", None) or "") if assessment else ""
    kids = pkg.made_for_kids if pkg else None

    def caption_detail() -> str:
        if track is None:
            return "No captions yet."
        if stale:
            return "The captions were timed on an older final video; make them again."
        if sync != "PASS":
            return "Some captions are off the voice; fix them on the Captions page."
        if must_read:
            return "Urdu captions must be read by you once (I have read them)."
        return "In time with the voice."

    items = [
        Item("thumbnails", passing >= THUMBNAILS_NEEDED,
             f"{passing} of {THUMBNAILS_NEEDED} thumbnails passed their checks.", f"{base}/thumbnails"),
        Item("thumbnail_chosen", chosen is not None and chosen.passed_checks,
             "Chosen." if chosen else "Choose the thumbnail YouTube will show.", f"{base}/thumbnails"),
        Item("title", bool(title) and len(title) <= rules.TITLE_MAX,
             f"“{title[:80]}”" if title else "Choose one title.", f"{base}/seo"),
        Item("chapters", chapters_valid,
             "Chapters are valid." if chapters_valid else
             ("Fix the chapters." if pkg else "Make the title and description first."), f"{base}/seo"),
        Item("captions", captions_synced, caption_detail(), f"{base}/captions"),
        Item("made_for_kids", kids is not None, _kids_text(kids), f"{base}/seo"),
        Item("ai_label", ai is not None and bool(ai_reason),
             _ai_todo(assessment) if ai is None else
             (f"{'Label' if ai else 'No label'}: {ai_reason[:120]}"), f"{base}/seo"),
    ]  # fmt: skip
    facts = {
        "thumbnails_passing": passing,
        "thumbnail_chosen": chosen is not None and bool(chosen and chosen.passed_checks),
        "title": title,
        "chapters_valid": chapters_valid,
        "captions_synced": captions_synced,
        "made_for_kids": kids,
        "contains_synthetic_media": ai,
        "synthetic_reason": ai_reason,
        "seo_sha256": pkg.content_sha256 if pkg else None,
    }
    return Checklist(items, facts)


def submit(db: Session, project: VideoProject, *, user_id: uuid.UUID) -> Checklist:
    """Send the package to the final checks (``package_ready``); refused while an item is open."""
    if project.state != "PACKAGING":
        raise NotAllowedError("Only a video in packaging can be sent to the final checks.")
    found = checklist(db, project)
    if not found.ready:
        open_items = ", ".join(i.code for i in found.items if not i.ok)
        raise NotAllowedError(f"Finish these first: {open_items}.")
    try:
        engine.transition(
            db, PROJECT, project.id, "package_ready", actor=ORCH,
            payload={**found.facts, "requested_by": str(user_id)}, reason="the owner sent the package",
        )  # fmt: skip
    except engine.TransitionRejected as exc:
        raise NotAllowedError(" ".join(exc.reasons)) from exc
    # The auditors run by job name only: production code never imports them (AUDIT_AND_POLICY_SPEC §5).
    defer_in_transaction(
        db, AUDIT_JOB, queue=QUEUE_AGENTS, args={"project_id": str(project.id)},
        queueing_lock=f"audit:{project.id}",
    )  # fmt: skip
    return found


def reopen(db: Session, project: VideoProject, *, actor: Actor) -> None:
    """Back to packaging: before the final checks finish (``reopen_packaging``), to fix what they
    blocked (``fix_packaging``, BLOCKED → PACKAGING), or to change a package that passed them
    (``request_changes``, READY_FOR_APPROVAL → PACKAGING; the checks run again when it is sent)."""
    event = {
        "QC_AUDIT": "reopen_packaging",
        "BLOCKED": "fix_packaging",
        "READY_FOR_APPROVAL": "request_changes",
    }.get(project.state)
    if event is None:
        raise NotAllowedError("Only a package in or after the final checks can be opened again.")
    try:
        engine.transition(db, PROJECT, project.id, event, actor=actor, reason="the owner reopened")
    except engine.TransitionRejected as exc:
        raise NotAllowedError(" ".join(exc.reasons)) from exc
