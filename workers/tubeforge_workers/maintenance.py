"""Maintenance and YouTube jobs (BACKEND_SPECIFICATION §5; retention rules DATABASE_SCHEMA §15).

Procrastinate evaluates cron in UTC: 02:00 UTC = 07:00 PKT.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge import progress
from tubeforge.audit import SYSTEM, record
from tubeforge.config import get_settings
from tubeforge.db.session import get_engine
from tubeforge.gateway.core import Gateway
from tubeforge.logging import get_logger
from tubeforge.notifications import notify_owners
from tubeforge.orchestrator import approvals, reconciler
from tubeforge.research.fetcher import ResearchFetcher
from tubeforge.secrets import SecretBox, default_store
from tubeforge.youtube import oauth, retention, uploads
from tubeforge.youtube.client import SafeYouTubeClient

OAUTH_HEALTH_CRON = "0 2 * * *"
#: External edits (ADR-0021): look for exported files in the hand-off return folders.
EXTERNAL_WATCH_CRON = "* * * * *"
REAUTH_CHECK_CRON = "30 2 * * *"
DELETION_CRON = "15 * * * *"
CACHE_PURGE_CRON = "45 * * * *"
PENDING_FLOWS_CRON = "*/10 * * * *"
RECONCILE_CRON = "*/2 * * * *"
APPROVALS_CRON = "5 * * * *"
A32_CRON = "*/15 * * * *"
#: A30 security posture: daily at 02:10 UTC = 07:10 PKT (after the token health check).
A30_CRON = "10 2 * * *"
#: A31 system audit: hourly.
A31_CRON = "20 * * * *"
RESEARCH_PURGE_CRON = "50 * * * *"
PROGRESS_PURGE_CRON = "40 3 * * *"
PUBLICATIONS_CRON = "25 */3 * * *"  # Phase 12 step C: every 3 hours, 1 unit per 50 videos
#: Phase 13 A: own-channel analytics daily at 10:40 UTC (15:40 PKT), after the Pacific day closed.
ANALYTICS_CRON = "40 10 * * *"
GROWTH_CRON = "20 11 * * 1"  # Phase 13 C: Mondays 16:20 PKT, after the daily analytics fetch
COMMENTS_CRON = "50 11 * * *"  # Phase 13 D: daily 16:50 PKT, only channels with the assistant on
NOTIFY_CRON = "* * * * *"  # Phase 14: send due Telegram / e-mail / SEMRS messages and digests
SEMRS_SUMMARY_CRON = "5 4 * * *"  # Phase 14: 09:05 PKT, yesterday's numbers to cs.semrs.com (ADR-0051)
TREND_SCAN_CRON = "0 1 * * *"  # 06:00 PKT (UTC+5), CHANNEL_DISCOVERY_SPEC §5
TEAM_HUB_CRON = (
    "*/10 * * * *"  # Phase 15T T4: a team member PC fetches a waiting licence / checks in with the hub
)
HEALTH_CRON = "10 4 * * 1"  # Phase 16 B: Mondays 09:10 PKT, the weekly health report
BACKUP_CRON = "0 22 * * *"  # Phase 15 A: 03:00 PKT, database backup (DEPLOYMENT_GUIDE §7, ADR-0054)

log = get_logger("tubeforge.jobs")


@contextmanager
def _deps() -> Iterator[tuple[Session, SecretBox, oauth.GoogleOAuth, SafeYouTubeClient]]:
    settings = get_settings()
    google, youtube = oauth.GoogleOAuth(), SafeYouTubeClient()
    try:
        with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
            yield db, SecretBox(default_store(settings.env)), google, youtube
    finally:
        google.close()
        youtube.close()


def _run[T](name: str, fn: Callable[[Session, SecretBox, oauth.GoogleOAuth, SafeYouTubeClient], T]) -> T:
    with _deps() as (db, box, google, youtube):
        result = fn(db, box, google, youtube)
        db.commit()
    log.info(name, result=repr(result))
    return result


def token_health(timestamp: int) -> dict[str, Any]:
    """mnt.token_health: refresh every active YouTube token; warn before Testing-mode expiry."""
    return asdict(_run("mnt.token_health", lambda db, box, g, _y: oauth.token_health(db, box, g)))


def track_publications(timestamp: int) -> dict[str, Any]:
    """yt.track_publications: scheduled and private videos that went public → PUBLISHED (§6 step 8)."""
    from tubeforge.youtube import publishing

    return asdict(
        _run("yt.track_publications", lambda db, box, g, y: publishing.track_publications(db, box, g, y))
    )


def analytics_fetch(timestamp: int) -> dict[str, Any]:
    """yt.analytics_fetch (A26, Phase 13 step A): own-channel YouTube Analytics into snapshots."""
    from tubeforge.youtube import analytics

    return asdict(_run("yt.analytics_fetch", lambda db, box, g, y: analytics.fetch_all(db, box, g, y)))


def analytics_refresh(channel_id: str) -> dict[str, Any]:
    """yt.analytics_refresh: the owner pressed Refresh on the Analytics Dashboard for one channel."""
    from tubeforge.youtube import analytics

    return asdict(
        _run(
            "yt.analytics_refresh",
            lambda db, box, g, y: analytics.fetch_all(db, box, g, y, channel_id=uuid.UUID(channel_id)),
        )
    )


def reauthorize_check(timestamp: int) -> dict[str, Any]:
    """mnt.retention.reauthorize_check: DP-3 30-day authorisation and video-existence check."""
    return asdict(
        _run(
            "mnt.retention.reauthorize_check",
            lambda db, box, g, y: retention.reauthorize_check(db, box, g, y),
        )
    )


def deletion_deadlines(timestamp: int) -> dict[str, Any]:
    """mnt.retention.deletion_deadlines: run open data-deletion tasks; alert when overdue (DP-4)."""
    return asdict(_run("mnt.retention.deletion_deadlines", lambda db, *_: retention.run_deletion_tasks(db)))


def purge_api_cache(timestamp: int) -> int:
    """Expired API cache rows, and comment snapshots 30 days after their fetch (ADR-0049)."""
    from tubeforge.youtube import comments

    return _run(
        "mnt.retention.purge_api_cache",
        lambda db, *_: retention.purge_api_cache(db) + comments.purge_expired(db, datetime.now(UTC)),
    )


def purge_pending_flows(timestamp: int) -> int:
    return _run("mnt.retention.oauth_pending_cleanup", lambda db, *_: retention.purge_pending_flows(db))


def purge_research_documents(timestamp: int) -> int:
    """mnt.retention.purge_research_docs: research documents older than 90 days are deleted."""
    from tubeforge.research.sources import purge_expired

    return _run("mnt.retention.purge_research_docs", lambda db, *_: purge_expired(db))


def purge_job_progress(timestamp: int) -> int:
    """mnt.retention.purge_job_progress: finished pipeline progress rows older than 30 days."""
    return _run("mnt.retention.purge_job_progress", lambda db, *_: progress.purge_finished(db))


def reconcile(timestamp: int) -> dict[str, Any]:
    """orch.reconcile: re-enqueue lost or stalled jobs exactly once (WORKFLOW_STATE_MACHINE rule 3)."""
    from tubeforge_agents.rendering import recover

    def both(db: Session) -> dict[str, Any]:
        out = asdict(reconciler.reconcile(db))
        found = recover(db)  # renders and cuts that would wait for ever (owner report 2026-12-27)
        if found.restarted or found.requeued or found.to_review:
            record(
                db, actor=SYSTEM, action="orch.recovered", entity_type="system", entity_id="reconciler",
                details=asdict(found),
            )  # fmt: skip
        return {**out, "renders": asdict(found)}

    return _run("orch.reconcile", lambda db, *_: both(db))


def expire_approvals(timestamp: int) -> int:
    """orch.approvals_expire: PENDING approvals past their deadline (14 days) expire."""
    return _run("orch.approvals_expire", lambda db, *_: approvals.expire_due(db))


def a32_usage_scan(timestamp: int) -> dict[str, Any]:
    """a32.usage_scan: provider/YouTube/budget thresholds, re-verify and statement reminders."""
    from tubeforge_auditors import a32_cost

    report = _run("a32.usage_scan", lambda db, *_: a32_cost.scan(db))
    return {"alerts": report.alerts, "reverify_due": report.reverify_due}


def a30_posture(timestamp: int) -> dict[str, Any]:
    """a30.posture: daily security posture check (AUDIT_AND_POLICY_SPEC §3, A30)."""
    from tubeforge_auditors import a30_security

    data_dir = get_settings().resolved_data_dir
    report = _run(
        "a30.posture",
        lambda db, box, *_: a30_security.posture(db, keystore_ok=box.keystore_ok, data_dir=data_dir),
    )
    return {"worst": report.worst, "checks": len(report.checks)}


def a31_system_scan(timestamp: int) -> dict[str, Any]:
    """a31.system_scan: hourly failure/repair rates, spikes, stuck jobs and the audit chain."""
    from tubeforge_auditors import a31_system

    report = _run("a31.system_scan", lambda db, *_: a31_system.scan(db))
    return {"anomalies": len(report.anomalies), "chain_ok": report.chain_ok}


def run_agent(
    agent_code: str, data: dict[str, Any], channel_id: str | None = None, idempotent: bool = True
) -> str:
    """agent.run: one agent task through the AI Provider Gateway; returns the run status."""
    from tubeforge_agents.base import run_agent as run
    from tubeforge_agents.hello import HANDLERS

    from tubeforge.gateway.core import Gateway

    with _deps() as (db, box, _google, _youtube):
        outcome = run(
            db,
            Gateway(box),
            HANDLERS[agent_code],
            data,
            channel_id=uuid.UUID(channel_id) if channel_id else None,
            idempotent=idempotent,
        )
        status = outcome.run.status
    log.info("agent.run", agent=agent_code, status=status)
    return status


@contextmanager
def _research() -> Iterator[tuple[Session, Gateway, ResearchFetcher]]:
    settings = get_settings()
    with (
        Session(get_engine(settings.database_url), expire_on_commit=False) as db,
        ResearchFetcher() as fetcher,
    ):
        yield db, Gateway(SecretBox(default_store(settings.env))), fetcher


@contextmanager
def _tracked(kind: str, **args: Any) -> Iterator[None]:
    """Show this job's live progress in the pipeline (ADR-0031)."""
    with progress.track(get_engine(get_settings().database_url), kind, args):
        yield


