"""A20 captions — Phase 10 step C (VIDEO_PRODUCTION_SPEC §4 and §8, FRONTEND_SPECIFICATION §18).

When the final video passes its quality check the project is at PACKAGING and ``content.captions``
runs (:func:`run_captions`) next to the thumbnails and the SEO package. A20 is deterministic:

1. The final video's cut says where every narration clip plays and which scene it belongs to; the
   caption text is that scene's narration, exactly as written and spoken (no model).
2. FFmpeg finds where the voice speaks in each clip (``tubeforge_media.speech``); the cues are laid
   on that speech (``tubeforge.content.captions``), so pauses in the voice are pauses in the captions.
3. The track is checked (order, overlaps, line length, reading speed) and measured against the voice:
   the first caption of every clip must start within 200 ms of the voice (the sync check).
4. It is stored as an SRT file with a rights record (made by TubeForge from the owner's own script)
   in ``caption_tracks``, one row per language; Urdu must be read by the owner before upload.

The owner's edits (:func:`save_track`) are checked the same way against the speech measured here, so
the API never needs FFmpeg. Nothing is sent to YouTube here (captions are uploaded in Phase 12).
Captions drawn on the picture (gap G7) are timed the same way by the renderer
(:func:`timeline_segments`); this track is the one YouTube shows under its CC button.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_media import speech as sp
from tubeforge_media.render import tools as fft

from tubeforge import progress
from tubeforge.assets import Rights, add_asset, blob_path
from tubeforge.content import captions as cap
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    CaptionTrack,
    Channel,
    MediaAsset,
    RenderJob,
    Scene,
    TimelineVersion,
    VideoProject,
)
from tubeforge.logging import get_logger
from tubeforge.notifications import notify_owners
from tubeforge_agents.discovery import PipelineError
from tubeforge_agents.storyboard import _language
from tubeforge_agents.thumbnails import final_video

log = get_logger(__name__)
JOB = "content.captions"
AGENT = "A20"
MIME = "application/x-subrip"
HISTORY_MAX = 20


class NotAllowedError(ValueError):
    """The owner's request cannot be done; the message says why."""


class InvalidTrackError(ValueError):
    """The owner's captions break a rule; ``issues`` names the caption and why."""

    def __init__(self, issues: list[cap.Issue]) -> None:
        super().__init__("; ".join(f"{i.cue}: {i.message}" for i in issues if i.level == "ERROR"))
        self.issues = issues


@dataclass
class CaptionResult:
    track: CaptionTrack
    cues: list[cap.Cue]
    issues: list[cap.Issue]
    sync: cap.SyncResult


def needs_review(language: str) -> bool:
    return language in cap.REVIEW_LANGUAGES


# ------------------------------------------------------------------------------- the cut
def segments_of(
    db: Session,
    data_dir: Path,
    render: RenderJob,
    *,
    tools: fft.Ffmpeg | None,
    runner: fft.Runner | None = None,
) -> list[cap.Segment]:
    """Every narration clip of the final cut with its scene's text and where the voice speaks."""
    version = db.get(TimelineVersion, render.timeline_version_id)
    if version is None:
        return []
    return timeline_segments(db, data_dir, tlm.parse(version.timeline), tools=tools, runner=runner)


def timeline_segments(
    db: Session,
    data_dir: Path,
    tl: tlm.Timeline,
    *,
    tools: fft.Ffmpeg | None,
    runner: fft.Runner | None = None,
) -> list[cap.Segment]:
    """Every narration clip of a cut with its scene's text and where the voice speaks (also used by
    the renderer to draw the captions on the picture, gap G7)."""
    position = {c.scene_id: n for n, c in enumerate(tl.video.clips, start=1) if c.scene_id}
    out: list[cap.Segment] = []
    for clip in tl.narration.clips:
        scene = db.get(Scene, uuid.UUID(clip.scene_id)) if clip.scene_id else None
        text = scene.narration if scene else ""
        start, end = clip.start_s, clip.start_s + clip.duration_s
        speech: list[cap.Span] = []
        asset = db.get(MediaAsset, clip.asset_id)
        if tools is not None and asset is not None:
            path = blob_path(data_dir, asset.sha256, asset.mime_type)
            length = float(asset.duration_s or clip.out_s)
            try:
                found = sp.speech_spans(tools, path, length, runner=runner)
            except fft.RenderError as exc:
                log.warning("captions.speech_failed", asset_id=str(asset.id), why=str(exc)[:200])
                found = []
            for s in found:  # file time → video time, only the part of the file that is played
                a = max(s.start_s, clip.in_s) - clip.in_s + start
                b = min(s.end_s, clip.out_s) - clip.in_s + start
                a, b = max(a, start), min(b, end)
                if b - a >= sp.MIN_SPEECH_S:
                    speech.append(cap.Span(round(a, 3), round(b, 3)))
        out.append(
            cap.Segment(
                position.get(clip.scene_id, 0) if clip.scene_id else 0,
                round(start, 3),
                round(end, 3),
                text,
                tuple(speech),
            )
        )
    return sorted(out, key=lambda s: s.start_s)


