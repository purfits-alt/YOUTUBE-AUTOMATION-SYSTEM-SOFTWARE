"""A16 Video Production (auto-assemble) and A17 Video Editing (edit instructions) — Phase 9 step A.

**A16 (deterministic):** builds timeline JSON v1 from the current storyboard: one clip per scene (the
scene's stock or own video clip when it has one, else its picture with a slow Ken Burns move), the
selected narration take of every scene, the video's chosen music bed ducked under the narration,
transitions (a cut into the first scene, a quick wipe into pattern interrupts, a dissolve
elsewhere; Shorts cut) and a caption overlay on moving clips. Every asset must have a rights record
allowed for the channel, or the cut is refused. The same inputs always give the same timeline.

**Shots (gap G7, owner request 2026-12-13: "put images according to scene length").** A scene is
shown as several shots, about one every 5 s (2.2 s in a Short), changing where a sentence starts
when one is near. The shots come from the scene's extra stock pictures and clips
(``template_params["shots"]``, filled by the stock-first job); a photo scene with too few gets new
framings of its own picture. Text and chart pictures stay one shot (their text must stay readable).
Every picture moves, and the moves take turns, so the video flows like one continuous camera.
Captions are drawn on the picture (``captions.burn_in``) unless the channel speaks a right-to-left
language; the owner can turn them off in the Video Studio.

**A17 (hybrid):** turns the owner's plain-language instruction ("trim the intro", "a slower zoom on
scene 4") into the fixed edit operations of :mod:`tubeforge.content.timeline`. The model only
proposes operations; code checks and applies them, and the result is a new timeline version.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, cast

from sqlalchemy.orm import Session

from tubeforge import progress
from tubeforge.content import timeline as tlm
from tubeforge.db.models import Channel, MediaAsset, Scene, TimelineVersion, VideoProject
from tubeforge.gateway.core import Gateway
from tubeforge_agents.discovery import PipelineError
from tubeforge_agents.narration import _current_scenes, selected_take, text_sha
from tubeforge_agents.storyboard import _language, _split

ASSEMBLY_STATES = {"ASSEMBLY"}
EDIT_STATES = {"ASSEMBLY", "ROUGH_CUT_REVIEW"}
PHOTO_TEMPLATES = {"ken_burns_photo", "owner_cam_frame", "map_highlight"}
STILL_TEMPLATES = {"screen_recording_frame"}  # stays still: a screen must stay readable
A16 = ("AGENT", "A16_VIDEO_PRODUCTION")
MUSIC_FADE_IN_S = 1.0
MUSIC_FADE_OUT_S = 2.0
#: Seconds per shot: the aim, the shortest and the longest (long-form, Short).
SHOT_S = {"LONG": (5.0, 3.0, 7.5), "SHORT": (2.2, 1.4, 3.5)}
SNAP_S = {"LONG": 1.5, "SHORT": 0.6}  # move a change this far to meet the start of a sentence
RTL = {"ur", "ar", "fa", "he", "ps", "sd"}  # captions stay a caption track (no font for them yet)


def shot_times(
    narration: str, *, speech_from_s: float, speech_s: float, length_s: float, fmt: str
) -> list[float]:
    """Where the picture changes inside a scene (seconds into the scene clip), deterministic.

    The scene is split into equal parts of about the aim length; each change moves to the nearest
    sentence start (by the share of words spoken before it) when one is close enough."""
    aim, shortest, _longest = SHOT_S.get(fmt, SHOT_S["LONG"])
    count = max(1, round(length_s / aim))
    if count == 1:
        return []
    sents = _split(narration)
    words = [len(x.split()) for x in sents]
    total = max(1, sum(words))
    starts: list[float] = []
    before = 0
    for w in words[:-1]:
        before += w
        starts.append(round(speech_from_s + speech_s * before / total, 3))
    times: list[float] = []
    last = 0.0
    for k in range(1, count):
        ideal = length_s * k / count
        near = min(starts, key=lambda t: abs(t - ideal), default=None)
        t = near if near is not None and abs(near - ideal) <= SNAP_S.get(fmt, 1.5) else ideal
        if t - last >= shortest and length_s - t >= shortest:
            times.append(round(t, 3))
            last = t
    return times


def _extra(db: Session, scene: Scene) -> list[MediaAsset]:
    """The scene's extra stock pictures and clips, in order (gap G7)."""
    out: list[MediaAsset] = []
    for raw in (scene.template_params or {}).get("shots", []) or []:
        try:
            asset = db.get(MediaAsset, uuid.UUID(str(raw.get("asset_id") if isinstance(raw, dict) else raw)))
        except ValueError:
            continue
        if asset is not None and asset.deleted_at is None and asset.kind in ("IMAGE", "VIDEO_CLIP"):
            out.append(asset)
    return out


