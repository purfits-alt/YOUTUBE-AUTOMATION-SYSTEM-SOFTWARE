"""A18 Thumbnail Design and the composer — Phase 10 step A (THUMBNAIL_SEO_SPEC §1).

When the final video passes its quality check the project is at PACKAGING and ``content.thumbnails``
runs (:func:`run_thumbnails`):

1. A18 proposes 3–5 concepts (text, layout, which moment of the video). Code keeps only honest ones:
   at most 6 words, no fake badges or bait phrases, numbers only from the script or the research,
   moments inside the video. Too few left, or no answer from the model: code adds concepts from the
   approved packaging promise, so there are always at least 3.
2. For a FRAME concept the sharpest well-lit still near that moment is taken from the owner's own
   final video; otherwise (or when none is sharp) the brand background is used.
3. The composer draws each 3840 × 2160 JPEG (Shorts 2160 × 3840), the checks run, and each variant is
   stored as a THUMBNAIL asset with its rights record.

The owner can change a variant's text (:func:`edit_thumbnail`), add their own picture
(:func:`add_owner_thumbnail`) and choose one (:func:`select_thumbnail`): a variant with a failed check
cannot be chosen. TubeForge never uploads anything here; the choice is used at upload (Phase 12).
"""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from PIL import Image
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from tubeforge_media.channel_art import FONT, Brand
from tubeforge_media.thumbnail import checks as chk
from tubeforge_media.thumbnail.compose import LAYOUTS, RENDERER, Aspect, Composed, Layout, compose
from tubeforge_media.thumbnail.frames import pick_frame

from tubeforge import progress
from tubeforge.assets import Rights, add_asset, blob_path, read_blob
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    Channel,
    MediaAsset,
    RenderJob,
    Scene,
    Thumbnail,
    TimelineVersion,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.logging import get_logger
from tubeforge.notifications import notify_owners
from tubeforge.research import forbidden
from tubeforge_agents.base import run_agent
from tubeforge_agents.content_agents import A18
from tubeforge_agents.discovery import PipelineError, _outcome_error
from tubeforge_agents.storyboard import _brief_claims, _language, channel_brand

log = get_logger(__name__)
JOB = "content.thumbnails"
MIN_VARIANTS = 3
MAX_VARIANTS = 5
MAX_WORDS = 6  # the agent is asked for ≤ 5; 6 is still allowed (warning), more is dropped
Source = Literal["AGENT", "CODE", "OWNER", "EDIT"]
Base = Literal["FRAME", "PROCEDURAL", "OWNER_PHOTO"]


class NotAllowedError(ValueError):
    """The owner's request cannot be done; the message says why."""


@dataclass
class Concept:
    concept: str
    overlay_text: str
    base: Base
    layout: Layout
    frame_time_s: float | None = None
    honesty_check: str = ""
    promise_change: bool = False
    source: Source = "AGENT"


@dataclass
class ThumbResult:
    batch: int
    rows: list[Thumbnail]
    dropped: list[str] = field(default_factory=list)
    by: str = "AGENT"


@dataclass(frozen=True)
class SceneTime:
    position: int
    start_s: float
    duration_s: float
    narration: str
    on_screen_text: str


def aspect_of(project: VideoProject) -> Aspect:
    return "16:9" if project.format == "LONG" else "9:16"


# ------------------------------------------------------------------------------------ the inputs
def final_video(db: Session, project: VideoProject) -> tuple[RenderJob, MediaAsset]:
    job = db.get(RenderJob, project.final_render_job_id) if project.final_render_job_id else None
    asset = db.get(MediaAsset, job.output_asset_id) if job and job.output_asset_id else None
    if job is None or asset is None:
        raise PipelineError("FAILED", "This project has no final video yet; render it first.")
    return job, asset


