"""A22 — YouTube policy audit (AUDIT_AND_POLICY_SPEC §2.3). Code rules first, then the A22 classifier.

| Code | Rule (code unless marked AI) | Severity |
|---|---|---|
| MADE_FOR_KIDS_UNSET | the owner has not decided | CRITICAL (fix: decide) |
| DISCLOSURE_MISSING | synthetic media recommended, the owner said no (or did not confirm) | CRITICAL (override with reason) |
| MISLEADING_METADATA | the SEO checks found an ERROR in the title, description or tags | CRITICAL |
| PROMISE_NOT_DELIVERED | the script does not address the promise in the first 15 s (Shorts 3 s) | CRITICAL |
| OPEN_LOOP_UNCLOSED | a curiosity loop of the script is never closed | WARNING |
| INAUTHENTIC_TEMPLATE | template reuse > 70 %, no narration at all, or a repeat of a recent script with no owner input | WARNING; CRITICAL in semi/fully automatic mode or when the channel blocks it in manual mode |
| REUSED_CONTENT | stock above the channel's share of the runtime (default 60 %) and no owner voice | WARNING |
| CAP_EXCEEDED | the channel's daily or weekly publishing cap is already used | CRITICAL (fix: wait or change the cap) |
| CLASSIFIER_UNAVAILABLE | the AI review could not run | CRITICAL (send again to retry) |
| IMPERSONATION (AI) | a real person shown saying or doing what they did not | CRITICAL, never overridable |
| CG_RISK, MISLEADING_METADATA, PROMISE_NOT_DELIVERED (AI) | as the classifier rates them | INFO–CRITICAL |
| FAKE_SUSPENSE, ADVERTISER_RISK, OTHER (AI) | as the classifier rates them, at most | WARNING |

Threshold: the channel's ``min_audit_scores.policy`` (default 80, floor 60).
"""

# ruff: noqa: E501  (owner-facing messages and the rule table read better unwrapped)
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge.content import craft
from tubeforge.db.models import (
    Channel,
    ChannelPublishingRules,
    DisclosureAssessment,
    MediaAsset,
    RenderJob,
    SeoPackage,
    Thumbnail,
    UploadJob,
    VideoProject,
)
from tubeforge_auditors.classifier import Review
from tubeforge_auditors.measures import Measures
from tubeforge_auditors.report import Severity, Verdict, finding, subject, threshold

CODE = "A22_POLICY_AUDITOR"
AUTOMATIC = frozenset({"SEMI_AUTOMATIC", "FULLY_AUTOMATIC"})
TEMPLATE_REUSE_MAX = 0.70
REPEAT_SIMILARITY = 0.85
CLOSED_UPLOADS = ("FAILED", "REJECTED")
DEFAULT_CAPS = (1, 7, 2)  # long a day, long a week, Shorts a day (DATABASE_SCHEMA channel_publishing_rules)
AGENTS = {"SCRIPT": "A11", "METADATA": "A19", "THUMBNAIL": "A18", "VIDEO": "A16", "CHANNEL": "OWNER"}
#: The most an AI finding of this code may weigh; IMPERSONATION is always CRITICAL.
AI_CAP: dict[str, Severity] = {
    "OPEN_LOOP_UNCLOSED": "WARNING", "FAKE_SUSPENSE": "WARNING", "REUSED_CONTENT": "WARNING",
    "ADVERTISER_RISK": "WARNING", "OTHER": "WARNING", "VIEWER_VALUE_LOW": "WARNING",
    "DISCLOSURE_MISSING": "WARNING",  # code decides the CRITICAL case from the files themselves
}  # fmt: skip
RANK = {"INFO": 0, "WARNING": 1, "CRITICAL": 2}


@dataclass(frozen=True)
class Packaging:
    """The latest packaging the owner sent: SEO, disclosure and the chosen thumbnail."""

    seo: SeoPackage | None
    disclosure: DisclosureAssessment | None
    thumbnail_text: str
    thumbnail_sha: str

    @staticmethod
    def load(db: Session, project: VideoProject) -> Packaging:
        seo = db.scalar(
            select(SeoPackage)
            .where(SeoPackage.project_id == project.id)
            .order_by(SeoPackage.version.desc())
            .limit(1)
        )
        disclosure = db.scalar(
            select(DisclosureAssessment)
            .where(DisclosureAssessment.project_id == project.id)
            .order_by(DisclosureAssessment.created_at.desc(), DisclosureAssessment.id.desc())
            .limit(1)
        )
        thumb = db.get(Thumbnail, project.selected_thumbnail_id) if project.selected_thumbnail_id else None
        asset = db.get(MediaAsset, thumb.asset_id) if thumb else None
        return Packaging(
            seo, disclosure, (thumb.overlay_text or "") if thumb else "", asset.sha256 if asset else ""
        )

    @property
    def title(self) -> str:
        return (self.seo.selected_title or "") if self.seo else ""


