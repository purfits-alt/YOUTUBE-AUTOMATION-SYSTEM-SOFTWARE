"""A27 Growth Optimization (Phase 13 step C, ADR-0048; AGENT_PROMPTS A27 v1.0).

The facts (``tubeforge.growth.gather_facts``) are measured in code; A27 writes at most 7
suggestions and cites fact ids. Here every cited id is checked against the facts and the stored
evidence is copied from them: a suggestion that cites no real fact is dropped (the
evidence-required rule), and so is one with a forbidden phrase (a growth promise). Nothing is
applied: the owner accepts or rejects each suggestion, and accepting a TOPIC one creates an idea.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tubeforge import growth, progress
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Channel, GrowthSuggestion, VideoProject
from tubeforge.gateway.core import Gateway
from tubeforge.logging import get_logger
from tubeforge.notifications import notify_owners
from tubeforge.research import forbidden
from tubeforge_agents.base import AgentTask
from tubeforge_agents.discovery import _run_clean, channel_brief
from tubeforge_agents.discovery_agents import FixNotes, _rules_and_fixes
from tubeforge_agents.prompting import render_user

log = get_logger(__name__)


class FactIn(BaseModel):
    id: str = Field(pattern=r"^F\d{1,2}$")
    metric: str = Field(max_length=160)
    value: str = Field(max_length=60)
    comparison: str = Field(max_length=240)


class GrowthInput(BaseModel):
    language: str = Field(default="en", max_length=5)
    channel_brief: str = Field(default="", max_length=1500)
    facts: list[FactIn] = Field(min_length=1, max_length=growth.MAX_FACTS)
    recent_titles: list[str] = Field(default_factory=list, max_length=30)
    fix_notes: FixNotes = ""


class GrowthAgent(AgentTask):
    code: ClassVar[str] = "A27_GROWTH"
    task_type: ClassVar[str] = "default"
    temperature: ClassVar[float] = 0.3
    max_output_tokens: ClassVar[int] = 3000
    input_model: ClassVar[type[BaseModel]] = GrowthInput

    def context(self, data: BaseModel, channel: Channel | None) -> dict[str, Any]:
        assert isinstance(data, GrowthInput)
        return {"channel_name": channel.name if channel else "", "language": data.language, "format": "LONG"}

    def user_message(self, data: BaseModel) -> str:
        assert isinstance(data, GrowthInput)
        return render_user(
            "What this channel is about: {{ brief | untrusted('channel_brief') }}\n"
            "Facts measured from the channel's own analytics (cite them by id):\n"
            "{{ facts | untrusted('facts') }}\n"
            "Recent video titles (do not suggest them again): {{ recent | untrusted('recent_titles') }}\n"
            "{{ rules }}",
            {
                "brief": data.channel_brief or "(not given)",
                "facts": "\n".join(f"{f.id}: {f.metric} = {f.value} ({f.comparison})" for f in data.facts),
                "recent": json.dumps(data.recent_titles, ensure_ascii=False),
                "rules": _rules_and_fixes(data.fix_notes),
            },
        )


A27 = GrowthAgent()


@dataclass
class GrowthResult:
    suggestions: list[GrowthSuggestion] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    skipped: str | None = None
    facts: int = 0


def check_items(
    items: list[dict[str, Any]], facts: list[growth.Fact]
) -> tuple[list[dict[str, Any]], list[str]]:
    """The evidence-required rule: keep a suggestion only if it cites at least one real fact; its
    evidence becomes the facts' own metric, value and comparison."""
    by_id = {f.id: f for f in facts}
    kept: list[dict[str, Any]] = []
    dropped: list[str] = []
    for item in items[: growth.MAX_SUGGESTIONS]:
        text = str(item.get("suggestion", "")).strip()[:300]
        cited = [str(e.get("fact_id", "")) for e in item.get("evidence") or [] if isinstance(e, dict)]
        real = [by_id[c] for c in dict.fromkeys(cited) if c in by_id]
        if not text:
            continue
        if not real:
            dropped.append(f"{text[:80]}: cites no measured fact")
            continue
        if item.get("kind") not in growth.KINDS:
            dropped.append(f"{text[:80]}: unknown kind {item.get('kind')!r}")
            continue
        hits = forbidden.scan(item)
        if hits:
            dropped.append(f"{text[:80]}: forbidden phrase '{hits[0].phrase}'")
            continue
        idea = item.get("idea") if isinstance(item.get("idea"), dict) else None
        projects = {f.project_id for f in real if f.project_id}
        kept.append(
            {
                "kind": item["kind"],
                "suggestion": text,
                "evidence": [f.evidence() for f in real],
                "experiment": str(item.get("experiment") or "")[:200] or None,
                "idea": (
                    {
                        "title": str(idea.get("title", ""))[:100],
                        "angle": str(idea.get("angle", ""))[:500],
                        "format": idea.get("format") if idea.get("format") in ("LONG", "SHORT") else "LONG",
                    }
                    if idea and str(idea.get("title", "")).strip()
                    else None
                ),
                "project_id": uuid.UUID(projects.pop()) if len(projects) == 1 else None,
            }
        )
    return kept, dropped


def run_growth(
    db: Session, gateway: Gateway, channel_id: uuid.UUID, *, now: datetime | None = None
) -> GrowthResult:
    now = now or datetime.now(UTC)
    channel = db.get_one(Channel, channel_id)
    result = GrowthResult()
    reason = growth.readiness(db, channel_id)
    if reason is not None:
        result.skipped = reason
        return result
    progress.report(10, "Measuring your channel's numbers")
    facts = growth.gather_facts(db, channel_id)
    result.facts = len(facts)
    recent = db.scalars(
        select(VideoProject.working_title)
        .where(VideoProject.channel_id == channel_id, VideoProject.deleted_at.is_(None))
        .order_by(VideoProject.created_at.desc())
        .limit(30)
    ).all()
    data = {
        "language": channel.content_language or "en",
        "channel_brief": channel_brief(db, channel)[:1500],
        "facts": [
            {"id": f.id, "metric": f.metric, "value": f.value, "comparison": f.comparison} for f in facts
        ],
        "recent_titles": [t[:200] for t in recent],
    }
    progress.report(40, "Writing suggestions from the numbers")
    outcome = _run_clean(db, gateway, A27, data, now, channel_id)
    kept, result.dropped = check_items(list(outcome.data.get("items", [])), facts)
    # A new run replaces the suggestions the owner has not decided yet; decided ones stay.
    db.execute(
        delete(GrowthSuggestion).where(
            GrowthSuggestion.channel_id == channel_id, GrowthSuggestion.state == "NEW"
        )
    )
    for item in kept:
        row = GrowthSuggestion(
            id=uuid7(),
            channel_id=channel_id,
            agent_run_id=outcome.run.id,
            state="NEW",
            created_at=now,
            **item,
        )
        db.add(row)
        result.suggestions.append(row)
    if result.suggestions:
        notify_owners(
            db,
            event_type="growth.ready",
            severity="INFO",
            title="New growth suggestions",
            body=f"{len(result.suggestions)} suggestions from {channel.name}'s own numbers."
            " Accept or reject them on the Growth page.",
            dedup_key=f"growth.ready:{channel_id}:{now:%Y-%m-%d}",
            dedup_window=timedelta(hours=20),
            link="/growth",
            now=now,
        )
    db.commit()
    log.info("growth.suggested", channel_id=str(channel_id), kept=len(kept), dropped=len(result.dropped))
    return result
