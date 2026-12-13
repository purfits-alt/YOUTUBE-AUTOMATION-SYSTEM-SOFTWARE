"""The upload package the owner approves (WORKFLOW_STATE_MACHINE §7; Phase 11 step F).

The package is exactly what YouTube would receive: the final video file, the title and description (SEO
package), the chosen thumbnail and the two owner decisions (made for kids, AI label). Its SHA-256 binds the
owner's approval to that content: any change gives a new hash, and the approval no longer counts.

``release_problem`` is the one independent re-check used by every way to YouTube (the approval decision,
the upload preflight I-4/I-5 and the upload runner): the project must be approved, every final check must
be present and passed or accepted, and the package must be the one that was approved.

Shared by the API, the orchestrator and the upload client. It never imports the auditors.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.audit import Actor
from tubeforge.content import overrides
from tubeforge.db.models import (
    ApprovalRequest,
    DisclosureAssessment,
    MediaAsset,
    RenderJob,
    SeoPackage,
    Thumbnail,
    VideoProject,
)

SUBJECT = "UPLOAD_PACKAGE"
#: States in which an approved package may still go to YouTube.
RELEASED = ("APPROVED", "UPLOADING")


def _latest_seo(db: Session, project: VideoProject) -> SeoPackage | None:
    return db.scalar(
        select(SeoPackage)
        .where(SeoPackage.project_id == project.id)
        .order_by(SeoPackage.version.desc())
        .limit(1)
    )


def _latest_assessment(db: Session, project: VideoProject) -> DisclosureAssessment | None:
    return db.scalar(
        select(DisclosureAssessment)
        .where(DisclosureAssessment.project_id == project.id)
        .order_by(DisclosureAssessment.created_at.desc(), DisclosureAssessment.id.desc())
        .limit(1)
    )


def contents(db: Session, project: VideoProject) -> dict[str, Any]:
    """What the approval covers, as plain values (also shown in the Approval Center)."""
    job = db.get(RenderJob, project.final_render_job_id) if project.final_render_job_id else None
    final = db.get(MediaAsset, job.output_asset_id) if job and job.output_asset_id else None
    thumb = db.get(Thumbnail, project.selected_thumbnail_id) if project.selected_thumbnail_id else None
    thumb_file = db.get(MediaAsset, thumb.asset_id) if thumb else None
    seo = _latest_seo(db, project)
    assessment = _latest_assessment(db, project)
    return {
        "project_id": str(project.id),
        "format": project.format,
        "final_asset_id": str(final.id) if final else None,
        "final_sha256": final.sha256 if final else None,
        "seo_package_id": str(seo.id) if seo else None,
        "seo_sha256": seo.content_sha256 if seo else None,
        "title": (seo.selected_title or "") if seo else "",
        "description_sha256": hashlib.sha256(seo.description.encode()).hexdigest() if seo else None,
        "thumbnail_id": str(thumb.id) if thumb else None,
        "thumbnail_sha256": thumb_file.sha256 if thumb_file else None,
        "made_for_kids": seo.made_for_kids if seo else None,
        "contains_synthetic_media": assessment.owner_confirmed_value if assessment else None,
    }


def digest(values: dict[str, Any]) -> str:
    canonical = json.dumps(values, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def package_sha256(db: Session, project: VideoProject) -> str:
    return digest(contents(db, project))


def audits_problem(db: Session, project: VideoProject) -> str | None:
    """None when every final check is present and passed or accepted; otherwise why not."""
    latest = overrides.latest(db, project)
    missing = [k.lower() for k in overrides.KINDS if k not in latest]
    if missing:
        return f"These final checks have not run: {', '.join(missing)}."
    failed = [
        r.audit_type.lower()
        for r in latest.values()
        if r.result not in ("PASSED", "WARNING")
        and not (r.result == "FAILED" and overrides.is_overridden(db, r))
    ]
    if failed:
        return f"These final checks failed and were not accepted: {', '.join(sorted(failed))}."
    return None


def open_request(db: Session, project: VideoProject) -> ApprovalRequest | None:
    return db.scalars(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.subject_type == SUBJECT,
            ApprovalRequest.subject_id == project.id,
            ApprovalRequest.state == "PENDING",
        )
        .order_by(ApprovalRequest.requested_at.desc())
        .limit(1)
    ).first()


def request_approval(db: Session, project: VideoProject, *, actor: Actor) -> ApprovalRequest:
    """Ask the owner to approve exactly the current package (an older open request expires)."""
    from tubeforge.orchestrator import approvals  # approvals → engine → this module's hook

    values = contents(db, project)
    return approvals.request(
        db,
        subject_type=SUBJECT,
        subject_id=project.id,
        subject_sha256=digest(values),
        channel_id=project.channel_id,
        actor=actor,
        payload={"package": values, "title": project.working_title},
    )


def release_problem(db: Session, project: VideoProject, approval: ApprovalRequest | None) -> str | None:
    """Why this project may not go to YouTube now, or None. Test projects are not judged here."""
    if project.is_test:
        return None
    if project.state not in RELEASED:
        return (
            f"The video is {project.state.replace('_', ' ').lower()}; only an approved video can be uploaded."
        )
    why = audits_problem(db, project)
    if why:
        return why
    if (
        approval is None
        or approval.subject_type != SUBJECT
        or approval.subject_id != project.id
        or approval.state != "APPROVED"
    ):
        return "The owner has not approved this package."
    if approval.subject_sha256 != package_sha256(db, project):
        return "The package changed after it was approved; approve it again."
    return None
