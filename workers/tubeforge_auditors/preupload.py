"""The pre-upload audits (AUDIT_AND_POLICY_SPEC §2, §4): job ``audit.preupload``, queued when the owner
sends the package to the final checks (PACKAGING → QC_AUDIT).

1. The A22 classifier reviews the video once through the AI Provider Gateway (Phase 11 step B).
2. A21 copyright, the thumbnail audit, the A22 content audit (with the originality score, stored on the
   project) and the A22 policy audit (with the publishing caps) write their reports; the video quality
   report is the one A23 wrote for the final file (Phase 9), with the owner's override if there was one.
3. Any FAILED audit that is not overridden → ``audit_failed`` (QC_AUDIT → BLOCKED) and the owner is told
   what to fix (``audit.failed``).
4. All five audits present, none failed → ``audits_passed`` (QC_AUDIT → READY_FOR_APPROVAL) with the
   originality score and the caps result, which the guard checks again.

The auditors never change what they audit; the owner fixes it and sends the package again.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.audit import Actor
from tubeforge.db.models import AuditOverride, AuditReport, MediaAsset, RenderJob, VideoProject
from tubeforge.gateway.core import Gateway
from tubeforge.notifications import notify_owners
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge_auditors import a21_copyright, a22_content, a22_policy, classifier, measures, thumbnail_audit
from tubeforge_auditors import a23_quality as a23
from tubeforge_auditors.report import write

JOB = "audit.preupload"
PROJECT = MACHINES["video_project"]
AUDITORS = Actor("AUDITOR", "preupload")
ALL = ("CONTENT", "COPYRIGHT", "POLICY", "QUALITY", "THUMBNAIL")


@dataclass(frozen=True)
class Outcome:
    state: str
    message: str
    audits: list[dict[str, Any]]


def entry(db: Session, report: AuditReport) -> dict[str, Any]:
    """What the guards read for one report: its kind, result and whether the owner accepted it."""
    overridden = db.scalar(
        select(AuditOverride.id).where(AuditOverride.audit_report_id == report.id).limit(1)
    )
    return {
        "kind": report.audit_type,
        "status": report.result,
        "critical": report.critical,
        "score": float(report.score),
        "report_id": str(report.id),
        "subject_sha256": report.subject_sha256,
        "overridden": overridden is not None,
    }


def _quality(db: Session, project: VideoProject) -> dict[str, Any]:
    job = db.get(RenderJob, project.final_render_job_id) if project.final_render_job_id else None
    asset = db.get(MediaAsset, job.output_asset_id) if job and job.output_asset_id else None
    report = a23.latest_report(db, project.id, asset.sha256) if asset else None
    if report is None:
        return {"kind": "QUALITY", "status": "FAILED", "critical": True, "score": 0.0, "report_id": None,
                "subject_sha256": asset.sha256 if asset else "", "overridden": False,
                "missing": "The final video has no quality check."}  # fmt: skip
    return entry(db, report)


def blocking(audits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [a for a in audits if a["status"] == "FAILED" and not a["overridden"]]


def run(db: Session, project_id: uuid.UUID, gateway: Gateway, *, now: datetime | None = None) -> Outcome:
    project = db.get(VideoProject, project_id)
    if project is None:
        return Outcome("GONE", "The project is gone.", [])
    if project.state != "QC_AUDIT":
        return Outcome(project.state, "The package is not waiting for the final checks.", [])
    m = measures.measure(db, project)
    review = classifier.review(db, gateway, project, a22_policy.classifier_inputs(db, project, m), now=now)
    db.commit()  # the AI review is recorded whatever happens next
    project = db.get(VideoProject, project_id, with_for_update=True, populate_existing=True)
    if project is None or project.state != "QC_AUDIT":
        db.commit()
        return Outcome(project.state if project else "GONE", "The package changed during the checks.", [])
    audits: list[dict[str, Any]] = []

    def keep(verdict: Any, inputs: dict[str, Any], code: str, started: datetime) -> None:
        report = write(
            db, verdict, agent_code=code, project_id=project.id, channel_id=project.channel_id,
            inputs=inputs, started=started,
        )  # fmt: skip
        audits.append(entry(db, report))

    for module in (a21_copyright, thumbnail_audit):
        started = datetime.now(UTC)
        verdict, inputs = module.audit(db, project)
        keep(verdict, inputs, module.CODE, started)
    started = datetime.now(UTC)
    verdict, inputs = a22_content.audit(db, project, m, review)
    keep(verdict, inputs, a22_content.CODE, started)
    originality = m.originality
    project.originality_score = Decimal(str(originality))
    project.inauthentic_risk = a22_content.risk(originality, a22_content.min_originality(db, project), m)
    started = datetime.now(UTC)
    verdict, inputs, caps_ok = a22_policy.audit(db, project, m, review, now=now)
    keep(verdict, inputs, a22_policy.CODE, started)
    audits.append(_quality(db, project))
    failed = blocking(audits)
    if failed:
        kinds = ", ".join(a["kind"].lower() for a in failed)
        engine.transition(
            db, PROJECT, project.id, "audit_failed", actor=AUDITORS,
            payload={"audits": audits, "originality_score": originality, "caps_ok": caps_ok},
            reason=f"failed: {kinds}"[:200],
        )  # fmt: skip
        notify_owners(
            db, event_type="audit.failed", severity="WARNING",
            title="The final checks found problems",
            body=f"“{project.working_title[:80]}” is blocked by the {kinds} check. "
            "Open the packaging checklist to see what to fix.",
            dedup_key=f"audit:{project.id}:" + ":".join(a["subject_sha256"][:12] for a in failed),
            link=f"/projects/{project.id}/seo", channel_id=project.channel_id,
            entity_type="video_project", entity_id=project.id,
        )  # fmt: skip
        db.commit()
        return Outcome("BLOCKED", f"Blocked by the {kinds} check.", audits)
    present = {a["kind"] for a in audits}
    if set(ALL) <= present:
        engine.transition(
            db, PROJECT, project.id, "audits_passed", actor=AUDITORS,
            payload={"audits": audits, "originality_score": originality, "caps_ok": caps_ok},
        )  # fmt: skip
        db.commit()
        return Outcome("READY_FOR_APPROVAL", "Every check passed.", audits)
    db.commit()
    waiting = ", ".join(k.lower() for k in ALL if k not in present)
    return Outcome("QC_AUDIT", f"Passed so far; waiting for the {waiting} checks.", audits)
