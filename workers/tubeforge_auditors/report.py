"""What every pre-upload auditor writes (AUDIT_AND_POLICY_SPEC §1): findings, a score, a result.

- **Score:** 100 − 40 per CRITICAL − 15 per WARNING (the same rule A23 uses), never below 0.
- **Result:** FAILED with any CRITICAL finding or a score below the channel's threshold for that audit;
  WARNING with any WARNING finding; otherwise PASSED.
- **Overridable:** never for the codes in :data:`NOT_OVERRIDABLE` (§4) or an INFO finding.

Auditors read the database; they never change what they audit. The report row is append-only.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy.orm import Session

from tubeforge.db.ids import uuid7
from tubeforge.db.models import AgentRun, AuditReport, ChannelPublishingRules
from tubeforge_auditors.role import save_report

Severity = Literal["INFO", "WARNING", "CRITICAL"]
PENALTY = {"CRITICAL": 40, "WARNING": 15, "INFO": 0}
#: AUDIT_AND_POLICY_SPEC §4: these must be fixed; no reason makes them acceptable.
NOT_OVERRIDABLE = frozenset(
    {
        "RIGHTS_MISSING", "LICENCE_NONCOMMERCIAL", "EDITORIAL_ONLY", "ATTRIBUTION_MISSING",
        "VOICE_CONSENT_MISSING", "TTS_VOICE_LICENCE", "MUSIC_UNKNOWN", "THIRD_PARTY_VIDEO",
        "IMPERSONATION", "FILE_CORRUPT", "AUDIO_MISSING", "STREAMS_WRONG", "SHORT_TOO_LONG",
        "SHORT_WRONG_SHAPE", "THUMBNAIL_FILE", "THUMBNAIL_NOT_CHOSEN",
        # Phase 11 B: fixes, not judgement calls (decide, wait for the cap, run the AI review again)
        "MADE_FOR_KIDS_UNSET", "CAP_EXCEEDED", "CLASSIFIER_UNAVAILABLE",
    }
)  # fmt: skip
DEFAULTS = {"content": 70, "policy": 80, "quality": 75, "thumbnail": 70}
FLOORS = {"content": 50, "policy": 60, "quality": 50, "thumbnail": 50}


def finding(
    code: str,
    severity: Severity,
    message: str,
    *,
    component: str,
    agent: str,
    evidence: str,
    remediation: str,
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "affected_component": component,
        "responsible_agent": agent,
        "evidence": evidence[:500],
        "remediation": remediation,
        "auto_fixable": False,
        "overridable": code not in NOT_OVERRIDABLE and severity != "INFO",
    }


@dataclass(frozen=True)
class Verdict:
    audit_type: str
    subject_sha256: str
    findings: list[dict[str, Any]]
    threshold: int | None = None

    @property
    def score(self) -> int:
        return max(0, 100 - sum(PENALTY[f["severity"]] for f in self.findings))

    @property
    def critical(self) -> bool:
        return any(f["severity"] == "CRITICAL" for f in self.findings)

    @property
    def result(self) -> str:
        if self.critical or (self.threshold is not None and self.score < self.threshold):
            return "FAILED"
        if any(f["severity"] == "WARNING" for f in self.findings):
            return "WARNING"
        return "PASSED"


def threshold(db: Session, channel_id: uuid.UUID, kind: str) -> int:
    """The channel's minimum score for ``kind`` (content, policy, quality, thumbnail), within its floor."""
    rules = db.get(ChannelPublishingRules, channel_id)
    raw = (rules.min_audit_scores or {}).get(kind) if rules else None
    try:
        value = int(raw) if raw is not None else DEFAULTS[kind]
    except (TypeError, ValueError):
        value = DEFAULTS[kind]
    return max(FLOORS[kind], min(100, value))


def subject(*parts: object) -> str:
    """One SHA-256 over what an audit looked at: any change gives a new subject (§4)."""
    raw = json.dumps([str(p) for p in parts], separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def write(
    db: Session,
    verdict: Verdict,
    *,
    agent_code: str,
    project_id: uuid.UUID,
    channel_id: uuid.UUID,
    inputs: dict[str, Any],
    started: datetime,
) -> AuditReport:
    finished = datetime.now(UTC)
    run = AgentRun(
        id=uuid7(),
        agent_code=agent_code,
        channel_id=channel_id,
        project_id=project_id,
        input_sha256=verdict.subject_sha256,
        input=inputs,
        output={"result": verdict.result, "score": verdict.score, "findings": verdict.findings},
        status="SUCCEEDED",
        duration_ms=int((finished - started).total_seconds() * 1000),
        quality_score=Decimal(verdict.score),
        started_at=started,
        finished_at=finished,
    )
    db.add(run)
    db.flush()
    report = AuditReport(
        id=uuid7(),
        project_id=project_id,
        channel_id=channel_id,
        audit_type=verdict.audit_type,
        subject_sha256=verdict.subject_sha256,
        result=verdict.result,
        critical=verdict.critical,
        score=Decimal(verdict.score),
        findings=verdict.findings,
        auditor_agent=agent_code,
        agent_run_id=run.id,
    )
    save_report(db, report)
    return report
