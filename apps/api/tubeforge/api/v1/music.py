"""Background music library (Phase 8 step D, owner request 2026-11-28).

Every track has a rights record before it can be chosen (VIDEO_PRODUCTION_SPEC §7):
- **TubeForge-made beds** (job ``media.music_bed``): original, SYSTEM_GENERATED, commercial use OK.
- **Your own music**: OWNER_CREATED (you confirm it is yours).
- **YouTube Audio Library**: tracks you download in YouTube Studio › Audio Library and import here
  with their licence (and the attribution text when the track asks for one).
- **CC0**: with the page you got it from.

No CapCut or Canva library music (ADR-0021). On a monetised channel only tracks that allow
commercial use can be chosen. Phase 9 mixes the chosen track under the narration.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_media.music import MAX_IMPORT_BYTES, MOODS, sniff, wav_seconds

from tubeforge.api.deps import Db
from tubeforge.api.errors import ProblemError, problem_doc
from tubeforge.api.v1.projects import Edit, QueuedOut, View, _audit, _project
from tubeforge.assets import Rights, add_asset, usable
from tubeforge.db.models import AssetRights, Channel, MediaAsset
from tubeforge.queue import defer_in_transaction

router = APIRouter(tags=["music"])
WRITE: dict[int | str, dict[str, Any]] = {
    409: problem_doc("MUSIC_BLOCKED"),
    413: problem_doc("TOO_LARGE: over 40 MB"),
    415: problem_doc("UNSUPPORTED_TYPE: send WAV, MP3 or OGG"),
    422: problem_doc("CONFIRM / MUSIC_INVALID / VALIDATION_ERROR"),
}
MoodId = Literal[
    "CALM_DOCUMENTARY", "INSPIRING", "UPBEAT", "SUSPENSE", "NEUTRAL",
    # Phase 15S step S1
    "FEAR_HORROR", "HAPPY", "SAD", "EPIC", "MYSTERY", "ACTION", "ROMANTIC", "RELAXING", "PLAYFUL",
    "LUXURY", "TECH", "MOTIVATIONAL",
]  # fmt: skip
Source = Literal["OWN", "YOUTUBE_AUDIO_LIBRARY", "CC0"]
assert set(MoodId.__args__) == set(MOODS)  # type: ignore[attr-defined]


class TrackOut(BaseModel):
    id: uuid.UUID
    title: str
    mood: str | None
    variation: int | None = Field(default=None, description="1–3 for a TubeForge-made bed.")
    source: str
    licence: str
    attribution: str | None
    commercial_use_allowed: bool
    duration_s: float | None
    audio_url: str


class MoodOut(BaseModel):
    id: str
    label: str


class LibraryOut(BaseModel):
    moods: list[MoodOut]
    tracks: list[TrackOut]


class BedIn(BaseModel):
    mood: MoodId
    seconds: Annotated[int, Field(ge=10, le=300)] = 90
    variation: Annotated[int, Field(ge=1, le=3, description="1 as written, 2 brighter, 3 darker.")] = 1


class ProjectMusicIn(BaseModel):
    asset_id: uuid.UUID | None = Field(description="None = no background music.")
    volume_db: Annotated[float, Field(ge=-30, le=-6)] = -18


class ProjectMusicOut(BaseModel):
    track: TrackOut | None
    volume_db: float
    auto: bool = Field(default=False, description="Chosen by TubeForge from the channel's sound style.")
    cut_version: int | None = Field(
        default=None, description="The new cut version when the change was put on the current cut."
    )


def _data_dir(request: Request) -> Path:
    path: Path = request.app.state.settings.resolved_data_dir
    return path


def track_out(a: MediaAsset, r: AssetRights) -> TrackOut:
    lineage = r.lineage or {}
    return TrackOut(
        id=a.id, title=str(lineage.get("title") or "Untitled"), mood=lineage.get("mood"),
        variation=lineage.get("variation"),
        source=str(lineage.get("music_source") or r.rights_basis), licence=r.licence_name,
        attribution=r.attribution_text, commercial_use_allowed=r.commercial_use_allowed,
        duration_s=float(a.duration_s) if a.duration_s is not None else None,
        audio_url=f"/api/v1/assets/{a.id}/download",
    )  # fmt: skip


def _tracks(db: Session, mood: str | None = None) -> list[TrackOut]:
    rows = db.execute(
        select(MediaAsset, AssetRights)
        .join(AssetRights, AssetRights.asset_id == MediaAsset.id)
        .where(
            MediaAsset.kind == "AUDIO_MUSIC",
            MediaAsset.deleted_at.is_(None),
            MediaAsset.quarantined.is_(False),
        )
        .order_by(MediaAsset.created_at.desc())
        .limit(200)
    ).all()
    out = [track_out(a, r) for a, r in rows]
    return [t for t in out if mood is None or t.mood == mood]


@router.get("/music", response_model=LibraryOut)
def library(db: Db, p: View, mood: MoodId | None = None) -> LibraryOut:
    return LibraryOut(
        moods=[MoodOut(id=m.id, label=m.label) for m in MOODS.values()], tracks=_tracks(db, mood)
    )


@router.post("/music/beds", response_model=QueuedOut, status_code=202, responses=WRITE)
def make_bed(body: BedIn, request: Request, db: Db, p: Edit) -> QueuedOut:
    """Queue an original TubeForge music bed for a mood."""
    args = {"mood": body.mood, "seconds": body.seconds, "variation": body.variation}
    job = defer_in_transaction(db, "media.music_bed", queue="heavy", args=args)
    db.commit()
    return QueuedOut(job_id=job)


LICENCES: dict[str, tuple[str, str, str]] = {
    "OWN": ("Your own recording", "OWNER_CREATED", "OWNER_UPLOAD"),
    "YOUTUBE_AUDIO_LIBRARY": (
        "YouTube Audio Library (free for YouTube videos)", "YOUTUBE_AUDIO_LIBRARY", "STOCK_MANUAL_IMPORT",
    ),
    "CC0": ("CC0 1.0 (public domain dedication)", "CC0", "CC0_IMPORT"),
}  # fmt: skip


async def read_audio(request: Request, what: str) -> tuple[bytes, str]:
    """The raw request body as an audio file (≤ 40 MB, WAV, MP3 or OGG) and its type."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_IMPORT_BYTES:
            raise ProblemError(413, "TOO_LARGE", "Too large", f"{what} must be 40 MB or smaller.")
    mime = sniff(bytes(data))
    if mime is None:
        raise ProblemError(415, "UNSUPPORTED_TYPE", "Not audio", "Send a WAV, MP3 or OGG file.")
    return bytes(data), mime