def _stopped(exc: Any) -> None:
    """A pipeline step stopped: WAITING for a free-tier limit or Emergency Stop, else FAILED."""
    progress.finish("WAITING" if exc.status in ("WAITING_QUOTA", "STOPPED") else "FAILED", exc.message)


def discover(report_id: str) -> str:
    """research.discover: one niche discovery report (A02)."""
    from tubeforge_agents.discovery import run_discovery

    with _tracked("research.discover", report_id=report_id), _research() as (db, gateway, fetcher):
        report = run_discovery(db, gateway, fetcher, uuid.UUID(report_id))
        status = report.status
        if status != "DONE":
            progress.finish(
                "WAITING" if status in ("WAITING_QUOTA", "STOPPED") else "FAILED",
                str(report.params.get("result", {}).get("error") or f"Discovery ended as {status}."),
            )
    log.info("research.discover", report_id=report_id, status=status)
    return status


def blueprint(candidate_id: str, owner_notes: str = "") -> str:
    """research.blueprint: A07 + A06 → blueprint DRAFT for a shortlisted candidate."""
    from tubeforge_agents.discovery import PipelineError, generate_blueprint

    with _tracked("research.blueprint", candidate_id=candidate_id), _research() as (db, gateway, _fetcher):
        try:
            result = generate_blueprint(db, gateway, uuid.UUID(candidate_id), owner_notes=owner_notes)
        except PipelineError as exc:
            _stopped(exc)
            notify_owners(
                db,
                event_type="research.blueprint_failed",
                severity="WARNING",
                title="The blueprint could not be made",
                body=exc.message[:300],
                dedup_key=f"blueprint:{candidate_id}:{exc.status}",
                link="/strategies",
            )
            db.commit()
            log.info("research.blueprint", candidate_id=candidate_id, status=exc.status)
            return exc.status
        status = f"DRAFT v{result.strategy.version} ({len(result.problems)} problems)"
    log.info("research.blueprint", candidate_id=candidate_id, status=status)
    return status


def _art_failed(db: Session, channel_id: str, title: str, message: str) -> str:
    progress.finish("FAILED", message)
    notify_owners(
        db,
        event_type="media.channel_art_failed",
        severity="WARNING",
        title=title,
        body=message[:300],
        dedup_key=f"channel-art:{channel_id}:{message[:40]}",
        link=f"/channels/{channel_id}/onboarding",
    )
    db.commit()
    return "FAILED"


def channel_art(channel_id: str, tagline: str | None = None, colours: list[str] | None = None) -> str:
    """media.channel_art: 3 logos and 3 banners from the channel's blueprint, or from the owner's colours
    for a channel without one (Phase 8, owner requests 2026-11-15 and 2026-12-19)."""
    from tubeforge_agents.brand_pictures import draw_channel_art
    from tubeforge_media.channel_art import ArtError

    data_dir = get_settings().resolved_data_dir
    with _tracked("media.channel_art", channel_id=channel_id), _deps() as (db, box, *_):
        try:
            rows, note = draw_channel_art(
                db, box, data_dir, uuid.UUID(channel_id), tagline=tagline, colours=colours
            )
            log.info("media.channel_art.photo", channel_id=channel_id, note=note)
        except ArtError as exc:
            db.rollback()
            return _art_failed(db, channel_id, "Channel art could not be made", str(exc))
        db.commit()
    log.info("media.channel_art", channel_id=channel_id, files=len(rows))
    return f"{len(rows)} files"


