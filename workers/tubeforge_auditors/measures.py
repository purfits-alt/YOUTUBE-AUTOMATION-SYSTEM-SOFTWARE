"""What the content and policy audits measure about a finished video (AUDIT_AND_POLICY_SPEC §2.1, §2.3).

Everything is read from the database: the timeline the final video was rendered from, the locked script,
the storyboard and the owner's value-add. Nothing is changed here.

**Originality score (0–100)** = 30 × value-add (0–1) + 20 × voice factor (owner recording 1.0, the owner's
clone 0.8, TTS 0.4, none 0) + 20 × (1 − highest similarity to the channel's last 20 scripts)
+ 15 × (1 − template reuse) + 15 × (1 − stock runtime above 60 %, scaled to 0 at 100 %).

- **Template reuse:** the share of the video's scenes that repeat a drawn template already used earlier in
  the same video (10 scenes on one template → 0.9; 10 different templates → 0).
- **Stock share:** the share of the picture's runtime that comes from stock or CC0 imports.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.content import similarity
from tubeforge.db.models import (
    MediaAsset,
    OwnerValueAdd,
    RenderJob,
    Scene,
    ScriptVersion,
    Storyboard,
    TimelineVersion,
    VideoProject,
)

CATALOGUE_SIZE = 20
STOCK_ORIGINS = frozenset({"STOCK_FREE_API", "STOCK_PAID_API", "STOCK_MANUAL_IMPORT", "CC0_IMPORT"})
VOICE_FACTORS = {"OWNER_RECORDING": 1.0, "VOICE_CLONE": 0.8, "TTS": 0.4}
VOICE_NAMES = {"OWNER_RECORDING": "OWNER", "VOICE_CLONE": "CLONE", "TTS": "TTS"}
STOCK_FREE_SHARE = 0.60


@dataclass(frozen=True)
class Measures:
    value_add: float  # 0–100, OwnerValueAdd.score
    voice: str  # OWNER | CLONE | TTS | NONE: the voice heard for most of the narration
    voice_factor: float
    narration_s: float
    runtime_s: float
    stock_share: float
    template_reuse: float
    scenes: int
    max_similarity: float
    similar_title: str | None
    similarity_method: str
    script_version_id: uuid.UUID | None
    script_text: str
    script_body: dict[str, Any] = field(default_factory=dict)

    @property
    def originality(self) -> float:
        stock_over = max(0.0, self.stock_share - STOCK_FREE_SHARE) / (1 - STOCK_FREE_SHARE)
        score = (
            30 * min(1.0, self.value_add / 100)
            + 20 * self.voice_factor
            + 20 * (1 - min(1.0, self.max_similarity))
            + 15 * (1 - self.template_reuse)
            + 15 * (1 - min(1.0, stock_over))
        )
        return round(max(0.0, min(100.0, score)), 1)

    def features(self) -> dict[str, Any]:
        """The channel-level features the A22 classifier reads (AGENT_PROMPTS A22)."""
        return {
            "owner_value_add_score": round(self.value_add),
            "voice": self.voice,
            "template_reuse": round(self.template_reuse, 2),
            "stock_share": round(self.stock_share, 2),
            "similarity_last20": round(self.max_similarity, 2),
            "narration_s": round(self.narration_s),
            "runtime_s": round(self.runtime_s),
            "scenes": self.scenes,
        }


def _clips(timeline: dict[str, Any], lane: int) -> list[dict[str, Any]]:
    tracks = timeline.get("tracks", [])
    return list(tracks[lane].get("clips", [])) if lane < len(tracks) else []


def _assets(db: Session, clips: list[dict[str, Any]]) -> dict[str, MediaAsset]:
    ids: list[uuid.UUID] = []
    for clip in clips:
        try:
            ids.append(uuid.UUID(str(clip["asset_id"])))
        except (KeyError, ValueError):
            continue
    rows = db.scalars(select(MediaAsset).where(MediaAsset.id.in_(ids))).all() if ids else []
    return {str(a.id): a for a in rows}


def _seconds(clip: dict[str, Any]) -> float:
    try:
        return max(0.0, float(clip.get("duration_s", 0)))
    except (TypeError, ValueError):
        return 0.0


def _shown(clip: dict[str, Any]) -> list[tuple[str, float]]:
    """(asset id, seconds on screen) for a scene clip and each of its shots (gap G7)."""
    length = _seconds(clip)
    marks: list[tuple[str, float]] = [(str(clip.get("asset_id")), 0.0)]
    for shot in clip.get("shots") or []:
        try:
            at = float(shot.get("at_s", 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if 0 < at < length:
            marks.append((str(shot.get("asset_id")), at))
    marks.sort(key=lambda m: m[1])
    ends = [m[1] for m in marks[1:]] + [length]
    return [(a, max(0.0, end - at)) for (a, at), end in zip(marks, ends, strict=True)]


def _voice(narration: list[dict[str, Any]], assets: dict[str, MediaAsset]) -> tuple[str, float, float]:
    by_origin: dict[str, float] = {}
    for clip in narration:
        asset = assets.get(str(clip.get("asset_id")))
        key = asset.origin if asset else "UNKNOWN"
        by_origin[key] = by_origin.get(key, 0.0) + _seconds(clip)
    total = sum(by_origin.values())
    if total <= 0:
        return "NONE", 0.0, 0.0
    factor = sum(VOICE_FACTORS.get(o, 0.0) * s for o, s in by_origin.items()) / total
    main = max(by_origin, key=lambda o: by_origin[o])
    return VOICE_NAMES.get(main, "NONE"), round(factor, 3), total


def _template_reuse(db: Session, project_id: uuid.UUID) -> tuple[float, int]:
    board = db.scalars(
        select(Storyboard).where(Storyboard.project_id == project_id).order_by(Storyboard.version.desc())
    ).first()
    if board is None:
        return 0.0, 0
    templates = db.scalars(select(Scene.template_id).where(Scene.storyboard_id == board.id)).all()
    if not templates:
        return 0.0, 0
    used = [t for t in templates if t]
    return (len(used) - len(set(used))) / len(templates), len(templates)


def _script(db: Session, project: VideoProject) -> ScriptVersion | None:
    if project.locked_script_version_id is None:
        return None
    return db.get(ScriptVersion, project.locked_script_version_id)


def _catalogue(db: Session, project: VideoProject) -> list[tuple[str, str]]:
    """The channel's last 20 other videos with a locked script: (title, script text)."""
    rows = db.execute(
        select(VideoProject.working_title, ScriptVersion.plain_text)
        .join(ScriptVersion, ScriptVersion.id == VideoProject.locked_script_version_id)
        .where(
            VideoProject.channel_id == project.channel_id,
            VideoProject.id != project.id,
            VideoProject.deleted_at.is_(None),
        )
        .order_by(VideoProject.created_at.desc())
        .limit(CATALOGUE_SIZE)
    ).all()
    return [(str(r[0]), str(r[1] or "")) for r in rows]