def inauthentic_blocks(db: Session, channel_id: uuid.UUID) -> bool:
    """OQ-4: always in semi/fully automatic mode; the owner's choice in manual mode."""
    channel = db.get(Channel, channel_id)
    rules = db.get(ChannelPublishingRules, channel_id)
    return (channel is not None and channel.operating_mode in AUTOMATIC) or bool(
        rules and rules.block_high_inauthentic_risk_in_manual
    )


def inauthentic_reasons(m: Measures) -> list[str]:
    out: list[str] = []
    if m.template_reuse > TEMPLATE_REUSE_MAX:
        out.append(f"{m.template_reuse:.0%} of the scenes repeat a template")
    if m.runtime_s > 0 and m.narration_s <= 0:
        out.append("pictures or text with no narration at all")
    if m.value_add <= 0 and m.voice not in ("OWNER", "CLONE") and m.max_similarity >= REPEAT_SIMILARITY:
        out.append(
            f"the script is {m.max_similarity:.0%} like “{(m.similar_title or '')[:60]}” "
            "and has no input of yours"
        )
    return out


def caps(db: Session, project: VideoProject, now: datetime) -> list[str]:
    """The channel caps already used up (AUDIT_AND_POLICY_SPEC §2.3 CAP_EXCEEDED). Uploads count from the
    moment they publish (or were created, when not scheduled); failed and rejected uploads do not count."""
    rules = db.get(ChannelPublishingRules, project.channel_id)
    per_day, per_week, shorts = (
        (rules.max_long_per_day, rules.max_long_per_week, rules.max_shorts_per_day) if rules else DEFAULT_CAPS
    )
    when = func.coalesce(UploadJob.publish_at, UploadJob.created_at)

    def used(since: timedelta) -> int:
        return int(
            db.scalar(
                select(func.count())
                .select_from(UploadJob)
                .join(VideoProject, VideoProject.id == UploadJob.project_id)
                .where(
                    UploadJob.channel_id == project.channel_id,
                    UploadJob.project_id != project.id,
                    UploadJob.state.not_in(CLOSED_UPLOADS),
                    VideoProject.format == project.format,
                    when >= now - since,
                )
            )
            or 0
        )

    out: list[str] = []
    if project.format == "SHORT":
        if used(timedelta(days=1)) >= shorts:
            out.append(f"{shorts} Shorts a day")
    else:
        if used(timedelta(days=1)) >= per_day:
            out.append(f"{per_day} long videos a day")
        if used(timedelta(days=7)) >= per_week:
            out.append(f"{per_week} long videos a week")
    return out


def ai_findings(
    review: Review, *, codes: frozenset[str], exclude: set[str], blocks: bool
) -> list[dict[str, Any]]:
    """The classifier's findings with ``codes``, at the severity the rules allow; codes the code checks
    already reported are not counted twice."""
    out: list[dict[str, Any]] = []
    for raw in review.findings or []:
        code = str(raw.get("code", "OTHER"))
        if code not in codes or code in exclude:
            continue
        severity: Severity = raw.get("severity") if raw.get("severity") in RANK else "WARNING"  # type: ignore[assignment]
        if code == "IMPERSONATION":
            severity = "CRITICAL"
        elif code == "INAUTHENTIC_TEMPLATE":
            severity = "CRITICAL" if blocks else "WARNING"
        elif code in AI_CAP and RANK[severity] > RANK[AI_CAP[code]]:
            severity = AI_CAP[code]
        component = str(raw.get("affected_component", "VIDEO"))
        out.append(
            finding(
                code, severity, "AI review: " + str(raw.get("message", ""))[:300], component=component,
                agent=AGENTS.get(component, "A16"), evidence=str(raw.get("evidence", "")),
                remediation=str(raw.get("remediation", "")) or "Change the video, or accept it with a reason.",
            )
        )  # fmt: skip
        exclude.add(code)
    return out


def _promise(m: Measures, project: VideoProject) -> list[str]:
    if not m.script_body:
        return []
    found = craft.check_script(
        m.script_body, fmt="SHORT" if project.format == "SHORT" else "LONG",
        target_duration_s=project.target_duration_s,
    )  # fmt: skip
    return [f.message for f in found if f.code in ("PROMISE_MISSING", "PROMISE_LATE", "OPEN_LOOP_UNCLOSED")]