def banner_design(
    channel_id: str,
    provider: str,
    item_id: str,
    layout: str,
    texts: list[dict[str, str]],
    align: str,
    user_id: str,
) -> str:
    """media.banner_design: the owner's banner from a free photo they picked (owner request 2026-12-19)."""
    from tubeforge_agents.brand_pictures import design_banner
    from tubeforge_media.channel_art import ArtError, TextBox

    data_dir = get_settings().resolved_data_dir
    boxes = [TextBox(str(t.get("text", "")), str(t.get("size", "title"))) for t in texts]
    with _tracked("media.banner_design", channel_id=channel_id), _deps() as (db, box, *_):
        try:
            design_banner(
                db, box, data_dir, uuid.UUID(channel_id), provider, item_id, layout, boxes, align,
                user_id=user_id,
            )  # fmt: skip
        except ArtError as exc:
            db.rollback()
            return _art_failed(db, channel_id, "Your banner could not be made", str(exc))
        db.commit()
    log.info("media.banner_design", channel_id=channel_id)
    return "banner ready"


def art_upload(channel_id: str, source_asset_id: str, role: str) -> str:
    """media.art_upload: a logo or banner the owner made elsewhere (e.g. Canva), fitted to size."""
    from tubeforge_media.channel_art import ArtError, add_uploaded_art

    data_dir = get_settings().resolved_data_dir
    with _tracked("media.art_upload", channel_id=channel_id), _deps() as (db, *_):
        try:
            add_uploaded_art(db, data_dir, uuid.UUID(channel_id), uuid.UUID(source_asset_id), role)
        except ArtError as exc:
            db.rollback()
            return _art_failed(db, channel_id, f"Your {role.lower()} could not be used", str(exc))
        db.commit()
    log.info("media.art_upload", channel_id=channel_id, role=role)
    return f"{role.lower()} ready"


def watermark(channel_id: str, source_asset_id: str) -> str:
    """media.watermark: the 150 × 150 video watermark from the owner's uploaded brand logo."""
    from tubeforge_media.channel_art import ArtError, make_watermark

    data_dir = get_settings().resolved_data_dir
    with _tracked("media.watermark", channel_id=channel_id), _deps() as (db, *_):
        try:
            make_watermark(db, data_dir, uuid.UUID(channel_id), uuid.UUID(source_asset_id))
        except ArtError as exc:
            db.rollback()
            return _art_failed(db, channel_id, "The video watermark could not be made", str(exc))
        db.commit()
    log.info("media.watermark", channel_id=channel_id)
    return "watermark ready"


def keywords(channel_id: str, seeds: list[str]) -> int:
    """research.keywords: A05 keyword suggestions for one channel."""
    from tubeforge_agents.discovery import run_keywords

    with _research() as (db, gateway, _fetcher):
        return len(run_keywords(db, gateway, uuid.UUID(channel_id), seeds))


def trend_scan_one(channel_id: str) -> int:
    """research.trend_scan: the owner pressed "Scan now" for one channel."""
    from tubeforge_agents.discovery import run_trend_scan

    with _research() as (db, gateway, fetcher):
        return len(run_trend_scan(db, gateway, fetcher, uuid.UUID(channel_id)))


def trend_scan(timestamp: int) -> dict[str, int]:
    """a03.trend_scan: daily at 06:00 PKT for every ACTIVE channel with an approved blueprint."""
    from tubeforge_agents.discovery import PipelineError, run_trend_scan

    from tubeforge.db.models import Channel

    found: dict[str, int] = {}
    with _research() as (db, gateway, fetcher):
        for channel in db.scalars(select(Channel).where(Channel.state == "ACTIVE")).all():
            try:
                found[str(channel.id)] = len(run_trend_scan(db, gateway, fetcher, channel.id))
            except PipelineError as exc:
                log.info("a03.trend_scan.skipped", channel_id=str(channel.id), status=exc.status)
    log.info("a03.trend_scan", channels=len(found), items=sum(found.values()))
    return found


def growth_weekly(timestamp: int) -> dict[str, str]:
    """growth.periodic (A27, Phase 13 C): weekly suggestions for every channel with analytics."""
    from tubeforge_agents.discovery import PipelineError
    from tubeforge_agents.growth import run_growth

    from tubeforge.db.models import Channel
    from tubeforge.youtube import analytics

    done: dict[str, str] = {}
    with _research() as (db, gateway, _fetcher):
        for channel in db.scalars(select(Channel).where(Channel.deleted_at.is_(None))).all():
            if not analytics.has_permission(db, channel.id):
                continue
            try:
                result = run_growth(db, gateway, channel.id)
                done[str(channel.id)] = result.skipped or f"{len(result.suggestions)} suggestions"
            except PipelineError as exc:
                done[str(channel.id)] = exc.status
    log.info("growth.periodic", channels=len(done))
    return done


def growth_run(channel_id: str) -> str:
    """growth.run: the owner pressed "Get suggestions now" on the Growth page."""
    from tubeforge_agents.discovery import PipelineError
    from tubeforge_agents.growth import run_growth

    with _tracked("growth.run", channel_id=channel_id), _research() as (db, gateway, _fetcher):
        try:
            result = run_growth(db, gateway, uuid.UUID(channel_id))
        except PipelineError as exc:
            return _content_failed(db, "growth", channel_id, "/growth", exc)
    if result.skipped:
        progress.finish("DONE", result.skipped)
        return result.skipped
    status = f"{len(result.suggestions)} suggestions ({len(result.dropped)} dropped, {result.facts} facts)"
    log.info("growth.run", channel_id=channel_id, status=status)
    return status


def _comment_channels() -> list[str]:
    from tubeforge.db.models import Channel

    with _deps() as (db, *_):
        return [
            str(c.id)
            for c in db.scalars(
                select(Channel).where(
                    Channel.deleted_at.is_(None), Channel.comment_assistant_enabled.is_(True)
                )
            )
        ]


def _comments_one(channel_id: str) -> str:
    from tubeforge_agents.comments import run_comments

    with _deps() as (db, box, google, youtube), _research() as (_db2, gateway, _fetcher):
        result = run_comments(db, box, google, youtube, gateway, uuid.UUID(channel_id))
    if result.skipped:
        return result.skipped
    kept, dropped = len(result.suggestions), len(result.dropped)
    return f"{kept} suggestions from {result.fetched} new comments ({dropped} dropped)"


