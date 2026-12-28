"""Content pipelines (Phase 7): ideas → project → research brief → script. Run in workers, never in
the API. The model drafts; code checks.

- :func:`generate_ideas` — A08 for one channel. Forbidden phrases are retried once, then dropped.
  Every idea is scored against the channel's earlier ideas with the similarity service (ADR-0029);
  ``similarity_max`` / ``similar_to_id`` feed the ``idea_original`` guard. Repeats inside one batch
  are dropped. Variation mode (``variation``) keeps only ideas clearly different from the source
  (below ``variation_max``).
- :func:`start_project` — an APPROVED idea becomes a project (packaging promise copied) and moves
  IDEA → RESEARCHING; the idea moves to IN_PRODUCTION.
- :func:`run_research` — Wikipedia articles (search + extracts) → A09 brief → claims checked in code
  (cited ids must be real documents; instruction-like text is dropped) → A10 on the claims →
  ``fact_check_claims`` rows → ``research_done``.
- :func:`run_script` — A11 from the approved brief → craft validators (``tubeforge.content.craft``),
  one repair call listing every failed check → script version → A10 on the script → ``script_done``.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tubeforge import outliers, progress
from tubeforge.audit import Actor, record
from tubeforge.content import craft, scripts, similarity
from tubeforge.content.promise import (
    INSTRUCTION_LIKE,
    auto_change,
    clean_check,
    current_packaging,
)
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    Channel,
    FactCheckClaim,
    OwnerValueAdd,
    ResearchBrief,
    Script,
    ScriptVersion,
    SourceDocument,
    TrendItem,
    VideoIdea,
    VideoProject,
)
from tubeforge.gateway.core import Gateway
from tubeforge.logging import get_logger
from tubeforge.notifications import notify_owners
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.research import forbidden
from tubeforge.research.fetcher import FetchError, ResearchFetcher
from tubeforge.research.net import FetchBlockedError
from tubeforge.research.sources import SourceUnavailableError
from tubeforge.research.wiki_articles import LANGUAGES, WikipediaArticles
from tubeforge_agents.base import RunOutcome, run_agent
from tubeforge_agents.content_agents import A08, A09, A10, A11, A11_PARTS
from tubeforge_agents.discovery import (
    PipelineError,
    _outcome_error,
    _run_clean,
    channel_brief,
    channel_pillars,
)
from tubeforge_agents.discovery_agents import DocIn

log = get_logger("tubeforge.content")

ORCH = Actor("ORCH", "orchestrator")
DEFAULT_DURATION_S = {"LONG": 480, "SHORT": 45}
RENDER_PROFILE = {"LONG": {"profile": "LONG_1080"}, "SHORT": {"profile": "SHORT_1080"}}
RECENT_TITLES = 80
MAX_ARTICLES = 6
MIN_DOCUMENTS = 2
MAX_QUERIES = 12


# ------------------------------------------------------------------------------------- ideas
@dataclass
class IdeasResult:
    ideas: list[VideoIdea] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    method: str = "trigram"


@dataclass(frozen=True)
class Variation:
    """An owner's own video to vary (US-4.6). The API checks that it belongs to the channel."""

    youtube_video_id: str
    title: str
    kind: str
    angle: str = ""
    format: str = "LONG"


def _decimal(x: float) -> Decimal:
    return Decimal(str(round(min(max(x, 0.0), 1.0), 3)))


