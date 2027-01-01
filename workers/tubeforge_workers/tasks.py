"""Worker tasks: Phase 1 smoke tasks and the maintenance jobs (Phase 4: token health).

Real agent and media tasks arrive in Phases 5–9 (BACKEND_SPECIFICATION §5).

A Procrastinate blueprint is modified when it is attached to an app (task names get the
namespace), so :func:`make_blueprint` returns a fresh one for every app instance.
"""

from __future__ import annotations

import procrastinate

from tubeforge.queue import (
    QUEUE_AGENTS,
    QUEUE_HEAVY,
    QUEUE_MAINTENANCE,
    QUEUE_NOTIFY,
    QUEUE_ORCHESTRATOR,
    QUEUE_YOUTUBE,
)
from tubeforge_workers import maintenance


def ping(message: str) -> str:
    """Light-queue smoke task."""
    return f"pong:{message}"


def heavy_ping(message: str) -> str:
    """Heavy-queue smoke task (no real media work in Phase 1)."""
    return f"heavy-pong:{message}"


def make_blueprint() -> procrastinate.Blueprint:
    bp = procrastinate.Blueprint()
    bp.task(name="mnt.ping", queue=QUEUE_MAINTENANCE)(ping)
    bp.task(name="heavy.ping", queue=QUEUE_HEAVY)(heavy_ping)
    periodic = [
        ("mnt.token_health", maintenance.OAUTH_HEALTH_CRON, maintenance.token_health),
        ("mnt.retention.reauthorize_check", maintenance.REAUTH_CHECK_CRON, maintenance.reauthorize_check),
        ("mnt.retention.deletion_deadlines", maintenance.DELETION_CRON, maintenance.deletion_deadlines),
        ("mnt.retention.purge_api_cache", maintenance.CACHE_PURGE_CRON, maintenance.purge_api_cache),
        (
            "mnt.retention.oauth_pending_cleanup",
            maintenance.PENDING_FLOWS_CRON,
            maintenance.purge_pending_flows,
        ),
        (
            "mnt.retention.purge_research_docs",
            maintenance.RESEARCH_PURGE_CRON,
            maintenance.purge_research_documents,
        ),
        (
            "mnt.retention.purge_job_progress",
            maintenance.PROGRESS_PURGE_CRON,
            maintenance.purge_job_progress,
        ),
        ("orch.reconcile", maintenance.RECONCILE_CRON, maintenance.reconcile),
        ("orch.approvals_expire", maintenance.APPROVALS_CRON, maintenance.expire_approvals),
        ("a32.usage_scan", maintenance.A32_CRON, maintenance.a32_usage_scan),
        ("a30.posture", maintenance.A30_CRON, maintenance.a30_posture),
        ("a31.system_scan", maintenance.A31_CRON, maintenance.a31_system_scan),
        ("a03.trend_scan", maintenance.TREND_SCAN_CRON, maintenance.trend_scan),
        ("mnt.external_edit_watch", maintenance.EXTERNAL_WATCH_CRON, maintenance.external_edit_watch),
        ("yt.track_publications", maintenance.PUBLICATIONS_CRON, maintenance.track_publications),
        ("yt.analytics_fetch", maintenance.ANALYTICS_CRON, maintenance.analytics_fetch),
        ("growth.periodic", maintenance.GROWTH_CRON, maintenance.growth_weekly),
        ("comments.periodic", maintenance.COMMENTS_CRON, maintenance.comments_daily),
        ("notify.dispatch", maintenance.NOTIFY_CRON, maintenance.notify_dispatch),
        ("notify.semrs_summary", maintenance.SEMRS_SUMMARY_CRON, maintenance.semrs_summary),
        ("mnt.backup", maintenance.BACKUP_CRON, maintenance.daily_backup),
        ("mnt.health_weekly", maintenance.HEALTH_CRON, maintenance.health_weekly),
        ("team.hub", maintenance.TEAM_HUB_CRON, maintenance.team_hub),
    ]
    for name, cron, fn in periodic:
        queue = (
            QUEUE_ORCHESTRATOR
            if name.startswith("orch.")
            else QUEUE_YOUTUBE
            if name.startswith("yt.")
            else QUEUE_AGENTS
            if name.startswith(("growth.", "comments."))
            else QUEUE_NOTIFY
            if name.startswith("notify.")
            else QUEUE_MAINTENANCE
        )
        bp.periodic(cron=cron)(bp.task(name=name, queue=queue)(fn))
    bp.task(name="mnt.backup_now", queue=QUEUE_MAINTENANCE)(maintenance.backup_db)
    bp.task(name="mnt.backup_restore_test", queue=QUEUE_MAINTENANCE)(maintenance.backup_restore_test)
    bp.task(name="yt.upload", queue=QUEUE_YOUTUBE)(maintenance.upload)
    bp.task(name="yt.after_upload", queue=QUEUE_YOUTUBE)(maintenance.after_upload)
    bp.task(name="yt.analytics_refresh", queue=QUEUE_YOUTUBE)(maintenance.analytics_refresh)
    bp.task(name="agent.run", queue=QUEUE_AGENTS)(maintenance.run_agent)
    bp.task(name="research.discover", queue=QUEUE_AGENTS)(maintenance.discover)
    bp.task(name="research.blueprint", queue=QUEUE_AGENTS)(maintenance.blueprint)
    bp.task(name="research.keywords", queue=QUEUE_AGENTS)(maintenance.keywords)
    bp.task(name="research.trend_scan", queue=QUEUE_AGENTS)(maintenance.trend_scan_one)
    bp.task(name="content.ideas", queue=QUEUE_AGENTS)(maintenance.content_ideas)
    bp.task(name="growth.run", queue=QUEUE_AGENTS)(maintenance.growth_run)
    bp.task(name="comments.run", queue=QUEUE_AGENTS)(maintenance.comments_run)
    bp.task(name="content.research", queue=QUEUE_AGENTS)(maintenance.content_research)
    bp.task(name="content.script", queue=QUEUE_AGENTS)(maintenance.content_script)
    bp.task(name="content.fact_check", queue=QUEUE_AGENTS)(maintenance.content_fact_check)
    bp.task(name="content.part_options", queue=QUEUE_AGENTS)(maintenance.content_part_options)
    bp.task(name="content.storyboard", queue=QUEUE_AGENTS)(maintenance.content_storyboard)
    bp.task(name="content.visuals", queue=QUEUE_HEAVY)(maintenance.content_visuals)
    bp.task(name="media.scene_visual", queue=QUEUE_HEAVY)(maintenance.scene_visual)
    bp.task(name="content.narration", queue=QUEUE_HEAVY)(maintenance.content_narration)
    bp.task(name="content.assemble", queue=QUEUE_HEAVY)(maintenance.content_assemble)
    bp.task(name="render.run", queue=QUEUE_HEAVY)(maintenance.render_run)
    bp.task(name="a23.quality_check", queue=QUEUE_HEAVY)(maintenance.a23_quality_check)
    bp.task(name="render.after_qc", queue=QUEUE_ORCHESTRATOR)(maintenance.render_after_qc)
    bp.task(name="audit.preupload", queue=QUEUE_AGENTS)(maintenance.audit_preupload)
    bp.task(name="content.edit", queue=QUEUE_AGENTS)(maintenance.content_edit)
    bp.task(name="content.shots", queue=QUEUE_HEAVY)(maintenance.content_shots)
    bp.task(name="content.thumbnails", queue=QUEUE_HEAVY)(maintenance.content_thumbnails)
    bp.task(name="content.seo", queue=QUEUE_AGENTS)(maintenance.content_seo)
    bp.task(name="content.captions", queue=QUEUE_HEAVY)(maintenance.content_captions)
    bp.task(name="external_edit.handoff", queue=QUEUE_MAINTENANCE)(maintenance.external_edit_handoff)
    bp.task(name="media.voice_preview", queue=QUEUE_HEAVY)(maintenance.voice_preview)
    bp.task(name="media.recording", queue=QUEUE_HEAVY)(maintenance.recording)
    bp.task(name="voice.verify", queue=QUEUE_HEAVY)(maintenance.voice_verify)
    bp.task(name="voice.clone_preview", queue=QUEUE_HEAVY)(maintenance.voice_clone_preview)
    bp.task(name="media.music_bed", queue=QUEUE_HEAVY)(maintenance.music_bed)
    bp.task(name="media.ambience", queue=QUEUE_HEAVY)(maintenance.ambience)
    bp.task(name="media.scene_media", queue=QUEUE_HEAVY)(maintenance.scene_media)
    bp.task(name="media.stock_import", queue=QUEUE_HEAVY)(maintenance.stock_import)
    bp.task(name="media.stock_fill", queue=QUEUE_HEAVY)(maintenance.stock_fill)
    bp.task(name="media.channel_art", queue=QUEUE_HEAVY)(maintenance.channel_art)
    bp.task(name="media.watermark", queue=QUEUE_HEAVY)(maintenance.watermark)
    bp.task(name="media.banner_design", queue=QUEUE_HEAVY)(maintenance.banner_design)
    bp.task(name="media.art_upload", queue=QUEUE_HEAVY)(maintenance.art_upload)
    return bp