def comments_daily(timestamp: int) -> dict[str, str]:
    """comments.periodic (A28, Phase 13 D): suggestions for channels whose owner switched it on."""
    from tubeforge_agents.discovery import PipelineError

    from tubeforge.youtube.errors import YouTubeApiError
    from tubeforge.youtube.quota import QuotaExhausted

    done: dict[str, str] = {}
    for channel_id in _comment_channels():
        try:
            done[channel_id] = _comments_one(channel_id)
        except PipelineError as exc:
            done[channel_id] = exc.status
        except (YouTubeApiError, QuotaExhausted, oauth.OAuthFlowError) as exc:
            done[channel_id] = type(exc).__name__
    log.info("comments.periodic", channels=len(done))
    return done


def comments_run(channel_id: str) -> str:
    """comments.run: the owner pressed "Check comments now" on the Growth page."""
    from tubeforge_agents.discovery import PipelineError

    from tubeforge.youtube.errors import YouTubeApiError
    from tubeforge.youtube.quota import QuotaExhausted

    with _tracked("comments.run", channel_id=channel_id):
        try:
            status = _comments_one(channel_id)
        except PipelineError as exc:
            with _deps() as (db, *_):
                return _content_failed(db, "comments", channel_id, "/growth?tab=comments", exc)
        except QuotaExhausted as exc:
            progress.finish("WAITING", f"No YouTube quota left ({exc.bucket}); try again after the reset.")
            return "WAITING_QUOTA"
        except (YouTubeApiError, oauth.OAuthFlowError) as exc:
            progress.finish("FAILED", f"YouTube refused the comment check: {exc}")
            return "FAILED"
        progress.finish("DONE", status)
    log.info("comments.run", channel_id=channel_id, status=status)
    return status


def _content_failed(db: Session, kind: str, subject_id: str, link: str, exc: Any) -> str:
    """A content job could not finish: tell the owner why (quota waits and stops are not failures)."""
    _stopped(exc)
    titles = {
        "ideas": "New ideas could not be generated",
        "research": "The research brief could not be made",
        "script": "The script draft could not be made",
        "parts": "Suggestions for your part could not be made",
        "storyboard": "The storyboard could not be made",
        "visuals": "The scene visuals could not be made",
        "narration": "The narration could not be made",
        "preview": "The voice sample could not be made",
        "assembly": "The rough cut could not be assembled",
        "edit": "Your edit could not be made",
        "thumbnails": "The thumbnails could not be made",
        "seo": "The title and description could not be made",
        "captions": "The captions could not be made",
        "growth": "Growth suggestions could not be made",
        "comments": "Comment suggestions could not be made",
    }
    hint = {
        "research": " — Open the project and press Research again.",
        "script": (
            " — Open the project: Script Studio shows a suggested title, promise and note. Use them,"
            " or Research again with extra search words, then press Write again."
        ),
        "storyboard": " — Open the Storyboard Studio and press Make the storyboard again.",
        "visuals": " — Open the Visual Studio and press Make the visuals again.",
        "narration": " — Open the Voiceover Studio: record it yourself or press Make it again.",
        "assembly": " — Open the Video Studio, fix the scene, and press Assemble again.",
        "edit": " — Open the Video Studio and try a clearer instruction, or edit the scene yourself.",
        "thumbnails": " — Open Thumbnails and press Make thumbnails again, or upload your own.",
        "seo": " — Open SEO and press Write them again.",
        "captions": " — Open Captions and press Make captions again.",
        "growth": " — Open Growth and press Get suggestions now again later.",
    }.get(kind, "")
    reason = exc.message if len(exc.message) + len(hint) <= 300 else exc.message[: 299 - len(hint)] + "…"
    notify_owners(
        db,
        event_type=f"content.{kind}_failed",
        severity="INFO" if exc.status in ("WAITING_QUOTA", "STOPPED") else "WARNING",
        title=titles[kind],
        body=reason + hint,  # the hint (what to do next) is never cut off
        dedup_key=f"content:{kind}:{subject_id}:{exc.status}",
        link=link,
    )
    db.commit()
    log.info(f"content.{kind}", subject_id=subject_id, status=exc.status)
    return str(exc.status)


def content_ideas(
    channel_id: str,
    count: int = 10,
    fmt: str | None = None,
    pillar: str | None = None,
    variation: dict[str, str] | None = None,
) -> str:
    """content.ideas: A08 ideas for one channel (variation = the owner's own video to vary)."""
    from tubeforge_agents.content import Variation, generate_ideas
    from tubeforge_agents.discovery import PipelineError

    with _tracked("content.ideas", channel_id=channel_id), _research() as (db, gateway, _fetcher):
        try:
            result = generate_ideas(
                db,
                gateway,
                uuid.UUID(channel_id),
                count=count,
                fmt=fmt,
                pillar=pillar,
                variation=Variation(**variation) if variation else None,
            )
        except PipelineError as exc:
            return _content_failed(db, "ideas", channel_id, "/ideas", exc)
    status = f"{len(result.ideas)} ideas ({len(result.dropped)} dropped, {result.method})"
    log.info("content.ideas", channel_id=channel_id, status=status)
    return status


def content_research(project_id: str, extra_queries: list[str] | None = None) -> str:
    """content.research: Wikipedia articles → A09 brief → A10 → RESEARCH_REVIEW."""
    from tubeforge_agents.content import run_research
    from tubeforge_agents.discovery import PipelineError

    with _tracked("content.research", project_id=project_id), _research() as (db, gateway, fetcher):
        try:
            result = run_research(
                db, gateway, fetcher, uuid.UUID(project_id), extra_queries=extra_queries or []
            )
        except PipelineError as exc:
            return _content_failed(db, "research", project_id, f"/projects/{project_id}/script", exc)
    log.info("content.research", project_id=project_id, brief=str(result.brief.id))
    return f"brief v{result.brief.version}"


def content_script(project_id: str, instruction: str = "") -> str:
    """content.script: A11 draft (with the owner's instruction, if any) + craft checks (one repair)
    → A10 → SCRIPT_REVIEW."""
    from tubeforge_agents.content import run_script
    from tubeforge_agents.discovery import PipelineError

    with _tracked("content.script", project_id=project_id), _research() as (db, gateway, _fetcher):
        try:
            result = run_script(db, gateway, uuid.UUID(project_id), instruction=instruction)
        except PipelineError as exc:
            return _content_failed(db, "script", project_id, f"/projects/{project_id}/script", exc)
    log.info("content.script", project_id=project_id, version=result.version.version)
    return f"script v{result.version.version} ({len(result.findings)} findings)"


def content_storyboard(project_id: str) -> str:
    """content.storyboard: A12 cuts the locked script into scenes → ASSET_GENERATION (+ content.visuals)."""
    from tubeforge_agents.discovery import PipelineError
    from tubeforge_agents.storyboard import run_storyboard

    with _tracked("content.storyboard", project_id=project_id), _research() as (db, gateway, _fetcher):
        try:
            result = run_storyboard(db, gateway, uuid.UUID(project_id))
        except PipelineError as exc:
            return _content_failed(db, "storyboard", project_id, f"/projects/{project_id}/storyboard", exc)
    log.info("content.storyboard", project_id=project_id, scenes=len(result.scenes), cut_by=result.cut_by)
    return f"storyboard v{result.storyboard.version} ({len(result.scenes)} scenes)"


