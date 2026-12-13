"""A19 YouTube SEO and the AI-disclosure assessment — Phase 10 step B (THUMBNAIL_SEO_SPEC §2–3).

When the final video passes its quality check the project is at PACKAGING and ``content.seo`` runs
(:func:`run_seo`) next to the thumbnails:

1. A19 writes 3–5 titles, the description's first lines and body, tags, hashtags and chapters (by
   scene). Code keeps only what passes YouTube's limits and TubeForge's honesty rules
   (``tubeforge.content.seo``): misleading titles and numbers the video does not say are dropped, tags
   are cut to 500 characters counted YouTube's way, links the model made up are removed.
2. Chapter times come from the final video's own cut, not from the model; short ones are joined so
   each is at least 10 s, and fewer than 3 means no chapters (YouTube's rule).
3. Code writes the description: A19's text, the chapters, the sources the fact-check used, the credit
   lines that licences require, and the hashtags; it is cut to 5000 bytes.
4. The AI-disclosure value is worked out from the files in the final video and the external-edit
   declaration (``tubeforge.content.disclosure``); the owner confirms it before upload.

No answer from the model: a package from the approved promise is stored instead, so the owner always
has something to edit. The owner's edits (:func:`save_package`) are checked the same way and make a
new version. Nothing is sent to YouTube here (Phase 12 uploads the chosen values).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge import progress
from tubeforge.content import disclosure as dis
from tubeforge.content import seo as rules
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AssetRights,
    Channel,
    DisclosureAssessment,
    ExternalEditSession,
    FactCheckClaim,
    MediaAsset,
    RenderJob,
    SeoPackage,
    SourceDocument,
    TimelineVersion,
    VideoIdea,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.logging import get_logger
from tubeforge.notifications import notify_owners
from tubeforge_agents.base import run_agent
from tubeforge_agents.content_agents import A19
from tubeforge_agents.discovery import PipelineError, _outcome_error
from tubeforge_agents.storyboard import _brief_claims, _language
from tubeforge_agents.thumbnails import SceneTime, allowed_numbers, final_video, scene_times

log = get_logger(__name__)
JOB = "content.seo"
MIN_TITLES = 3
MAX_TITLES = 5
MAX_SOURCES = 10


class NotAllowedError(ValueError):
    """The owner's request cannot be done; the message says why."""


class InvalidPackageError(ValueError):
    """The owner's edit breaks a rule; ``issues`` says which field and why."""

    def __init__(self, issues: list[rules.Issue]) -> None:
        super().__init__("; ".join(f"{i.field}: {i.message}" for i in issues if i.level == "ERROR"))
        self.issues = issues


@dataclass
class Package:
    title_options: list[str]
    summary: str
    body: str
    tags: list[str]
    hashtags: list[str]
    chapters: list[rules.Chapter]
    category_hint: str = ""
    made_for_kids_hint: dict[str, Any] = field(default_factory=dict)
    dropped: list[str] = field(default_factory=list)


@dataclass
class SeoResult:
    package: SeoPackage
    assessment: DisclosureAssessment
    by: str


# ------------------------------------------------------------------------------------ the inputs
def sources_of(db: Session, project_id: uuid.UUID) -> list[tuple[str, str]]:
    """(title, url) of the documents that back the video's supported claims, in first-use order."""
    ids: list[uuid.UUID] = []
    for c in db.scalars(
        select(FactCheckClaim)
        .where(FactCheckClaim.project_id == project_id, FactCheckClaim.verdict == "SUPPORTED")
        .order_by(FactCheckClaim.created_at)
    ):
        ids += [i for i in c.source_document_ids if i not in ids]
    if not ids:
        return []
    docs = {d.id: d for d in db.scalars(select(SourceDocument).where(SourceDocument.id.in_(ids)))}
    out: list[tuple[str, str]] = []
    for i in ids:
        d = docs.get(i)
        if d and d.url not in {u for _t, u in out}:
            out.append(((d.title or d.url)[:120], d.url))
    return out[:MAX_SOURCES]


