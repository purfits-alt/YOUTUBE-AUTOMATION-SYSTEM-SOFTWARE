"""Permission codes and role grants (OAUTH_SECURITY §3, BACKEND_SPECIFICATION §4 "Perm").

The seed migrations store a frozen copy of these lists (0003, and 0044 for the team roles of
ADR-0055); tests assert they match.

Team roles (Phase 15T step T1, TEAM_ROLES_PLAN §2, owner's choice 2026-12-26):
- **OWNER** is the Admin: every permission and every channel.
- **EDITOR**, **AUTHOR** and **SUBSCRIBER** work only on the channels given to them
  (``user_channels``; enforced for every database read by :mod:`tubeforge.auth.scope`).
  - An Editor approves and publishes on their channels.
  - An Author makes videos and sends them to an Editor or the Admin for the publish decision.
  - A Subscriber/Worker makes videos on the channels given to them, and cannot add channels.
- Admin only: settings and users, provider keys and budgets, kill switches, clearing Emergency Stop,
  the security pages, overriding audits, paid stock, the voice clone (ADR-0019) and the channel mode.
- REVIEWER and VIEWER are kept from Phase 3 and are not offered when adding a user.
"""

from __future__ import annotations

from typing import Final

PERMISSIONS: Final[dict[str, str]] = {
    "dashboard.view": "View dashboards and search",
    "channel.view": "View channels",
    "channel.manage": "Create and edit channels, onboarding",
    "channel.mode": "Change operating mode and Private-only mode (owner)",
    "oauth.manage": "Connect or disconnect YouTube (OAuth)",
    "strategy.view": "View channel blueprints",
    "strategy.manage": "Edit and approve blueprints",
    "research.view": "View research, niches, trends",
    "research.run": "Run discovery and trend scans",
    "research.lookup": "Look up one public channel or video",
    "content.view": "View ideas, projects, scripts, storyboards",
    "content.edit": "Edit scripts, storyboards, timelines, metadata",
    "content.approve": "Approve research, script and cut gates",
    "project.cancel": "Cancel a project",
    "asset.view": "View assets",
    "asset.edit": "Upload assets, set rights",
    "stock.search": "Search free stock providers",
    "stock.import": "Import stock media",
    "stock.purchase": "Buy paid stock (owner)",
    "voice.view": "View voice configuration",
    "voice.profile": "Manage own voice profiles (owner)",
    "render.run": "Start, cancel and retry renders",
    "upload.view": "View uploads and schedule",
    "upload.execute": "Run uploads",
    "publish.decide": "Approve publish, privacy, made-for-kids (owner)",
    "approval.view": "View approvals",
    "audit.view": "View audit reports",
    "audit.override": "Override audits (owner)",
    "analytics.view": "View analytics",
    "comments.moderate": "Moderate comments",
    "agents.view": "View agents and runs",
    "agents.manage": "Configure agents",
    "providers.view": "View providers and usage",
    "providers.manage": "Enable providers, set limits and credentials",
    "providers.paid": "Activate paid providers, budgets (owner)",
    "emergency.activate": "Press Emergency Stop",
    "emergency.clear": "Clear Emergency Stop (owner)",
    "publishing.control": "Publishing kill switch",
    "controls.manage": "Kill switches",
    "settings.manage": "Settings, users, roles, backups",
    "security.view": "Audit log, security events, posture (owner)",
}

_VIEW = {
    "dashboard.view",
    "channel.view",
    "strategy.view",
    "research.view",
    "content.view",
    "asset.view",
    "upload.view",
    "approval.view",
    "audit.view",
    "analytics.view",
    "agents.view",
    "providers.view",
    "voice.view",
}

#: Making videos: discovery, ideas, scripts, storyboards, pictures, voice-over, the cut and renders.
_MAKE = {
    "content.edit",
    "content.approve",  # the research, script and cut gates of their own videos
    "asset.edit",
    "research.run",
    "research.lookup",
    "stock.search",
    "stock.import",
    "render.run",
    "emergency.activate",
}

ROLE_PERMISSIONS: Final[dict[str, frozenset[str]]] = {
    "OWNER": frozenset(PERMISSIONS),
    "EDITOR": frozenset(
        _VIEW
        | _MAKE
        | {
            "project.cancel",
            "channel.manage",
            "strategy.manage",
            "oauth.manage",
            "comments.moderate",
            "upload.execute",
            "publish.decide",
        }
    ),
    "AUTHOR": frozenset(
        _VIEW | _MAKE | {"project.cancel", "channel.manage", "strategy.manage", "oauth.manage"}
    ),
    "SUBSCRIBER": frozenset(_VIEW | _MAKE),
    # "Approve gates (if delegated)" is granted per user later, not by default.
    "REVIEWER": frozenset(_VIEW | {"emergency.activate"}),
    "VIEWER": frozenset(_VIEW),
}

#: On a worker PC (Team edition, Phase 15T T2) the licence holder also looks after that PC
#: (TEAM_ROLES_PLAN §2 "own PC"): an Editor its provider keys, settings and backups; everyone may clear
#: an Emergency Stop they pressed there, since no Admin sits at that PC.
OWN_PC: Final[dict[str, frozenset[str]]] = {
    "EDITOR": frozenset({"emergency.clear", "providers.manage", "settings.manage"}),
    # D-17 (owner, 2026-12-27): everyone enters their own free AI keys, from their own Gmail, on their
    # own PC. Paid providers and budgets stay Admin-PC-only (providers.paid below).
    "AUTHOR": frozenset({"emergency.clear", "providers.manage"}),
    "SUBSCRIBER": frozenset({"emergency.clear", "providers.manage"}),
}

#: Never on a worker PC, whatever its database says (ADR-0055: "the server refuses admin actions").
ADMIN_PC_ONLY: Final[frozenset[str]] = frozenset(
    {
        "audit.override",
        "channel.mode",
        "providers.paid",
        "security.view",
        "voice.profile",  # the voice clone stays the owner's (ADR-0019)
        "stock.purchase",
        "controls.manage",
        "publishing.control",
        "agents.manage",
    }
)


def team_pc_permissions(role: str) -> frozenset[str]:
    """What the licence holder of a worker PC may do there."""
    return (ROLE_PERMISSIONS[role] | OWN_PC[role]) - ADMIN_PC_ONLY


#: The roles the Admin can give when adding a user (TEAM_ROLES_PLAN §2).
TEAM_ROLES: Final[tuple[str, ...]] = ("EDITOR", "AUTHOR", "SUBSCRIBER")

ROLE_DESCRIPTIONS: Final[dict[str, str]] = {
    "OWNER": "Admin: all permissions and every channel",
    "EDITOR": "Makes videos, approves and publishes them on the channels given to them",
    "AUTHOR": "Makes videos and adds channels; an Editor or the Admin decides on publishing",
    "SUBSCRIBER": "Makes videos on the channels given to them",
    "REVIEWER": "Reviews and comments; may be delegated gate approvals",
    "VIEWER": "Read-only",
}