def content_assemble(project_id: str) -> str:
    """content.assemble: A16 builds the rough cut (timeline JSON v1) from scenes, narration and music."""
    from tubeforge_agents.assembly import run_assembly
    from tubeforge_agents.discovery import PipelineError

    with _tracked("content.assemble", project_id=project_id), _deps() as (db, *_):
        try:
            result = run_assembly(db, uuid.UUID(project_id))
        except PipelineError as exc:
            db.rollback()
            return _content_failed(db, "assembly", project_id, f"/projects/{project_id}/studio", exc)
        db.commit()
    log.info(
        "content.assemble", project_id=project_id, version=result.version.version, created=result.created
    )
    return f"timeline v{result.version.version} ({result.scenes} scenes, {result.duration_s:.1f} s)"


def render_run(render_id: str, project_id: str = "") -> str:
    """render.run: one render (proxy or final) with FFmpeg — resumable, RAM guard, night window."""
    from tubeforge_agents.rendering import run_render

    data_dir = get_settings().resolved_data_dir
    with _tracked("render.run", project_id=project_id), _deps() as (db, *_):
        outcome = run_render(db, data_dir, uuid.UUID(render_id))
        if outcome.state in ("WAITING_RESOURCES", "STOPPED", "RETRYING"):
            progress.finish("WAITING", outcome.message)
        elif outcome.state == "FAILED":
            progress.finish("FAILED", outcome.message)
    log.info("render.run", render_id=render_id, state=outcome.state)
    return f"{outcome.state}: {outcome.message}"


def a23_quality_check(render_id: str, project_id: str = "") -> str:
    """a23.quality_check: A23 audits a finished final video (black, frozen, silence, loudness, ...)."""
    from tubeforge_auditors.a23_quality import run_quality_check

    data_dir = get_settings().resolved_data_dir
    with _tracked("a23.quality_check", project_id=project_id), _deps() as (db, *_):
        outcome = run_quality_check(db, data_dir, uuid.UUID(render_id))
    log.info("a23.quality_check", render_id=render_id, state=outcome.state)
    return f"{outcome.state}: {outcome.message}"


def audit_preupload(project_id: str) -> str:
    """audit.preupload: the pre-upload audits plus A23's quality report (Phase 11)."""
    from tubeforge_auditors.preupload import run

    with _tracked("audit.preupload", project_id=project_id), _deps() as (db, box, *_):
        outcome = run(db, uuid.UUID(project_id), Gateway(box))
    log.info("audit.preupload", project_id=project_id, state=outcome.state)
    return f"{outcome.state}: {outcome.message}"


def content_thumbnails(project_id: str, instruction: str = "") -> str:
    """content.thumbnails: A18 concepts, checked in code, drawn on frames of the final video (Phase 10 A)."""
    from tubeforge_agents.discovery import PipelineError
    from tubeforge_agents.thumbnails import run_thumbnails

    data_dir = get_settings().resolved_data_dir
    with _tracked("content.thumbnails", project_id=project_id), _research() as (db, gateway, _fetcher):
        try:
            result = run_thumbnails(db, gateway, data_dir, uuid.UUID(project_id), instruction=instruction)
        except PipelineError as exc:
            db.rollback()
            return _content_failed(db, "thumbnails", project_id, f"/projects/{project_id}/thumbnails", exc)
    log.info("content.thumbnails", project_id=project_id, batch=result.batch, variants=len(result.rows))
    return f"batch {result.batch}: {len(result.rows)} thumbnails ({result.by})"


def content_seo(project_id: str, instruction: str = "") -> str:
    """content.seo: A19 titles and description, checked in code; the AI-disclosure assessment (Phase 10 B)."""
    from tubeforge_agents.discovery import PipelineError
    from tubeforge_agents.seo import run_seo

    with _tracked("content.seo", project_id=project_id), _research() as (db, gateway, _fetcher):
        try:
            result = run_seo(db, gateway, uuid.UUID(project_id), instruction=instruction)
        except PipelineError as exc:
            db.rollback()
            return _content_failed(db, "seo", project_id, f"/projects/{project_id}/seo", exc)
    log.info("content.seo", project_id=project_id, version=result.package.version, by=result.by)
    return f"version {result.package.version} ({result.by})"


def content_captions(project_id: str) -> str:
    """content.captions: A20 captions from the script, timed on the voice and sync-checked (Phase 10 C)."""
    from tubeforge_agents.captions import run_captions
    from tubeforge_agents.discovery import PipelineError

    data_dir = get_settings().resolved_data_dir
    with _tracked("content.captions", project_id=project_id), _deps() as (db, *_):
        try:
            result = run_captions(db, data_dir, uuid.UUID(project_id))
        except PipelineError as exc:
            db.rollback()
            return _content_failed(db, "captions", project_id, f"/projects/{project_id}/captions", exc)
    log.info("content.captions", project_id=project_id, cues=len(result.cues), sync=result.sync.status)
    return f"version {result.track.version}: {len(result.cues)} captions ({result.sync.status})"


def render_after_qc(render_id: str, project_id: str = "") -> str:
    """render.after_qc: on to packaging, one automatic sound fix, or tell the owner what failed."""
    from tubeforge_agents.rendering import after_quality_check

    with _deps() as (db, *_):
        outcome = after_quality_check(db, uuid.UUID(render_id))
    log.info("render.after_qc", render_id=render_id, project_id=project_id, state=outcome.state)
    return f"{outcome.state}: {outcome.message}"


def external_edit_handoff(session_id: str, render_id: str) -> str:
    """external_edit.handoff: copy the files for an external editor and open the folder (ADR-0021)."""
    from tubeforge_agents.external_edit import prepare_handoff

    data_dir = get_settings().resolved_data_dir
    with _deps() as (db, *_):
        outcome = prepare_handoff(db, data_dir, uuid.UUID(session_id), uuid.UUID(render_id))
    log.info("external_edit.handoff", session_id=session_id, state=outcome.state)
    return f"{outcome.state}: {outcome.message}"


def external_edit_watch(timestamp: int) -> int:
    """mnt.external_edit_watch: tell the owner when an edited video lands in a return folder."""
    from tubeforge_agents.external_edit import watch_returns

    with _deps() as (db, *_):
        return watch_returns(db)


