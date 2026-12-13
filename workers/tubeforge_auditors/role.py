"""Write an audit report as the auditor database role (AUDIT_AND_POLICY_SPEC §5.2, migration 0030).

``audit_reports`` accepts rows only from ``tf_auditor``. The switch is as narrow as possible:
everything else in the transaction is flushed first, the report is inserted under
``SET LOCAL ROLE tf_auditor``, and the role is put back at once. Only this package calls it.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from tubeforge.db.models import AuditReport

ROLE = "tf_auditor"


def save_report(db: Session, report: AuditReport) -> AuditReport:
    """Insert ``report`` as ``tf_auditor``; nothing else is written under that role."""
    db.flush()  # other pending rows are written as the application role, before the switch
    db.execute(text(f"SET LOCAL ROLE {ROLE}"))
    db.add(report)
    db.flush()
    # On an error above the transaction is aborted and the rollback ends SET LOCAL by itself.
    db.execute(text("RESET ROLE"))
    return report
