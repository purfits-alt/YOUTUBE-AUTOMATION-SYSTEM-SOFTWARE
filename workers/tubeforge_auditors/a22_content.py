"""A22 — content audit (AUDIT_AND_POLICY_SPEC §2.1): the facts, the owner's input, originality and
repetition of the channel's own catalogue, plus the classifier's view of the value to the viewer.

| Code | Rule | Severity |
|---|---|---|
| FACT_CONTRADICTED | a claim of the locked script is CONTRADICTED and the owner did not accept it | CRITICAL |
| FACT_UNSUPPORTED_HIGH | more than 20 % of the script's claims are UNSUPPORTED | WARNING |
| VALUE_ADD_MISSING | the owner's value-add score is 0 | WARNING; CRITICAL in semi/fully automatic mode |
| CATALOGUE_REPETITION | the script is > 0.85 similar to one of the channel's last 20 | WARNING; > 0.92 CRITICAL |
| ORIGINALITY_LOW | the originality score is below the channel's minimum (default 70) | CRITICAL (override with reason) |
| VIEWER_VALUE_LOW (AI) | no educational, entertainment or narrative value | WARNING |

Threshold: the channel's ``min_audit_scores.content`` (default 70, floor 50). The originality score and
its risk band are stored on the project (``originality_score``, ``inauthentic_risk``).
"""

# ruff: noqa: E501  (owner-facing messages and the rule table read better unwrapped)
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.content import similarity
from tubeforge.db.models import Channel, ChannelPublishingRules, FactCheckClaim, RenderJob, VideoProject
from tubeforge_auditors.a22_policy import AUTOMATIC, ai_findings
from tubeforge_auditors.classifier import Review
from tubeforge_auditors.measures import Measures
from tubeforge_auditors.report import Verdict, finding, subject, threshold

CODE = "A22_POLICY_AUDITOR"
UNSUPPORTED_SHARE = 0.20
DEFAULT_MIN_ORIGINALITY = 70.0


def min_originality(db: Session, project: VideoProject) -> float:
    rules = db.get(ChannelPublishingRules, project.channel_id)
    return float(rules.min_originality_score) if rules else DEFAULT_MIN_ORIGINALITY


def risk(score: float, minimum: float, m: Measures) -> str:
    """The inauthentic-content risk band stored on the project."""
    if score < 50 or m.template_reuse > 0.70 or (m.runtime_s > 0 and m.narration_s <= 0):
        return "HIGH"
    return "MEDIUM" if score < minimum else "LOW"


def _claims(db: Session, project: VideoProject, m: Measures) -> list[FactCheckClaim]:
    query = select(FactCheckClaim).where(FactCheckClaim.project_id == project.id)
    if m.script_version_id is not None:
        query = query.where(
            FactCheckClaim.subject_type == "SCRIPT_VERSION", FactCheckClaim.subject_id == m.script_version_id
        )
    return list(db.scalars(query.order_by(FactCheckClaim.created_at)).all())


def audit(db: Session, project: VideoProject, m: Measures, review: Review) -> tuple[Verdict, dict[str, Any]]:
    limit = threshold(db, project.channel_id, "content")
    minimum = min_originality(db, project)
    originality = m.originality
    channel = db.get(Channel, project.channel_id)
    automatic = channel is not None and channel.operating_mode in AUTOMATIC
    found: list[dict[str, Any]] = []
    claims = _claims(db, project, m)
    wrong = [c for c in claims if c.verdict == "CONTRADICTED" and not c.owner_override_reason]
    if wrong:
        found.append(
            finding(
                "FACT_CONTRADICTED", "CRITICAL",
                f"{len(wrong)} claim(s) in the script are contradicted by the sources.",
                component="SCRIPT", agent="A11", evidence="; ".join(c.claim_text[:120] for c in wrong[:3]),
                remediation="Correct the claims in Script Studio, or accept each one with a reason.",
            )
        )  # fmt: skip
    unsupported = [c for c in claims if c.verdict == "UNSUPPORTED"]
    if claims and len(unsupported) / len(claims) > UNSUPPORTED_SHARE:
        found.append(
            finding(
                "FACT_UNSUPPORTED_HIGH", "WARNING",
                f"{len(unsupported)} of {len(claims)} claims have no source behind them.",
                component="SCRIPT", agent="A09", evidence="; ".join(c.claim_text[:120] for c in unsupported[:3]),
                remediation="Research again, or soften the claims to what the sources say.",
            )
        )  # fmt: skip
    if m.value_add <= 0:
        found.append(
            finding(
                "VALUE_ADD_MISSING", "CRITICAL" if automatic else "WARNING",
                "The video has nothing of yours in it: no opinion, experience, data, examples or footage.",
                component="SCRIPT", agent="OWNER", evidence="owner value-add score 0",
                remediation="Add your own experience or examples in the Owner parts of Script Studio.",
            )
        )  # fmt: skip
    if m.max_similarity > similarity.CATALOGUE_WARNING:
        found.append(
            finding(
                "CATALOGUE_REPETITION", "CRITICAL" if m.max_similarity > similarity.CATALOGUE_CRITICAL else "WARNING",
                f"The script is {m.max_similarity:.0%} like your video “{(m.similar_title or '')[:80]}”.",
                component="SCRIPT", agent="A11",
                evidence=f"{m.similarity_method} similarity {m.max_similarity:.2f}",
                remediation="Take a new angle, or change the script so it is clearly a different video.",
            )
        )  # fmt: skip
    if originality < minimum:
        found.append(
            finding(
                "ORIGINALITY_LOW", "CRITICAL", f"Originality is {originality:g}; this channel needs {minimum:g}.",
                component="VIDEO", agent="OWNER", evidence=str(m.features()),
                remediation="Add your own input or voice, vary the pictures, or use less stock footage.",
            )
        )  # fmt: skip
    if review.ran:
        found += ai_findings(
            review, codes=frozenset({"VIEWER_VALUE_LOW"}), exclude={f["code"] for f in found}, blocks=False
        )
    job = db.get(RenderJob, project.final_render_job_id) if project.final_render_job_id else None
    subj = subject(
        "CONTENT", m.script_version_id, job.timeline_version_id if job else None, m.value_add,
        round(m.max_similarity, 3), sorted((str(c.id), c.verdict, bool(c.owner_override_reason)) for c in claims),
    )  # fmt: skip
    inputs = {
        "features": m.features(), "originality_score": originality, "min_originality_score": minimum,
        "claims": len(claims), "similarity_method": m.similarity_method,
        "classifier_run_id": str(review.run_id) if review.run_id else None,
    }  # fmt: skip
    return Verdict("CONTENT", subj, found, limit), inputs