def content_shots(project_id: str, user_id: str) -> str:
    """content.shots: more pictures for long scenes and captions on the picture (gap G7)."""
    from tubeforge_agents.assembly import add_shots
    from tubeforge_agents.discovery import PipelineError

    from tubeforge.content import timeline as tlm
    from tubeforge.db.models import VideoProject

    data_dir = get_settings().resolved_data_dir
    with _tracked("content.shots", project_id=project_id), _deps() as (db, box, *_):
        project = db.get_one(VideoProject, uuid.UUID(project_id), with_for_update=True)
        try:
            result = add_shots(db, box, data_dir, project, by=("USER", user_id))
        except (tlm.EditError, PipelineError) as exc:
            db.rollback()
            progress.finish("FAILED", getattr(exc, "message", None) or str(exc))
            return "refused"
        db.commit()
    log.info("content.shots", project_id=project_id, version=result.version.version, fetched=result.fetched)
    return f"timeline v{result.version.version}: {result.shots} shots, {result.fetched} new stock items"


def content_edit(project_id: str, base_version: int, instruction: str, user_id: str) -> str:
    """content.edit: A17 turns the owner's instruction into checked edit operations (a new version)."""
    from tubeforge_agents.assembly import run_instruction
    from tubeforge_agents.discovery import PipelineError

    with _tracked("content.edit", project_id=project_id), _research() as (db, gateway, _fetcher):
        try:
            row = run_instruction(
                db, gateway, uuid.UUID(project_id), base_version, instruction, user_id=user_id
            )
        except PipelineError as exc:
            db.rollback()
            return _content_failed(db, "edit", project_id, f"/projects/{project_id}/studio", exc)
        db.commit()
    log.info("content.edit", project_id=project_id, version=row.version)
    return f"timeline v{row.version}"


def content_visuals(project_id: str) -> str:
    """content.visuals: A13 template per scene, checked in code, keyframes drawn → VOICEOVER."""
    from tubeforge_agents.discovery import PipelineError
    from tubeforge_agents.storyboard import run_visuals

    data_dir = get_settings().resolved_data_dir
    with _tracked("content.visuals", project_id=project_id), _research() as (db, gateway, _fetcher):
        try:
            box = SecretBox(default_store(get_settings().env))
            result = run_visuals(db, gateway, data_dir, uuid.UUID(project_id), box=box)
        except PipelineError as exc:
            db.rollback()
            return _content_failed(db, "visuals", project_id, f"/projects/{project_id}/visuals", exc)
    log.info("content.visuals", project_id=project_id, scenes=len(result.scenes), changed=result.changed)
    return f"{len(result.scenes)} scene visuals ({result.changed} changed by checks)"


def content_narration(project_id: str, redo: bool = False) -> str:
    """content.narration: speak every scene without a take with the channel's licensed voice."""
    from tubeforge_agents.discovery import PipelineError
    from tubeforge_agents.narration import run_narration

    data_dir = get_settings().resolved_data_dir
    with _tracked("content.narration", project_id=project_id), _research() as (db, _gateway, _fetcher):
        try:
            box = SecretBox(default_store(get_settings().env))
            result = run_narration(db, data_dir, uuid.UUID(project_id), redo=redo, box=box)
        except PipelineError as exc:
            db.rollback()
            return _content_failed(db, "narration", project_id, f"/projects/{project_id}/voice", exc)
    log.info(
        "content.narration", project_id=project_id, spoken=result.spoken, waiting=result.waiting_for_owner
    )
    return f"{result.spoken} scenes spoken, {result.waiting_for_owner} to record"


def voice_preview(channel_id: str, voice_id: str, text: str = "") -> str:
    """media.voice_preview: a short sample of a voice for the owner to listen to."""
    from tubeforge_agents.discovery import PipelineError
    from tubeforge_agents.narration import make_preview

    data_dir = get_settings().resolved_data_dir
    with _tracked("media.voice_preview", channel_id=channel_id), _deps() as (db, *_):
        try:
            make_preview(db, data_dir, uuid.UUID(channel_id), voice_id, text)
        except PipelineError as exc:
            db.rollback()
            return _content_failed(db, "preview", channel_id, f"/channels/{channel_id}", exc)
        db.commit()
    return f"sample of {voice_id}"


def recording(scene_id: str, file: str, user_id: str) -> str:
    """media.recording: the owner's uploaded take — checked, cleaned, stored with rights, selected."""
    from tubeforge_agents.narration import add_recording
    from tubeforge_media.audio import AudioError

    data_dir = get_settings().resolved_data_dir
    staged = data_dir / "uploads" / "recordings" / Path(file).name  # only a file name is accepted
    with _tracked("media.recording", scene_id=scene_id), _deps() as (db, *_):
        try:
            if not staged.is_file():
                raise AudioError("The uploaded take is missing; record it again.")
            add_recording(db, data_dir, uuid.UUID(scene_id), staged.read_bytes(), uuid.UUID(user_id))
        except AudioError as exc:
            db.rollback()
            progress.finish("FAILED", str(exc))
            return "refused"
        finally:
            staged.unlink(missing_ok=True)
        db.commit()
    return "take saved"


def _similarity_threshold(db: Session) -> float:
    from tubeforge.db.models import SystemSettings

    row = db.get(SystemSettings, 1)
    return float(((row.settings if row else None) or {}).get("voice_similarity_threshold", 0.75))


NO_CLONE_TOOLS = (
    "The voice-clone tools are not installed on this PC, so your consent could not be checked. "
    "Run tubeforge.ps1 install-voice-clone, then record the consent again."
)


def voice_verify(profile_id: str, consent_asset_id: str, token_id: str) -> str:
    """voice.verify: the owner's consent — spoken code (local STT) and same speaker as the samples.

    When the check cannot run (tools missing, an error), the profile goes back to consent with the
    reason, so it never stays "Checking…" (owner report 2026-12-26)."""
    from tubeforge_agents.voice_profiles import VoiceError, check_failed, verify
    from tubeforge_media.audio import AudioError
    from tubeforge_media.tts import clone
    from tubeforge_media.tts.engines import TtsError

    settings = get_settings()
    data_dir = settings.resolved_data_dir
    with _tracked("voice.verify", profile_id=profile_id), _deps() as (db, box, *_):
        try:
            if not clone.installed(data_dir):
                raise VoiceError(NO_CLONE_TOOLS)
            consent = verify(
                db, box, data_dir, uuid.UUID(profile_id), uuid.UUID(consent_asset_id),
                uuid.UUID(token_id), threshold=_similarity_threshold(db), now=datetime.now(UTC),
            )  # fmt: skip
        except (VoiceError, TtsError, AudioError, OSError) as exc:
            db.rollback()
            reason = str(exc) or "The check stopped with an error."
            check_failed(db, uuid.UUID(profile_id), reason, datetime.now(UTC))
            db.commit()
            progress.finish("FAILED", reason)
            return "failed"
        db.commit()
    return str(consent.result)


def voice_clone_preview(profile_id: str, voice_id: str, text: str = "") -> str:
    """voice.clone_preview: "hear my cloned voice" — a short sentence in the owner's own voice."""
    from tubeforge_agents.voice_profiles import VoiceError, make_preview

    settings = get_settings()
    with _tracked("voice.clone_preview", profile_id=profile_id), _deps() as (db, box, *_):
        try:
            make_preview(db, box, settings.resolved_data_dir, uuid.UUID(profile_id), voice_id, text,
                         datetime.now(UTC))  # fmt: skip
        except VoiceError as exc:
            db.rollback()
            progress.finish("FAILED", str(exc))
            return "failed"
        db.commit()
    return "preview ready"