@dataclass(frozen=True)
class CutFiles:
    elements: list[dis.Element]
    credits: list[str]


def cut_files(db: Session, render: RenderJob) -> CutFiles:
    """What is in the final video: each file's origin (for the disclosure) and required credit lines."""
    version = db.get(TimelineVersion, render.timeline_version_id)
    if version is None:
        return CutFiles([], [])
    tl = tlm.parse(version.timeline)
    lanes: list[tuple[str, uuid.UUID]] = [
        *(("video", a) for _clip, a in tlm.video_files(tl)),  # with each scene's extra shots
        *(("narration", c.asset_id) for c in tl.narration.clips),
        *(("music", c.asset_id) for c in tl.music.clips),
    ]
    ids = {a for _l, a in lanes}
    assets = {a.id: a for a in db.scalars(select(MediaAsset).where(MediaAsset.id.in_(ids)))} if ids else {}
    rights = (
        {r.asset_id: r for r in db.scalars(select(AssetRights).where(AssetRights.asset_id.in_(ids)))}
        if ids
        else {}
    )
    elements: list[dis.Element] = []
    credits: list[str] = []
    for lane, asset_id in lanes:
        asset = assets.get(asset_id)
        if asset is None:
            continue
        r = rights.get(asset_id)
        lineage = (r.lineage if r else None) or {}
        elements.append(
            dis.Element(
                lane=lane,  # type: ignore[arg-type]
                origin=asset.origin,
                style=str(lineage.get("style") or "") or None,
                depicts_real_person=bool(lineage.get("depicts_real_person")),
            )
        )
        if r and r.attribution_required and r.attribution_text:
            line = " ".join(r.attribution_text.split())[:300]
            if line not in credits:
                credits.append(line)
    if tl.overlay.clips:
        elements.append(dis.Element(lane="graphics", origin="GRAPHIC"))
    return CutFiles(elements, credits[:30])


def external_declaration(db: Session, render: RenderJob) -> tuple[dis.AiContent | None, str]:
    """The owner's AI statement when the final video came back from another app (ADR-0021)."""
    if render.output_asset_id is None:
        return None, ""
    session = db.scalar(
        select(ExternalEditSession)
        .where(ExternalEditSession.returned_asset_id == render.output_asset_id)
        .order_by(ExternalEditSession.started_at.desc())
        .limit(1)
    )
    decl = (session.declaration if session else None) or {}
    value = decl.get("ai_content")
    if value in ("NONE", "NOT_REALISTIC", "REALISTIC"):
        return value, str(decl.get("ai_note") or "")
    return None, ""


def assess_disclosure(db: Session, render: RenderJob) -> dis.Assessment:
    files = cut_files(db, render)
    ai, note = external_declaration(db, render)
    return dis.assess(files.elements, external_ai=ai, ai_note=note)


