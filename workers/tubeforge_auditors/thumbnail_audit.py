"""Thumbnail audit (AUDIT_AND_POLICY_SPEC §2.5): the chosen thumbnail's checks (THUMBNAIL_SEO_SPEC §1.3).

The checks were measured when the thumbnail was made (A18's composer, or the owner's upload); the audit
judges them independently and adds what the production side does not decide:

| Check | Audit code | Severity |
|---|---|---|
| none chosen | THUMBNAIL_NOT_CHOSEN | CRITICAL (fix: choose one) |
| FILE / DIMENSIONS fail | THUMBNAIL_FILE | CRITICAL (fix) |
| FAKE_UI / NUMBERS fail | THUMBNAIL_MISLEADING | CRITICAL |
| CONTRAST / SMALL_SIZE / WORDS / SAFE_AREA / TEXT_DRAWN fail or warn | THUMBNAIL_READABILITY | WARNING |

Threshold: the channel's ``min_audit_scores.thumbnail`` (default 70, floor 50).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from tubeforge.db.models import MediaAsset, Thumbnail, VideoProject
from tubeforge_auditors.report import Verdict, finding, subject, threshold

CODE = "A22_POLICY_AUDITOR"
FILE_CHECKS = frozenset({"FILE", "DIMENSIONS"})
MISLEADING_CHECKS = frozenset({"FAKE_UI", "NUMBERS"})


def audit(db: Session, project: VideoProject) -> tuple[Verdict, dict[str, Any]]:
    limit = threshold(db, project.channel_id, "thumbnail")
    thumb = db.get(Thumbnail, project.selected_thumbnail_id) if project.selected_thumbnail_id else None
    asset = db.get(MediaAsset, thumb.asset_id) if thumb else None
    found: list[dict[str, Any]] = []
    if thumb is None or asset is None:
        found.append(
            finding(
                "THUMBNAIL_NOT_CHOSEN", "CRITICAL", "No thumbnail is chosen.", component="THUMBNAIL",
                agent="OWNER", evidence=f"project {project.id}",
                remediation="Choose a thumbnail on the Thumbnail Creator page.",
            )
        )  # fmt: skip
        return Verdict("THUMBNAIL", subject("THUMBNAIL", "none"), found, limit), {"thumbnail_id": None}
    agent = "OWNER" if asset.origin == "OWNER_UPLOAD" else "A18"
    for check in thumb.checks or []:
        code, status = str(check.get("code")), str(check.get("status"))
        detail = str(check.get("detail") or "")
        if status == "FAIL" and code in FILE_CHECKS:
            found.append(
                finding(
                    "THUMBNAIL_FILE", "CRITICAL", f"The thumbnail's {code.lower()} is wrong: {detail}",
                    component="THUMBNAIL", agent=agent, evidence=detail,
                    remediation="Choose or upload a JPEG/PNG of the right size.",
                )
            )  # fmt: skip
        elif status == "FAIL" and code in MISLEADING_CHECKS:
            found.append(
                finding(
                    "THUMBNAIL_MISLEADING", "CRITICAL", f"The thumbnail is misleading: {detail}",
                    component="THUMBNAIL", agent=agent, evidence=detail,
                    remediation="Change the text, or choose another thumbnail.",
                )
            )  # fmt: skip
        elif status in ("FAIL", "WARN"):
            found.append(
                finding(
                    "THUMBNAIL_READABILITY", "WARNING", f"Hard to read on a phone ({code.lower()}): {detail}",
                    component="THUMBNAIL", agent=agent, evidence=detail,
                    remediation="Shorten or enlarge the text, or choose another thumbnail.",
                )
            )  # fmt: skip
    subj = subject("THUMBNAIL", asset.sha256, thumb.overlay_text or "")
    return Verdict("THUMBNAIL", subj, found, limit), {"thumbnail_id": str(thumb.id), "sha256": asset.sha256}