@router.post(
    "/music",
    response_model=TrackOut,
    status_code=201,
    responses=WRITE,
    openapi_extra={
        "requestBody": {
            "required": True,
            "description": "The music file as the raw body (WAV, MP3 or OGG, ≤ 40 MB).",
            "content": {
                m: {"schema": {"type": "string", "format": "binary"}}
                for m in ("audio/wav", "audio/mpeg", "audio/ogg")
            },
        }
    },
)
async def import_track(
    request: Request,
    db: Db,
    p: Edit,
    title: Annotated[str, Query(min_length=1, max_length=120)],
    source: Source,
    confirm: Annotated[
        bool, Query(description="You confirm the source and licence you chose are true.")
    ] = False,
    mood: MoodId | None = None,
    attribution_text: Annotated[str | None, Query(max_length=300)] = None,
    source_url: Annotated[str | None, Query(max_length=500, pattern=r"^https://")] = None,
) -> TrackOut:
    """Add your own music, a YouTube Audio Library track or a CC0 track, with its licence."""
    if not confirm:
        raise ProblemError(
            422, "CONFIRM", "Confirm the licence", "Tick the box to confirm where the music comes from."
        )
    if source == "CC0" and not source_url:
        raise ProblemError(
            422, "MUSIC_INVALID", "Where is it from?", "Give the https page you got the CC0 track from."
        )
    data, mime = await read_audio(request, "A music file")
    licence, basis, origin = LICENCES[source]
    licence = "Your own music" if source == "OWN" else licence
    asset = add_asset(
        db, _data_dir(request), data, mime_type=mime, kind="AUDIO_MUSIC", origin=origin,
        rights=Rights(
            basis=basis, licence_name=licence, commercial_use_allowed=True,
            attribution_required=bool(attribution_text), attribution_text=attribution_text or None,
            source_url=source_url,
            lineage={"title": title, "mood": mood, "music_source": source, "confirmed_by": str(p.user.id)},
        ),
        created_by=("USER", str(p.user.id)),
        duration_s=wav_seconds(data) if mime == "audio/wav" else None,
    )  # fmt: skip
    rights = db.get_one(AssetRights, asset.id)
    out = track_out(asset, rights)
    db.commit()
    return out


def project_music_out(db: Session, music: dict[str, Any] | None) -> ProjectMusicOut:
    track = None
    if music and music.get("asset_id"):
        asset = db.get(MediaAsset, uuid.UUID(str(music["asset_id"])))
        rights = usable(db, asset) if asset else None
        if asset is not None and rights is not None:
            track = track_out(asset, rights)
    return ProjectMusicOut(
        track=track,
        volume_db=float((music or {}).get("volume_db", -18)),
        auto=bool((music or {}).get("auto")),
    )


@router.get("/projects/{project_id}/music", response_model=ProjectMusicOut)
def get_project_music(project_id: uuid.UUID, db: Db, p: View) -> ProjectMusicOut:
    return project_music_out(db, _project(db, project_id).music)


@router.put("/projects/{project_id}/music", response_model=ProjectMusicOut, responses=WRITE)
def set_project_music(
    project_id: uuid.UUID, body: ProjectMusicIn, request: Request, db: Db, p: Edit
) -> ProjectMusicOut:
    """Choose the background music for this video (or none). Mixed under the narration in Phase 9."""
    project = _project(db, project_id, lock=True)
    if body.asset_id is not None:
        asset = db.get(MediaAsset, body.asset_id)
        rights = usable(db, asset) if asset else None
        if asset is None or rights is None or asset.kind != "AUDIO_MUSIC":
            raise ProblemError(
                422, "MUSIC_INVALID", "Not a music track", "Choose a track from the music library."
            )
        channel = db.get_one(Channel, project.channel_id)
        if channel.is_monetised and not rights.commercial_use_allowed:
            raise ProblemError(
                409,
                "MUSIC_BLOCKED",
                "Not for monetised channels",
                "This track does not allow commercial use.",
            )
    project.music = {"asset_id": str(body.asset_id), "volume_db": body.volume_db} if body.asset_id else None
    _audit(
        request,
        db,
        p,
        "project.music_chosen",
        project,
        asset_id=str(body.asset_id) if body.asset_id else None,
    )
    from tubeforge.api.v1.timeline import sounds_changed

    version = sounds_changed(db, project, request, p)
    out = project_music_out(db, project.music).model_copy(update={"cut_version": version})
    db.commit()
    return out
