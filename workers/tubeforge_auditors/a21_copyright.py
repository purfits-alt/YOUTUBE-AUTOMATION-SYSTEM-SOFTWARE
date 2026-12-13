"""A21 — Copyright Auditor (AUDIT_AND_POLICY_SPEC §2.2). Deterministic; reads the database only.

What it looks at: every file in the final cut (the video, narration and music clips of the timeline the
final was rendered from), the final file itself (it may come back from an external editor), and the
chosen thumbnail. For each file, its rights record against the channel:

| Code | Severity | Overridable |
|---|---|---|
| RIGHTS_MISSING (no usable rights record) | CRITICAL | no |
| LICENCE_NONCOMMERCIAL / EDITORIAL_ONLY (monetised channel) | CRITICAL | no |
| ATTRIBUTION_MISSING (the credit is not in the description) | CRITICAL | no: add it |
| PAID_PROOF_MISSING (paid stock or a manual import without licence proof) | WARNING | yes |
| BLOCKED_LIBRARY_ITEM (external edit with a flagged library item, no proof) | CRITICAL | only with proof |
| VOICE_CONSENT_MISSING (cloned narration without a READY voice profile) | CRITICAL | no |
| TTS_VOICE_LICENCE (TTS voice not cleared for commercial use, monetised) | CRITICAL | no |
| MUSIC_UNKNOWN (music without a known licence) | CRITICAL | no |
| THIRD_PARTY_VIDEO (anything that points at a YouTube video) | CRITICAL | no |

The subject is the final file, the timeline version, the description and the thumbnail: a change to any
of them gives a new subject, so the audit runs again.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.db.models import (
    AssetRights,
    Channel,
    MediaAsset,
    RenderJob,
    SeoPackage,
    Thumbnail,
    TimelineVersion,
    VideoProject,
    VoiceProfile,
)
from tubeforge_auditors.report import Severity, Verdict, finding, subject

CODE = "A21_COPYRIGHT_AUDITOR"
BASES = frozenset(
    {
        "OWNER_CREATED", "SYSTEM_GENERATED", "CC0", "PUBLIC_DOMAIN", "CC_BY", "STOCK_FREE_LICENCE",
        "STOCK_PAID_LICENCE", "YOUTUBE_AUDIO_LIBRARY", "MODEL_OUTPUT",
    }
)  # fmt: skip
YOUTUBE_HOSTS = ("youtube.com", "youtu.be", "googlevideo.com")
PROOF_NEEDED = frozenset({"STOCK_PAID_API", "STOCK_MANUAL_IMPORT"})


@dataclass(frozen=True)
class Used:
    """One file the video uses, and where."""

    asset_id: uuid.UUID
    role: str  # video, narration, music, final, thumbnail


def _agent(asset: MediaAsset | None, role: str) -> str:
    if asset is not None and asset.origin in ("OWNER_UPLOAD", "OWNER_RECORDING"):
        return "OWNER"
    if asset is not None and asset.origin == "EXTERNAL_EDIT":
        return "EXTERNAL_EDIT"
    return {
        "video": "A13", "narration": "A15", "music": "A16", "final": "A16", "thumbnail": "A18"
    }.get(role, "A16")  # fmt: skip


def _component(role: str) -> str:
    return {"narration": "AUDIO", "music": "AUDIO", "thumbnail": "THUMBNAIL", "final": "VIDEO"}.get(
        role, "ASSET"
    )


def used_files(db: Session, project: VideoProject) -> tuple[list[Used], RenderJob | None]:
    """The files of the final video, in the order they are checked."""
    job = db.get(RenderJob, project.final_render_job_id) if project.final_render_job_id else None
    out: list[Used] = []
    if job is not None:
        version = db.get(TimelineVersion, job.timeline_version_id)
        tracks = (version.timeline or {}).get("tracks", []) if version else []
        lanes = {0: "video", 2: "narration", 3: "music"}
        for index, role in lanes.items():
            clips = tracks[index].get("clips", []) if index < len(tracks) else []
            for clip in clips:
                shots = (clip.get("shots") or []) if index == 0 else []  # gap G7: a scene's extra pictures
                for item in [clip, *shots]:
                    try:
                        out.append(Used(uuid.UUID(str(item["asset_id"])), role))
                    except (KeyError, ValueError, TypeError):
                        continue
        if job.output_asset_id is not None:
            out.append(Used(job.output_asset_id, "final"))
    if project.selected_thumbnail_id is not None:
        thumb = db.get(Thumbnail, project.selected_thumbnail_id)
        if thumb is not None:
            out.append(Used(thumb.asset_id, "thumbnail"))
    return list(dict.fromkeys(out)), job


def _latest_description(db: Session, project_id: uuid.UUID) -> tuple[str, str]:
    row = db.scalars(
        select(SeoPackage).where(SeoPackage.project_id == project_id).order_by(SeoPackage.version.desc())
    ).first()
    return (row.description, row.content_sha256) if row else ("", "")


def _youtube(*texts: str | None) -> bool:
    return any(t and any(h in t.lower() for h in YOUTUBE_HOSTS) for t in texts)


class _Findings:
    """Collects findings about the files, naming the file and the agent responsible for it."""

    def __init__(self, assets: dict[uuid.UUID, MediaAsset]) -> None:
        self.assets = assets
        self.items: list[dict[str, Any]] = []

    def add(self, code: str, severity: Severity, message: str, u: Used, evidence: str, fix: str) -> None:
        self.items.append(
            finding(
                code,
                severity,
                message,
                component=_component(u.role),
                agent=_agent(self.assets.get(u.asset_id), u.role),
                evidence=f"{u.role} file {u.asset_id}: {evidence}",
                remediation=fix,
            )
        )

    def has(self, code: str) -> bool:
        return any(f["code"] == code for f in self.items)


def _usable(a: MediaAsset | None) -> bool:
    return a is not None and a.deleted_at is None and not a.quarantined and a.retention_class != "SENSITIVE"


def _consent_ok(db: Session, lineage: dict[str, Any]) -> bool:
    try:
        profile = db.get(VoiceProfile, uuid.UUID(str(lineage.get("voice_profile_id"))))
    except ValueError:
        return False
    return profile is not None and profile.state == "READY" and profile.deleted_at is None


def _check_file(
    db: Session, out: _Findings, u: Used, a: MediaAsset, r: AssetRights, *, monetised: bool, description: str
) -> None:
    lineage = r.lineage or {}
    voice = a.origin in ("TTS", "VOICE_CLONE")
    flagged = a.origin == "EXTERNAL_EDIT" and bool(lineage.get("flagged_items"))
    if _youtube(r.source_url, r.source_provider, r.licence_url) or "YOUTUBE" in a.origin.upper():
        out.add(
            "THIRD_PARTY_VIDEO", "CRITICAL", "A file points at a YouTube video; TubeForge never uses those.",
            u, r.source_url or a.origin, "Remove the file.",
        )  # fmt: skip
    if monetised and r.editorial_only:
        out.add(
            "EDITORIAL_ONLY", "CRITICAL", "An editorial-only file cannot be used on a monetised channel.",
            u, r.licence_name, "Replace it with a file cleared for commercial use.",
        )  # fmt: skip
    elif monetised and not r.commercial_use_allowed:
        code = "LICENCE_NONCOMMERCIAL"
        if voice or flagged:
            code = "TTS_VOICE_LICENCE" if voice else "BLOCKED_LIBRARY_ITEM"
        out.add(
            code, "CRITICAL", "A file is not cleared for commercial use on a monetised channel.",
            u, r.licence_name, "Replace it with a file whose licence allows commercial use.",
        )  # fmt: skip
    elif monetised and voice and lineage.get("commercial_use") not in (None, "OK"):
        out.add(
            "TTS_VOICE_LICENCE", "CRITICAL", "The voice is not confirmed for commercial use.", u,
            f"voice {lineage.get('voice_id')}: {lineage.get('commercial_use')}",
            "Narrate with a voice cleared for commercial use, or record it yourself.",
        )  # fmt: skip
    if (a.origin == "VOICE_CLONE" or lineage.get("voice_source") == "owner_clone") and not _consent_ok(
        db, lineage
    ):
        out.add(
            "VOICE_CONSENT_MISSING", "CRITICAL", "Cloned narration without your recorded consent.", u,
            f"voice profile {lineage.get('voice_profile_id')}",
            "Narrate these scenes again with a licensed voice or your own recording.",
        )  # fmt: skip
    if u.role == "music" and (r.rights_basis not in BASES or not (r.licence_name or "").strip()):
        out.add(
            "MUSIC_UNKNOWN", "CRITICAL", "The music's licence is unknown.", u, r.rights_basis,
            "Choose a track from the music library with a licence.",
        )  # fmt: skip
    credit = (r.attribution_text or "").strip()
    if r.attribution_required and (not credit or credit not in description):
        out.add(
            "ATTRIBUTION_MISSING", "CRITICAL", "A credit the licence requires is not in the description.", u,
            credit or "no credit text recorded",
            "Write the description again (TubeForge adds the credits) or add the credit yourself.",
        )  # fmt: skip
    if (a.origin in PROOF_NEEDED or r.rights_basis == "STOCK_PAID_LICENCE") and r.proof_asset_id is None:
        out.add(
            "PAID_PROOF_MISSING", "WARNING", "A paid or manually imported file has no licence proof.", u,
            r.licence_name, "Add the licence proof in the Asset Library.",
        )  # fmt: skip
    if flagged and monetised and r.proof_asset_id is None and not out.has("BLOCKED_LIBRARY_ITEM"):
        out.add(
            "BLOCKED_LIBRARY_ITEM", "CRITICAL", "The edit uses a library item that needs proof.", u,
            "; ".join(map(str, lineage.get("flagged_items", []))),
            "Export again without it, or bring it back with the licence proof.",
        )  # fmt: skip


def audit(db: Session, project: VideoProject) -> tuple[Verdict, dict[str, Any]]:
    channel = db.get_one(Channel, project.channel_id)
    monetised = bool(channel.is_monetised)
    files, job = used_files(db, project)
    ids = {u.asset_id for u in files}
    assets = {a.id: a for a in db.scalars(select(MediaAsset).where(MediaAsset.id.in_(ids)))} if ids else {}
    rights = (
        {r.asset_id: r for r in db.scalars(select(AssetRights).where(AssetRights.asset_id.in_(ids)))}
        if ids
        else {}
    )
    description, seo_sha = _latest_description(db, project.id)
    out = _Findings(assets)
    if job is None:
        out.items.append(
            finding(
                "RIGHTS_MISSING", "CRITICAL", "There is no final video to check.", component="VIDEO",
                agent="A16", evidence=f"project {project.id}", remediation="Render the final video again.",
            )
        )  # fmt: skip
    for u in files:
        a, r = assets.get(u.asset_id), rights.get(u.asset_id)
        if a is None or r is None or not _usable(a):
            out.add(
                "RIGHTS_MISSING", "CRITICAL", "A file has no usable rights record.", u,
                "missing, deleted, quarantined or without a rights record",
                "Replace the file with one that has a rights record.",
            )  # fmt: skip
            continue
        _check_file(db, out, u, a, r, monetised=monetised, description=description)
    final = assets.get(job.output_asset_id) if job and job.output_asset_id else None
    thumbs = [assets[u.asset_id].sha256 for u in files if u.role == "thumbnail" and u.asset_id in assets]
    render_sha, thumb_sha = (final.sha256 if final else ""), (thumbs[0] if thumbs else "")
    subj = subject("COPYRIGHT", render_sha, job.timeline_version_id if job else "", seo_sha, thumb_sha)
    inputs = {
        "project_id": str(project.id),
        "monetised": monetised,
        "files": len(files),
        "render_sha256": render_sha,
        "seo_sha256": seo_sha,
        "thumbnail_sha256": thumb_sha,
    }
    return Verdict("COPYRIGHT", subj, out.items), inputs
