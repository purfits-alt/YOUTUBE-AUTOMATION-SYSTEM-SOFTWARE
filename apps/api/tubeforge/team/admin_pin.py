"""Only the owner's PC is an Admin PC (owner decision 2026-12-27, ADR-0055 amendment).

The Admin edition opens only with the owner's Admin key, whose fingerprint is pinned here (a
fingerprint is not a secret: it only names the key). A fresh Admin install by anyone else makes a
different key, so it stays locked; the owner's key comes back only with the owner's backup and key
file. Team member PCs (Team edition) never hold an Admin key and are not affected.

Honest limit: the code is public, so a programmer can change this file and build a separate copy.
That copy has nothing of the owner's (channels, keys, videos, team) and cannot open the owner's team
PCs, which accept only licences signed by the owner's key.
"""

from __future__ import annotations

import os
from typing import Final

from tubeforge.team.licence import fingerprint

#: The owner's Admin key (shown in Settings › Users and roles, sent by the owner 2026-12-27).
OWNER_ADMIN_KEYS: Final[frozenset[str]] = frozenset({"19F3-BF81-300C-2FE0"})

#: The test suites and the CI machines make throwaway Admin keys; only they set this.
TEST_SWITCH: Final = "TUBEFORGE_CI_UNPINNED"


def pinned() -> frozenset[str]:
    return frozenset() if os.environ.get(TEST_SWITCH) == "1" else OWNER_ADMIN_KEYS


def issuers() -> frozenset[str]:
    """Whose Admin licences open a new Admin PC (C3, D-18): only the owner's. CI may name a test key."""
    keys = pinned()
    if keys:
        return keys
    extra = os.environ.get("TUBEFORGE_CI_OWNER_KEYS", "")
    return frozenset(k.strip().upper() for k in extra.split(",") if k.strip())


def is_owner_key(public_key: bytes | None) -> bool:
    """The owner's own Admin PC (C1). Unpinned (tests, CI) every Admin key counts as the owner's."""
    keys = pinned()
    if not keys:
        return True
    return public_key is not None and fingerprint(public_key) in keys


def problem(public_key: bytes | None) -> tuple[str, str] | None:
    """Why this Admin-edition PC must stay locked, or None when it holds the owner's key."""
    keys = pinned()
    if not keys:
        return None
    if public_key is None:
        return (
            "NO_ADMIN_KEY",
            "This PC is not the owner's Admin PC. The owner's Admin PC is set up only by moving it here "
            "with the owner's backup and USB key file. A new, separate Admin PC opens with an Admin "
            "licence from the owner: paste it below. Team members install TubeForge as a team member "
            "PC and open it with the licence from their Admin.",
        )
    found = fingerprint(public_key)
    if found in keys:
        return None
    return (
        "NOT_THE_ADMIN_PC",
        f"This copy of TubeForge is not the owner's Admin PC (its Admin key is {found}). An Admin PC "
        "opens only with the owner's Admin key, which comes back with the owner's backup and key "
        "file, or with an Admin licence from the owner (paste it below). Team members install "
        "TubeForge as a team member PC.",
    )
