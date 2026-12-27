# ruff: noqa: E501  (the rule table is one mood per line)
"""Automatic sound choice (Phase 15S step S4, owner request 2026-12-26).

- **A sound style per channel** (``channels.sound_style``): ``{mood, ambience: [sound ids ≤ 3],
  scene_sounds}``. TubeForge suggests one from the channel's blueprint (niche, tone, positioning,
  pillars) with **local keyword rules** (:func:`suggest_style`); the owner accepts or changes it. No
  AI step is used here; any later AI step must go through the AI Provider Gateway.
- **Per video, at assembly** (:func:`auto_sounds`): when the channel has a sound style and the video
  has no music / no layers chosen yet, TubeForge picks them:
  - the music bed: a TubeForge bed of the style's mood (reused from the library, or made);
  - the style's ambience under the whole video;
  - with ``scene_sounds``, one sound per scene from the scene's own words (rain, forest, sea,
    night, fire …; :func:`tubeforge_media.ambience.suggest`), joined into one layer per sound.
  The choice is saved on the video (marked ``auto``), so the owner sees it in the sound studio and
  can change any of it. A channel without a sound style is left exactly as before (no music unless
  the owner chooses one).
- Every sound TubeForge makes is SYSTEM_GENERATED (commercial use OK) with a rights record.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_media.ambience import SOUNDS, suggest
from tubeforge_media.music import MOODS, wav_seconds

from tubeforge.assets import Rights, add_asset
from tubeforge.content.timeline import MAX_AMBIENCE_LAYERS
from tubeforge.db.models import AssetRights, Channel, ChannelStrategy, MediaAsset, Scene, VideoProject

MAX_STYLE_AMBIENCE = 3
SCENE_VOLUME_DB = -6.0
WHOLE_VOLUME_DB = -9.0
MUSIC_VOLUME_DB = -18.0

#: Words of a niche or tone → mood, first match wins (most specific first).
MOOD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("FEAR_HORROR", ("horror", "scary", "creepy", "ghost", "haunted", "paranormal", "nightmare")),
    ("SUSPENSE", ("true crime", "crime", "unsolved", "thriller", "detective", "suspense")),
    ("MYSTERY", ("mystery", "mysteries", "unexplained", "conspiracy", "secrets", "ancient")),
    ("RELAXING", ("meditation", "sleep", "relax", "relaxing", "yoga", "asmr", "mindful")),
    ("EPIC", ("history", "war", "battle", "empire", "epic", "legend", "mythology")),
    ("TECH", ("tech", "technology", "ai", "software", "coding", "gadget", "gadgets", "computer", "crypto")),
    ("LUXURY", ("luxury", "rich", "wealth", "fashion", "cars", "real estate")),
    ("MOTIVATIONAL", ("motivation", "motivational", "self improvement", "success", "fitness", "business", "finance", "money")),
    ("ACTION", ("action", "gaming", "sports", "extreme", "racing")),
    ("PLAYFUL", ("kids", "funny", "comedy", "pets", "cartoon", "fun")),
    ("ROMANTIC", ("romance", "romantic", "love", "wedding", "relationships")),
    ("SAD", ("sad", "emotional", "tragic", "grief")),
    ("HAPPY", ("cooking", "food", "recipes", "travel vlog", "happy", "lifestyle", "diy", "crafts")),
    ("INSPIRING", ("travel", "science", "space", "inspiring", "education", "explained", "facts")),
    ("CALM_DOCUMENTARY", ("nature", "wildlife", "animals", "documentary", "ocean", "planet")),
    ("NEUTRAL", ("news", "review", "reviews", "tutorial", "how to")),
)  # fmt: skip
assert {m for m, _ in MOOD_RULES} <= set(MOODS)


def _has(text: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def _mood(text: str) -> str | None:
    low = text.lower()
    return next((m for m, words in MOOD_RULES if any(_has(low, w) for w in words)), None)


def suggest_style(*texts: str) -> dict[str, Any]:
    """A sound style from a channel's words (local rules only, deterministic).

    ``texts`` go from the most telling to the least (the niche, then the tone, then the rest): the
    first one with a match decides the mood, so a word in a channel's name cannot outvote its niche.
    """
    mood = next((m for t in texts if (m := _mood(t)) is not None), "CALM_DOCUMENTARY")
    return {"mood": mood, "ambience": suggest(" ".join(texts))[:MAX_STYLE_AMBIENCE], "scene_sounds": True}


def channel_text(db: Session, channel: Channel) -> list[str]:
    """The words that describe a channel, most telling first: its latest blueprint's niche, its tone,
    then its pillars, description and positioning, and the channel's name."""
    strategy = db.scalars(
        select(ChannelStrategy)
        .where(ChannelStrategy.channel_id == channel.id)
        .order_by(ChannelStrategy.approved_at.desc().nulls_last(), ChannelStrategy.version.desc())
        .limit(1)
    ).first()
    bp = strategy.blueprint if strategy is not None else {}
    pillars = [str(p.get("name") or p) if isinstance(p, dict) else str(p) for p in bp.get("pillars") or []]
    words = [
        str((bp.get("niche") or {}).get("name") or ""),
        " ".join(str(t) for t in (bp.get("brand") or {}).get("tone") or []),
        " ".join(pillars),
        str(bp.get("description") or "")[:600],
        str(bp.get("positioning") or "")[:400],
        channel.name,
    ]
    return [w for w in words if w]


