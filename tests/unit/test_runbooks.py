"""Phase 16 runbooks (docs/runbooks): complete, and every app label they quote is a real one."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNBOOKS = ROOT / "docs" / "runbooks"
# Runbook section headings and Windows' own labels: bold, but not TubeForge screen text.
NOT_APP_TEXT = {
    "What you see", "Why", "What to do", "Why and what to do", "When", "When to use it",
    "What you need", "To start again", "Restore on the same PC", "what you see", "what to do",
    "Safety rules that never change", "What you see** on the **Upload Manager", "Smaller switches",
}  # fmt: skip
TOPICS = ["reauth", "quota", "failed-upload", "provider-limit", "disk-full", "emergency-stop", "restore"]


def _app_text() -> str:
    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, str):
            found.append(node)

    walk(json.loads((ROOT / "apps" / "web" / "src" / "i18n" / "en.json").read_text(encoding="utf-8")))
    return "\n".join(found)


def test_the_seven_roadmap_runbooks_exist_and_the_index_lists_them() -> None:
    # IMPLEMENTATION_ROADMAP Phase 16 task 2: re-auth, quota exhaustion, failed upload, provider limit,
    # disk full, emergency stop, restore.
    index = (RUNBOOKS / "README.md").read_text(encoding="utf-8")
    for number, topic in enumerate(TOPICS, start=1):
        name = f"{number:02d}-{topic}.md"
        assert (RUNBOOKS / name).is_file(), name
        assert f"({name})" in index, name
        assert (RUNBOOKS / name).read_text(encoding="utf-8").startswith(f"# {number}. "), name


def test_every_screen_label_a_runbook_quotes_is_in_the_app() -> None:
    app = _app_text()
    missing = []
    for path in sorted(RUNBOOKS.glob("*.md")):
        for bold in re.findall(r"\*\*(.+?)\*\*", path.read_text(encoding="utf-8")):
            if bold in NOT_APP_TEXT or bold.endswith(":"):
                continue
            missing += [f"{path.name}: {part}" for part in map(str.strip, bold.split("›")) if part not in app]
    assert not missing, missing