def _transition(scene: Scene, fmt: str) -> tlm.TransitionIn:
    """Calm, natural joins (ADR-0043): a soft dissolve between scenes; a short dip through black
    where the script resets attention (no wipes or slides); Shorts keep their quick cuts."""
    if scene.position == 1 or fmt == "SHORT":
        return tlm.TransitionIn(type="cut", duration_s=0.0)
    if scene.pattern_interrupt:
        return tlm.TransitionIn(type="fade", duration_s=0.5)
    return tlm.TransitionIn(type="dissolve", duration_s=0.6)


def _media(db: Session, scene: Scene) -> MediaAsset | None:
    """The scene's own or stock video clip, when it has one."""
    raw = (scene.template_params or {}).get("media_asset_id")
    if not raw:
        return None
    try:
        asset = db.get(MediaAsset, uuid.UUID(str(raw)))
    except ValueError:
        return None
    return asset if asset is not None and asset.kind == "VIDEO_CLIP" and asset.deleted_at is None else None


def build(db: Session, project: VideoProject) -> tlm.Timeline:
    """The deterministic auto-assembly (no database writes)."""
    scenes = _current_scenes(db, project)
    if not scenes:
        raise PipelineError("FAILED", "There is no storyboard to assemble yet.")
    fmt = cast(Literal["LONG", "SHORT"], project.format)
    channel = db.get_one(Channel, project.channel_id)
    tl = tlm.empty(fmt, fps=int((project.render_profile or {}).get("fps", 30)))
    video: list[tlm.VideoClip] = []
    narration: list[tlm.AudioClip] = []
    overlay: list[tlm.GraphicClip] = []
    missing: list[int] = []
    turn = 0  # every moving picture takes the next move, so the camera never stops or repeats

    def move(gentle: bool = False) -> list[tlm.Effect]:
        nonlocal turn
        effects = tlm.ken_burns(tlm.MOTIONS[turn % len(tlm.MOTIONS)], gentle=gentle)
        turn += 1
        return effects

    for scene in scenes:
        sid = str(scene.id)
        take = selected_take(db, project.id, text_sha(scene.narration))
        if scene.visual_asset_id is None or take is None:
            missing.append(scene.position)
            continue
        speech = db.get_one(MediaAsset, take.audio_asset_id)
        speech_s = float(speech.duration_s or scene.duration_s or 1)
        trans = _transition(scene, fmt)
        length = round(trans.duration_s + tlm.LEAD_S + speech_s + tlm.TAIL_S, 3)
        narration.append(
            tlm.AudioClip(
                id=f"n{scene.position}",
                scene_id=sid,
                asset_id=speech.id,
                out_s=round(speech_s, 3),
                duration_s=round(speech_s, 3),
            )
        )
        clip = _media(db, scene)
        photo = clip is None and scene.template_id in PHOTO_TEMPLATES
        if clip is not None:
            src = float(clip.duration_s or length)
            video.append(
                tlm.VideoClip(
                    id=f"s{scene.position}",
                    scene_id=sid,
                    asset_id=clip.id,
                    out_s=round(min(src, length), 3),
                    duration_s=length,
                    fill="loop" if src < length - tlm.EPS else "none",
                    transition_in=trans,
                    shots=scene_shots(
                        db,
                        scene,
                        own=None,
                        moving=True,
                        trans_s=trans.duration_s,
                        speech_s=speech_s,
                        length_s=length,
                        fmt=fmt,
                        move=move,
                    ),
                )
            )
            caption = str((scene.template_params or {}).get("caption") or scene.on_screen_text or "").strip()
            if caption:
                overlay.append(
                    tlm.GraphicClip(
                        id=f"t{scene.position}",
                        scene_id=sid,
                        template_id="lower_third",
                        params={"text": caption[:80]},
                        duration_s=tlm.OVERLAY_S,
                    )
                )
            continue
        if scene.template_id in STILL_TEMPLATES:
            effects: list[tlm.Effect] = []
        elif photo:
            effects = move()
        else:
            effects = tlm.ken_burns("zoom_in", gentle=True)
        video.append(
            tlm.VideoClip(
                id=f"s{scene.position}",
                scene_id=sid,
                asset_id=scene.visual_asset_id,
                still=True,
                out_s=length,
                duration_s=length,
                effects=effects,
                transition_in=trans,
                shots=scene_shots(
                    db,
                    scene,
                    own=scene.visual_asset_id if photo else None,
                    moving=False,
                    trans_s=trans.duration_s,
                    speech_s=speech_s,
                    length_s=length,
                    fmt=fmt,
                    move=move,
                ),
            )
        )
    if missing:
        listed = ", ".join(str(p) for p in missing[:10])
        raise PipelineError("FAILED", f"Scenes {listed} still need a picture or narration.")
    music = sound_clips(db, project, {str(c.scene_id) for c in video if c.scene_id})
    tracks = (
        tl.video.model_copy(update={"clips": video}),
        tl.overlay.model_copy(update={"clips": overlay}),
        tl.narration.model_copy(update={"clips": narration}),
        tl.music.model_copy(update={"clips": music}),
        tl.captions.model_copy(update={"burn_in": _language(channel) not in RTL}),
    )
    # relayout loops the bed and the whole-video layers to the end, and puts a scene's own sound on
    # that scene (with a short fade in and out).
    built = tlm.relayout(tl.model_copy(update={"tracks": tracks}))
    return built.model_copy(
        update={"meta": tlm.Meta(made_by="A16", note="Auto-assembled from the storyboard")}
    )


