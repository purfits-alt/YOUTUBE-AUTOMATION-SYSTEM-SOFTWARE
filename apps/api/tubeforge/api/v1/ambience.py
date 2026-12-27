"""Nature and ambience sounds (Phase 15S step S2, owner request 2026-12-26).

Every sound has a rights record before it can be chosen, like music (VIDEO_PRODUCTION_SPEC §7):
- **TubeForge-made sounds** (job ``media.ambience``): forest, birds, rain, waterfall and so on, made
  by synthesis only (no samples or recordings): SYSTEM_GENERATED, commercial use OK.
- **Your own recordings**: OWNER_CREATED (you confirm it is yours).
- **YouTube Audio Library** sound effects, imported with their licence (and the credit text if any).
- **CC0** sounds, with the page you got them from.

Each sound is a separate ``AUDIO_SFX`` item. Step S3 layers them under the narration.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from tubeforge_media.ambience import SOUNDS
from tubeforge_media.music import wav_seconds

from tubeforge.api.deps import Db
from tubeforge.api.errors import ProblemError
from tubeforge.api.v1.music import LICENCES, WRITE, Source, _data_dir, read_audio
from tubeforge.api.v1.projects import Edit, QueuedOut, View
from tubeforge.assets import Rights, add_asset
from tubeforge.db.models import AssetRights, MediaAsset
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["ambience"])
SoundId = Literal[
    "FOREST", "JUNGLE", "SONGBIRDS", "SPARROWS", "OWL", "CRICKETS", "INSECTS", "WIND_TREES",
    "WATERFALL", "RIVER", "RAIN", "THUNDER", "OCEAN", "CAMPFIRE", "NIGHT",
]  # fmt: skip
assert set(SoundId.__args__) == set(SOUNDS)  # type: ignore[attr-defined]


class SoundKindOut(BaseModel):
    id: str
    label: str
    group: str


class AmbienceOut(BaseModel):
    id: uuid.UUID
    title: str
    sound: str | None = Field(description="Which kind of sound (FOREST, RAIN …), if known.")
    source: str
    licence: str
    attribution: str | None
    commercial_use_allowed: bool
    duration_s: float | None
    audio_url: str


class AmbienceLibraryOut(BaseModel):
    sounds: list[SoundKindOut]
    items: list[AmbienceOut]


class MakeIn(BaseModel):
    sound: SoundId
    seconds: Annotated[int, Field(ge=10, le=300)] = 60


def ambience_out(a: MediaAsset, r: AssetRights) -> AmbienceOut:
    lineage = r.lineage or {}
    return AmbienceOut(
        id=a.id, title=str(lineage.get("title") or "Untitled"), sound=lineage.get("sound"),
        source=str(lineage.get("sound_source") or r.rights_basis), licence=r.licence_name,
        attribution=r.attribution_text, commercial_use_allowed=r.commercial_use_allowed,
        duration_s=float(a.duration_s) if a.duration_s is not None else None,
        audio_url=f"/api/v1/assets/{a.id}/download",
    )  # fmt: skip


@router.get("/ambience", response_model=AmbienceLibraryOut)
def library(db: Db, p: View, sound: SoundId | None = None) -> AmbienceLibraryOut:
    rows = db.execute(
        select(MediaAsset, AssetRights)
        .join(AssetRights, AssetRights.asset_id == MediaAsset.id)
        .where(
            MediaAsset.kind == "AUDIO_SFX",
            MediaAsset.deleted_at.is_(None),
            MediaAsset.quarantined.is_(False),
        )
        .order_by(MediaAsset.created_at.desc())
        .limit(300)
    ).all()
    items = [ambience_out(a, r) for a, r in rows]
    return AmbienceLibraryOut(
        sounds=[SoundKindOut(id=s.id, label=s.label, group=s.group) for s in SOUNDS.values()],
        items=[i for i in items if sound is None or i.sound == sound],
    )


@router.post("/ambience/make", response_model=QueuedOut, status_code=202, responses=WRITE)
def make_sound(body: MakeIn, db: Db, p: Edit) -> QueuedOut:
    """Queue an original TubeForge nature or ambience sound (it loops without a seam)."""
    args = {"sound": body.sound, "seconds": body.seconds}
    job = defer_in_transaction(db, "media.ambience", queue="heavy", args=args)
    db.commit()
    return QueuedOut(job_id=job)


@router.post(
    "/ambience",
    response_model=AmbienceOut,
    status_code=201,
    responses=WRITE,
    openapi_extra={
        "requestBody": {
            "required": True,
            "description": "The sound file as the raw body (WAV, MP3 or OGG, ≤ 40 MB).",
            "content": {
                m: {"schema": {"type": "string", "format": "binary"}}
                for m in ("audio/wav", "audio/mpeg", "audio/ogg")
            },
        }
    },
)
async def import_sound(
    request: Request,
    db: Db,
    p: Edit,
    title: Annotated[str, Query(min_length=1, max_length=120)],
    source: Source,
    confirm: Annotated[
        bool, Query(description="You confirm the source and licence you chose are true.")
    ] = False,
    sound: SoundId | None = None,
    attribution_text: Annotated[str | None, Query(max_length=300)] = None,
    source_url: Annotated[str | None, Query(max_length=500, pattern=r"^https://")] = None,
) -> AmbienceOut:
    """Add a real recording (your own, a YouTube Audio Library sound effect or CC0) with its licence."""
    if not confirm:
        raise ProblemError(
            422, "CONFIRM", "Confirm the licence", "Tick the box to confirm where the sound comes from."
        )
    if source == "CC0" and not source_url:
        raise ProblemError(
            422, "MUSIC_INVALID", "Where is it from?", "Give the https page you got the CC0 sound from."
        )
    data, mime = await read_audio(request, "A sound file")
    licence, basis, origin = LICENCES[source]
    asset = add_asset(
        db, _data_dir(request), data, mime_type=mime, kind="AUDIO_SFX", origin=origin,
        rights=Rights(
            basis=basis, licence_name=licence, commercial_use_allowed=True,
            attribution_required=bool(attribution_text), attribution_text=attribution_text or None,
            source_url=source_url,
            lineage={"title": title, "sound": sound, "sound_source": source, "confirmed_by": str(p.user.id)},
        ),
        created_by=("USER", str(p.user.id)),
        duration_s=wav_seconds(data) if mime == "audio/wav" else None,
    )  # fmt: skip
    out = ambience_out(asset, db.get_one(AssetRights, asset.id))
    db.commit()
    return out