def scene_times(db: Session, job: RenderJob) -> list[SceneTime]:
    """Where each scene is in the final video (from the cut it was rendered from)."""
    version = db.get(TimelineVersion, job.timeline_version_id)
    if version is None:
        return []
    tl = tlm.parse(version.timeline)
    out: list[SceneTime] = []
    for pos, clip in enumerate(tl.video.clips, start=1):
        scene = db.get(Scene, uuid.UUID(clip.scene_id)) if clip.scene_id else None
        out.append(
            SceneTime(
                position=pos,
                start_s=round(clip.start_s, 2),
                duration_s=round(clip.duration_s, 2),
                narration=(scene.narration if scene else "")[:300],
                on_screen_text=((scene.on_screen_text or "") if scene else "")[:120],
            )
        )
    return out


def allowed_numbers(project: VideoProject, scenes: list[SceneTime], claims: list[dict[str, str]]) -> set[str]:
    """Numbers the thumbnail may show: said in the video, on screen, in the promise or the research."""
    promise = project.packaging_promise or {}
    texts = [project.working_title, *(str(v) for v in promise.values() if isinstance(v, str))]
    texts += [s.narration for s in scenes] + [s.on_screen_text for s in scenes]
    texts += [c.get("text", "") for c in claims]
    out: set[str] = set()
    for text in texts:
        out |= chk.numbers(text)
    return out


def _words(text: str, limit: int) -> str:
    return " ".join(text.split()[:limit])


# ----------------------------------------------------------------------------------- the concepts
def clean_concepts(
    raw: list[dict[str, Any]], *, allowed: set[str], duration_s: float, hook_s: float
) -> tuple[list[Concept], list[str]]:
    """Keep A18's honest concepts; say why the others were dropped."""
    kept: list[Concept] = []
    dropped: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    for i, c in enumerate(raw[:MAX_VARIANTS], start=1):
        text = " ".join(str(c.get("overlay_text", "")).split())[:40]
        why = None
        if chk.word_count(text) > MAX_WORDS:
            why = "more than 5 words"
        elif chk.fake_ui(text) or forbidden.scan(text):
            why = "misleading words"
        elif chk.numbers(text) - allowed:
            why = "a number the video does not say"
        layout = c.get("layout") if c.get("layout") in LAYOUTS else "LEFT_TEXT"
        base: Base = "FRAME" if c.get("base") == "FRAME" else "PROCEDURAL"  # no owner photo library yet
        t = c.get("frame_time_s")
        when = float(t) if isinstance(t, (int, float)) and base == "FRAME" else None
        if base == "FRAME":
            when = hook_s if when is None or not 0 <= when <= duration_s else when
        key = (text.lower(), str(layout), f"{base}:{round(when or -1)}")
        if why is None and key in seen:
            why = "the same as another concept"
        if why:
            dropped.append(f"Concept {i}: {why}.")
            continue
        seen.add(key)
        kept.append(
            Concept(
                concept=str(c.get("concept", ""))[:200] or "Thumbnail",
                overlay_text=text,
                base=base,
                layout=layout,  # type: ignore[arg-type]
                frame_time_s=round(when, 2) if when is not None else None,
                honesty_check=str(c.get("honesty_check", ""))[:200],
                promise_change=bool(c.get("promise_change")),
            )
        )
    return kept, dropped


