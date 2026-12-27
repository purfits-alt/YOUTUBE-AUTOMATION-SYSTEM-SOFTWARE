"""Timeline JSON v1 (VIDEO_PRODUCTION_SPEC §3, Phase 9 step A).

One timeline describes a whole cut: a video lane with one clip per scene, the narration lane, an
optional overlay lane (text drawn by TubeForge), the music lane (the music bed and, since Phase 15S
step S3, nature/ambience layers for the whole video or one scene, all ducked under the narration) and
the captions lane (A20, Phase 10; ``burn_in`` draws them on the picture). The renderer (step B) turns it
into FFmpeg work.

- **Shots (gap G7, owner request 2026-12-13).** A scene clip may hold more pictures or clips
  (``shots``) that take over at ``at_s`` seconds into the scene, so a long scene never shows one
  picture for half a minute. The edits still work per scene; :func:`shot_spans` says what shows
  when, and :func:`video_files` lists every file of the video lane, shots included (rights, credits,
  the copyright check and the renderer all read it).

- **Layout is computed, never typed.** Scene clips sit back to back; a transition overlaps the end
  of the previous clip. Each scene's narration starts after its transition plus a short lead, and the
  scene lasts at least until its narration has ended. :func:`relayout` recomputes every start time
  from the scene order, so the edit operations (:func:`apply_ops`) cannot leave gaps or overlaps.
- **Checks** (:func:`check_structure`, :func:`check_assets`): every asset exists, is not quarantined
  or deleted, has a rights record, is commercial-OK on a monetised channel (``RIGHTS_MISSING``,
  ``RIGHTS_NOT_COMMERCIAL``); source ranges lie inside the asset; lanes do not overlap; a Short is at
  most 180 s.
- ``content_sha256`` covers everything except ``meta`` (who made the version and why), so the
  owner's approval of a cut is tied to exactly what will be rendered.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.db.ids import uuid7
from tubeforge.db.models import AssetRights, Channel, MediaAsset, TimelineVersion, VideoProject

SCHEMA_VERSION = "1"
LEAD_S = 0.3  # silence before a scene's narration (after its transition)
TAIL_S = 0.5  # silence after a scene's narration (default; owner trims may shorten it)
MIN_TAIL_S = 0.1  # trims never cut closer than this to the end of the narration
MAX_SHORT_S = 180.0  # YouTube Shorts limit used by TubeForge (Y9)
MAX_LONG_S = 12 * 3600.0
EPS = 0.05
OVERLAY_S = 4.0
MUSIC_DUCK_DB = -10.0
AMBIENCE_FADE_S = 1.0  # a scene's own ambience fades in and out over this (Phase 15S step S3)
MAX_AMBIENCE_LAYERS = 8  # whole-video and per-scene layers of one video together

Transition = Literal["cut", "fade", "dissolve", "wipeleft", "slideleft"]
Motion = Literal["none", "zoom_in", "zoom_out", "pan_left", "pan_right"]
MOTIONS: tuple[Motion, ...] = ("zoom_in", "pan_right", "zoom_out", "pan_left")
#: Motion presets for still pictures: start and end framing (x/y: share of the spare room, zoom ≥ 1).
KEN_BURNS: dict[str, tuple[dict[str, float], dict[str, float]]] = {
    "zoom_in": ({"x": 0.5, "y": 0.5, "zoom": 1.0}, {"x": 0.5, "y": 0.5, "zoom": 1.12}),
    "zoom_out": ({"x": 0.5, "y": 0.5, "zoom": 1.12}, {"x": 0.5, "y": 0.5, "zoom": 1.0}),
    "pan_right": ({"x": 0.0, "y": 0.5, "zoom": 1.1}, {"x": 1.0, "y": 0.5, "zoom": 1.1}),
    "pan_left": ({"x": 1.0, "y": 0.5, "zoom": 1.1}, {"x": 0.0, "y": 0.5, "zoom": 1.1}),
}
GENTLE = 0.04  # text and chart pictures only drift (zoom 1.00 → 1.04) so their text stays sharp


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Canvas(_Strict):
    width: Annotated[int, Field(ge=144, le=3840)]
    height: Annotated[int, Field(ge=144, le=3840)]
    fps: Annotated[int, Field(ge=24, le=60)] = 30
    background: Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")] = "#000000"


class TransitionIn(_Strict):
    type: Transition = "cut"
    duration_s: Annotated[float, Field(ge=0, le=1.0)] = 0.0


class Effect(_Strict):
    type: Literal["ken_burns"] = "ken_burns"
    motion: Motion = "none"
    gentle: bool = False
    from_: Annotated[dict[str, float], Field(alias="from")] = Field(default_factory=dict)
    to: dict[str, float] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Shot(_Strict):
    """Another picture or clip of the same scene, shown from ``at_s`` seconds into the scene clip."""

    asset_id: uuid.UUID
    at_s: Annotated[float, Field(gt=0, le=600)]
    still: bool = True
    in_s: Annotated[float, Field(ge=0)] = 0.0
    effects: list[Effect] = Field(default_factory=list, max_length=3)


class VideoClip(_Strict):
    id: Annotated[str, Field(min_length=1, max_length=40)]
    scene_id: str | None = None
    asset_id: uuid.UUID
    still: bool = False  # a picture (keyframe or photo) shown for duration_s
    in_s: Annotated[float, Field(ge=0)] = 0.0
    out_s: Annotated[float, Field(gt=0)]
    start_s: Annotated[float, Field(ge=0)] = 0.0
    duration_s: Annotated[float, Field(gt=0, le=600)]
    fill: Literal["loop", "none"] = "none"  # a clip shorter than its scene loops
    effects: list[Effect] = Field(default_factory=list, max_length=3)
    transition_in: TransitionIn = Field(default_factory=TransitionIn)
    shots: list[Shot] = Field(default_factory=list, max_length=60)

    @field_validator("shots")
    @classmethod
    def _shots_in_order(cls, v: list[Shot]) -> list[Shot]:
        if any(b.at_s <= a.at_s for a, b in itertools.pairwise(v)):
            raise ValueError("shots must start one after another")
        return v


class GraphicClip(_Strict):
    id: Annotated[str, Field(min_length=1, max_length=40)]
    scene_id: str | None = None
    template_id: Annotated[str, Field(min_length=1, max_length=60)]
    params: dict[str, Any] = Field(default_factory=dict)
    start_s: Annotated[float, Field(ge=0)] = 0.0
    duration_s: Annotated[float, Field(gt=0, le=60)]


class AudioClip(_Strict):
    id: Annotated[str, Field(min_length=1, max_length=40)]
    scene_id: str | None = None
    asset_id: uuid.UUID
    in_s: Annotated[float, Field(ge=0)] = 0.0
    out_s: Annotated[float, Field(gt=0)]
    start_s: Annotated[float, Field(ge=0)] = 0.0
    duration_s: Annotated[float, Field(gt=0)]
    gain_db: Annotated[float, Field(ge=-40, le=6)] = 0.0
    fill: Literal["loop", "none"] = "none"
    duck_under: Literal["narration"] | None = None
    duck_db: Annotated[float, Field(ge=-30, le=0)] = MUSIC_DUCK_DB
    fade_in_s: Annotated[float, Field(ge=0, le=10)] = 0.0
    fade_out_s: Annotated[float, Field(ge=0, le=10)] = 0.0
    # Music lane only (Phase 15S step S3): the music bed, or an ambience layer (an AUDIO_SFX sound)
    # for the whole video (scene_id None) or for one scene (scene_id set).
    layer: Literal["music", "ambience"] = "music"


class VideoTrack(_Strict):
    id: Literal["video"] = "video"
    type: Literal["video"] = "video"
    clips: list[VideoClip] = Field(default_factory=list, max_length=2000)


class GraphicsTrack(_Strict):
    id: Literal["overlay"] = "overlay"
    type: Literal["graphics"] = "graphics"
    clips: list[GraphicClip] = Field(default_factory=list, max_length=2000)


class AudioTrack(_Strict):
    id: Literal["narration", "music"]
    type: Literal["audio"] = "audio"
    clips: list[AudioClip] = Field(default_factory=list, max_length=2000)


class CaptionsTrack(_Strict):
    id: Literal["captions"] = "captions"
    type: Literal["captions"] = "captions"
    caption_track_id: uuid.UUID | None = None  # A20 (Phase 10)
    burn_in: bool = False


class Meta(_Strict):
    made_by: str = ""
    note: str = Field(default="", max_length=500)
    ops: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


class Timeline(_Strict):
    schema_version: Literal["1"] = "1"
    canvas: Canvas
    format: Literal["LONG", "SHORT"]
    duration_s: Annotated[float, Field(ge=0)] = 0.0
    tracks: tuple[VideoTrack, GraphicsTrack, AudioTrack, AudioTrack, CaptionsTrack]
    meta: Meta = Field(default_factory=Meta)

    @field_validator("tracks")
    @classmethod
    def _audio_ids(cls, v: tuple[Any, ...]) -> tuple[Any, ...]:
        if (v[2].id, v[3].id) != ("narration", "music"):
            raise ValueError("tracks must be video, overlay, narration, music, captions")
        return v

    @property
    def video(self) -> VideoTrack:
        return self.tracks[0]

    @property
    def overlay(self) -> GraphicsTrack:
        return self.tracks[1]

    @property
    def narration(self) -> AudioTrack:
        return self.tracks[2]

    @property
    def music(self) -> AudioTrack:
        return self.tracks[3]

    @property
    def captions(self) -> CaptionsTrack:
        return self.tracks[4]

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


def empty(fmt: Literal["LONG", "SHORT"], *, fps: int = 30) -> Timeline:
    w, h = (1920, 1080) if fmt == "LONG" else (1080, 1920)
    return Timeline(
        canvas=Canvas(width=w, height=h, fps=fps),
        format=fmt,
        tracks=(
            VideoTrack(),
            GraphicsTrack(),
            AudioTrack(id="narration"),
            AudioTrack(id="music"),
            CaptionsTrack(burn_in=fmt == "SHORT"),
        ),
    )


def parse(data: dict[str, Any]) -> Timeline:
    return Timeline.model_validate(data)


def content_sha256(tl: Timeline) -> str:
    body = tl.dump()
    body.pop("meta", None)
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def ken_burns(motion: Motion, *, gentle: bool = False) -> list[Effect]:
    if motion == "none":
        return []
    start, end = KEN_BURNS[motion]
    if gentle:  # text pictures: a slow drift in, never a pan that could crop text
        start, end = {"x": 0.5, "y": 0.5, "zoom": 1.0}, {"x": 0.5, "y": 0.5, "zoom": 1.0 + GENTLE}
    return [Effect(motion=motion, gentle=gentle, **{"from": dict(start)}, to=dict(end))]


@dataclass(frozen=True)
class ShotSpan:
    """What a scene clip shows from ``from_s`` to ``to_s`` (seconds into the clip)."""

    asset_id: uuid.UUID
    still: bool
    in_s: float
    effects: tuple[Effect, ...]
    from_s: float
    to_s: float


MIN_SHOT_S = 0.5  # a shot that would last less than this (after a trim) is not shown


def shot_spans(clip: VideoClip) -> list[ShotSpan]:
    """The clip's own picture or clip, then each shot, cut to the clip's length."""
    spans: list[ShotSpan] = []
    marks = [(clip.asset_id, clip.still, clip.in_s, tuple(clip.effects), 0.0)] + [
        (s.asset_id, s.still, s.in_s, tuple(s.effects), s.at_s)
        for s in clip.shots
        if s.at_s <= clip.duration_s - MIN_SHOT_S
    ]
    for n, (asset, still, in_s, effects, start) in enumerate(marks):
        end = marks[n + 1][4] if n + 1 < len(marks) else clip.duration_s
        spans.append(ShotSpan(asset, still, in_s, effects, _r(start), _r(end)))
    return spans


def video_files(tl: Timeline) -> list[tuple[str, uuid.UUID]]:
    """Every file of the video lane as (clip id, asset id): each scene clip and its shots."""
    return [(c.id, a) for c in tl.video.clips for a in [c.asset_id, *(s.asset_id for s in c.shots)]]


# ------------------------------------------------------------------------------------------ layout
def _r(x: float) -> float:
    return round(x, 3)


def min_duration(clip: VideoClip, narration: AudioClip | None) -> float:
    """The shortest a scene clip may be without cutting its narration."""
    speech = narration.duration_s if narration else 0.0
    return _r(clip.transition_in.duration_s + LEAD_S + speech + MIN_TAIL_S) if narration else 0.5


def relayout(tl: Timeline) -> Timeline:
    """Recompute every start time and the total from the scene order (pure, deterministic)."""
    narr = {c.scene_id: c for c in tl.narration.clips if c.scene_id}
    overlays: dict[str, list[GraphicClip]] = {}
    for g in tl.overlay.clips:
        overlays.setdefault(g.scene_id or "", []).append(g)
    t = 0.0
    video: list[VideoClip] = []
    narration: list[AudioClip] = []
    overlay: list[GraphicClip] = []
    for i, clip in enumerate(tl.video.clips):
        trans = clip.transition_in
        if i == 0 or trans.type == "cut":
            trans = TransitionIn(type="cut", duration_s=0.0)
        trans = TransitionIn(type=trans.type, duration_s=_r(min(trans.duration_s, clip.duration_s / 2)))
        start = _r(max(0.0, t - trans.duration_s))
        clip = clip.model_copy(update={"start_s": start, "transition_in": trans})
        video.append(clip)
        speech = narr.get(clip.scene_id or "")
        if speech is not None:
            narration.append(speech.model_copy(update={"start_s": _r(start + trans.duration_s + LEAD_S)}))
        for g in overlays.get(clip.scene_id or "", []):
            begin = _r(start + trans.duration_s + 0.2)
            overlay.append(
                g.model_copy(
                    update={"start_s": begin, "duration_s": _r(min(OVERLAY_S, clip.duration_s - 0.4))}
                )
            )
        t = _r(start + clip.duration_s)
    total = _r(t)
    # On-screen text ends 0.2 s before the next scene starts to come in (never over another scene).
    next_start = {
        v.scene_id: (video[i + 1].start_s if i + 1 < len(video) else total) for i, v in enumerate(video)
    }

    def _fit(g: GraphicClip) -> GraphicClip:
        if g.scene_id not in next_start:
            return g
        room = next_start[g.scene_id] - 0.2 - g.start_s
        return g.model_copy(update={"duration_s": _r(max(0.5, min(g.duration_s, room)))})

    overlay = [_fit(g) for g in overlay]
    spans = {v.scene_id: (v.start_s, v.duration_s) for v in video if v.scene_id}
    music: list[AudioClip] = []
    for m in tl.music.clips if total > 0 else []:
        if m.layer == "ambience" and m.scene_id is not None:  # one scene's sound: on that scene
            if m.scene_id not in spans:
                continue  # the scene was removed
            start, dur = spans[m.scene_id]
            fade = _r(min(AMBIENCE_FADE_S, dur / 4))
            music.append(
                m.model_copy(
                    update={"start_s": start, "duration_s": dur, "fade_in_s": fade, "fade_out_s": fade}
                )
            )
            continue
        whole = {"start_s": 0.0, "duration_s": total, "fade_out_s": min(m.fade_out_s, total / 4)}
        music.append(m.model_copy(update=whole))
    tracks = (
        tl.video.model_copy(update={"clips": video}),
        tl.overlay.model_copy(update={"clips": overlay}),
        tl.narration.model_copy(update={"clips": narration}),
        tl.music.model_copy(update={"clips": music}),
        tl.captions,
    )
    return tl.model_copy(update={"tracks": tracks, "duration_s": total})


# ------------------------------------------------------------------------------------------ checks
@dataclass(frozen=True)
class Problem:
    code: str
    message: str
    clip_id: str | None = None


def _overlaps(
    clips: Iterable[tuple[str, float, float]], allowed: dict[str, float] | None = None
) -> list[str]:
    out = []
    prev_end, prev_id = 0.0, ""
    for cid, start, dur in sorted(clips, key=lambda c: c[1]):
        slack = (allowed or {}).get(cid, 0.0)
        if prev_id and start < prev_end - slack - EPS:
            out.append(cid)
        prev_end, prev_id = max(prev_end, start + dur), cid
    return out


def check_structure(tl: Timeline) -> list[Problem]:
    """Checks that need no database: ids, lanes, durations, format limits."""
    problems: list[Problem] = []
    ids: list[str] = [
        *(c.id for c in tl.video.clips),
        *(g.id for g in tl.overlay.clips),
        *(a.id for a in [*tl.narration.clips, *tl.music.clips]),
    ]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(Problem("DUPLICATE_ID", f"Clip id {dup} is used twice.", dup))
    if not tl.video.clips:
        problems.append(Problem("EMPTY", "The timeline has no scenes."))
    for c in tl.video.clips:
        if c.out_s <= c.in_s:
            problems.append(Problem("BAD_RANGE", "A clip ends before it starts.", c.id))
    for a in [*tl.narration.clips, *tl.music.clips]:
        if a.out_s <= a.in_s:
            problems.append(Problem("BAD_RANGE", "An audio clip ends before it starts.", a.id))
    trans = {c.id: c.transition_in.duration_s for c in tl.video.clips}
    for cid in _overlaps(((c.id, c.start_s, c.duration_s) for c in tl.video.clips), trans):
        problems.append(Problem("OVERLAP", "Two scenes overlap.", cid))
    for cid in _overlaps((c.id, c.start_s, c.duration_s) for c in tl.narration.clips):
        problems.append(Problem("OVERLAP", "Two narration clips overlap.", cid))
    ordered = sorted(tl.video.clips, key=lambda c: c.start_s)
    if ordered and ordered[0].start_s > EPS:
        problems.append(Problem("GAP", "The video does not start with a scene.", ordered[0].id))
    for before, after in itertools.pairwise(ordered):
        if after.start_s > before.start_s + before.duration_s + EPS:
            problems.append(Problem("GAP", "There is an empty gap before a scene.", after.id))
    scene_end = {c.scene_id: c.start_s + c.duration_s for c in tl.video.clips}
    for n in tl.narration.clips:
        end = scene_end.get(n.scene_id)
        if end is not None and n.start_s + n.duration_s > end + EPS:
            problems.append(Problem("NARRATION_CUT", "A scene ends before its narration does.", n.id))
    end = max((c.start_s + c.duration_s for c in tl.video.clips), default=0.0)
    if abs(end - tl.duration_s) > EPS:
        problems.append(Problem("DURATION", f"The total {tl.duration_s:.2f} s does not match the scenes."))
    limit = MAX_SHORT_S if tl.format == "SHORT" else MAX_LONG_S
    if tl.duration_s > limit + EPS:
        problems.append(
            Problem(
                "TOO_LONG", f"A {'Short' if tl.format == 'SHORT' else 'video'} can be at most {limit:.0f} s."
            )
        )
    if tl.format == "SHORT" and tl.canvas.height <= tl.canvas.width:
        problems.append(Problem("ASPECT", "A Short must be vertical (9:16)."))
    return problems


KIND_FOR = {
    "video": {"IMAGE", "VIDEO_CLIP"},
    "narration": {"AUDIO_NARRATION"},
    "music": {"AUDIO_MUSIC"},
    "ambience": {"AUDIO_SFX"},  # Phase 15S step S3: a nature/ambience layer on the music lane
}


def check_assets(db: Session, tl: Timeline, channel: Channel) -> list[Problem]:
    """Every asset exists, has rights allowed for this channel, and the ranges fit inside it."""
    problems: list[Problem] = []
    clips: list[tuple[str, VideoClip | AudioClip | Shot]] = [
        *(("video", c) for c in tl.video.clips),
        *(("video", s) for c in tl.video.clips for s in c.shots),
        *(("narration", c) for c in tl.narration.clips),
        *((c.layer, c) for c in tl.music.clips),
    ]
    ids = {c.asset_id for _lane, c in clips}
    assets = {a.id: a for a in db.scalars(select(MediaAsset).where(MediaAsset.id.in_(ids)))} if ids else {}
    rights = (
        {r.asset_id: r for r in db.scalars(select(AssetRights).where(AssetRights.asset_id.in_(ids)))}
        if ids
        else {}
    )
    owner = {id(s): c.id for c in tl.video.clips for s in c.shots}
    for lane, item in clips:
        a = assets.get(item.asset_id)
        if isinstance(item, Shot):  # a problem with a shot is reported on its scene clip
            if a is None or a.deleted_at is not None or a.quarantined:
                problems.append(Problem("ASSET_MISSING", "A picture in a scene is missing.", owner[id(item)]))
                continue
            r = rights.get(a.id)
            if a.kind not in KIND_FOR[lane]:
                problems.append(Problem("WRONG_KIND", f"A {a.kind} file cannot be a shot.", owner[id(item)]))
            if r is None:
                problems.append(Problem("RIGHTS_MISSING", "A file has no rights record.", owner[id(item)]))
            elif channel.is_monetised and (r.editorial_only or not r.commercial_use_allowed):
                problems.append(
                    Problem(
                        "RIGHTS_NOT_COMMERCIAL",
                        "A file is not cleared for a monetised channel.",
                        owner[id(item)],
                    )
                )
            continue
        c = item
        if a is None or a.deleted_at is not None or a.quarantined:
            problems.append(Problem("ASSET_MISSING", "A file in the timeline is missing.", c.id))
            continue
        if a.kind not in KIND_FOR[lane]:
            problems.append(Problem("WRONG_KIND", f"A {a.kind} file cannot go on the {lane} lane.", c.id))
        r = rights.get(a.id)
        if r is None:
            problems.append(Problem("RIGHTS_MISSING", "A file has no rights record.", c.id))
        elif channel.is_monetised and (r.editorial_only or not r.commercial_use_allowed):
            problems.append(
                Problem("RIGHTS_NOT_COMMERCIAL", "A file is not cleared for a monetised channel.", c.id)
            )
        still = isinstance(c, VideoClip) and (c.still or a.kind == "IMAGE")
        if not still and a.duration_s is not None and c.out_s > float(a.duration_s) + EPS:
            problems.append(Problem("OUT_OF_RANGE", "A clip runs past the end of its file.", c.id))
    return problems


def check(db: Session, tl: Timeline, channel: Channel) -> list[Problem]:
    return [*check_structure(tl), *check_assets(db, tl, channel)]


# ------------------------------------------------------------------------------------------ edit ops
class SetDuration(_Strict):
    op: Literal["set_duration"]
    clip_id: str
    duration_s: Annotated[float, Field(gt=0, le=600)]


class TrimTail(_Strict):
    """Shorten (or lengthen) the pause after a scene's narration."""

    op: Literal["set_pause_after"]
    clip_id: str
    pause_s: Annotated[float, Field(ge=MIN_TAIL_S, le=10)]