# ------------------------------------------------------------------------------- storing
def latest_track(db: Session, project_id: uuid.UUID, language: str | None = None) -> CaptionTrack | None:
    q = select(CaptionTrack).where(CaptionTrack.project_id == project_id)
    if language:
        q = q.where(CaptionTrack.language == language)
    return db.scalar(q.order_by(CaptionTrack.updated_at.desc()).limit(1))


def tracks_of(db: Session, project_id: uuid.UUID) -> list[CaptionTrack]:
    return list(
        db.scalars(
            select(CaptionTrack).where(CaptionTrack.project_id == project_id).order_by(CaptionTrack.language)
        )
    )


def cues_of(data_dir: Path, db: Session, track: CaptionTrack) -> list[cap.Cue]:
    asset = db.get_one(MediaAsset, track.asset_id)
    path = blob_path(data_dir, asset.sha256, asset.mime_type)
    try:
        return cap.parse(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("captions.unreadable", track_id=str(track.id), why=str(exc)[:200])
        return []


def segments_from(track: CaptionTrack) -> list[cap.Segment]:
    return [cap.Segment.from_json(s) for s in (track.notes or {}).get("segments") or []]


def _store(
    db: Session,
    data_dir: Path,
    project: VideoProject,
    *,
    language: str,
    cues: list[cap.Cue],
    segments: list[cap.Segment],
    method: str,
    reviewed: bool,
    by: tuple[str, str],
    render_id: uuid.UUID | None,
    duration_s: float,
) -> tuple[CaptionTrack, list[cap.Issue], cap.SyncResult]:
    issues = cap.check_cues(cues, duration_s=duration_s)
    sync = cap.sync_check(cues, segments)
    owner = method == "OWNER_EDITED"
    rights = Rights(
        basis="OWNER_CREATED" if owner else "SYSTEM_GENERATED",
        licence_name="Your own captions" if owner else "Made by TubeForge from your own script (A20)",
        commercial_use_allowed=True,
        lineage={"agent": AGENT, "method": method, "language": language,
                 "render_job_id": str(render_id) if render_id else None},
    )  # fmt: skip
    asset = add_asset(
        db, data_dir, cap.to_srt(cues).encode("utf-8"), mime_type=MIME, kind="CAPTION",
        origin="OWNER_UPLOAD" if owner else "PROCEDURAL", rights=rights, created_by=by,
        channel_id=project.channel_id, project_id=project.id, duration_s=duration_s or None,
    )  # fmt: skip
    notes = {
        "segments": [s.as_json() for s in segments][:2000],
        "issues": cap.issues_json(issues)[:500],
        "duration_s": round(duration_s, 3),
        "by": f"{by[0]}:{by[1]}",
    }
    row = latest_track(db, project.id, language)
    now = datetime.now(UTC)
    if row is None:
        row = CaptionTrack(
            id=uuid7(), project_id=project.id, channel_id=project.channel_id, language=language,
            format="SRT", asset_id=asset.id, method=method, owner_reviewed=reviewed,
            sync_check=sync.as_json(), version=1, render_job_id=render_id,
            notes={**notes, "history": []}, created_at=now, updated_at=now,
        )  # fmt: skip
        db.add(row)
    else:
        history = [*((row.notes or {}).get("history") or []), str(row.asset_id)][-HISTORY_MAX:]
        row.asset_id = asset.id
        row.method = method
        row.owner_reviewed = reviewed
        row.sync_check = sync.as_json()
        row.version += 1
        row.render_job_id = render_id
        row.notes = {**notes, "history": history}
        row.updated_at = now
    db.flush()
    return row, issues, sync


# ------------------------------------------------------------------------------- A20
def run_captions(
    db: Session, data_dir: Path, project_id: uuid.UUID, *, runner: fft.Runner | None = None
) -> CaptionResult:
    project = db.get_one(VideoProject, project_id)
    if project.state != "PACKAGING":
        raise PipelineError("FAILED", f"The project is {project.state}, not PACKAGING.")
    channel: Channel = db.get_one(Channel, project.channel_id)
    language = _language(channel)
    render, video = final_video(db, project)
    progress.report(10, "Finding where the voice speaks")
    tools = fft.find() if runner is None else fft.Ffmpeg("ffmpeg", "ffprobe", 7)
    segments = segments_of(db, data_dir, render, tools=tools, runner=runner)
    duration = float(video.duration_s or 0) or max((s.end_s for s in segments), default=0.0)
    progress.report(60, "Timing the captions")
    cues = cap.build(segments, duration_s=duration)
    if not cues:
        raise PipelineError("FAILED", "The final video has no narration to make captions from.")
    row, issues, sync = _store(
        db, data_dir, project, language=language, cues=cues, segments=segments, method="SCRIPT_ALIGNED",
        reviewed=False, by=("AGENT", AGENT), render_id=render.id, duration_s=duration,
    )  # fmt: skip
    review = " Please read them once: Urdu captions need your check." if needs_review(language) else ""
    synced = {
        "PASS": "in time with the voice",
        "FAIL": "some need a look",
        "NOT_MEASURED": "timing not measured",
    }
    notify_owners(
        db,
        event_type="content.captions_ready",
        severity="INFO",
        title="Captions are ready",
        body=f"{len(cues)} captions for “{project.working_title[:80]}” ({synced[sync.status]}).{review}",
        dedup_key=f"captions:{project.id}:{language}:{row.version}",
        link=f"/projects/{project.id}/captions",
        channel_id=project.channel_id,
        entity_type="video_project",
        entity_id=project.id,
    )
    db.commit()
    log.info(
        "captions.done", project_id=str(project.id), cues=len(cues), sync=sync.status, version=row.version
    )
    return CaptionResult(row, cues, issues, sync)


# ------------------------------------------------------------------------------- owner's edits
def _tidy(text: str) -> str:
    return "\n".join(" ".join(line.split()) for line in text.strip().splitlines() if line.strip())


def _editable(project: VideoProject) -> None:
    if project.state not in ("PACKAGING", "BLOCKED"):
        raise NotAllowedError("Captions can be changed while the video is being packaged.")


def save_track(
    db: Session,
    data_dir: Path,
    project: VideoProject,
    track: CaptionTrack,
    *,
    base_version: int,
    cues: list[cap.Cue],
    user_id: uuid.UUID,
) -> CaptionResult:
    """The owner's captions: checked like A20's; an error refuses them. Saving counts as reviewed."""
    _editable(project)
    if track.version != base_version:
        raise NotAllowedError(
            f"A newer version ({track.version}) was saved meanwhile; reload the page and edit that one."
        )
    clean = [cap.Cue(round(c.start_s, 3), round(c.end_s, 3), _tidy(c.text)) for c in cues]
    duration = float((track.notes or {}).get("duration_s") or 0)
    issues = cap.check_cues(clean, duration_s=duration)
    if cap.has_errors(issues):
        raise InvalidTrackError(issues)
    row, issues, sync = _store(
        db, data_dir, project, language=track.language, cues=clean, segments=segments_from(track),
        method="OWNER_EDITED", reviewed=True, by=("USER", str(user_id)), render_id=track.render_job_id,
        duration_s=duration,
    )  # fmt: skip
    return CaptionResult(row, clean, issues, sync)


def mark_reviewed(
    db: Session, project: VideoProject, track: CaptionTrack, *, base_version: int
) -> CaptionTrack:
    """The owner has read the captions as they are."""
    _editable(project)
    if track.version != base_version:
        raise NotAllowedError("The captions changed meanwhile; reload the page and read the new version.")
    if any(i.get("level") == "ERROR" for i in (track.notes or {}).get("issues") or []):
        raise NotAllowedError("Fix the captions marked in red first.")
    track.owner_reviewed = True
    track.updated_at = datetime.now(UTC)
    db.flush()
    return track


def view_issues(track: CaptionTrack) -> list[dict[str, Any]]:
    return list((track.notes or {}).get("issues") or [])