def music_bed(mood: str, seconds: int = 90, variation: int = 1) -> str:
    """media.music_bed: an original TubeForge music bed for a mood (SYSTEM_GENERATED rights)."""
    from tubeforge_media.music import MOODS, bed, wav_seconds

    from tubeforge.assets import Rights, add_asset

    data_dir = get_settings().resolved_data_dir
    data = bed(mood, seconds, seed=int(datetime.now(UTC).timestamp()) % 1000, variation=variation)
    title = f"{MOODS[mood].label} bed" + (f" (variation {variation})" if variation > 1 else "")
    with _deps() as (db, *_):
        add_asset(
            db, data_dir, data, mime_type="audio/wav", kind="AUDIO_MUSIC", origin="PROCEDURAL",
            rights=Rights(
                basis="SYSTEM_GENERATED", licence_name="Made by TubeForge (original music bed)",
                commercial_use_allowed=True,
                lineage={"title": title,
                         "mood": mood, "variation": variation, "music_source": "TUBEFORGE",
                         "generator": "tubeforge_media.music v2"},
            ),
            created_by=("SYSTEM", "tubeforge_media.music"), duration_s=wav_seconds(data),
        )  # fmt: skip
        db.commit()
    return f"{mood} bed (variation {variation}), {seconds} s"


def ambience(sound: str, seconds: int = 60) -> str:
    """media.ambience: an original TubeForge nature/ambience sound (SYSTEM_GENERATED, Phase 15S S2)."""
    from tubeforge_media.ambience import SOUNDS, make
    from tubeforge_media.music import wav_seconds

    from tubeforge.assets import Rights, add_asset

    data_dir = get_settings().resolved_data_dir
    data = make(sound, seconds, seed=int(datetime.now(UTC).timestamp()) % 1000)
    with _deps() as (db, *_):
        add_asset(
            db, data_dir, data, mime_type="audio/wav", kind="AUDIO_SFX", origin="PROCEDURAL",
            rights=Rights(
                basis="SYSTEM_GENERATED", licence_name="Made by TubeForge (original ambience sound)",
                commercial_use_allowed=True,
                lineage={"title": SOUNDS[sound].label, "sound": sound, "sound_source": "TUBEFORGE",
                         "generator": "tubeforge_media.ambience v1"},
            ),
            created_by=("SYSTEM", "tubeforge_media.ambience"), duration_s=wav_seconds(data),
        )  # fmt: skip
        db.commit()
    return f"{sound} sound, {seconds} s"


def scene_media(scene_id: str, media_asset_id: str, template_id: str, caption: str = "") -> str:
    """media.scene_media: a scene drawn from the owner's own (or licensed) photo or clip."""
    from tubeforge_agents.storyboard import SceneEditError, attach_media

    data_dir = get_settings().resolved_data_dir
    with _tracked("media.scene_media", scene_id=scene_id), _deps() as (db, *_):
        try:
            attach_media(db, data_dir, uuid.UUID(scene_id), uuid.UUID(media_asset_id), template_id, caption)
        except SceneEditError as exc:
            db.rollback()
            progress.finish("FAILED", str(exc))
            return "refused"
        db.commit()
    return "scene drawn from your file"


def stock_import(
    scene_id: str, provider: str, kind: str, item_id: str, template_id: str, caption: str, user_id: str
) -> str:
    """media.stock_import: the ONE stock photo or video the owner picked, for one scene (ADR-0035)."""
    from tubeforge_agents.stock_media import import_for_scene
    from tubeforge_agents.storyboard import SceneEditError

    from tubeforge import stock
    from tubeforge.research.net import FetchBlockedError

    data_dir = get_settings().resolved_data_dir
    with _tracked("media.stock_import", scene_id=scene_id), _deps() as (db, box, *_):
        try:
            import_for_scene(
                db, box, data_dir, uuid.UUID(scene_id), provider, kind, item_id, template_id, caption,
                user_id=user_id,
            )  # fmt: skip
        except (stock.StockError, FetchBlockedError, SceneEditError) as exc:
            db.rollback()
            progress.finish("FAILED", getattr(exc, "message", None) or str(exc))
            return "failed"
        db.commit()
    return f"scene drawn from {provider} {kind} {item_id}"


def stock_fill(project_id: str) -> str:
    """media.stock_fill: stock first for a project's scenes (videos, then photos; ADR-0036)."""
    from tubeforge_agents.stock_media import fill_scenes
    from tubeforge_agents.storyboard import PICTURE_EDIT_STATES, latest_storyboard, scenes_of

    from tubeforge.db.models import VideoProject

    data_dir = get_settings().resolved_data_dir
    with _tracked("media.stock_fill", project_id=project_id), _deps() as (db, box, *_):
        project = db.get_one(VideoProject, uuid.UUID(project_id))
        board = latest_storyboard(db, project.id)
        if project.state not in PICTURE_EDIT_STATES or board is None:
            progress.finish("FAILED", f"Scenes cannot be changed while the project is {project.state}.")
            return "refused"
        result = fill_scenes(db, box, data_dir, project, scenes_of(db, board.id))
        db.commit()
    return f"{result.videos} stock videos, {result.photos} stock photos, {result.kept} drawn"


def scene_visual(scene_id: str, template_id: str, params: dict[str, Any]) -> str:
    """media.scene_visual: redraw one scene with the template and text the owner chose."""
    from tubeforge_agents.storyboard import SceneEditError, redraw_scene

    data_dir = get_settings().resolved_data_dir
    with _tracked("media.scene_visual", scene_id=scene_id), _deps() as (db, *_):
        try:
            scene = redraw_scene(db, data_dir, uuid.UUID(scene_id), template_id, params)
        except SceneEditError as exc:
            db.rollback()
            progress.finish("FAILED", str(exc))
            return "refused"
        db.commit()
    log.info("media.scene_visual", scene_id=scene_id, template_id=template_id)
    return f"scene {scene.position} redrawn"


def content_fact_check(version_id: str) -> str:
    """content.fact_check: A10 on one script version (after the owner edits the script)."""
    from tubeforge_agents.content import fact_check_version
    from tubeforge_agents.discovery import PipelineError

    with _tracked("content.fact_check", version_id=version_id), _research() as (db, gateway, _fetcher):
        try:
            found = fact_check_version(db, gateway, uuid.UUID(version_id))
        except PipelineError as exc:
            return _content_failed(db, "script", version_id, "/projects", exc)
    log.info("content.fact_check", version_id=version_id, claims=found)
    return f"{found} claims"