def music_clips(db: Session, chosen: dict[str, Any] | None) -> list[tlm.AudioClip]:
    """The video's music bed as a music-lane clip (looped, ducked under the narration), or none."""
    if not (chosen or {}).get("asset_id"):
        return []
    bed = db.get(MediaAsset, uuid.UUID(str((chosen or {})["asset_id"])))
    if bed is None or bed.deleted_at is not None:
        return []
    src = round(float(bed.duration_s or 1), 3)
    return [
        tlm.AudioClip(
            id="m1", asset_id=bed.id, out_s=src, duration_s=src,
            gain_db=float((chosen or {}).get("volume_db", -18)), fill="loop", duck_under="narration",
            fade_in_s=MUSIC_FADE_IN_S, fade_out_s=MUSIC_FADE_OUT_S,
        )
    ]  # fmt: skip


def sound_clips(db: Session, project: VideoProject, scene_ids: set[str]) -> list[tlm.AudioClip]:
    """The whole music lane: the music bed, then the nature/ambience layers (Phase 15S step S3)."""
    return [*music_clips(db, project.music), *ambience_clips(db, project.ambience, scene_ids)]


def apply_sounds(db: Session, project: VideoProject, *, by: tuple[str, str]) -> TimelineVersion | None:
    """After the owner changes the music or the sound layers, put them on the current cut.

    Saved as a new cut version (and a new preview), like an edit, so the owner approves exactly what
    is rendered. Not through the edit operations, so A17 can never choose sounds. None when there is
    no cut yet, or it cannot be edited now (the next assembly uses the choice anyway).
    """
    last = tlm.latest(db, project.id)
    if last is None or project.state not in EDIT_STATES:
        return None
    tl = tlm.parse(last.timeline)
    lane = sound_clips(db, project, {str(c.scene_id) for c in tl.video.clips if c.scene_id})
    tracks = (*tl.tracks[:3], tl.music.model_copy(update={"clips": lane}), tl.captions)
    tl = tlm.relayout(tl.model_copy(update={"tracks": tracks}))
    problems = tlm.check(db, tl, db.get_one(Channel, project.channel_id))
    if problems:
        raise tlm.EditError(problems[0].message)
    note = f"Sounds changed: {sum(c.layer == 'ambience' for c in lane)} ambience clip(s)"
    tl = tl.model_copy(update={"meta": tlm.Meta(made_by=by[1], note=note, ops=[{"op": "set_sounds"}])})
    saved, _created = tlm.save(db, project, tl, by=by)
    from tubeforge_agents.rendering import request_proxy  # a preview with the new sound

    request_proxy(db, project)
    return saved


