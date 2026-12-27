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
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_media.ambience import SOUNDS, suggest
from tubeforge_media.music import MOODS, wav_seconds

from tubeforge.api.deps import Db, client_ip, request_id
from tubeforge.api.errors import ProblemError, not_found
from tubeforge.api.v1.channels import ChannelManage, ChannelView
from tubeforge.api.v1.music import LICENCES, WRITE, Source, _data_dir, read_audio
from tubeforge.api.v1.projects import Edit, QueuedOut, View, _audit, _project
from tubeforge.assets import Rights, add_asset, usable
from tubeforge.audit import record
from tubeforge.content.timeline import MAX_AMBIENCE_LAYERS
from tubeforge.db.models import AssetRights, Channel, MediaAsset, Scene, Storyboard, VideoProject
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


# ------------------------------------------------------------------ the video's layers (step S3)
class LayerIn(BaseModel):
    asset_id: uuid.UUID
    volume_db: Annotated[float, Field(ge=-30, le=0, description="Gain on the sound file.")] = -6
    scene_ids: list[uuid.UUID] | None = Field(
        default=None, max_length=500, description="None = the whole video; else only these scenes."
    )


class ProjectAmbienceIn(BaseModel):
    layers: list[LayerIn] = Field(max_length=MAX_AMBIENCE_LAYERS)


class LayerOut(BaseModel):
    sound: AmbienceOut
    volume_db: float
    scene_ids: list[uuid.UUID] | None
    auto: bool = Field(default=False, description="Chosen by TubeForge from the channel's sound style.")


class SceneSoundOut(BaseModel):
    id: uuid.UUID
    position: int
    text: str
    suggested: list[str] = Field(description="Sounds this scene's words suggest, best first (local rules).")


class ProjectAmbienceOut(BaseModel):
    layers: list[LayerOut]
    chosen: bool = Field(description="False = not chosen for this video yet.")
    scenes: list[SceneSoundOut] = Field(default_factory=list, description="This video's scenes, in order.")
    cut_version: int | None = Field(
        default=None, description="The new cut version when the change was put on the current cut."
    )


def project_ambience_out(db: Session, layers: list[dict[str, Any]] | None) -> ProjectAmbienceOut:
    out: list[LayerOut] = []
    for layer in layers or []:
        asset = db.get(MediaAsset, uuid.UUID(str(layer["asset_id"])))
        rights = usable(db, asset) if asset else None
        if asset is None or rights is None:
            continue  # the sound was deleted: it is left out of the video too
        ids = layer.get("scene_ids")
        out.append(
            LayerOut(
                sound=ambience_out(asset, rights),
                volume_db=float(layer.get("volume_db", -6)),
                scene_ids=[uuid.UUID(str(x)) for x in ids] if ids is not None else None,
                auto=bool(layer.get("auto")),
            )
        )
    return ProjectAmbienceOut(layers=out, chosen=layers is not None)


def _scenes(db: Session, project: VideoProject) -> list[SceneSoundOut]:
    from tubeforge_agents.narration import _current_scenes

    return [
        SceneSoundOut(
            id=s.id, position=s.position, text=s.narration[:200],
            suggested=suggest(f"{s.narration} {s.visual_instruction or ''} {s.on_screen_text or ''}")[:3],
        )
        for s in _current_scenes(db, project)
    ]  # fmt: skip


@router.get("/projects/{project_id}/ambience", response_model=ProjectAmbienceOut)
def get_project_ambience(project_id: uuid.UUID, db: Db, p: View) -> ProjectAmbienceOut:
    project = _project(db, project_id)
    return project_ambience_out(db, project.ambience).model_copy(update={"scenes": _scenes(db, project)})