def _library_sound(db: Session, kind: str, key: str, value: str) -> MediaAsset | None:
    """A TubeForge-made sound already in the library (newest first)."""
    return db.scalars(
        select(MediaAsset)
        .join(AssetRights, AssetRights.asset_id == MediaAsset.id)
        .where(
            MediaAsset.kind == kind,
            MediaAsset.deleted_at.is_(None),
            MediaAsset.quarantined.is_(False),
            AssetRights.rights_basis == "SYSTEM_GENERATED",
            AssetRights.lineage[key].astext == value,
        )
        .order_by(MediaAsset.created_at.desc())
        .limit(1)
    ).first()


def _seed() -> int:
    return int(datetime.now(UTC).timestamp()) % 1000


def music_bed(db: Session, data_dir: Path, mood: str) -> MediaAsset:
    """A TubeForge bed of this mood: from the library, or made now."""
    found = _library_sound(db, "AUDIO_MUSIC", "mood", mood)
    if found is not None:
        return found
    from tubeforge_media.music import bed

    data = bed(mood, 120, seed=_seed())
    return add_asset(
        db, data_dir, data, mime_type="audio/wav", kind="AUDIO_MUSIC", origin="PROCEDURAL",
        rights=Rights(
            basis="SYSTEM_GENERATED", licence_name="Made by TubeForge (original music bed)",
            commercial_use_allowed=True,
            lineage={"title": f"{MOODS[mood].label} bed", "mood": mood, "variation": 1,
                     "music_source": "TUBEFORGE", "generator": "tubeforge_media.music v2"},
        ),
        created_by=("SYSTEM", "tubeforge_agents.sound_style"), duration_s=wav_seconds(data),
    )  # fmt: skip


def ambience_sound(db: Session, data_dir: Path, sound: str) -> MediaAsset:
    """A TubeForge sound of this kind: from the library, or made now."""
    found = _library_sound(db, "AUDIO_SFX", "sound", sound)
    if found is not None:
        return found
    from tubeforge_media.ambience import make

    data = make(sound, 60, seed=_seed())
    return add_asset(
        db, data_dir, data, mime_type="audio/wav", kind="AUDIO_SFX", origin="PROCEDURAL",
        rights=Rights(
            basis="SYSTEM_GENERATED", licence_name="Made by TubeForge (original ambience sound)",
            commercial_use_allowed=True,
            lineage={"title": SOUNDS[sound].label, "sound": sound, "sound_source": "TUBEFORGE",
                     "generator": "tubeforge_media.ambience v1"},
        ),
        created_by=("SYSTEM", "tubeforge_agents.sound_style"), duration_s=wav_seconds(data),
    )  # fmt: skip


def scene_picks(scenes: list[Scene], skip: set[str]) -> dict[str, list[str]]:
    """Per scene, the first sound its words suggest (not one already under the whole video):
    sound id → the scene ids it plays under, in scene order."""
    picks: dict[str, list[str]] = {}
    for s in scenes:
        words = f"{s.narration} {s.visual_instruction or ''} {s.on_screen_text or ''}"
        pick = next((x for x in suggest(words) if x not in skip), None)
        if pick is not None:
            picks.setdefault(pick, []).append(str(s.id))
    return picks


def auto_sounds(db: Session, data_dir: Path, project: VideoProject, scenes: list[Scene]) -> bool:
    """Choose the music and the ambience of a video from its channel's sound style (see the module
    notes). Returns True when anything was chosen. Never replaces the owner's own choice."""
    channel = db.get_one(Channel, project.channel_id)
    style = channel.sound_style
    if not style:
        return False
    changed = False
    mood = str(style.get("mood") or "")
    if project.music is None and mood in MOODS:
        bed = music_bed(db, data_dir, mood)
        project.music = {"asset_id": str(bed.id), "volume_db": MUSIC_VOLUME_DB, "auto": True}
        changed = True
    if project.ambience is None:
        whole = [s for s in style.get("ambience") or [] if s in SOUNDS][:MAX_STYLE_AMBIENCE]
        layers: list[dict[str, Any]] = [
            {"asset_id": str(ambience_sound(db, data_dir, s).id), "volume_db": WHOLE_VOLUME_DB,
             "scene_ids": None, "auto": True}
            for s in whole
        ]  # fmt: skip
        if style.get("scene_sounds", True):
            for sound, ids in scene_picks(scenes, set(whole)).items():
                if len(layers) >= MAX_AMBIENCE_LAYERS:
                    break
                layers.append(
                    {"asset_id": str(ambience_sound(db, data_dir, sound).id), "volume_db": SCENE_VOLUME_DB,
                     "scene_ids": ids, "auto": True}
                )  # fmt: skip
        project.ambience = layers
        changed = True
    return changed