def code_concepts(
    project: VideoProject, scenes: list[SceneTime], duration_s: float, have: list[Concept], allowed: set[str]
) -> list[Concept]:
    """Concepts from the approved promise, so there are always at least 3 honest variants."""
    promise = project.packaging_promise or {}
    texts = [
        str(promise.get("thumbnail_text_idea") or ""),
        _words(project.working_title, 5),
        _words(str(promise.get("title_idea") or ""), 5),
    ]
    texts = [
        " ".join(t.split())[:40]
        for t in texts
        if t.strip() and not chk.fake_ui(t) and not forbidden.scan(t) and not (chk.numbers(t) - allowed)
    ] or [""]
    hook = scenes[0] if scenes else None
    middle = scenes[len(scenes) // 2] if scenes else None
    hook_s = hook.start_s + hook.duration_s / 2 if hook else duration_s * 0.1
    mid_s = middle.start_s + middle.duration_s / 2 if middle else duration_s * 0.5
    plans: list[tuple[str, Base, Layout, float | None]] = [
        ("The promise over the hook scene", "FRAME", "LEFT_TEXT", hook_s),
        ("The promise on the brand colours", "PROCEDURAL", "CENTER", None),
        ("A key scene beside the promise", "FRAME", "SPLIT", mid_s),
        ("The promise over a key scene", "FRAME", "RIGHT_TEXT", mid_s),
    ]
    out: list[Concept] = []
    used = {(c.overlay_text.lower(), c.layout, c.base) for c in have}
    for i, (label, base, layout, when) in enumerate(plans):
        if len(have) + len(out) >= MIN_VARIANTS:
            break
        text = texts[i % len(texts)]
        if (text.lower(), layout, base) in used:
            continue
        used.add((text.lower(), layout, base))
        out.append(
            Concept(
                concept=label,
                overlay_text=text,
                base=base,
                layout=layout,
                frame_time_s=round(min(max(0.0, when), duration_s), 2) if when is not None else None,
                honesty_check="Uses the approved packaging promise, which the intro delivers.",
                source="CODE",
            )
        )
    return out


# -------------------------------------------------------------------------------------- drawing
def _rights(lineage: dict[str, Any]) -> Rights:
    return Rights(
        basis="SYSTEM_GENERATED",
        licence_name="Made by TubeForge from your own video and brand colours; font Source Sans Pro "
        "(SIL OFL 1.1)",
        licence_url=FONT["licence_url"],
        commercial_use_allowed=True,
        lineage={"renderer": RENDERER, "font": FONT, **lineage},
    )


def _store_thumbnail(
    db: Session,
    data_dir: Path,
    project: VideoProject,
    drawn: Composed,
    *,
    concept: Concept,
    batch: int,
    allowed: set[str],
    lineage: dict[str, Any],
    base_asset_id: uuid.UUID | None,
) -> Thumbnail:
    aspect = aspect_of(project)
    found = chk.run_checks(
        drawn.jpeg, aspect=aspect, overlay_text=concept.overlay_text, text=drawn.text, allowed_numbers=allowed
    )
    asset = add_asset(
        db, data_dir, drawn.jpeg, mime_type="image/jpeg", kind="THUMBNAIL",
        origin="RENDER" if concept.base == "FRAME" else "PROCEDURAL",
        rights=_rights({**lineage, "concept_source": concept.source}),
        created_by=("SYSTEM", RENDERER), channel_id=project.channel_id, project_id=project.id,
        width=drawn.image.width, height=drawn.image.height,
    )  # fmt: skip
    row = Thumbnail(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        asset_id=asset.id,
        aspect=aspect,
        concept=concept.concept,
        overlay_text=concept.overlay_text or None,
        checks=chk.as_json(found),
        passed_checks=chk.passed(found),
        batch=batch,
        design={
            "source": concept.source,
            "layout": concept.layout,
            "base": concept.base,
            "frame_time_s": concept.frame_time_s,
            "base_asset_id": str(base_asset_id) if base_asset_id else None,
            "honesty_check": concept.honesty_check,
            "promise_change": concept.promise_change,
            "text_box": list(drawn.text.box) if drawn.text else None,
            **({"edited_from": lineage["edited_from"]} if "edited_from" in lineage else {}),
        },
    )
    db.add(row)
    return row


def next_batch(db: Session, project_id: uuid.UUID) -> int:
    current = db.scalar(
        select(func.coalesce(func.max(Thumbnail.batch), 0)).where(Thumbnail.project_id == project_id)
    )
    return int(current or 0) + 1


def _frame_asset(
    db: Session, data_dir: Path, project: VideoProject, img: Image.Image, *, render: RenderJob, at: float
) -> MediaAsset:
    """Keep the still so the text can be changed later on the same picture."""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=92)
    return add_asset(
        db, data_dir, buf.getvalue(), mime_type="image/jpeg", kind="IMAGE", origin="RENDER",
        rights=Rights(
            basis="SYSTEM_GENERATED", licence_name="A still of your own final video",
            commercial_use_allowed=True,
            lineage={"use": "thumbnail base", "render_job_id": str(render.id),
                     "render_asset_id": str(render.output_asset_id), "frame_time_s": at},
        ),
        created_by=("SYSTEM", RENDERER), channel_id=project.channel_id, project_id=project.id,
        width=img.width, height=img.height, retention_class="INTERMEDIATE",
    )  # fmt: skip