@router.put("/projects/{project_id}/ambience", response_model=ProjectAmbienceOut, responses=WRITE)
def set_project_ambience(
    project_id: uuid.UUID, body: ProjectAmbienceIn, request: Request, db: Db, p: Edit
) -> ProjectAmbienceOut:
    """This video's nature/ambience layers (an empty list = none), each for the whole video or for
    some scenes, all ducked under the narration. Put on the current cut as a new version."""
    project = _project(db, project_id, lock=True)
    channel = db.get_one(Channel, project.channel_id)
    scenes = set(
        db.scalars(
            select(Scene.id).join(Storyboard, Storyboard.id == Scene.storyboard_id)
            .where(Storyboard.project_id == project.id)
        )
    )  # fmt: skip
    for layer in body.layers:
        asset = db.get(MediaAsset, layer.asset_id)
        rights = usable(db, asset) if asset else None
        if asset is None or rights is None or asset.kind != "AUDIO_SFX":
            raise ProblemError(
                422, "MUSIC_INVALID", "Not an ambience sound", "Choose a sound from the ambience library."
            )
        if channel.is_monetised and not rights.commercial_use_allowed:
            raise ProblemError(
                409,
                "MUSIC_BLOCKED",
                "Not for monetised channels",
                "This sound does not allow commercial use.",
            )
        if layer.scene_ids is not None and (not layer.scene_ids or set(layer.scene_ids) - scenes):
            raise ProblemError(
                422, "MUSIC_INVALID", "Which scenes?", "Choose one or more scenes of this video."
            )
    project.ambience = [
        {"asset_id": str(x.asset_id), "volume_db": x.volume_db,
         "scene_ids": [str(s) for s in x.scene_ids] if x.scene_ids is not None else None}
        for x in body.layers
    ]  # fmt: skip
    _audit(request, db, p, "project.ambience_chosen", project, layers=len(body.layers))
    from tubeforge.api.v1.timeline import sounds_changed

    version = sounds_changed(db, project, request, p)
    out = project_ambience_out(db, project.ambience).model_copy(
        update={"cut_version": version, "scenes": _scenes(db, project)}
    )
    db.commit()
    return out


# --------------------------------------------------------------- the channel's sound style (step S4)
MoodId = Literal[
    "CALM_DOCUMENTARY", "INSPIRING", "UPBEAT", "SUSPENSE", "NEUTRAL", "FEAR_HORROR", "HAPPY", "SAD",
    "EPIC", "MYSTERY", "ACTION", "ROMANTIC", "RELAXING", "PLAYFUL", "LUXURY", "TECH", "MOTIVATIONAL",
]  # fmt: skip


class SoundStyle(BaseModel):
    mood: MoodId = Field(description="The music mood for this channel's videos.")
    ambience: list[SoundId] = Field(default_factory=list, max_length=3, description="Under every video.")
    scene_sounds: bool = Field(default=True, description="Add a sound per scene from its words.")


class SoundStyleIn(BaseModel):
    style: SoundStyle | None = Field(description="None = no automatic sounds for this channel.")


class SoundStyleOut(BaseModel):
    style: SoundStyle | None
    suggested: SoundStyle = Field(description="TubeForge's suggestion from the channel's blueprint.")


def _style_out(db: Session, channel: Channel) -> SoundStyleOut:
    from tubeforge_agents.sound_style import channel_text, suggest_style

    stored = SoundStyle.model_validate(channel.sound_style) if channel.sound_style else None
    return SoundStyleOut(
        style=stored, suggested=SoundStyle.model_validate(suggest_style(*channel_text(db, channel)))
    )


def _channel(db: Session, channel_id: uuid.UUID) -> Channel:
    channel = db.get(Channel, channel_id)
    if channel is None or channel.deleted_at is not None:
        raise not_found("No such channel.")
    return channel


@router.get("/channels/{channel_id}/sound-style", response_model=SoundStyleOut)
def get_sound_style(channel_id: uuid.UUID, db: Db, p: ChannelView) -> SoundStyleOut:
    """The channel's sound style, and TubeForge's suggestion from its blueprint (local rules)."""
    return _style_out(db, _channel(db, channel_id))


@router.put("/channels/{channel_id}/sound-style", response_model=SoundStyleOut, responses=WRITE)
def set_sound_style(
    channel_id: uuid.UUID, body: SoundStyleIn, request: Request, db: Db, p: ChannelManage
) -> SoundStyleOut:
    """Set the channel's sound style (or none). New cuts of its videos then get their music and
    ambience chosen automatically; a video's own choice is never replaced."""
    channel = _channel(db, channel_id)
    channel.sound_style = body.style.model_dump(mode="json") if body.style else None
    record(
        db, actor=p.actor, action="channel.sound_style_set", entity_type="channel",
        entity_id=str(channel.id), channel_id=channel.id,
        details={"mood": body.style.mood if body.style else None,
                 "ambience": list(body.style.ambience) if body.style else []},
        request_id=request_id(request), ip=client_ip(request),
    )  # fmt: skip
    out = _style_out(db, channel)
    db.commit()
    return out


assert set(MoodId.__args__) == set(MOODS)  # type: ignore[attr-defined]