def measure(db: Session, project: VideoProject) -> Measures:
    job = db.get(RenderJob, project.final_render_job_id) if project.final_render_job_id else None
    version = db.get(TimelineVersion, job.timeline_version_id) if job else None
    timeline = (version.timeline or {}) if version else {}
    picture, narration = _clips(timeline, 0), _clips(timeline, 2)
    shown = [part for c in picture for part in _shown(c)]
    assets = _assets(db, [{"asset_id": a} for a, _s in shown] + narration)
    runtime = sum(_seconds(c) for c in picture)
    stock = sum(
        seconds
        for asset_id, seconds in shown
        if (a := assets.get(str(asset_id))) is not None and a.origin in STOCK_ORIGINS
    )
    voice, factor, spoken = _voice(narration, assets)
    reuse, scenes = _template_reuse(db, project.id)
    value = db.get(OwnerValueAdd, project.id)
    script = _script(db, project)
    text = script.plain_text if script else ""
    others = _catalogue(db, project)
    sim = similarity.get_similarity()
    near = similarity.nearest(text, [t for _, t in others], sim) if text and others else None
    return Measures(
        value_add=float(value.score if value else Decimal(0)),
        voice=voice,
        voice_factor=factor,
        narration_s=spoken,
        runtime_s=runtime,
        stock_share=stock / runtime if runtime > 0 else 0.0,
        template_reuse=reuse,
        scenes=scenes,
        max_similarity=near.score if near else 0.0,
        similar_title=others[near.index][0] if near and near.index is not None else None,
        similarity_method=sim.method,
        script_version_id=script.id if script else None,
        script_text=text,
        script_body=dict(script.body or {}) if script else {},
    )