# ---------------------------------------------------------------------------------- the package
def _clean_text(text: str, limit: int) -> str:
    """A19's prose: no links it made up, no < or >, tidy spacing."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[<>]", "", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(lines).strip()[:limit]


def chapters_from_scenes(
    picks: list[tuple[int, str]], scenes: list[SceneTime], duration_s: float
) -> tuple[list[rules.Chapter], list[str]]:
    """Chapter times from the cut: scene ``position`` → its start. Too-short chapters are joined into the
    one before; fewer than 3 left means none (YouTube shows no chapters then)."""
    start_of = {s.position: int(s.start_s) for s in scenes}
    raw = sorted({start_of[p]: t for p, t in picks if p in start_of}.items())
    if not raw:
        return [], []
    raw[0] = (0, raw[0][1])
    out: list[tuple[int, str]] = []
    for start, title in raw:
        if out and start - out[-1][0] < rules.CHAPTER_MIN_S:
            continue
        out.append((start, " ".join(title.split())[: rules.CHAPTER_TITLE_MAX]))
    while out and duration_s - out[-1][0] < rules.CHAPTER_MIN_S:
        out.pop()
    if len(out) < rules.CHAPTERS_MIN:
        return [], ["Chapters left out: the video has fewer than 3 parts of 10 seconds or more."]
    return [rules.Chapter(s, t or f"Part {i}") for i, (s, t) in enumerate(out, start=1)], []


def clean_package(
    raw: dict[str, Any],
    *,
    project: VideoProject,
    scenes: list[SceneTime],
    duration_s: float,
    allowed: set[str],
) -> Package:
    """Keep what passes the rules from A19's answer; say what was dropped and why."""
    dropped: list[str] = []
    titles: list[str] = []
    for i, t in enumerate(list(raw.get("title_options", []))[:MAX_TITLES], start=1):
        title = " ".join(str(t).split())
        errors = [x for x in rules.check_title(title, allowed_numbers=allowed) if x.level == "ERROR"]
        if errors:
            dropped.append(f"Title {i}: {errors[0].message}")
        elif title.lower() not in {x.lower() for x in titles}:
            titles.append(title)
    tags: list[str] = []
    for t in raw.get("tags", []):
        tag = rules.clean_tag(str(t))
        if not tag or tag.lower() in {x.lower() for x in tags} or rules.deceptive(tag):
            continue
        if rules.tags_length([*tags, tag]) > rules.TAGS_MAX_CHARS or len(tags) >= rules.TAGS_GOOD[1]:
            dropped.append("Some tags left out: YouTube allows 500 characters of tags.")
            break
        tags.append(tag)
    hashtags: list[str] = []
    for h in raw.get("hashtags", []):
        tag = rules.clean_hashtag(str(h))
        if tag and tag.lower() not in {x.lower() for x in hashtags} and not rules.deceptive(tag):
            hashtags.append(tag)
    hashtags = hashtags[: rules.HASHTAGS_GOOD]
    chapters: list[rules.Chapter] = []
    if project.format == "LONG":
        picks = [
            (int(c.get("scene", 0)), str(c.get("title", "")))
            for c in raw.get("chapters", [])
            if isinstance(c, dict) and not rules.deceptive(str(c.get("title", "")))
        ]
        chapters, why = chapters_from_scenes(picks, scenes, duration_s)
        dropped += why
    summary = _clean_text(str(raw.get("summary", "")), 400)
    body = _clean_text(str(raw.get("body", "")), 3000)
    for name, text in (("summary", summary), ("body", body)):
        if rules.deceptive(text):
            dropped.append(f"The description {name} had misleading words and was left out.")
            if name == "summary":
                summary = ""
            else:
                body = ""
    hint = raw.get("made_for_kids_hint") if isinstance(raw.get("made_for_kids_hint"), dict) else {}
    return Package(
        title_options=titles,
        summary=summary,
        body=body,
        tags=tags,
        hashtags=hashtags,
        chapters=chapters,
        category_hint=str(raw.get("category_hint", ""))[:60],
        made_for_kids_hint={"value": bool(hint.get("value")), "reason": str(hint.get("reason", ""))[:300]}
        if hint
        else {},
        dropped=dropped,
    )


def code_titles(project: VideoProject, have: list[str], allowed: set[str]) -> list[str]:
    """Titles from the approved promise, so there are always some to choose from."""
    promise = project.packaging_promise or {}
    out: list[str] = []
    for t in (str(promise.get("title_idea") or ""), project.working_title):
        title = " ".join(t.split())[: rules.TITLE_MAX]
        if not title or title.lower() in {x.lower() for x in [*have, *out]}:
            continue
        if not [x for x in rules.check_title(title, allowed_numbers=allowed) if x.level == "ERROR"]:
            out.append(title)
    return out[: max(0, MIN_TITLES - len(have))] if have else out