def ambience_clips(
    db: Session, layers: list[dict[str, Any]] | None, scene_ids: set[str]
) -> list[tlm.AudioClip]:
    """The video's nature/ambience layers (Phase 15S step S3) as music-lane clips.

    A layer is ``{asset_id, volume_db, scene_ids}``: ``scene_ids`` None plays it under the whole
    video, a list plays it under those scenes only. Every layer loops and is ducked under the
    narration with the music. A deleted sound, or a scene no longer in the cut, is left out.
    """
    out: list[tlm.AudioClip] = []
    for n, layer in enumerate((layers or [])[: tlm.MAX_AMBIENCE_LAYERS], start=1):
        sound = db.get(MediaAsset, uuid.UUID(str(layer["asset_id"])))
        if sound is None or sound.deleted_at is not None or sound.kind != "AUDIO_SFX":
            continue
        src = round(float(sound.duration_s or 1), 3)
        gain = float(layer.get("volume_db", -6))
        base = {
            "asset_id": sound.id, "out_s": src, "duration_s": src, "gain_db": gain,
            "fill": "loop", "duck_under": "narration", "layer": "ambience",
        }  # fmt: skip
        wanted = layer.get("scene_ids")
        if wanted is None:
            out.append(
                tlm.AudioClip(id=f"a{n}", fade_in_s=MUSIC_FADE_IN_S, fade_out_s=MUSIC_FADE_OUT_S, **base)
            )
            continue
        for k, scene_id in enumerate(str(x) for x in wanted):
            if scene_id in scene_ids:
                out.append(tlm.AudioClip(id=f"a{n}s{k + 1}", scene_id=scene_id, **base))
    return out


def scene_shots(
    db: Session,
    scene: Scene,
    *,
    own: uuid.UUID | None,
    moving: bool,
    trans_s: float,
    speech_s: float,
    length_s: float,
    fmt: str,
    move: Callable[[], list[tlm.Effect]],
) -> list[tlm.Shot]:
    """The shots of one scene clip (gap G7). ``own`` is the scene's photo when it may be framed
    anew; ``moving`` means the scene shows a video clip. A text or chart picture without extra
    pictures stays one shot, so its words stay readable."""
    extra = _extra(db, scene)
    changes = shot_times(
        scene.narration, speech_from_s=trans_s + tlm.LEAD_S, speech_s=speech_s, length_s=length_s, fmt=fmt
    )
    if own is None or moving:
        changes = changes[: len(extra)]
    return _shots(changes, extra, own, move)


def _shots(
    changes: list[float],
    extra: list[MediaAsset],
    own: uuid.UUID | None,
    move: Callable[[], list[tlm.Effect]],
) -> list[tlm.Shot]:
    """A shot at each change: the next extra picture or clip, else (photo scenes only) a new
    framing of the scene's own picture."""
    out: list[tlm.Shot] = []
    for n, at in enumerate(changes):
        if n < len(extra):
            asset = extra[n]
            still = asset.kind == "IMAGE"
            out.append(tlm.Shot(asset_id=asset.id, at_s=at, still=still, effects=move() if still else []))
        elif own is not None:
            out.append(tlm.Shot(asset_id=own, at_s=at, effects=move()))
    return out