def run_thumbnails(
    db: Session,
    gateway: Gateway,
    data_dir: Path,
    project_id: uuid.UUID,
    *,
    instruction: str = "",
    now: datetime | None = None,
) -> ThumbResult:
    project = db.get_one(VideoProject, project_id)
    if project.state != "PACKAGING":
        raise PipelineError("FAILED", f"The project is {project.state}, not PACKAGING.")
    channel = db.get_one(Channel, project.channel_id)
    render, video = final_video(db, project)
    duration = float(video.duration_s or 0) or sum(s.duration_s for s in scene_times(db, render)) or 1.0
    scenes = scene_times(db, render)
    claims = _brief_claims(db, project.id)
    allowed = allowed_numbers(project, scenes, claims)
    promise = project.packaging_promise or {}
    hook = scenes[0] if scenes else None
    hook_s = hook.start_s + hook.duration_s / 2 if hook else duration * 0.1
    intro_limit = 15.0 if project.format == "LONG" else 3.0
    intro = " ".join(s.narration for s in scenes if s.start_s < intro_limit)[:1500]
    progress.report(5, "Asking for thumbnail ideas")
    data = {
        "language": _language(channel),
        "format": project.format,
        "title": project.working_title[:200],
        "packaging_promise": {
            "title_idea": str(promise.get("title_idea") or project.working_title)[:100],
            "thumbnail_text_idea": str(promise.get("thumbnail_text_idea") or "")[:40],
            "promise_statement": str(promise.get("promise_statement") or "")[:200],
        },
        "intro": intro,
        "duration_s": round(min(duration, 7200), 2),
        "scenes": [
            {"position": s.position, "start_s": s.start_s, "duration_s": s.duration_s,
             "narration": s.narration, "on_screen_text": s.on_screen_text}
            for s in scenes[:40]
        ] or [{"position": 1, "start_s": 0, "duration_s": round(duration, 2)}],
        "claims": claims,
        "instruction": instruction[:300],
    }  # fmt: skip
    out = run_agent(db, gateway, A18, data, channel_id=project.channel_id, project_id=project.id,
                    idempotent=False, now=now)  # fmt: skip
    by = "AGENT"
    concepts: list[Concept] = []
    dropped: list[str] = []
    if out.data is None:
        err = _outcome_error(out)
        if err.status == "STOPPED":  # Emergency Stop: nothing more runs
            raise err
        log.info("thumbnails.no_agent_answer", project_id=str(project.id), why=err.message)
        dropped.append("No ideas from the model; made from your promise instead.")
        by = "CODE"
    else:
        concepts, dropped = clean_concepts(
            list(out.data.get("concepts", [])), allowed=allowed, duration_s=duration, hook_s=hook_s
        )
    extra = code_concepts(project, scenes, duration, concepts, allowed)
    if extra and by == "AGENT":
        by = "AGENT+CODE"
    concepts = (concepts + extra)[:MAX_VARIANTS]
    brand = channel_brand(db, channel)
    batch = next_batch(db, project.id)
    video_path = blob_path(data_dir, video.sha256, video.mime_type)
    frames: dict[float, tuple[Image.Image, MediaAsset] | None] = {}
    rows: list[Thumbnail] = []
    for i, concept in enumerate(concepts, start=1):
        progress.report(10 + 80 * (i - 1) // len(concepts), f"Drawing thumbnail {i} of {len(concepts)}")
        base_img: Image.Image | None = None
        base_asset: MediaAsset | None = None
        if concept.base == "FRAME" and concept.frame_time_s is not None:
            key = round(concept.frame_time_s, 1)
            if key not in frames:
                frame = pick_frame(video_path, concept.frame_time_s, duration)
                frames[key] = (
                    (frame.image, _frame_asset(db, data_dir, project, frame.image, render=render,
                                               at=frame.time_s))
                    if frame else None
                )  # fmt: skip
            got = frames[key]
            if got is None:  # no sharp, well-lit still there: the brand background instead
                concept.base, concept.frame_time_s = "PROCEDURAL", None
            else:
                base_img, base_asset = got
        drawn = compose(
            aspect=aspect_of(project), layout=concept.layout, overlay_text=concept.overlay_text,
            brand=brand, base=base_img,
        )  # fmt: skip
        rows.append(
            _store_thumbnail(
                db, data_dir, project, drawn, concept=concept, batch=batch, allowed=allowed,
                lineage={"render_job_id": str(render.id), "render_asset_id": str(video.id),
                         "frame_time_s": concept.frame_time_s, "palette": brand.palette},
                base_asset_id=base_asset.id if base_asset else None,
            )
        )  # fmt: skip
    db.flush()
    ok = sum(1 for r in rows if r.passed_checks)
    notify_owners(
        db,
        event_type="content.thumbnails_ready",
        severity="INFO",
        title="Thumbnails are ready to choose",
        body=f"{len(rows)} thumbnails for “{project.working_title[:80]}”, {ok} passed every check. "
        "Open Thumbnails to compare them at phone size and choose one.",
        dedup_key=f"thumbnails:{project.id}:{batch}",
        link=f"/projects/{project.id}/thumbnails",
        channel_id=project.channel_id,
        entity_type="video_project",
        entity_id=project.id,
    )
    db.commit()
    log.info("thumbnails.done", project_id=str(project.id), batch=batch, variants=len(rows), by=by)
    return ThumbResult(batch, rows, dropped, by)


# ------------------------------------------------------------------------------ owner's actions
def _editable(project: VideoProject) -> None:
    if project.state not in ("PACKAGING", "BLOCKED"):
        raise NotAllowedError("Thumbnails can be changed while the video is being packaged.")


def thumbnails_of(db: Session, project_id: uuid.UUID) -> list[Thumbnail]:
    return list(
        db.scalars(
            select(Thumbnail)
            .where(Thumbnail.project_id == project_id)
            .order_by(Thumbnail.batch.desc(), Thumbnail.created_at, Thumbnail.id)
            .limit(60)
        )
    )


def edit_thumbnail(
    db: Session, data_dir: Path, thumb: Thumbnail, *, overlay_text: str, layout: Layout
) -> Thumbnail:
    """A new variant with the owner's text and layout on the same picture (same batch)."""
    project = db.get_one(VideoProject, thumb.project_id)
    _editable(project)
    design = thumb.design or {}
    if design.get("source") == "OWNER":
        raise NotAllowedError("This is your own picture; change it in your app and upload it again.")
    text = " ".join(overlay_text.split())
    if chk.word_count(text) > MAX_WORDS:
        raise NotAllowedError("Use 5 words or fewer: longer text cannot be read on a phone.")
    if chk.fake_ui(text) or forbidden.scan(text):
        raise NotAllowedError(
            "That text looks like a fake badge or a bait phrase; YouTube treats it as misleading."
        )
    render, video = final_video(db, project)
    scenes = scene_times(db, render)
    allowed = allowed_numbers(project, scenes, _brief_claims(db, project.id))
    base_img: Image.Image | None = None
    base_id = design.get("base_asset_id")
    if base_id:
        base_asset = db.get(MediaAsset, uuid.UUID(str(base_id)))
        if base_asset is not None:
            with Image.open(io.BytesIO(read_blob(data_dir, base_asset))) as img:
                base_img = img.convert("RGB")
    channel = db.get_one(Channel, project.channel_id)
    brand: Brand = channel_brand(db, channel)
    concept = Concept(
        concept=f"Your text: {text}"[:200] if text else "Your version without text",
        overlay_text=text,
        base="FRAME" if base_img is not None else "PROCEDURAL",
        layout=layout,
        frame_time_s=design.get("frame_time_s"),
        honesty_check=str(design.get("honesty_check") or ""),
        source="EDIT",
    )
    drawn = compose(aspect=aspect_of(project), layout=layout, overlay_text=text, brand=brand, base=base_img)
    row = _store_thumbnail(
        db, data_dir, project, drawn, concept=concept, batch=thumb.batch, allowed=allowed,
        lineage={"render_job_id": str(render.id), "render_asset_id": str(video.id),
                 "frame_time_s": concept.frame_time_s, "edited_from": str(thumb.id)},
        base_asset_id=uuid.UUID(str(base_id)) if base_id and base_img is not None else None,
    )  # fmt: skip
    db.flush()
    return row


def add_owner_thumbnail(
    db: Session,
    data_dir: Path,
    project: VideoProject,
    data: bytes,
    mime: str,
    *,
    user_id: uuid.UUID,
    overlay_text: str = "",
) -> Thumbnail:
    """The owner's own picture (made in their app), checked like the others; its own batch."""
    _editable(project)
    aspect = aspect_of(project)
    text = " ".join(overlay_text.split())[:40]
    try:
        scenes = scene_times(db, final_video(db, project)[0])
    except PipelineError:
        scenes = []
    allowed = allowed_numbers(project, scenes, _brief_claims(db, project.id))
    found = chk.run_checks(data, aspect=aspect, overlay_text=text, text=None, allowed_numbers=allowed)
    with Image.open(io.BytesIO(data)) as img:
        size = img.size
    asset = add_asset(
        db, data_dir, data, mime_type=mime, kind="THUMBNAIL", origin="OWNER_UPLOAD",
        rights=Rights(
            basis="OWNER_CREATED", licence_name="Your own thumbnail", commercial_use_allowed=True,
            lineage={"use": "thumbnail", "confirmed_by": str(user_id)},
        ),
        created_by=("USER", str(user_id)), channel_id=project.channel_id, project_id=project.id,
        width=size[0], height=size[1],
    )  # fmt: skip
    row = Thumbnail(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        asset_id=asset.id,
        aspect=aspect,
        concept="Your own thumbnail",
        overlay_text=text or None,
        checks=chk.as_json(found),
        passed_checks=chk.passed(found),
        batch=next_batch(db, project.id),
        design={"source": "OWNER", "layout": None, "base": "OWNER_PHOTO", "frame_time_s": None},
    )
    db.add(row)
    db.flush()
    return row


def select_thumbnail(db: Session, project: VideoProject, thumb: Thumbnail) -> None:
    """The owner's choice (part of the upload approval later). A failed check cannot be chosen."""
    _editable(project)
    if not thumb.passed_checks:
        failed = [c.get("detail", "") for c in thumb.checks if c.get("status") == "FAIL"]
        raise NotAllowedError("This thumbnail failed a check: " + " ".join(failed)[:300])
    db.execute(
        update(Thumbnail)
        .where(Thumbnail.project_id == project.id, Thumbnail.selected.is_(True))
        .values(selected=False)
    )
    db.flush()
    thumb.selected = True
    project.selected_thumbnail_id = thumb.id
    db.flush()