def build_description(pkg: Package, *, sources: list[tuple[str, str]], credits: list[str], fmt: str) -> str:
    """The description in YouTube's usual order; the body is shortened if it would pass 5000 bytes."""
    tail: list[str] = []
    if pkg.chapters and fmt == "LONG":
        tail.append("Chapters\n" + rules.chapters_text(pkg.chapters))
    if sources:
        tail.append("Sources\n" + "\n".join(f"- {t}: {u}" for t, u in sources))
    if credits:
        tail.append("Credits\n" + "\n".join(f"- {c}" for c in credits))
    if pkg.hashtags:
        tail.append(" ".join(pkg.hashtags))
    head = pkg.summary
    end = "\n\n".join(tail)
    room = rules.DESCRIPTION_MAX_BYTES - rules.byte_len(head) - rules.byte_len(end) - 8
    body = rules.cut_bytes(pkg.body, max(0, room))
    text = "\n\n".join(p for p in (head, body, end) if p.strip())
    return rules.cut_bytes(text, rules.DESCRIPTION_MAX_BYTES)


def parse_chapters(rows: list[dict[str, Any]]) -> list[rules.Chapter]:
    return [rules.Chapter(int(r.get("start_s", 0)), str(r.get("title", ""))) for r in rows]


def next_version(db: Session, project_id: uuid.UUID) -> int:
    current = db.scalar(
        select(func.coalesce(func.max(SeoPackage.version), 0)).where(SeoPackage.project_id == project_id)
    )
    return int(current or 0) + 1


def latest_package(db: Session, project_id: uuid.UUID) -> SeoPackage | None:
    return db.scalar(
        select(SeoPackage)
        .where(SeoPackage.project_id == project_id)
        .order_by(SeoPackage.version.desc())
        .limit(1)
    )


def latest_assessment(db: Session, project_id: uuid.UUID) -> DisclosureAssessment | None:
    return db.scalar(
        select(DisclosureAssessment)
        .where(DisclosureAssessment.project_id == project_id)
        .order_by(DisclosureAssessment.created_at.desc(), DisclosureAssessment.id.desc())
        .limit(1)
    )


def _sha(row: SeoPackage) -> str:
    return rules.package_sha(
        {
            "title_options": row.title_options, "selected_title": row.selected_title,
            "description": row.description, "tags": row.tags, "hashtags": row.hashtags,
            "chapters": row.chapters, "category_id": row.category_id,
            "default_language": row.default_language, "made_for_kids": row.made_for_kids,
        }
    )  # fmt: skip


def _store(
    db: Session,
    project: VideoProject,
    *,
    titles: list[str],
    selected: str | None,
    description: str,
    tags: list[str],
    hashtags: list[str],
    chapters: list[rules.Chapter],
    language: str,
    duration_s: float,
    allowed: set[str],
    by: tuple[str, str],
    notes: dict[str, Any],
    previous: SeoPackage | None,
) -> tuple[SeoPackage, list[rules.Issue]]:
    issues = rules.check_package(
        title=selected, title_options=titles, description=description, tags=tags, hashtags=hashtags,
        chapters=chapters, duration_s=duration_s, fmt=project.format, allowed_numbers=allowed,
    )  # fmt: skip
    playlists: list[str] = []
    if project.idea_id:
        idea = db.get(VideoIdea, project.idea_id)
        if idea and idea.pillar:
            playlists.append(idea.pillar[:150])
    row = SeoPackage(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        version=next_version(db, project.id),
        title_options=titles,
        selected_title=selected,
        description=description,
        tags=tags,
        hashtags=hashtags,
        chapters=[{"start_s": c.start_s, "title": c.title} for c in chapters],
        playlist_suggestions=playlists,
        category_id=previous.category_id if previous else None,
        default_language=language,
        default_audio_language=language,
        made_for_kids=previous.made_for_kids if previous else None,
        made_for_kids_decided_by=previous.made_for_kids_decided_by if previous else None,
        made_for_kids_decided_at=previous.made_for_kids_decided_at if previous else None,
        misleading_check=rules.as_json(issues),
        content_sha256="",
        created_by_type=by[0],
        created_by_id=by[1],
        notes={**notes, "duration_s": round(duration_s, 2)},
    )
    row.content_sha256 = _sha(row)
    db.add(row)
    return row, issues