def audit(
    db: Session, project: VideoProject, m: Measures, review: Review, *, now: datetime | None = None
) -> tuple[Verdict, dict[str, Any], bool]:
    """The policy verdict, what it looked at, and whether the publishing caps allow the video."""
    now = now or datetime.now(UTC)
    limit = threshold(db, project.channel_id, "policy")
    pack = Packaging.load(db, project)
    blocks = inauthentic_blocks(db, project.channel_id)
    found: list[dict[str, Any]] = []

    def add(
        code: str, severity: Severity, message: str, component: str, agent: str, evidence: str, fix: str
    ) -> None:
        found.append(
            finding(
                code, severity, message, component=component, agent=agent, evidence=evidence, remediation=fix
            )
        )

    if pack.seo is None or pack.seo.made_for_kids is None:
        add("MADE_FOR_KIDS_UNSET", "CRITICAL", "You have not decided whether the video is made for kids.",
            "METADATA", "OWNER", f"project {project.id}", "Decide “Made for kids” on the SEO page.")  # fmt: skip
    d = pack.disclosure
    if d is not None and d.recommended_value and d.owner_confirmed_value is not True:
        said = "not confirmed" if d.owner_confirmed_value is None else "set to No"
        add("DISCLOSURE_MISSING", "CRITICAL",
            f"The video has realistic AI-made or altered content, but the label is {said}.",
            "METADATA", "OWNER", "; ".join(str(r.get("reason", r)) for r in (d.reasons or []))[:300],
            "Turn the “altered or synthetic content” label on, or accept it with a reason.")  # fmt: skip
    errors = [i for i in (pack.seo.misleading_check or []) if i.get("level") == "ERROR"] if pack.seo else []
    if errors:
        add("MISLEADING_METADATA", "CRITICAL", "The title, description or tags are misleading.", "METADATA",
            "A19", "; ".join(str(i.get("message", "")) for i in errors)[:300],
            "Fix the title or description on the SEO page.")  # fmt: skip
    for message in _promise(m, project):
        if "open loop" in message.lower():
            add("OPEN_LOOP_UNCLOSED", "WARNING", message, "SCRIPT", "A11", message,
                "Close the loop later in the script, or remove it.")  # fmt: skip
        else:
            add("PROMISE_NOT_DELIVERED", "CRITICAL", message, "SCRIPT", "A11", message,
                "Address the title and thumbnail promise in the intro of the script.")  # fmt: skip
    reasons = inauthentic_reasons(m)
    if reasons:
        add("INAUTHENTIC_TEMPLATE", "CRITICAL" if blocks else "WARNING",
            "The video may look templated or mass-produced to YouTube: " + "; ".join(reasons) + ".",
            "VIDEO", "A13", "; ".join(reasons),
            "Add your own commentary, examples or voice, and vary the pictures.")  # fmt: skip
    rules = db.get(ChannelPublishingRules, project.channel_id)
    stock_max = float(rules.max_stock_runtime_share) if rules else 0.60
    if m.stock_share > stock_max and m.voice not in ("OWNER", "CLONE"):
        add("REUSED_CONTENT", "WARNING",
            f"{m.stock_share:.0%} of the picture is stock footage, with no narration in your voice.",
            "VIDEO", "A13", f"stock share {m.stock_share:.2f} > {stock_max:.2f}",
            "Use fewer stock clips, or record the narration yourself.")  # fmt: skip
    full = caps(db, project, now)
    if full:
        add("CAP_EXCEEDED", "CRITICAL", "Publishing now would go over your cap of " + " and ".join(full) + ".",
            "CHANNEL", "OWNER", ", ".join(full),
            "Wait until the cap frees up, or change it in the channel's publishing rules.")  # fmt: skip
    if review.ran:
        policy_codes = frozenset(
            {"INAUTHENTIC_TEMPLATE", "REUSED_CONTENT", "MISLEADING_METADATA", "PROMISE_NOT_DELIVERED",
             "OPEN_LOOP_UNCLOSED", "FAKE_SUSPENSE", "CG_RISK", "ADVERTISER_RISK", "DISCLOSURE_MISSING",
             "IMPERSONATION", "OTHER"}
        )  # fmt: skip
        found += ai_findings(review, codes=policy_codes, exclude={f["code"] for f in found}, blocks=blocks)
    else:
        add("CLASSIFIER_UNAVAILABLE", "CRITICAL", f"The AI policy review did not run: {review.reason}",
            "VIDEO", "A22", review.reason, "Send the package to the final checks again to retry.")  # fmt: skip
    job = db.get(RenderJob, project.final_render_job_id) if project.final_render_job_id else None
    subj = subject(
        "POLICY", m.script_version_id, job.timeline_version_id if job else None,
        pack.seo.content_sha256 if pack.seo else "", pack.thumbnail_sha,
        d.id if d else None, d.owner_confirmed_value if d else None, sorted(full),
    )  # fmt: skip
    inputs = {
        "features": m.features(), "seo_package_id": str(pack.seo.id) if pack.seo else None,
        "disclosure_id": str(d.id) if d else None, "caps_used": full, "inauthentic_blocks": blocks,
        "classifier_run_id": str(review.run_id) if review.run_id else None,
    }  # fmt: skip
    return Verdict("POLICY", subj, found, limit), inputs, not full


def classifier_inputs(db: Session, project: VideoProject, m: Measures) -> dict[str, Any]:
    pack = Packaging.load(db, project)
    promise = project.packaging_promise or {}
    return {
        "format": project.format,
        "features": m.features(),
        "title": pack.title or project.working_title,
        "description": (pack.seo.description if pack.seo else "")[:3000],
        "thumbnail_text": pack.thumbnail_text,
        "promise": str(promise.get("promise_statement", "")),
        "script": m.script_text,
    }