def _refuse(problems: list[tlm.Problem]) -> None:
    if problems:
        first = "; ".join(f"{p.message} ({p.clip_id})" if p.clip_id else p.message for p in problems[:5])
        code = problems[0].code
        raise PipelineError("FAILED", f"{code}: {first}")


@dataclass
class AssemblyResult:
    version: TimelineVersion
    created: bool
    scenes: int
    duration_s: float


def run_assembly(db: Session, project_id: uuid.UUID) -> AssemblyResult:
    """A16: assemble the cut and save it as a new timeline version (job ``content.assemble``)."""
    project = db.get_one(VideoProject, project_id)
    if project.state not in ASSEMBLY_STATES:
        raise PipelineError("FAILED", f"The project is {project.state}, not ASSEMBLY.")
    from tubeforge.config import get_settings
    from tubeforge_agents.sound_style import auto_sounds  # Phase 15S step S4

    auto_sounds(db, get_settings().resolved_data_dir, project, _current_scenes(db, project))
    progress.report(20, "Putting the scenes, narration and music on the timeline")
    tl = build(db, project)
    progress.report(70, "Checking every file and its rights")
    _refuse(tlm.check(db, tl, db.get_one(Channel, project.channel_id)))
    row, created = tlm.save(db, project, tl, by=A16)
    from tubeforge_agents.rendering import request_proxy  # the preview for the owner's review

    request_proxy(db, project)
    return AssemblyResult(row, created, len(tl.video.clips), tl.duration_s)


# --------------------------------------------------------------------------------------- edits
def edit(
    db: Session,
    project: VideoProject,
    base_version: int,
    raw_ops: list[dict[str, Any]],
    *,
    by: tuple[str, str],
    note: str = "",
) -> tuple[TimelineVersion, bool]:
    """Apply edit operations to the given version and save the result (owner or A17)."""
    if project.state not in EDIT_STATES:
        raise tlm.EditError(f"The cut cannot be edited while the project is {project.state}.")
    last = tlm.latest(db, project.id)
    if last is None:
        raise tlm.EditError("There is no cut yet. Assemble the video first.")
    if last.version != base_version:
        raise tlm.EditError(
            f"The cut changed (now version {last.version}). Reload it and make your edit again."
        )
    ops = tlm.parse_ops(raw_ops)
    tl = tlm.apply_ops(tlm.parse(last.timeline), ops)
    problems = tlm.check(db, tl, db.get_one(Channel, project.channel_id))
    if problems:
        raise tlm.EditError(problems[0].message)
    tl = tl.model_copy(
        update={
            "meta": tlm.Meta(made_by=by[1], note=note[:500], ops=[o.model_dump(mode="json") for o in ops])
        }
    )
    saved = tlm.save(db, project, tl, by=by)
    from tubeforge_agents.rendering import request_proxy  # a preview of the edited cut

    request_proxy(db, project)
    return saved


@dataclass
class ShotsResult:
    version: TimelineVersion
    created: bool
    fetched: int  # new stock pictures and clips
    shots: int  # shots in the cut