def run_seo(
    db: Session,
    gateway: Gateway,
    project_id: uuid.UUID,
    *,
    instruction: str = "",
    now: datetime | None = None,
) -> SeoResult:
    project = db.get_one(VideoProject, project_id)
    if project.state != "PACKAGING":
        raise PipelineError("FAILED", f"The project is {project.state}, not PACKAGING.")
    channel: Channel = db.get_one(Channel, project.channel_id)
    render, video = final_video(db, project)
    scenes = scene_times(db, render)
    duration = float(video.duration_s or 0) or sum(s.duration_s for s in scenes) or 1.0
    claims = _brief_claims(db, project.id)
    allowed = allowed_numbers(project, scenes, claims)
    promise = project.packaging_promise or {}
    language = _language(channel)
    progress.report(10, "Writing the title and description")
    data = {
        "language": language,
        "format": project.format,
        "title": project.working_title[:200],
        "packaging_promise": {
            "title_idea": str(promise.get("title_idea") or project.working_title)[:100],
            "thumbnail_text_idea": str(promise.get("thumbnail_text_idea") or "")[:40],
            "promise_statement": str(promise.get("promise_statement") or "")[:200],
        },
        "duration_s": round(min(duration, 7200), 2),
        "scenes": [
            {"position": s.position, "start_s": s.start_s, "duration_s": s.duration_s,
             "narration": s.narration, "on_screen_text": s.on_screen_text}
            for s in scenes[:60]
        ] or [{"position": 1, "start_s": 0, "duration_s": round(duration, 2)}],
        "claims": claims,
        "instruction": instruction[:300],
    }  # fmt: skip
    out = run_agent(db, gateway, A19, data, channel_id=project.channel_id, project_id=project.id,
                    idempotent=False, now=now)  # fmt: skip
    if out.data is None:
        err = _outcome_error(out)
        if err.status == "STOPPED":  # Emergency Stop: nothing more runs
            raise err
        log.info("seo.no_agent_answer", project_id=str(project.id), why=err.message)
        pkg = Package([], str(promise.get("promise_statement") or "")[:400], "", [], [], [])
        pkg.dropped.append("No answer from the model; made from your promise instead. Edit it below.")
        by = "CODE"
    else:
        pkg = clean_package(out.data, project=project, scenes=scenes, duration_s=duration, allowed=allowed)
        by = "AGENT"
    extra = code_titles(project, pkg.title_options, allowed)
    if extra and by == "AGENT":
        by = "AGENT+CODE"
    titles = (pkg.title_options + extra)[:MAX_TITLES]
    progress.report(70, "Adding sources and credits")
    files = cut_files(db, render)
    description = build_description(
        pkg, sources=sources_of(db, project.id), credits=files.credits, fmt=project.format
    )
    previous = latest_package(db, project.id)
    row, _issues = _store(
        db, project, titles=titles, selected=None, description=description, tags=pkg.tags,
        hashtags=pkg.hashtags, chapters=pkg.chapters, language=language, duration_s=duration,
        allowed=allowed, by=("AGENT", A19.code), previous=previous,
        notes={"by": by, "dropped": pkg.dropped, "category_hint": pkg.category_hint,
               "made_for_kids_hint": pkg.made_for_kids_hint, "instruction": instruction[:300],
               "agent_run_id": str(out.run.id)},
    )  # fmt: skip
    progress.report(85, "Checking for realistic AI content")
    ai, note = external_declaration(db, render)
    result = dis.assess(files.elements, external_ai=ai, ai_note=note)
    before = latest_assessment(db, project.id)
    assessment = DisclosureAssessment(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        recommended_value=result.recommended_value,
        reasons=result.reasons_json(),
        agent_run_id=out.run.id,
    )
    same = (
        before is not None
        and before.owner_confirmed_value is not None
        and before.recommended_value == assessment.recommended_value
        and before.reasons == assessment.reasons
    )
    if same and before is not None:  # nothing in the video changed: the owner's decision still holds
        assessment.owner_confirmed_value = before.owner_confirmed_value
        assessment.owner_reason = before.owner_reason
        assessment.confirmed_by = before.confirmed_by
        assessment.confirmed_at = before.confirmed_at
    db.add(assessment)
    db.flush()
    notify_owners(
        db,
        event_type="content.seo_ready",
        severity="INFO",
        title="Title and description are ready",
        body=f"{len(titles)} titles, the description and tags for “{project.working_title[:80]}”. "
        "Open SEO to choose a title and check the AI-content label.",
        dedup_key=f"seo:{project.id}:{row.version}",
        link=f"/projects/{project.id}/seo",
        channel_id=project.channel_id,
        entity_type="video_project",
        entity_id=project.id,
    )
    db.commit()
    log.info("seo.done", project_id=str(project.id), version=row.version, titles=len(titles), by=by)
    return SeoResult(row, assessment, by)