def generate_ideas(
    db: Session,
    gateway: Gateway,
    channel_id: uuid.UUID,
    *,
    count: int = 10,
    fmt: str | None = None,
    pillar: str | None = None,
    variation: Variation | None = None,
    now: datetime | None = None,
) -> IdeasResult:
    now = now or datetime.now(UTC)
    channel = db.get_one(Channel, channel_id)
    pillars = channel_pillars(db, channel_id) or ([pillar] if pillar else ["General"])
    existing = list(
        db.scalars(
            select(VideoIdea)
            .where(VideoIdea.channel_id == channel_id, VideoIdea.deleted_at.is_(None))
            .order_by(VideoIdea.created_at.desc())
        )
    )
    trends = list(
        db.scalars(
            select(TrendItem)
            .where(
                TrendItem.channel_id == channel_id,
                TrendItem.status == "ACTIVE",
                TrendItem.expires_at > now,
            )
            .order_by(TrendItem.signal_strength.desc())
            .limit(20)
        )
    )
    data: dict[str, Any] = {
        "language": channel.content_language if channel.content_language in LANGUAGES else "en",
        "count": count,
        "pillars": pillars,
        "channel_brief": channel_brief(db, channel),
        "format": fmt,
        "pillar": pillar,
        "recent_titles": [i.title for i in existing[:RECENT_TITLES]],
        "trends": [{"id": str(t.id), "term": t.topic[:120]} for t in trends],
        "own_outliers": outliers.patterns(outliers.compute(db, channel_id)),
    }
    if variation is not None:
        data["variation_of"] = {
            "title": variation.title,
            "angle": variation.angle,
            "format": variation.format,
            "kind": variation.kind,
        }
    progress.report(10, f"Writing {count} ideas for this channel")
    outcome = _run_clean(db, gateway, A08, data, now, channel_id)
    progress.report(70, "Comparing the ideas with your earlier videos")
    sim = similarity.get_similarity()
    limits = similarity.limits_for(sim)
    result = IdeasResult(method=sim.method)
    trend_by_id = {str(t.id): t for t in trends}
    corpus = [i.title for i in existing]
    batch: list[str] = []
    for item in outcome.data.get("items", [])[:count]:
        title = str(item.get("title", "")).strip()[:100]
        if not title:
            continue
        hits = forbidden.scan(item)
        if hits:
            result.dropped.append(f"{title}: forbidden phrase '{hits[0].phrase}'")
            continue
        repeat = similarity.nearest(title, batch, sim)
        if repeat.index is not None and repeat.score >= limits.duplicate:
            result.dropped.append(f"{title}: repeats another idea in this batch ({repeat.score:.2f})")
            continue
        near = similarity.nearest(title, corpus, sim)
        to_source: float | None = None
        if variation is not None:
            to_source = similarity.nearest(title, [variation.title], sim).score
            if to_source >= limits.variation_max:
                result.dropped.append(
                    f"{title}: too close to the source video ({to_source:.2f} ≥ {limits.variation_max:.2f})"
                )
                continue
        trend = trend_by_id.get(str(item.get("trend_item_id") or ""))
        idea_format = str(item.get("format", "LONG"))
        idea = VideoIdea(
            id=uuid7(),
            channel_id=channel_id,
            state="SUGGESTED",
            title=title,
            angle=str(item.get("angle", ""))[:500],
            target_viewer=str(item.get("target_viewer", ""))[:200] or None,
            format=idea_format if idea_format in ("LONG", "SHORT") else "LONG",
            pillar=next((p for p in pillars if p.lower() == str(item.get("pillar", "")).lower()), None),
            trend_item_id=trend.id if trend else None,
            originality_notes=str(item.get("originality_notes", ""))[:300] or None,
            similarity_max=_decimal(near.score) if near.index is not None else None,
            similar_to_id=existing[near.index].id if near.index is not None else None,
            expires_at=trend.expires_at if trend else None,
            source="REPLICATE" if variation else "AGENT",
            based_on_youtube_video_id=variation.youtube_video_id if variation else None,
            variation_kind=variation.kind if variation else None,
            similarity_to_source=_decimal(to_source) if to_source is not None else None,
            packaging_promise=dict(item.get("packaging_promise") or {}) or None,
            owner_value_add_prompt=str(item.get("owner_value_add_prompt", ""))[:200] or None,
        )
        db.add(idea)
        result.ideas.append(idea)
        batch.append(title)
    db.commit()
    log.info(
        "ideas.generated", channel_id=str(channel_id), kept=len(result.ideas), dropped=len(result.dropped)
    )
    return result


# ------------------------------------------------------------------------------------ project
def start_project(
    db: Session,
    idea_id: uuid.UUID,
    *,
    target_duration_s: int | None = None,
    now: datetime | None = None,
    commit: bool = True,
) -> VideoProject:
    """APPROVED idea → project in RESEARCHING (the orchestrator's step after the owner's approval).
    The API passes ``commit=False`` so the approval, the project and the research job share one
    transaction."""
    idea = db.get_one(VideoIdea, idea_id)
    if idea.state != "APPROVED":
        raise PipelineError("FAILED", "Approve the idea first.")
    project = VideoProject(
        id=uuid7(),
        channel_id=idea.channel_id,
        idea_id=idea.id,
        format=idea.format,
        state="IDEA",
        working_title=idea.title,
        packaging_promise=idea.packaging_promise,
        target_duration_s=target_duration_s or DEFAULT_DURATION_S[idea.format],
        render_profile=dict(RENDER_PROFILE[idea.format]),
    )
    db.add(project)
    db.flush()
    db.add(OwnerValueAdd(project_id=project.id))
    db.flush()
    engine.transition(
        db, MACHINES["video_idea"], idea.id, "start_production", actor=ORCH,
        idempotency_key=f"start-production:{idea.id}", now=now,
    )  # fmt: skip
    engine.transition(
        db, MACHINES["video_project"], project.id, "start_research", actor=ORCH,
        idempotency_key=f"start-research:{project.id}", now=now,
    )  # fmt: skip
    if commit:
        db.commit()
    return project


# ----------------------------------------------------------------------------------- research
@dataclass
class ResearchResult:
    brief: ResearchBrief
    dropped: list[str]


def _docs_for(db: Session, ids: list[str]) -> list[DocIn]:
    out: list[DocIn] = []
    for raw in ids:
        doc = db.get(SourceDocument, uuid.UUID(raw))
        if doc is not None:
            out.append(DocIn(id=str(doc.id), url=doc.url, title=doc.title, text=doc.content_text[:4000]))
    return out


# Minimum relevance of an article to the video topic (same 0–1 cosine as the idea checks, ADR-0029).
# model2vec: unrelated text scores ~0.0, related ~0.5; trigrams score lower overall.
RELEVANCE_MIN = {"model2vec": 0.30, "trigram": 0.05}
MAX_CANDIDATES = 12


