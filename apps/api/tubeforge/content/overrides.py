"""Accepting a failed audit with a reason (AUDIT_AND_POLICY_SPEC §4, Phase 11 step C).

- **Who:** the owner only, with a fresh password check (the API asks for re-authentication) and a written
  reason of at least 20 characters. Stored in ``audit_overrides`` (append-only) and the audit log.
- **What:** one audit report, the newest of its kind for the project, FAILED, while the project is
  BLOCKED. Refused when any of its findings can never be accepted (``overridable`` false: rights,
  licences, voice consent, impersonation, broken files, the made-for-kids decision, caps, a missing AI
  review…), for any critical copyright finding (the guard ``no_copyright_critical``) and for a critical
  video-quality finding (Phase 9: only quality warnings are accepted).
- **Then:** when no other audit still blocks, the project moves on (``override``, BLOCKED →
  READY_FOR_APPROVAL) with the reason; otherwise it stays BLOCKED until the rest is fixed or accepted.
- **Carried forward:** a new report of the same kind about the same subject (same SHA-256) with no new
  finding codes counts as accepted too, so sending the same package again does not ask twice. Any change
  to what was audited gives a new subject and needs a new decision.

Shared by the API and the auditors' runner (both may import ``tubeforge``; they never import each other).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.audit import Actor
from tubeforge.db.ids import uuid7
from tubeforge.db.models import AuditOverride, AuditReport, MediaAsset, RenderJob, VideoProject
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES

MIN_REASON = 20
KINDS = ("COPYRIGHT", "THUMBNAIL", "QUALITY", "CONTENT", "POLICY")
PROJECT = MACHINES["video_project"]


class OverrideRefused(Exception):  # noqa: N818 - the API maps it to 409 NOT_ALLOWED
    pass


@dataclass(frozen=True)
class Accepted:
    """Who accepted a report, why, and whether it was this report or an identical earlier one."""

    override: AuditOverride
    carried: bool


def _codes(report: AuditReport) -> set[str]:
    return {str(f.get("code")) for f in report.findings or [] if f.get("severity") != "INFO"}


def acceptance(db: Session, report: AuditReport) -> Accepted | None:
    own = db.scalars(
        select(AuditOverride)
        .where(AuditOverride.audit_report_id == report.id)
        .order_by(AuditOverride.created_at.desc())
        .limit(1)
    ).first()
    if own is not None:
        return Accepted(own, False)
    earlier = db.execute(
        select(AuditOverride, AuditReport)
        .join(AuditReport, AuditReport.id == AuditOverride.audit_report_id)
        .where(
            AuditReport.project_id == report.project_id,
            AuditReport.audit_type == report.audit_type,
            AuditReport.subject_sha256 == report.subject_sha256,
            AuditReport.id != report.id,
        )
        .order_by(AuditOverride.created_at.desc())
    ).all()
    for row, old in earlier:
        if _codes(report) <= _codes(old):
            return Accepted(row, True)
    return None


def is_overridden(db: Session, report: AuditReport) -> bool:
    return acceptance(db, report) is not None


def latest(db: Session, project: VideoProject) -> dict[str, AuditReport]:
    """The newest report of each kind; for quality, the one about the current final file."""
    job = db.get(RenderJob, project.final_render_job_id) if project.final_render_job_id else None
    final = db.get(MediaAsset, job.output_asset_id) if job and job.output_asset_id else None
    out: dict[str, AuditReport] = {}
    for kind in KINDS:
        q = select(AuditReport).where(AuditReport.project_id == project.id, AuditReport.audit_type == kind)
        if kind == "QUALITY":
            q = q.where(AuditReport.subject_sha256 == (final.sha256 if final else ""))
        row = db.scalars(q.order_by(AuditReport.created_at.desc(), AuditReport.id.desc()).limit(1)).first()
        if row is not None:
            out[kind] = row
    return out


def entry(db: Session, report: AuditReport) -> dict[str, object]:
    """What the state-machine guards read for one report."""
    return {
        "kind": report.audit_type,
        "status": report.result,
        "critical": report.critical,
        "score": float(report.score),
        "report_id": str(report.id),
        "subject_sha256": report.subject_sha256,
        "overridden": is_overridden(db, report),
    }


def report_problem(report: AuditReport) -> str | None:
    """Why this report can never be accepted, or None (whatever the project's state)."""
    if report.result != "FAILED":
        return "Only a failed check needs to be accepted."
    fixed = [
        str(f.get("code"))
        for f in report.findings or []
        if f.get("severity") != "INFO" and f.get("overridable") is False
    ]
    if fixed:
        codes = ", ".join(sorted(set(fixed)))
        return f"These must be fixed; they cannot be accepted with a reason: {codes}."
    if report.audit_type == "COPYRIGHT" and report.critical:
        return "Critical copyright problems cannot be accepted; they must be fixed."
    if report.audit_type == "QUALITY" and report.critical:  # Phase 9 rule: only warnings are accepted
        return "Critical video-quality problems cannot be accepted; they must be fixed."
    return None


def problem(db: Session, report: AuditReport, project: VideoProject) -> str | None:
    """Why the owner cannot accept this report now, or None."""
    why = report_problem(report)
    if why:
        return why
    if project.state != "BLOCKED":
        return "Only a video blocked by the final checks can have a check accepted."
    current = latest(db, project).get(report.audit_type)
    if current is None or current.id != report.id:
        return "A newer check of this kind replaced this report."
    if is_overridden(db, report):
        return "You have already accepted this check."
    return None


def override(
    db: Session, report_id: uuid.UUID, *, user_id: uuid.UUID, actor: Actor, reason: str
) -> tuple[AuditOverride, VideoProject]:
    """Accept one failed report. Moves the project on when nothing else blocks it."""
    report = db.get(AuditReport, report_id)
    if report is None or report.project_id is None:
        raise OverrideRefused("The report is gone.")
    project = db.get_one(VideoProject, report.project_id, with_for_update=True, populate_existing=True)
    text = reason.strip()
    if len(text) < MIN_REASON:
        raise OverrideRefused(f"Write at least {MIN_REASON} characters on why this is fine.")
    why = problem(db, report, project)
    if why:
        raise OverrideRefused(why)
    row = AuditOverride(id=uuid7(), audit_report_id=report.id, overridden_by=user_id, reason=text)
    db.add(row)
    db.flush()
    audits = [entry(db, r) for r in latest(db, project).values()]
    still = [a for a in audits if a["status"] == "FAILED" and not a["overridden"]]
    if not still and len(audits) == len(KINDS):
        try:
            engine.transition(
                db, PROJECT, project.id, "override", actor=actor,
                payload={"audits": audits, "override_reason": text},
                reason=f"the owner accepted the {report.audit_type.lower()} check: {text[:150]}",
            )  # fmt: skip
        except engine.TransitionRejected as exc:
            raise OverrideRefused(" ".join(exc.reasons)) from exc
    return row, project