class SetSourceIn(_Strict):
    op: Literal["set_source_in"]
    clip_id: str
    in_s: Annotated[float, Field(ge=0, le=3600)]


class RemoveScene(_Strict):
    op: Literal["remove_scene"]
    clip_id: str


class MoveScene(_Strict):
    op: Literal["move_scene"]
    clip_id: str
    to_position: Annotated[int, Field(ge=1, le=2000)]


class SetTransition(_Strict):
    op: Literal["set_transition"]
    clip_id: str
    type: Transition
    duration_s: Annotated[float, Field(ge=0, le=1.0)] = 0.4


class SetMotion(_Strict):
    op: Literal["set_motion"]
    clip_id: str
    motion: Motion


class SetGain(_Strict):
    op: Literal["set_gain"]
    clip_id: str
    gain_db: Annotated[float, Field(ge=-40, le=6)]


class SetMusic(_Strict):
    op: Literal["set_music"]
    gain_db: Annotated[float, Field(ge=-40, le=0)] | None = None
    duck_db: Annotated[float, Field(ge=-30, le=0)] | None = None


class SetCaptions(_Strict):
    """Draw the captions on the picture, or leave them to YouTube's caption button only."""

    op: Literal["set_captions"]
    burn_in: bool


class SetOverlayText(_Strict):
    op: Literal["set_overlay_text"]
    clip_id: str  # the scene clip
    text: Annotated[str, Field(max_length=80)]  # empty removes the overlay