def collect_articles(
    db: Session,
    fetcher: ResearchFetcher,
    language: str,
    queries: list[str],
    *,
    topic: str = "",
    pinned_queries: Sequence[str] = (),
) -> tuple[list[DocIn], list[str]]:
    """Search Wikipedia, read up to ``MAX_CANDIDATES`` articles and keep the ``MAX_ARTICLES`` most
    relevant to ``topic``. Articles found with the owner's own search words are always kept; others
    must reach ``RELEVANCE_MIN`` (owner report 2026-11-17: loose searches returned unrelated pages
    such as San Francisco history for a video about AI sampling settings)."""
    wiki = WikipediaArticles(db, fetcher)
    titles: list[str] = []
    pinned: set[str] = set()
    skipped: list[str] = []
    for i, q in enumerate(queries):
        if not q.strip():
            continue
        progress.report(
            5 + 15 * i // max(1, len(queries)), f"Searching Wikipedia ({i + 1} of {len(queries)})"
        )
        try:
            for t in wiki.search(language, q, limit=4):
                if q in pinned_queries:
                    pinned.add(t)
                if t not in titles:
                    titles.append(t)
        except (FetchError, FetchBlockedError) as exc:
            skipped.append(f"search '{q[:60]}': {exc}")
    found: list[tuple[str, str]] = []
    reading = titles[:MAX_CANDIDATES]
    for i, t in enumerate(reading):
        progress.report(20 + 25 * i // max(1, len(reading)), f"Reading articles ({i + 1} of {len(reading)})")
        try:
            art = wiki.article(language, t)
        except (FetchError, FetchBlockedError) as exc:
            skipped.append(f"{t}: {exc}")
            continue
        if art is not None:
            found.append((t, art.document_id))
    db.commit()
    docs = _docs_for(db, [doc_id for _, doc_id in found])
    if not topic.strip() or not docs:
        return docs[:MAX_ARTICLES], skipped
    progress.report(46, "Keeping the articles about this topic")
    sim = similarity.get_similarity()
    floor = RELEVANCE_MIN.get(sim.method, 0.0)
    scores = sim.against(topic, [f"{d.title or ''}\n{d.text[:1500]}" for d in docs])
    ranked = sorted(zip(docs, scores, [t for t, _ in found], strict=True), key=lambda x: -x[1])
    kept: list[DocIn] = []
    for doc, score, title in ranked:
        if title in pinned or score >= floor:
            kept.append(doc)
        else:
            skipped.append(f"{title}: not about this topic ({score:.2f})")
    return kept[:MAX_ARTICLES], skipped


STOPWORDS = frozenset({
    "a", "an", "the", "and", "or", "for", "to", "of", "in", "on", "at", "by", "with", "from", "how",
    "why", "what", "when", "which", "who", "your", "my", "our", "i", "you", "we", "is", "are", "was",
    "be", "it", "this", "that", "these", "those", "vs", "versus", "into", "using", "use", "guide",
    "tips", "best", "top", "new", "free", "explained", "step", "steps", "setup", "set", "up",
    # verbs and filler of video titles and angles (owner report 2026-11-27: "How Late Meals Impact
    # Deep Sleep and Recovery" searched Wikipedia for "Impact" and "Deep" on their own)
    "impact", "impacts", "affect", "affects", "affecting", "alter", "alters", "change", "changes",
    "really", "does", "do", "can", "could", "make", "makes", "ruin", "ruins", "boost", "boosts",
    "examine", "explore", "explain", "show", "shows", "evidence", "breakdown", "in-depth",
    "actually", "truth", "about", "behind", "inside", "everything", "need", "know", "should",
    "setting", "getting", "building", "running", "making", "beats", "beat",
})  # fmt: skip
MAX_PHRASES = 6


def _words(text: str) -> list[str]:
    return [w.rstrip(".-") for w in re.findall(r"[\w][\w.+#-]*", text, flags=re.UNICODE)]


def _brand_like(word: str) -> bool:
    """A product or proper name even inside a Title Case title: CodeLlama, DeepSeek-Coder, GPT-4, HRV."""
    inner_caps = any(c.isupper() for part in word.split("-") for c in part[1:]) and not word.isupper()
    return inner_caps or any(c.isdigit() for c in word) or (word.isupper() and len(word) >= 2)


def phrases(text: str) -> list[str]:
    """Multi-word subjects in a sentence: runs of 2–3 content words between filler words ("deep
    sleep", "heart rate variability", "meal timing"). Wikipedia finds articles for these where
    single words ("Deep", "Late") find unrelated pages."""
    out: list[str] = []
    run: list[str] = []
    for w in [*_words(text), "."]:
        if w.lower() in STOPWORDS or len(w) < 3 or not w[0].isalpha():
            if len(run) >= 2:
                out.append(" ".join(run[:3]).lower())
            run = []
        else:
            run.append(w)
    return list(dict.fromkeys(out))


def search_terms(title: str) -> list[str]:
    """Shorter Wikipedia searches from a long title: the names in it (CodeLlama, DeepSeek-Coder,
    VS Code), its multi-word subjects and the remaining key words, so research finds articles a
    whole-title search misses. In a Title Case title only real names count as names."""
    words = _words(title)
    content = [w for w in words if w.lower() not in STOPWORDS and len(w) >= 3]
    title_case = len(content) >= 3 and sum(w[0].isupper() for w in content) >= 0.6 * len(content)
    names = [
        w
        for w in content
        if (_brand_like(w) if title_case else (w[0].isupper() or any(c.isdigit() for c in w)))
    ]
    out = list(dict.fromkeys(names))[:4]
    if title_case:
        out += [p for p in phrases(title) if p not in out]
    if len(content) >= 2:
        out.append(" ".join(content[:4]))
    return list(dict.fromkeys(out))


def focus_keywords(project: VideoProject, idea: VideoIdea | None, tried: Sequence[str]) -> list[str]:
    """The topic's key words, one by one, for a second, broader search when the first found too few
    articles (owner request 2026-12-08): names and content words of the title and angle, the pillar."""
    text = " ".join(filter(None, [project.working_title, idea.angle if idea else ""]))
    words = [w for w in _words(text) if w.lower() not in STOPWORDS and len(w) >= 4 and w[0].isalpha()]
    names = [w for w in words if _brand_like(w) or w[0].isupper()]
    out = [*names, *(w.lower() for w in words), *([idea.pillar] if idea and idea.pillar else [])]
    seen = {q.lower() for q in tried}
    keep: list[str] = []
    for q in out:
        if q.lower() not in seen:
            seen.add(q.lower())
            keep.append(q)
    return keep[:6]


def _auto_packaging(
    db: Session, project: VideoProject, suggestion: Any, *, stage: str, reason: str, now: datetime | None
) -> bool:
    """Switch the title, thumbnail text and promise to wording the research backs (owner request
    2026-12-08). The old wording is kept for Undo; the owner is told; at most ``MAX_AUTO_CHANGES``."""
    at = (now or datetime.now(UTC)).isoformat()
    changed = auto_change(
        project.working_title, project.packaging_promise, suggestion, stage=stage, reason=reason, at=at
    )
    if changed is None:
        return False
    old = project.working_title
    project.working_title, project.packaging_promise = changed
    project.version += 1
    record(
        db,
        actor=Actor("AGENT", "A09_RESEARCH" if stage == "research" else "A11_SCRIPTWRITING"),
        action="project.packaging_auto_changed",
        entity_type="video_project",
        entity_id=str(project.id),
        channel_id=project.channel_id,
        before=changed[1]["auto_changed"]["from"],
        after=changed[1]["auto_changed"]["to"],
        details={"stage": stage, "from_title": old, "to_title": project.working_title},
    )
    log.info("content.auto_packaging", project_id=str(project.id), stage=stage)
    notify_owners(
        db,
        event_type="content.packaging_auto_changed",
        severity="WARNING",
        title="Title and promise changed to match the research",
        body=f"“{old}” is now “{project.working_title}”: {reason[:120]}"
        " Undo it in Script Studio if you prefer the old one.",
        dedup_key=f"auto-packaging:{project.id}:{changed[1]['auto_changes']}",
        channel_id=project.channel_id,
        link=f"/projects/{project.id}/script",
        entity_type="video_project",
        entity_id=project.id,
    )
    db.flush()
    return True


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def check_brief(
    brief: dict[str, Any], docs: list[DocIn], checked: dict[str, str] | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Keep claims that cite real documents and are not instructions; mark whether the quote is verbatim.
    ``checked`` is the title, thumbnail text and promise A09 checked the claims against (v1.2)."""
    known = {d.id: _normal(d.text) for d in docs}
    claims: list[dict[str, Any]] = []
    dropped: list[str] = []
    for i, c in enumerate(brief.get("claims", [])):
        text = str(c.get("text", ""))
        cited = [s for s in c.get("source_document_ids", []) if s in known]
        if INSTRUCTION_LIKE.search(text) or INSTRUCTION_LIKE.search(str(c.get("quote", ""))):
            dropped.append(f"claim {c.get('id', i)}: looks like an instruction from a source")
            continue
        if not cited:
            dropped.append(f"claim {c.get('id', i)}: cites no supplied document")
            continue
        quote = _normal(str(c.get("quote", "")))
        claims.append(
            {
                **c,
                "id": str(c.get("id") or f"c{i + 1}")[:10],
                "source_document_ids": cited,
                "quote_verified": bool(quote) and any(quote in known[s] for s in cited),
            }
        )
    clean = {
        **brief,
        "claims": claims,
        "key_points": [k for k in brief.get("key_points", []) if not INSTRUCTION_LIKE.search(str(k))],
        "hook_ideas": [h for h in brief.get("hook_ideas", []) if not INSTRUCTION_LIKE.search(str(h))],
    }
    check = clean_check(brief.get("promise_check"), checked or {})
    if check is None:
        clean.pop("promise_check", None)
    else:
        clean["promise_check"] = check
    return clean, dropped


def _store_claims(
    db: Session,
    project: VideoProject,
    subject_type: str,
    subject_id: uuid.UUID,
    outcome: RunOutcome,
    docs: list[DocIn],
) -> list[FactCheckClaim]:
    known = {d.id for d in docs}
    rows: list[FactCheckClaim] = []
    for c in outcome.data.get("claims", []):
        rows.append(
            FactCheckClaim(
                id=uuid7(),
                project_id=project.id,
                channel_id=project.channel_id,
                subject_type=subject_type,
                subject_id=subject_id,
                claim_text=str(c.get("claim_text", ""))[:400],
                verdict=str(c.get("verdict", "UNSUPPORTED")),
                source_document_ids=[uuid.UUID(s) for s in c.get("source_document_ids", []) if s in known],
                explanation=str(c.get("explanation", ""))[:300],
                agent_run_id=outcome.run.id,
            )
        )
    db.add_all(rows)
    return rows


def _fact_check(
    db: Session, gateway: Gateway, project: VideoProject, text: str, docs: list[DocIn], now: datetime | None
) -> RunOutcome:
    channel = db.get_one(Channel, project.channel_id)
    language = channel.content_language if channel.content_language in LANGUAGES else "en"
    data = {"language": language, "text": text[:40000], "documents": [d.model_dump() for d in docs]}
    outcome = run_agent(
        db,
        gateway,
        A10,
        data,
        channel_id=project.channel_id,
        project_id=project.id,
        idempotent=False,
        now=now,
    )
    if outcome.data is None:
        raise _outcome_error(outcome)
    return outcome


def _verdicts_for(claims: list[dict[str, Any]], checked: list[FactCheckClaim]) -> list[dict[str, Any]]:
    """Attach the closest A10 verdict to every brief claim (claims are sent as 'id: text' lines)."""
    out: list[dict[str, Any]] = []
    for c in claims:
        verdict = "UNSUPPORTED"
        match = next((f for f in checked if f.claim_text.startswith(f"{c['id']}:")), None)
        if match is None:
            texts = [f.claim_text for f in checked]
            near = similarity.nearest(str(c.get("text", "")), texts, similarity.TrigramSimilarity())
            if near.index is not None and near.score >= 0.6:
                match = checked[near.index]
        if match is not None:
            verdict = match.verdict
        out.append({**c, "verdict": verdict})
    return out


def brief_facts(brief: ResearchBrief) -> list[dict[str, Any]]:
    """The ``claims`` fact for the ``research_brief_valid`` guard."""
    return [
        {
            "id": c.get("id"),
            "sources": len(c.get("source_document_ids", [])),
            # An owner override (``/claims/{id}/override``) turns a contradicted claim into an accepted one.
            "verdict": "overridden" if c.get("override_reason") else str(c.get("verdict", "")).lower(),
        }
        for c in brief.content.get("claims", [])
    ]


def run_research(
    db: Session,
    gateway: Gateway,
    fetcher: ResearchFetcher,
    project_id: uuid.UUID,
    *,
    extra_queries: Sequence[str] = (),
    now: datetime | None = None,
) -> ResearchResult:
    project = db.get_one(VideoProject, project_id)
    if project.state != "RESEARCHING":
        raise PipelineError("FAILED", f"The project is {project.state}, not RESEARCHING.")
    channel = db.get_one(Channel, project.channel_id)
    language = channel.content_language if channel.content_language in LANGUAGES else "en"
    idea = db.get(VideoIdea, project.idea_id) if project.idea_id else None
    promise = project.packaging_promise or {}
    # Most specific first: the owner's words, the title's subjects, the subjects of the angle and
    # promise ("heart rate variability", "meal timing"), then the whole title, pillar and promise title.
    about = " . ".join(
        filter(None, [idea.angle if idea else "", str(promise.get("promise_statement") or "")])
    )
    queries = [
        *(q.strip() for q in extra_queries if q.strip()),
        *search_terms(project.working_title),
        *phrases(about)[:MAX_PHRASES],
        project.working_title,
    ]
    if idea is not None and idea.pillar:
        queries.append(idea.pillar)
    if promise.get("title_idea"):
        queries.append(str(promise["title_idea"]))
    first: dict[str, str] = {}
    for q in queries:
        first.setdefault(q.lower(), q)  # the same search once, whatever its capitals
    queries = list(first.values())[:MAX_QUERIES]
    progress.report(3, "Choosing search words")
    topic = " ".join(
        filter(None, [project.working_title, idea.angle if idea else "", promise.get("promise_statement")])
    )
    try:
        docs, skipped = collect_articles(
            db,
            fetcher,
            language,
            queries,
            topic=topic,
            pinned_queries=[q.strip() for q in extra_queries if q.strip()],
        )
        broader = focus_keywords(project, idea, queries) if len(docs) < MIN_DOCUMENTS else []
        if broader:
            # Owner request 2026-12-08: too few articles → search once more with the topic's key words.
            progress.report(47, "Searching again with the topic's key words")
            more, more_skipped = collect_articles(db, fetcher, language, broader, topic=topic)
            known = {d.id for d in docs}
            docs = [*docs, *(d for d in more if d.id not in known)][:MAX_ARTICLES]
            skipped += more_skipped
    except SourceUnavailableError as exc:
        raise PipelineError("STOPPED" if exc.code == "STOPPED" else "FAILED", exc.message) from exc
    if len(docs) < MIN_DOCUMENTS:
        raise PipelineError(
            "FAILED",
            f"Only {len(docs)} Wikipedia article(s) about “{project.working_title}” were found; at least "
            f"{MIN_DOCUMENTS} are needed. Press Research again and add the names of Wikipedia articles "
            "on this topic as extra search words, or edit the working title.",
        )
    data = {
        "language": language,
        "idea": {
            "title": project.working_title,
            "angle": idea.angle if idea else "",
            "format": project.format,
            "packaging_promise": promise or None,
        },
        "documents": [d.model_dump() for d in docs],
    }
    progress.report(50, f"Writing the research brief from {len(docs)} articles")
    outcome = run_agent(
        db,
        gateway,
        A09,
        data,
        channel_id=project.channel_id,
        project_id=project.id,
        idempotent=False,
        now=now,
    )
    if outcome.data is None:
        raise _outcome_error(outcome)
    content, dropped = check_brief(
        outcome.data, docs, current_packaging(project.working_title, project.packaging_promise)
    )
    check = content.get("promise_check") or {}
    if check and not check.get("backed"):
        # Owner request 2026-12-08: switch to the wording the research backs before the owner reviews it.
        missing = "; ".join(check.get("unsupported", []))
        why = f"the research has no facts for: {missing}." if missing else "the research does not back it."
        if _auto_packaging(db, project, check.get("suggestion"), stage="research", reason=why, now=now):
            content["promise_check"] = {**check, "applied": True}
    if not content["claims"]:
        raise PipelineError("FAILED", "The research brief has no usable claims: " + "; ".join(dropped[:5]))
    version = (
        db.scalar(
            select(func.coalesce(func.max(ResearchBrief.version), 0)).where(
                ResearchBrief.project_id == project.id
            )
        )
        or 0
    ) + 1
    brief = ResearchBrief(
        id=uuid7(),
        project_id=project.id,
        channel_id=project.channel_id,
        version=version,
        content={**content, "documents": [{"id": d.id, "url": d.url, "title": d.title} for d in docs]},
        agent_run_id=outcome.run.id,
        status="DRAFT",
    )
    db.add(brief)
    db.flush()
    progress.report(75, f"Fact-checking {len(content['claims'])} claims")
    text = "\n".join(f"{c['id']}: {c['text']}" for c in content["claims"])
    checked = _store_claims(
        db, project, "RESEARCH_BRIEF", brief.id, _fact_check(db, gateway, project, text, docs, now), docs
    )
    brief.content = {
        **brief.content,
        "claims": _verdicts_for(content["claims"], checked),
        "skipped": skipped[:20],
    }
    brief.status = "SUBMITTED"
    progress.report(95, "Sending the brief to you for review")
    engine.transition(
        db, MACHINES["video_project"], project.id, "research_done", actor=Actor("AGENT", A09.code),
        payload={"research_done": True, "fact_check_done": True},
        idempotency_key=f"research-done:{brief.id}", now=now,
    )  # fmt: skip
    contradicted = sum(1 for c in brief.content["claims"] if c["verdict"] == "CONTRADICTED")
    check = content.get("promise_check") or {}
    unbacked = (
        " The title and promise were changed to what the research backs (Undo in Script Studio)."
        if check.get("applied")
        else " The research does not back part of your promise: change the title and promise (a suggestion"
        " is ready) or Research again before you approve."
        if check and not check.get("backed")
        else ""
    )
    notify_owners(
        db,
        event_type="research.ready",
        severity="WARNING" if contradicted or unbacked else "INFO",
        title="Research brief ready for review",
        body=f"“{project.working_title}”: {len(content['claims'])} claims, {contradicted} contradicted."
        + unbacked,
        dedup_key=f"research-ready:{brief.id}",
        channel_id=project.channel_id,
        link=f"/projects/{project.id}/script",
        entity_type="video_project",
        entity_id=project.id,
    )
    if channel.operating_mode == "SEMI_AUTOMATIC" and not contradicted and not unbacked:
        auto_approve_research(db, project, brief, now=now)
    db.commit()
    return ResearchResult(brief, dropped)


def auto_approve_research(
    db: Session, project: VideoProject, brief: ResearchBrief, *, now: datetime | None = None
) -> None:
    """Semi-automatic mode: a clean brief moves on to the script by itself (WORKFLOW_STATE_MACHINE rule 6,
    the research gate is unmarked). A brief with contradicted claims or an unbacked promise waits for you."""
    from tubeforge.queue import defer_in_transaction

    engine.transition(
        db, MACHINES["video_project"], project.id, "approve_research", actor=ORCH,
        payload={"claims": brief_facts(brief)}, idempotency_key=f"research-auto:{brief.id}",
        reason="Semi-automatic mode: the brief has no contradicted claims.", now=now,
    )  # fmt: skip
    brief.status = "APPROVED"
    defer_in_transaction(db, "content.script", queue="agents", args={"project_id": str(project.id)})


# ------------------------------------------------------------------------------------- script
@dataclass
class ScriptResult:
    version: ScriptVersion
    findings: list[craft.Finding]
    repaired: bool


def recent_phrases(db: Session, channel_id: uuid.UUID, exclude: uuid.UUID, limit: int = 5) -> list[str]:
    """Openings and CTAs of the channel's latest scripts (anti-template, A11 rule 6)."""
    rows: list[dict[str, Any]] = list(
        db.execute(
            select(ScriptVersion.body)
            .join(Script, Script.id == ScriptVersion.script_id)
            .where(Script.channel_id == channel_id, Script.project_id != exclude)
            .order_by(ScriptVersion.created_at.desc())
            .limit(limit)
        ).scalars()
    )
    phrases: list[str] = []
    for body in rows:
        for part in (str(body.get("hook", {}).get("text", "")), str(body.get("cta", ""))):
            first = re.split(r"(?<=[.!?])\s", part.strip(), maxsplit=1)[0].strip(" .!?")
            if len(first.split()) >= 4 and first not in phrases:
                phrases.append(first)
    return phrases[:40]


def _value_add(row: OwnerValueAdd | None) -> dict[str, str]:
    if row is None:
        return {}
    fields = {
        "own_opinion": row.own_opinion,
        "own_experience": row.own_experience,
        "own_data": row.own_data,
        "own_examples": row.own_examples,
    }
    return {k: v for k, v in fields.items() if v and v.strip()}


def _describe(findings: list[craft.Finding]) -> str:
    return "; ".join(f"{f.code}: {f.message}" for f in craft.errors(findings))[:3000]


def run_script(
    db: Session,
    gateway: Gateway,
    project_id: uuid.UUID,
    *,
    wpm: int = craft.DEFAULT_WPM,
    instruction: str = "",
    now: datetime | None = None,
) -> ScriptResult:
    project = db.get_one(VideoProject, project_id)
    if project.state != "SCRIPTING":
        raise PipelineError("FAILED", f"The project is {project.state}, not SCRIPTING.")
    brief = db.scalar(
        select(ResearchBrief)
        .where(ResearchBrief.project_id == project.id, ResearchBrief.status == "APPROVED")
        .order_by(ResearchBrief.version.desc())
        .limit(1)
    )
    if brief is None:
        raise PipelineError("FAILED", "Approve the research brief first.")
    channel = db.get_one(Channel, project.channel_id)
    language = channel.content_language if channel.content_language in LANGUAGES else "en"
    claims = [
        {"id": c["id"], "text": c["text"]}
        for c in brief.content.get("claims", [])
        if c.get("verdict") != "CONTRADICTED" or c.get("override_reason")
    ]
    if not claims:
        raise PipelineError("FAILED", "The approved brief has no usable claims.")
    promise = project.packaging_promise or {}
    phrases = recent_phrases(db, project.channel_id, project.id)
    data: dict[str, Any] = {
        "language": language,
        "format": project.format,
        "title": project.working_title,
        "packaging_promise": {
            "title_idea": str(promise.get("title_idea") or project.working_title)[:100],
            "thumbnail_text_idea": str(promise.get("thumbnail_text_idea") or "")[:40],
            "promise_statement": str(promise.get("promise_statement") or project.working_title)[:200],
        },
        "summary": str(brief.content.get("summary", ""))[:1200],
        "claims": claims[:40],
        "suggested_structure": brief.content.get("suggested_structure", [])[:10],
        "hook_ideas": brief.content.get("hook_ideas", [])[:5],
        "value_add": _value_add(db.get(OwnerValueAdd, project.id)),
        "target_duration_s": project.target_duration_s,
        "wpm": wpm,
        "recent_script_phrases": phrases,
    }
    claim_ids = {c["id"] for c in claims}

    def check(body: dict[str, Any]) -> list[craft.Finding]:
        return craft.check_script(
            body, fmt=project.format, target_duration_s=project.target_duration_s,  # type: ignore[arg-type]
            wpm=wpm, recent_phrases=tuple(phrases), claim_ids=claim_ids,
        )  # fmt: skip

    def draft(extra: dict[str, Any], *, auto: bool = True) -> dict[str, Any]:
        out = run_agent(
            db, gateway, A11, {**data, **extra},
            channel_id=project.channel_id, project_id=project.id, idempotent=False, now=now,
        )  # fmt: skip
        if out.data is None:
            refusal = (out.run.output or {}).get("refusal") or {}
            suggestion = refusal.get("suggestion") or (brief.content.get("promise_check") or {}).get(
                "suggestion"
            )
            if (
                auto
                and out.run.error_class == "REFUSAL"
                and _auto_packaging(
                    db,
                    project,
                    suggestion,
                    stage="script",
                    reason=str(refusal.get("reason") or "the writer refused the old promise."),
                    now=now,
                )
            ):
                # Owner request 2026-12-08: write once more with the new title and promise and the note.
                progress.report(30, "Writing again with a title and promise the research backs")
                promise_now = project.packaging_promise or {}
                data["title"] = project.working_title
                data["packaging_promise"] = {
                    "title_idea": project.working_title,
                    "thumbnail_text_idea": str(promise_now.get("thumbnail_text_idea") or "")[:40],
                    "promise_statement": str(promise_now.get("promise_statement") or "")[:200],
                }
                note = str((promise_now.get("auto_changed") or {}).get("write_note") or "")
                notes = "; ".join(filter(None, [str(extra.get("fix_notes") or ""), note]))[:3000]
                db.commit()  # keep the change (and its notice) even if the second draft fails too
                return draft({**extra, "fix_notes": notes} if notes else extra, auto=False)
            raise _outcome_error(out)
        # Owner decision 2026-11-27: the owner's own words are optional. Empty [[OWNER: …]] places
        # become suggestions beside the script, so the draft is complete and nothing like "OWNER: …"
        # can be read aloud.
        return scripts.lift_owner_slots(dict(out.data))

    asked = f"Owner's instruction for this draft: {instruction.strip()[:800]}" if instruction.strip() else ""
    if asked:
        latest = db.scalar(
            select(ScriptVersion)
            .join(Script, Script.id == ScriptVersion.script_id)
            .where(Script.project_id == project.id)
            .order_by(ScriptVersion.version.desc())
            .limit(1)
        )
        if latest is not None:
            data["current_draft"] = latest.plain_text[:40000]
    progress.report(10, "Writing the script draft")
    body = draft({"fix_notes": asked} if asked else {})
    progress.report(45, "Checking the draft (hook, timing, facts)")
    findings = check(body)
    repaired = False
    if craft.errors(findings):
        progress.report(50, "Fixing what the checks found")
        log.info("script.repair", project_id=str(project.id), codes=[f.code for f in craft.errors(findings)])
        body = draft({"fix_notes": "; ".join(filter(None, [asked, _describe(findings)]))[:3000]})
        findings = check(body)
        repaired = True
    words, est = craft.measure(body, wpm)
    body = {**scripts.content(body), "word_count": words, "est_duration_s": est}  # measured by code
    script = db.scalar(select(Script).where(Script.project_id == project.id))
    if script is None:
        script = Script(id=uuid7(), project_id=project.id, channel_id=project.channel_id)
        db.add(script)
        db.flush()
    number = (
        db.scalar(
            select(func.coalesce(func.max(ScriptVersion.version), 0)).where(
                ScriptVersion.script_id == script.id
            )
        )
        or 0
    ) + 1
    info = scripts.summary(body, wpm)
    version = ScriptVersion(
        id=uuid7(),
        script_id=script.id,
        version=number,
        author_type="AGENT",
        author_id=A11.code,
        body=body,
        plain_text=info["plain_text"],
        word_count=info["word_count"],
        est_duration_s=info["est_duration_s"],
        content_sha256=info["content_sha256"],
    )
    db.add(version)
    db.flush()
    docs = _docs_for(db, [str(d["id"]) for d in brief.content.get("documents", [])])
    version.body = {**version.body, "_fact_check": "DONE" if docs else "NO_SOURCES"}
    progress.report(80, "Fact-checking the script")
    if docs:
        _store_claims(
            db, project, "SCRIPT_VERSION", version.id,
            _fact_check(db, gateway, project, version.plain_text, docs, now), docs,
        )  # fmt: skip
    engine.transition(
        db, MACHINES["video_project"], project.id, "script_done", actor=Actor("AGENT", A11.code),
        payload={"script_done": True, "fact_check_done": bool(docs)},
        idempotency_key=f"script-done:{version.id}", now=now,
    )  # fmt: skip
    left = craft.errors(findings)
    notify_owners(
        db,
        event_type="script.ready",
        severity="WARNING" if left else "INFO",
        title="Script draft ready for review",
        body=(
            f"“{project.working_title}” v{number}: about {est} s."
            + (f" {len(left)} craft check(s) still need your edit." if left else " All craft checks pass.")
        ),
        dedup_key=f"script-ready:{version.id}",
        channel_id=project.channel_id,
        link=f"/projects/{project.id}/script",
        entity_type="video_project",
        entity_id=project.id,
    )
    db.commit()
    return ScriptResult(version, findings, repaired)


def fact_check_version(
    db: Session, gateway: Gateway, version_id: uuid.UUID, *, now: datetime | None = None
) -> int:
    """A10 on one script version (the owner's own edits). Marks ``_fact_check`` DONE; returns the
    number of claims found."""
    version = db.get_one(ScriptVersion, version_id)
    script = db.get_one(Script, version.script_id)
    project = db.get_one(VideoProject, script.project_id)
    brief = db.scalar(
        select(ResearchBrief)
        .where(ResearchBrief.project_id == project.id, ResearchBrief.status == "APPROVED")
        .order_by(ResearchBrief.version.desc())
        .limit(1)
    )
    docs = _docs_for(db, [str(d["id"]) for d in brief.content.get("documents", [])]) if brief else []
    rows: list[FactCheckClaim] = []
    if docs:
        progress.report(20, "Fact-checking your edited script")
        outcome = _fact_check(db, gateway, project, version.plain_text, docs, now)
        rows = _store_claims(db, project, "SCRIPT_VERSION", version.id, outcome, docs)
    version.body = {**version.body, "_fact_check": "DONE" if docs else "NO_SOURCES"}
    db.commit()
    return len(rows)


# --------------------------------------------------------------------------- owner-part options
FIRST_PERSON = re.compile(r"\b(?:I|I'm|I've|I'd|I'll|me|my|mine|myself)\b", re.IGNORECASE)
PART_KINDS = ("FILL_IN", "QUESTION", "NEUTRAL")
PART_CONTEXT = 600


def _slot_text(body: dict[str, Any], field: str) -> str:
    name, _, index = field.partition(".")
    if name == "sections":
        return str(body.get("sections", [])[int(index)].get("text", ""))
    value = body.get(name)
    return str(value.get("text", "")) if isinstance(value, dict) else str(value or "")


def check_part_option(kind: str, text: str) -> str | None:
    """Why a suggestion breaks the rules (None = keep it). It must never pass off an experience as
    the owner's: only the fill-in may say "I", and then every personal detail is a ___ blank."""
    if kind not in PART_KINDS:
        return "unknown kind"
    if forbidden.scan(text):
        return "makes a promise TubeForge cannot keep"
    if kind == "FILL_IN" and "___" not in text:
        return "a fill-in needs ___ blanks for the owner's real details"
    if kind != "FILL_IN" and FIRST_PERSON.search(text):
        return "speaks as the owner"
    if kind == "QUESTION" and not text.rstrip().endswith("?"):
        return "a question must end with ?"
    return None


def owner_part_options(
    db: Session, gateway: Gateway, version_id: uuid.UUID, marker: str, *, now: datetime | None = None
) -> list[dict[str, str]]:
    """3 options for one [[OWNER: …]] place (owner request 2026-11-27); stored on the version as
    ``_part_options[marker]`` (bookkeeping, not part of the script or its fingerprint)."""
    version = db.get_one(ScriptVersion, version_id)
    script = db.get_one(Script, version.script_id)
    project = db.get_one(VideoProject, script.project_id)
    slot = next((s for s in scripts.open_owner_slots(version.body) if s["marker"] == marker), None)
    if slot is None:
        raise PipelineError("FAILED", "That part is already filled or no longer in this version.")
    text = _slot_text(version.body, slot["field"])
    before, _, after = text.partition(marker)
    channel = db.get_one(Channel, project.channel_id)
    brief = db.scalar(
        select(ResearchBrief)
        .where(ResearchBrief.project_id == project.id, ResearchBrief.status == "APPROVED")
        .order_by(ResearchBrief.version.desc())
        .limit(1)
    )
    claims = [
        {"id": str(c.get("id", ""))[:10], "text": str(c.get("text", ""))[:400]}
        for c in (brief.content.get("claims", []) if brief else [])
        if c.get("verdict") in (None, "SUPPORTED")
    ][:20]
    progress.report(20, "Writing 3 suggestions for your part")
    outcome = run_agent(
        db,
        gateway,
        A11_PARTS,
        {
            "language": channel.content_language if channel.content_language in LANGUAGES else "en",
            "title": project.working_title,
            "prompt": slot["prompt"][:300],
            "before": before[-PART_CONTEXT:],
            "after": after[:PART_CONTEXT],
            "claims": claims,
        },
        channel_id=project.channel_id,
        project_id=project.id,
        idempotent=False,
        now=now,
    )
    if outcome.data is None:
        raise _outcome_error(outcome)
    progress.report(85, "Checking the suggestions")
    options: list[dict[str, str]] = []
    for option in outcome.data.get("options", []):
        kind, value = str(option.get("kind")), str(option.get("text", "")).strip()
        if check_part_option(kind, value) is None and kind not in {o["kind"] for o in options}:
            options.append({"kind": kind, "text": value})
    if not options:
        raise PipelineError(
            "FAILED", "The suggestions did not follow the rules. Press Suggest 3 options again."
        )
    stored = dict(version.body.get("_part_options") or {})
    ordered = sorted(options, key=lambda o: PART_KINDS.index(o["kind"]))
    stored[marker] = ordered
    version.body = {**version.body, "_part_options": stored}
    db.flush()
    return ordered
