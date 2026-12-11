"""Phase 11 step A: how an audit is scored and judged (AUDIT_AND_POLICY_SPEC §1, §4), and the two guards
that read the audits (QC_AUDIT → BLOCKED / READY_FOR_APPROVAL)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from tubeforge_auditors.report import NOT_OVERRIDABLE, Verdict, finding, subject

from tubeforge.orchestrator import guards

ALL = ("CONTENT", "COPYRIGHT", "POLICY", "QUALITY", "THUMBNAIL")


def f(code: str, severity: str) -> dict[str, Any]:
    return finding(code, severity, "m", component="ASSET", agent="A16", evidence="e", remediation="r")  # type: ignore[arg-type]


def test_score_and_result() -> None:
    assert Verdict("COPYRIGHT", "s", []).result == "PASSED"
    warn = Verdict("THUMBNAIL", "s", [f("THUMBNAIL_READABILITY", "WARNING")], threshold=70)
    assert warn.score == 85 and warn.result == "WARNING"
    two = Verdict("THUMBNAIL", "s", [f("A", "WARNING"), f("B", "WARNING")], threshold=75)
    assert two.score == 70 and two.result == "FAILED" and not two.critical  # under the threshold
    crit = Verdict("COPYRIGHT", "s", [f("RIGHTS_MISSING", "CRITICAL")])
    assert crit.result == "FAILED" and crit.critical and crit.score == 60
    many = Verdict("COPYRIGHT", "s", [f("X", "CRITICAL")] * 4)
    assert many.score == 0
    assert Verdict("COPYRIGHT", "s", [f("NOTE", "INFO")]).result == "PASSED"


def test_overridable_follows_the_never_list() -> None:
    assert not f("RIGHTS_MISSING", "CRITICAL")["overridable"]
    assert not f("VOICE_CONSENT_MISSING", "CRITICAL")["overridable"]
    assert f("PAID_PROOF_MISSING", "WARNING")["overridable"]
    assert f("THUMBNAIL_MISLEADING", "CRITICAL")["overridable"]
    assert not f("NOTE", "INFO")["overridable"]
    assert {"IMPERSONATION", "THIRD_PARTY_VIDEO", "MUSIC_UNKNOWN"} <= NOT_OVERRIDABLE


def test_subject_changes_with_any_part() -> None:
    assert subject("A", "x", 1) == subject("A", "x", "1")
    assert subject("A", "x") != subject("A", "y") and len(subject("A")) == 64


def ctx(audits: list[dict[str, Any]], **extra: Any) -> Any:
    return SimpleNamespace(
        payload={"audits": audits, **extra}, rules=lambda: SimpleNamespace(min_originality_score=70)
    )


@pytest.mark.parametrize(
    ("audit", "blocks"),
    [
        ({"status": "FAILED", "critical": True}, True),
        ({"status": "FAILED", "critical": False}, True),  # a score under the threshold
        ({"status": "FAILED", "critical": False, "overridden": True}, False),
        ({"status": "WARNING"}, False),
        ({"status": "PASSED"}, False),
    ],
)
def test_any_failed_audit_not_overridden_blocks(audit: dict[str, Any], blocks: bool) -> None:
    assert (guards._critical(ctx([{"kind": "COPYRIGHT", **audit}])) is None) is blocks


def test_audits_pass_accepts_warnings_and_overrides_but_needs_all_five() -> None:
    ok = [{"kind": k, "status": "PASSED"} for k in ALL]
    ok[1] = {"kind": "COPYRIGHT", "status": "WARNING"}
    ok[3] = {"kind": "QUALITY", "status": "FAILED", "overridden": True}
    assert guards._audits_pass(ctx(ok, originality_score=80, caps_ok=True)) is None
    assert "missing" in str(guards._audits_pass(ctx(ok[:3], originality_score=80, caps_ok=True)))
    ok[0] = {"kind": "CONTENT", "status": "FAILED"}
    assert guards._audits_pass(ctx(ok, originality_score=80, caps_ok=True)) == "Not every audit passed."