def content_part_options(version_id: str, marker: str) -> str:
    """content.part_options: A11's 3 suggestions for one [[OWNER: …]] part (owner request 2026-11-27)."""
    from tubeforge_agents.content import owner_part_options
    from tubeforge_agents.discovery import PipelineError

    with _tracked("content.part_options", version_id=version_id), _research() as (db, gateway, _fetcher):
        try:
            options = owner_part_options(db, gateway, uuid.UUID(version_id), marker)
        except PipelineError as exc:
            return _content_failed(db, "parts", version_id, "/projects", exc)
        db.commit()
    log.info("content.part_options", version_id=version_id, options=len(options))
    return f"{len(options)} options"


def upload(upload_job_id: str) -> str:
    """yt.upload: run or resume one upload job (test uploads; approved videos since Phase 12 step A)."""
    data_dir = get_settings().resolved_data_dir
    with _deps() as (db, box, google, youtube):
        job = uploads.run_upload_job(db, box, google, youtube, uuid.UUID(upload_job_id), data_dir=data_dir)
        state = job.state
    log.info("yt.upload", upload_job_id=upload_job_id, state=state)
    return state


def after_upload(upload_job_id: str) -> str:
    """yt.after_upload: thumbnail, captions, playlist and the processing check (Phase 12 step B)."""
    from tubeforge.youtube import publishing

    data_dir = get_settings().resolved_data_dir
    with _deps() as (db, box, google, youtube):
        out = publishing.run_after_upload(
            db, box, google, youtube, uuid.UUID(upload_job_id), data_dir=data_dir
        )
    log.info("yt.after_upload", upload_job_id=upload_job_id, state=out.state)
    return out.state


# ------------------------------------------------------------------ Phase 14: notification delivery
@contextmanager
def _notify_deps() -> Iterator[tuple[Session, SecretBox, Any]]:
    from tubeforge.notify.dispatch import Senders
    from tubeforge.notify.gmail import GMAIL_HOST, Gmail
    from tubeforge.notify.senders import SEMRS_HOSTS, TELEGRAM_HOST, Email, GuardedHttp, Semrs, Telegram
    from tubeforge.youtube.oauth import GoogleOAuth

    settings = get_settings()
    google = GoogleOAuth()
    try:
        with (
            GuardedHttp((TELEGRAM_HOST,)) as tg_http,
            GuardedHttp(SEMRS_HOSTS) as semrs_http,
            GuardedHttp((GMAIL_HOST,)) as gmail_http,
            Session(get_engine(settings.database_url), expire_on_commit=False) as db,
        ):
            yield (
                db,
                SecretBox(default_store(settings.env)),
                Senders(Telegram(tg_http), Email(), Semrs(semrs_http), Gmail(gmail_http, google)),
            )
    finally:
        google.close()


def notify_dispatch(timestamp: int) -> dict[str, int]:
    """notify.dispatch (A29, every minute): due messages first, then due digests."""
    from tubeforge.notify import dispatch

    with _notify_deps() as (db, box, senders):
        counts = dispatch.dispatch_due(db, box, senders)
        counts.update(dispatch.send_digests(db, box, senders))
    if any(counts.values()):
        log.info("notify.dispatch", **counts)
    return counts


def semrs_summary(timestamp: int) -> str:
    """notify.semrs_summary (daily): summary numbers to the SEMRS data center, if switched on."""
    from tubeforge.notify import dispatch

    with _notify_deps() as (db, box, senders):
        return dispatch.semrs_daily_summary(db, box, senders)


def health_weekly(timestamp: int) -> str:
    """health.weekly (Phase 16 B): the last 7 days' PRD §8 numbers as one notification on Monday."""
    from tubeforge import health_report

    settings = get_settings()
    with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
        report = health_report.build(db, days=7, data_dir=settings.resolved_data_dir)
        title, body = health_report.summary_text(report)
        notify_owners(
            db,
            event_type="health.weekly",
            severity="WARNING" if report.problems else "INFO",
            title=title,
            body=body,
            dedup_key=f"health.weekly:{report.end:%G-W%V}",
            dedup_window=timedelta(days=6),
            link="/security#health",
        )
        db.commit()
    log.info("health.weekly", title=title)
    return title


def _backup_failed(db: Session, title: str, body: str, key: str) -> None:
    notify_owners(
        db,
        event_type="backup.failed",
        severity="WARNING",
        title=title,
        body=body,
        dedup_key=f"backup.failed:{key}",
        link="/settings#backups",
    )
    db.commit()


def backup_db(label: str = "DAILY") -> dict[str, Any]:
    """mnt.backup (daily 03:00 PKT) and mnt.backup_now (Settings › Backups › Back up now)."""
    from tubeforge import backup

    settings = get_settings()
    with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
        box = SecretBox(default_store(settings.env))
        row = backup.run_backup(db, box, settings, label=label)
        if row.status != "OK":
            _backup_failed(db, "Backup failed", f"{row.error} Your earlier backups are kept.", str(row.id))
        elif row.copy_error:
            _backup_failed(
                db,
                "Backup made, extra copy missing",
                f"{row.copy_error} The backup itself is fine.",
                f"copy:{row.id}",
            )
    log.info("mnt.backup", label=label, status=row.status, size=row.size_bytes)
    return {"id": str(row.id), "status": row.status}


def daily_backup(timestamp: int) -> dict[str, Any]:
    return backup_db("DAILY")


def team_hub(timestamp: int) -> dict[str, Any]:
    """team.hub (T4): on a team member PC, fetch a waiting licence and check in with the Admin's hub."""
    from tubeforge.team import hub_member

    settings = get_settings()
    if settings.edition != "team":
        return {"skipped": "admin edition"}
    with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
        result = hub_member.periodic(db, SecretBox(default_store(settings.env)), settings)
        db.commit()
    log.info("team.hub", result=repr(result))
    return result


def backup_restore_test(backup_id: str, source: str = "main") -> dict[str, Any]:
    """mnt.backup_restore_test: restore one backup (its main file or its extra copy) into a test database."""
    from pathlib import Path as _Path

    from tubeforge import backup
    from tubeforge.db.models import Backup

    settings = get_settings()
    with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
        row = db.get(Backup, uuid.UUID(backup_id))
        if row is None or row.kind != "DB":
            return {"status": "missing"}
        box = SecretBox(default_store(settings.env))
        dump = _Path(row.copy_path) if source == "copy" and row.copy_path else _Path(row.path)
        report = backup.restore_test(
            settings, dump, box.master_key(), key_id=box.key_id, expected_sha256=row.sha256
        )
        backup.remember_test(db, row, report)
        backup.write_report(settings, dump, report)
        if not report.ok:
            failed = next(c for c in report.checks if not c.ok)
            _backup_failed(db, "Restore test failed", failed.detail, f"test:{row.id}")
    log.info("mnt.backup_restore_test", ok=report.ok)
    return {"ok": report.ok}