Op = Annotated[
    SetDuration | TrimTail | SetSourceIn | RemoveScene | MoveScene | SetTransition | SetMotion | SetGain
    | SetMusic | SetOverlayText | SetCaptions,
    Field(discriminator="op"),
]  # fmt: skip


class OpList(BaseModel):
    ops: list[Op] = Field(min_length=1, max_length=50)


class EditError(ValueError):
    pass


def parse_ops(raw: list[dict[str, Any]]) -> list[Op]:
    try:
        return OpList.model_validate({"ops": raw}).ops
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"][1:])
        raise EditError(f"An edit is not valid ({where}: {first['msg']}).") from exc


def _scene(tl: Timeline, clip_id: str) -> tuple[int, VideoClip]:
    for i, c in enumerate(tl.video.clips):
        if c.id == clip_id:
            return i, c
    raise EditError(f"There is no scene clip {clip_id}.")


def _swap(tl: Timeline, lane: int, clips: list[Any]) -> Timeline:
    tracks = list(tl.tracks)
    tracks[lane] = tracks[lane].model_copy(update={"clips": clips})
    return tl.model_copy(update={"tracks": tuple(tracks)})


def _apply(tl: Timeline, op: Op) -> Timeline:
    narr = {c.scene_id: c for c in tl.narration.clips}
    if isinstance(op, SetCaptions):
        tracks = list(tl.tracks)
        tracks[4] = tl.captions.model_copy(update={"burn_in": op.burn_in})
        return tl.model_copy(update={"tracks": tuple(tracks)})
    if isinstance(op, SetMusic):
        beds = [m for m in tl.music.clips if m.layer == "music"]
        if not beds:
            raise EditError("This video has no music to change.")
        upd: dict[str, Any] = {}
        if op.gain_db is not None:
            upd["gain_db"] = op.gain_db
        if op.duck_db is not None:
            upd["duck_db"] = op.duck_db
        return _swap(tl, 3, [m.model_copy(update=upd) if m.layer == "music" else m for m in tl.music.clips])
    if isinstance(op, SetGain):
        for lane in (2, 3):
            clips = list(tl.tracks[lane].clips)  # type: ignore[union-attr]
            for i, c in enumerate(clips):
                if c.id == op.clip_id:
                    clips[i] = c.model_copy(update={"gain_db": op.gain_db})
                    return _swap(tl, lane, clips)
        raise EditError(f"There is no audio clip {op.clip_id}.")
    i, clip = _scene(tl, op.clip_id)
    video = list(tl.video.clips)
    if isinstance(op, RemoveScene):
        if len(video) == 1:
            raise EditError("The last scene cannot be removed.")
        del video[i]
        tl = _swap(tl, 0, video)
        tl = _swap(tl, 2, [c for c in tl.narration.clips if c.scene_id != clip.scene_id])
        return _swap(tl, 1, [g for g in tl.overlay.clips if g.scene_id != clip.scene_id])
    if isinstance(op, MoveScene):
        del video[i]
        video.insert(min(op.to_position, len(video) + 1) - 1, clip)
        return _swap(tl, 0, video)
    if isinstance(op, SetOverlayText):
        rest = [g for g in tl.overlay.clips if g.scene_id != clip.scene_id]
        if op.text.strip():
            rest.append(
                GraphicClip(
                    id=f"t-{clip.id}",
                    scene_id=clip.scene_id,
                    template_id="lower_third",
                    params={"text": op.text.strip()},
                    duration_s=OVERLAY_S,
                )
            )
        return _swap(tl, 1, rest)
    upd = {}
    if isinstance(op, SetDuration):
        need = min_duration(clip, narr.get(clip.scene_id))
        if op.duration_s < need - 1e-6:
            raise EditError(f"Scene {i + 1} must be at least {need:.1f} s, or its narration is cut.")
        upd["duration_s"] = _r(op.duration_s)
    elif isinstance(op, TrimTail):
        speech = narr.get(clip.scene_id)
        if speech is None:
            raise EditError(f"Scene {i + 1} has no narration.")
        upd["duration_s"] = _r(clip.transition_in.duration_s + LEAD_S + speech.duration_s + op.pause_s)
    elif isinstance(op, SetSourceIn):
        if clip.still:
            raise EditError(f"Scene {i + 1} is a picture: there is nothing to trim at its start.")
        length = clip.out_s - clip.in_s
        upd.update(in_s=_r(op.in_s), out_s=_r(op.in_s + length))
    elif isinstance(op, SetTransition):
        if i == 0 and op.type != "cut":
            raise EditError("The first scene has nothing before it to transition from.")
        dur = 0.0 if op.type == "cut" else op.duration_s
        upd["transition_in"] = TransitionIn(type=op.type, duration_s=dur)
    elif isinstance(op, SetMotion):
        if not clip.still:
            raise EditError(f"Scene {i + 1} is a moving clip; motion is for pictures.")
        gentle = any(e.gentle for e in clip.effects)
        upd["effects"] = ken_burns(op.motion, gentle=gentle)
    video[i] = clip.model_copy(update=upd)
    return _swap(tl, 0, video)


