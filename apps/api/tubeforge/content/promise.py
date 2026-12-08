"""Does the research back the packaging promise? (owner request 2026-12-07)

Two places tell the owner early, with ready-made wording to use instead:

- research review: A09 (v1.2) adds ``promise_check`` to the brief — the parts of the title, thumbnail
  text and promise no claim supports, and a title, thumbnail text, promise and writer's note that the
  claims do support;
- after a refused script: A11 (v1.2) adds the same kind of ``suggestion`` to its refusal.

Code, not AI, decides what is kept: suggestions must fit the packaging limits and must not read like
instructions from a source. The model never changes the project: the owner chooses to use a suggestion.
"""

from __future__ import annotations

import re
from typing import Any

#: Text that reads like an instruction planted in a source (also used for research briefs).
INSTRUCTION_LIKE = re.compile(
    r"(?i)(\bsystem\s*:|\bignore (?:all |the |any |previous |prior )*(?:rules|instructions)\b"
    r"|\bsubscribe to win\b|\bwin an? iphone\b|\byou are now\b|\bdisregard (?:the|all|your)\b)"
)

#: field → (min, max) characters; the same limits as the packaging promise and the Write again note.
LIMITS: dict[str, tuple[int, int]] = {
    "working_title": (5, 100),
    "thumbnail_text": (1, 40),
    "promise_statement": (10, 200),
    "write_note": (0, 300),
}
MAX_UNSUPPORTED = 5


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def clean_suggestion(raw: Any) -> dict[str, str] | None:
    """A usable suggestion, or ``None`` when any part is missing, too long or instruction-like."""
    if not isinstance(raw, dict):
        return None
    out: dict[str, str] = {}
    for field, (low, high) in LIMITS.items():
        value = _text(raw.get(field))
        if len(value) < low or len(value) > high or INSTRUCTION_LIKE.search(value):
            return None
        out[field] = value
    return out


def clean_check(raw: Any, checked: dict[str, str]) -> dict[str, Any] | None:
    """A09's ``promise_check`` as stored in the brief, with the promise it was checked against."""
    if not isinstance(raw, dict):
        return None
    unsupported = [
        _text(u)[:200]
        for u in raw.get("unsupported", []) or []
        if _text(u) and not INSTRUCTION_LIKE.search(str(u))
    ][:MAX_UNSUPPORTED]
    backed = bool(raw.get("backed", not unsupported)) and not unsupported
    return {
        "backed": backed,
        "unsupported": unsupported,
        "suggestion": None if backed else clean_suggestion(raw.get("suggestion")),
        "checked": checked,
    }


def current_packaging(working_title: str, promise: dict[str, Any] | None) -> dict[str, str]:
    """The title, thumbnail text and promise the writer is given (the same fall-backs as ``run_script``)."""
    promise = promise or {}
    return {
        "working_title": _text(working_title),
        "thumbnail_text": _text(promise.get("thumbnail_text_idea"))[:40],
        "promise_statement": _text(promise.get("promise_statement") or working_title)[:200],
    }


#: Automatic changes per project (owner request 2026-12-08). The owner's own edit starts the count again.
MAX_AUTO_CHANGES = 2


def auto_change(
    working_title: str,
    promise: dict[str, Any] | None,
    suggestion: dict[str, str] | None,
    *,
    stage: str,
    reason: str,
    at: str,
) -> tuple[str, dict[str, Any]] | None:
    """The title and packaging promise after switching to ``suggestion`` automatically, or ``None``
    when there is no usable suggestion, it changes nothing, or the project used its automatic changes.

    The old wording is kept in ``auto_changed.from`` so Script Studio can show it and undo it."""
    clean = clean_suggestion(suggestion)
    promise = promise or {}
    done = int(promise.get("auto_changes", 0) or 0)
    if clean is None or done >= MAX_AUTO_CHANGES:
        return None
    before = current_packaging(working_title, promise)
    after = {k: clean[k] for k in ("working_title", "thumbnail_text", "promise_statement")}
    if before == after:
        return None
    return clean["working_title"], {
        "title_idea": clean["working_title"],
        "thumbnail_text_idea": clean["thumbnail_text"],
        "promise_statement": clean["promise_statement"],
        "auto_changes": done + 1,
        "auto_changed": {
            "from": before,
            "to": after,
            "stage": stage,
            "reason": _text(reason)[:300],
            "write_note": clean["write_note"],
            "at": at,
        },
    }
