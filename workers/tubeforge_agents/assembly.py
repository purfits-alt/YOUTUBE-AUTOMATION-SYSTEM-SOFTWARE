"""A16 Video Production (auto-assemble) and A17 Video Editing (edit instructions) — Phase 9 step A.

**A16 (deterministic):** builds timeline JSON v1 from the current storyboard: one clip per scene (the
scene's stock or own video clip when it has one, else its picture with a slow Ken Burns move), the
selected narration take of every scene, the video's chosen music bed ducked under the narration,
transitions (a cut into the first scene, a quick wipe into pattern interrupts, a dissolve
elsewhere; Shorts cut) and a caption overlay on moving clips. Every asset must have a rights record
allowed for the channel, or the cut is refused. The same inputs always give the same timeline.

**A17 (hybrid):** turns the owner's plain-language instruction ("trim the intro", "a slower zoom on
scene 4") into the fixed edit operations of :mod:`tubeforge.content.timeline`. The model only
proposes operations; code checks and applies them, and the result is a new timeline version.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

from sqlalchemy.orm import Session

from tubeforge import progress
from tubeforge.content import timeline as tlm
from tubeforge.db.models import Channel, MediaAsset, Scene, TimelineVersion, VideoProject
from tubeforge.gateway.core import Gateway
from tubeforge_agents.discovery import PipelineError
from tubeforge_agents.narration import _current_scenes, selected_take, text_sha

ASSEMBLY_STATES = {"ASSEMBLY"}
EDIT_STATES = {"ASSEMBLY", "ROUGH_CUT_REVIEW"}
PHOTO_TEMPLATES = {"ken_burns_photo", "owner_cam_frame", "map_highlight"}
STILL_TEMPLATES = {"screen_recording_frame"}  # stays still: a screen must stay readable
A16 = ("AGENT", "A16_VIDEO_PRODUCTION")
MUSIC_FADE_IN_S = 1.0
MUSIC_FADE_OUT_S = 2.0


def _transition(scene: Scene, fmt: str) -> tlm.TransitionIn:
    if scene.position == 1 or fmt == "SHORT":
        return tlm.TransitionIn(type="cut", duration_s=0.0)
    if scene.pattern_interrupt:
        return tlm.TransitionIn(type="wipeleft", duration_s=0.3)
    return tlm.TransitionIn(type="dissolve", duration_s=0.4)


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
    tl = tlm.empty(fmt, fps=int((project.render_profile or {}).get("fps", 30)))
    video: list[tlm.VideoClip] = []
    narration: list[tlm.AudioClip] = []
    overlay: list[tlm.GraphicClip] = []
    missing: list[int] = []
    photo_turn = 0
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
        elif scene.template_id in PHOTO_TEMPLATES:
            effects = tlm.ken_burns(tlm.MOTIONS[photo_turn % len(tlm.MOTIONS)])
            photo_turn += 1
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
            )
        )
    if missing:
        listed = ", ".join(str(p) for p in missing[:10])
        raise PipelineError("FAILED", f"Scenes {listed} still need a picture or narration.")
    music: list[tlm.AudioClip] = []
    chosen = project.music or {}
    if chosen.get("asset_id"):
        bed = db.get(MediaAsset, uuid.UUID(str(chosen["asset_id"])))
        if bed is not None and bed.deleted_at is None:
            src = float(bed.duration_s or 1)
            music.append(
                tlm.AudioClip(
                    id="m1",
                    asset_id=bed.id,
                    out_s=round(src, 3),
                    duration_s=round(src, 3),
                    gain_db=float(chosen.get("volume_db", -18)),
                    fill="loop",
                    duck_under="narration",
                    fade_in_s=MUSIC_FADE_IN_S,
                    fade_out_s=MUSIC_FADE_OUT_S,
                )
            )
    tracks = (
        tl.video.model_copy(update={"clips": video}),
        tl.overlay.model_copy(update={"clips": overlay}),
        tl.narration.model_copy(update={"clips": narration}),
        tl.music.model_copy(update={"clips": music}),
        tl.captions,
    )
    built = tlm.relayout(tl.model_copy(update={"tracks": tracks}))
    if built.music.clips:  # loop the bed to the end, and never past its own length per loop
        m = built.music.clips[0]
        built = built.model_copy(
            update={
                "tracks": (*built.tracks[:3], built.music.model_copy(update={"clips": [m]}), built.captions)
            }
        )
    return built.model_copy(
        update={"meta": tlm.Meta(made_by="A16", note="Auto-assembled from the storyboard")}
    )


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