def apply_ops(tl: Timeline, ops: list[Op]) -> Timeline:
    """Apply owner or A17 edits, then lay the timeline out again. Raises :class:`EditError`."""
    for op in ops:
        tl = relayout(_apply(tl, op))
        # A transition or a later start can push a scene's narration past its end: grow the scene.
        narr = {c.scene_id: c for c in tl.narration.clips}
        grown = [
            c.model_copy(update={"duration_s": max(c.duration_s, min_duration(c, narr.get(c.scene_id)))})
            for c in tl.video.clips
        ]
        tl = relayout(_swap(tl, 0, grown))
    return tl


def summary(tl: Timeline, scene_text: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """A compact view of the scenes (for A17 and the Video Studio)."""
    narr = {c.scene_id: c for c in tl.narration.clips}
    text = {g.scene_id: str(g.params.get("text", "")) for g in tl.overlay.clips}
    out = []
    for pos, c in enumerate(tl.video.clips, start=1):
        n = narr.get(c.scene_id)
        out.append({
            "clip_id": c.id, "position": pos, "start_s": c.start_s, "duration_s": c.duration_s,
            "kind": "picture" if c.still else "video", "transition": c.transition_in.type,
            "shots": len(shot_spans(c)),
            "motion": c.effects[0].motion if c.effects else "none",
            "narration_s": n.duration_s if n else 0.0, "narration_clip_id": n.id if n else None,
            "overlay_text": text.get(c.scene_id, ""),
            "narration": (scene_text or {}).get(c.scene_id or "", "")[:160],
        })  # fmt: skip
    return out


# ------------------------------------------------------------------------------------------ versions
def latest(db: Session, project_id: uuid.UUID) -> TimelineVersion | None:
    return db.scalar(
        select(TimelineVersion)
        .where(TimelineVersion.project_id == project_id)
        .order_by(TimelineVersion.version.desc())
        .limit(1)
    )


def save(
    db: Session, project: VideoProject, tl: Timeline, *, by: tuple[str, str]
) -> tuple[TimelineVersion, bool]:
    """Store a new version unless it equals the latest one. Returns (version, created)."""
    sha = content_sha256(tl)
    last = latest(db, project.id)
    if last is not None and last.content_sha256 == sha:
        return last, False
    row = TimelineVersion(
        id=uuid7(), project_id=project.id, channel_id=project.channel_id,
        version=(last.version + 1) if last else 1, schema_version=SCHEMA_VERSION, timeline=tl.dump(),
        content_sha256=sha, created_by_type=by[0], created_by_id=by[1],
    )  # fmt: skip
    db.add(row)
    db.flush()
    return row, True


def json_schema() -> dict[str, Any]:
    """The JSON Schema of timeline v1 (``packages/shared/schemas/timeline.json``)."""
    schema = Timeline.model_json_schema(by_alias=True, mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://tubeforge.local/schemas/timeline.json"
    schema["title"] = "TubeForge timeline v1"
    return schema