def add_shots(
    db: Session,
    box: Any,
    data_dir: Path,
    project: VideoProject,
    *,
    by: tuple[str, str],
    http_for: Any = None,
) -> ShotsResult:
    """The Video Studio's *More pictures for long scenes* (gap G7): fetch the extra free stock
    pictures the scenes still need (when a stock source is on), give every scene of the CURRENT cut
    its shots (the owner's edits are kept) and draw the captions on the picture. A new version and
    a new preview."""
    if project.state not in EDIT_STATES:
        raise tlm.EditError(f"The cut cannot be changed while the project is {project.state}.")
    last = tlm.latest(db, project.id)
    if last is None:
        raise tlm.EditError("There is no cut yet. Assemble the video first.")
    scenes = _current_scenes(db, project)
    fetched = 0
    if box is not None:
        from tubeforge_agents.stock_media import fill_more_shots

        fetched = fill_more_shots(db, box, data_dir, project, scenes, http_for=http_for)
    tl = tlm.parse(last.timeline)
    fmt = tl.format
    narr = {c.scene_id: c for c in tl.narration.clips}
    by_id = {str(s.id): s for s in scenes}
    turn = 0

    def move() -> list[tlm.Effect]:
        nonlocal turn
        effects = tlm.ken_burns(tlm.MOTIONS[turn % len(tlm.MOTIONS)])
        turn += 1
        return effects

    clips = []
    for c in tl.video.clips:
        scene, speech = by_id.get(c.scene_id or ""), narr.get(c.scene_id)
        if scene is None or speech is None:
            clips.append(c)
            continue
        photo = c.still and scene.template_id in PHOTO_TEMPLATES and c.asset_id == scene.visual_asset_id
        shots = scene_shots(
            db, scene, own=c.asset_id if photo else None, moving=not c.still,
            trans_s=c.transition_in.duration_s, speech_s=speech.duration_s, length_s=c.duration_s,
            fmt=fmt, move=move,
        )  # fmt: skip
        clips.append(c.model_copy(update={"shots": shots}))
    channel = db.get_one(Channel, project.channel_id)
    tracks = list(tl.tracks)
    tracks[0] = tl.video.model_copy(update={"clips": clips})
    tracks[4] = tl.captions.model_copy(update={"burn_in": _language(channel) not in RTL})
    tl = tlm.relayout(tl.model_copy(update={"tracks": tuple(tracks)}))
    _refuse(tlm.check(db, tl, channel))
    tl = tl.model_copy(update={"meta": tlm.Meta(made_by=by[1], note="More pictures for long scenes")})
    saved, created = tlm.save(db, project, tl, by=by)
    if created:
        from tubeforge_agents.rendering import request_proxy  # a preview of the new cut

        request_proxy(db, project)
    return ShotsResult(saved, created, fetched, sum(len(tlm.shot_spans(c)) for c in clips))


def scene_texts(db: Session, project: VideoProject) -> dict[str, str]:
    return {str(s.id): s.narration for s in _current_scenes(db, project)}


def run_instruction(
    db: Session,
    gateway: Gateway,
    project_id: uuid.UUID,
    base_version: int,
    instruction: str,
    *,
    user_id: str,
    now: datetime | None = None,
) -> TimelineVersion:
    """A17: the owner's instruction → edit operations (proposed by the model, checked by code)."""
    from tubeforge_agents.base import run_agent
    from tubeforge_agents.content_agents import VideoEditingAgent
    from tubeforge_agents.discovery import _outcome_error

    project = db.get_one(VideoProject, project_id)
    last = tlm.latest(db, project.id)
    if last is None:
        raise PipelineError("FAILED", "There is no cut yet. Assemble the video first.")
    tl = tlm.parse(last.timeline)
    progress.report(20, "Reading your instruction")
    out = run_agent(
        db, gateway, VideoEditingAgent(),
        {"instruction": instruction[:1000], "format": project.format,
         "scenes": tlm.summary(tl, scene_texts(db, project)),
         "has_music": bool(tl.music.clips)},
        channel_id=project.channel_id, project_id=project.id, idempotent=False, now=now,
    )  # fmt: skip
    if out.data is None:
        raise _outcome_error(out)
    if "refusal" in out.data:
        raise PipelineError("FAILED", str(out.data["refusal"].get("reason", "The instruction was refused.")))
    progress.report(70, "Checking and applying the edits")
    try:
        row, _ = edit(
            db, project, base_version, list(out.data.get("ops", [])),
            by=("AGENT", "A17_VIDEO_EDITING"),
            note=f"{str(out.data.get('summary', ''))[:300]} (asked by {user_id[:8]}: {instruction[:120]})",
        )  # fmt: skip
    except tlm.EditError as exc:
        raise PipelineError("FAILED", f"The edit could not be made: {exc}") from exc
    return row