# ------------------------------------------------------------------------------- owner's edits
def _editable(project: VideoProject) -> None:
    if project.state not in ("PACKAGING", "BLOCKED"):
        raise NotAllowedError("The title and description can be changed while the video is being packaged.")


def save_package(
    db: Session,
    project: VideoProject,
    *,
    base_version: int,
    title_options: list[str],
    selected_title: str | None,
    description: str,
    tags: list[str],
    hashtags: list[str],
    chapters: list[rules.Chapter],
    user_id: uuid.UUID,
) -> tuple[SeoPackage, list[rules.Issue]]:
    """The owner's version: checked like A19's; an error refuses it, a warning is shown with it."""
    _editable(project)
    previous = latest_package(db, project.id)
    if previous is None:
        raise NotAllowedError("There is no title and description yet; make them first.")
    if previous.version != base_version:
        raise NotAllowedError(
            f"A newer version ({previous.version}) was saved meanwhile; reload the page and edit that one."
        )
    titles = [" ".join(t.split()) for t in title_options if t.strip()][:MAX_TITLES]
    title = " ".join((selected_title or "").split()) or None
    if title and title not in titles:
        titles = [title, *titles][:MAX_TITLES]
    try:
        render, video = final_video(db, project)
        scenes = scene_times(db, render)
        duration = float(video.duration_s or 0) or float(previous.notes.get("duration_s") or 0)
    except PipelineError:
        scenes, duration = [], float(previous.notes.get("duration_s") or 0)
    allowed = allowed_numbers(project, scenes, _brief_claims(db, project.id))
    clean_tags = [t for t in (rules.clean_tag(x) for x in tags) if t]
    clean_hashtags = [h.strip() for h in hashtags if h.strip()]
    issues = rules.check_package(
        title=title, title_options=titles, description=description, tags=clean_tags,
        hashtags=clean_hashtags, chapters=chapters, duration_s=duration or 1.0, fmt=project.format,
        allowed_numbers=allowed,
    )  # fmt: skip
    if rules.has_errors(issues):
        raise InvalidPackageError(issues)
    row, issues = _store(
        db, project, titles=titles, selected=title, description=description, tags=clean_tags,
        hashtags=clean_hashtags, chapters=chapters, language=previous.default_language,
        duration_s=duration or 1.0, allowed=allowed, by=("OWNER", str(user_id)), previous=previous,
        notes={"by": "OWNER", "edited_from": previous.version,
               "category_hint": previous.notes.get("category_hint", ""),
               "made_for_kids_hint": previous.notes.get("made_for_kids_hint", {})},
    )  # fmt: skip
    db.flush()
    return row, issues
