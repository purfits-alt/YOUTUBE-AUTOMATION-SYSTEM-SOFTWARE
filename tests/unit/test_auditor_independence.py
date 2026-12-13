"""Auditor independence, import-lint both ways (AUDIT_AND_POLICY_SPEC §5.1–5.2, Phase 11 step D).

The auditors judge the production agents' work, so neither side may reach into the other:
- production agents (``workers/tubeforge_agents``) import nothing from ``tubeforge_auditors``;
- the auditors import nothing from ``tubeforge_agents``;
- the API and the shared ``tubeforge`` package never import the auditors (jobs run them by name);
- only ``tubeforge_auditors/role.py`` switches to the ``tf_auditor`` database role.
Dynamic imports count too: the module name may not even appear as a string.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "workers" / "tubeforge_agents"
AUDITORS = ROOT / "workers" / "tubeforge_auditors"
API = ROOT / "apps" / "api" / "tubeforge"
WORKERS = ROOT / "workers" / "tubeforge_workers"
MEDIA = ROOT / "workers" / "tubeforge_media"


def _files(*dirs: Path) -> Iterator[Path]:
    for d in dirs:
        yield from sorted(d.rglob("*.py"))


def references(path: Path) -> set[str]:
    """Top-level packages a file imports, plus any string that names a module path."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            for word in ("tubeforge_agents", "tubeforge_auditors"):
                if word in node.value:
                    found.add(word)
    return found


def _offenders(forbidden: str, *dirs: Path) -> list[str]:
    return [p.relative_to(ROOT).as_posix() for p in _files(*dirs) if forbidden in references(p)]


def test_production_agents_import_nothing_from_the_auditors() -> None:
    assert _offenders("tubeforge_auditors", AGENTS, MEDIA) == []


def test_auditors_import_nothing_from_the_production_agents() -> None:
    assert _offenders("tubeforge_agents", AUDITORS) == []


def test_the_api_never_imports_the_auditors() -> None:
    assert _offenders("tubeforge_auditors", API) == []


def test_only_the_job_runner_starts_auditors() -> None:
    # The worker's job table may run auditor jobs by name; nothing else outside the package may.
    users = _offenders("tubeforge_auditors", API, AGENTS, MEDIA, WORKERS)
    assert users == ["workers/tubeforge_workers/maintenance.py"]


def test_only_the_auditor_package_switches_to_the_auditor_role() -> None:
    hits = [
        p.relative_to(ROOT).as_posix()
        for p in _files(API, AGENTS, AUDITORS, MEDIA, WORKERS)
        if "tf_auditor" in p.read_text(encoding="utf-8")
    ]
    assert hits == ["workers/tubeforge_auditors/role.py"]


def test_only_the_auditor_package_sets_the_writer_marker() -> None:
    # Where the role cannot be created (ADR-0040) the marker is the switch; only role.py may set it.
    hits = [
        p.relative_to(ROOT).as_posix()
        for p in _files(API, AGENTS, AUDITORS, MEDIA, WORKERS)
        if "tubeforge.writer" in p.read_text(encoding="utf-8")
    ]
    assert hits == ["workers/tubeforge_auditors/role.py"]


def test_reports_are_saved_only_through_the_auditor_role() -> None:
    for path in _files(AUDITORS):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        made = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "AuditReport"
        ]
        if made:
            assert "save_report(db, report)" in path.read_text(encoding="utf-8"), path.name


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import tubeforge_auditors.report", {"tubeforge_auditors"}),
        ("from tubeforge_agents.seo import x", {"tubeforge_agents"}),
        (
            "import importlib\nimportlib.import_module('tubeforge_auditors.a21_copyright')",
            {"importlib", "tubeforge_auditors"},
        ),
        ("from . import sibling", set()),
    ],
)
def test_the_lint_sees_every_kind_of_import(tmp_path: Path, source: str, expected: set[str]) -> None:
    f = tmp_path / "m.py"
    f.write_text(source, encoding="utf-8")
    assert references(f) == expected
