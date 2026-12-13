"""A23 — Video Quality Auditor (AUDIT_AND_POLICY_SPEC §2.4, VIDEO_PRODUCTION_SPEC §8). Deterministic.

Runs on every FINAL render (job ``a23.quality_check``, heavy queue), after the file is joined:

- measures the file (:mod:`tubeforge_media.render.qc`): streams, size, frame rate, duration, loudness,
  true peak, black / frozen / silent runs, the audio and picture start and end;
- judges it against the cut it came from: a still picture without motion is an *intended* still,
  a stretch with no narration and no music is an *intended* pause;
- writes one ``audit_reports`` row (``QUALITY``, ``subject_sha256`` = the file's SHA-256) and the
  ``agent_runs`` row, then moves the render to ``SUCCEEDED`` (``qc_pass``, guard ``qc_passed``)
  or ``QC_FAILED``. What happens to the project next is the production side's job
  (``render.after_qc``); the auditor never edits, fixes or re-renders anything.

Severities: ``CRITICAL`` (never overridable: a corrupt file, no sound, a Short that is too long or
the wrong shape), ``WARNING`` (fails the check; the owner may override with a reason, Phase 9 step D)
and ``INFO`` (shown, never blocks). Loudness, true peak and A/V drift are **auto-fixable**.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session
from tubeforge_media.render import qc as measure_qc
from tubeforge_media.render import tools

from tubeforge.assets import blob_path
from tubeforge.audit import Actor
from tubeforge.content import timeline as tlm
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AgentRun,
    AuditReport,
    ChannelPublishingRules,
    MediaAsset,
    RenderJob,
    TimelineVersion,
)
from tubeforge.orchestrator import engine
from tubeforge.orchestrator.machines import MACHINES
from tubeforge.queue import defer_in_transaction
from tubeforge_auditors.role import save_report

CODE = "A23_QUALITY_AUDITOR"
AUDITOR = Actor("SYSTEM", "a23_quality")
RENDER = MACHINES["render_job"]
JOB_AFTER = "render.after_qc"
DEFAULT_THRESHOLD = 75
FLOOR = 50

# Thresholds (VIDEO_PRODUCTION_SPEC §8).
DURATION_TOL_S = 0.1
LOUDNESS_TOL_LU = 1.0
#: AAC encoding can push the true peak a little above the −1 dBTP the mix was limited to.
TRUE_PEAK_TOL_DB = 0.5
BLACK_MAX_S = 2.0
FROZEN_MAX_S = 3.0
SILENCE_MAX_S = 3.0
AV_DRIFT_MAX_MS = 80.0
SHORT_MAX_S = 180.0
SHORT_SHAPES = {(9, 16), (1, 1)}
CODECS = ("h264", "aac")
#: Findings a re-render can fix on its own (WORKFLOW_STATE_MACHINE §3 "auto-fixable").
FIXABLE = frozenset({"LOUDNESS_OUT_OF_RANGE", "TRUE_PEAK_HIGH", "AV_DRIFT"})
#: Never overridable (AUDIT_AND_POLICY_SPEC §4).
NOT_OVERRIDABLE = frozenset(
    {"FILE_CORRUPT", "AUDIO_MISSING", "STREAMS_WRONG", "SHORT_TOO_LONG", "SHORT_WRONG_SHAPE"}
)
PENALTY = {"CRITICAL": 40, "WARNING": 15, "INFO": 0}

Severity = Literal["INFO", "WARNING", "CRITICAL"]
Span = tuple[float, float]


@dataclass(frozen=True)
class Expected:
    """What the file should be: from the render preset and the cut."""

    width: int
    height: int
    fps: int
    duration_s: float
    fmt: Literal["LONG", "SHORT"]
    lufs: float | None  # None: the sound was not normalised (a proxy)
    true_peak: float
    intended_stills: tuple[Span, ...] = ()
    intended_pauses: tuple[Span, ...] = ()
    #: An externally edited file (ADR-0021): the app's name. Its length may differ from the cut,
    #: nothing is fixed automatically, and ``watermark_risk`` means a free plan known to watermark.
    external: str = ""
    watermark_risk: bool = False


@dataclass
class Verdict:
    findings: list[dict[str, Any]]
    qc: dict[str, Any]
    result: Literal["PASSED", "WARNING", "FAILED"]
    critical: bool
    score: int
    fixable: bool
    measures: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not any(f["severity"] in ("WARNING", "CRITICAL") for f in self.findings)


def _finding(
    code: str,
    severity: Severity,
    message: str,
    component: str,
    agent: str,
    evidence: str,
    remediation: str,
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "affected_component": component,
        "responsible_agent": agent,
        "evidence": evidence,
        "remediation": remediation,
        "auto_fixable": code in FIXABLE,
        "overridable": code not in NOT_OVERRIDABLE and severity != "INFO",
    }


def _spans(spans: Sequence[Span]) -> str:
    return ", ".join(f"{a:.1f}–{b:.1f} s" for a, b in spans[:5]) + (" …" if len(spans) > 5 else "")


def expected_for(tl: tlm.Timeline, preset: dict[str, Any]) -> Expected:
    """Intended stills: pictures shown without motion. Intended pauses: no narration and no music."""
    stills = tuple(
        (c.start_s, c.start_s + c.duration_s)
        for c in tl.video.clips
        if c.still and not (c.effects and c.effects[0].motion != "none")
    )
    sound = [(c.start_s, c.start_s + c.duration_s) for c in (*tl.narration.clips, *tl.music.clips)]
    pauses = tuple(measure_qc.complement(sound, tl.duration_s))
    ext = preset.get("external") or {}
    return Expected(
        width=int(preset["width"]),
        height=int(preset["height"]),
        fps=int(preset["fps"]),
        duration_s=float(tl.duration_s),
        fmt=tl.format,
        lufs=float(preset["lufs"]) if preset.get("normalise") else None,
        true_peak=float(preset.get("true_peak", -1.0)),
        intended_stills=stills,
        intended_pauses=pauses,
        external=str(ext.get("editor_name") or "") if ext else "",
        watermark_risk=bool(ext.get("watermark_risk")),
    )


#: An external edit keeps the cut's timing when it is this close to the cut's length: the cut's
#: stills and pauses then still count as intended.
SAME_TIMING_S = 0.5


def evaluate(m: measure_qc.Measures, exp: Expected, *, threshold: int = DEFAULT_THRESHOLD) -> Verdict:
    """The rules. Pure: the same measurements always give the same verdict."""
    f: list[dict[str, Any]] = []
    if not m.readable:
        f.append(
            _finding(
                "FILE_CORRUPT", "CRITICAL", "The video file cannot be read.", "VIDEO", "A16",
                m.error or "ffprobe/ffmpeg could not read the file", "Render the video again.",
            )
        )  # fmt: skip
        return _verdict(f, {"streams_ok": False, "resolution_ok": False}, m, threshold)
    if m.audio_streams == 0:
        f.append(
            _finding(
                "AUDIO_MISSING", "CRITICAL", "The video has no sound track.", "AUDIO", "A16",
                f"{m.video_streams} video stream(s), 0 audio streams", "Render the video again.",
            )
        )  # fmt: skip
    elif m.video_streams != 1 or m.audio_streams != 1:
        f.append(
            _finding(
                "STREAMS_WRONG", "CRITICAL", "The file should have one picture and one sound track.",
                "VIDEO", "A16", f"{m.video_streams} video, {m.audio_streams} audio streams",
                "Render the video again.",
            )
        )  # fmt: skip
    if (m.video_codec, m.audio_codec or "aac") != CODECS:
        f.append(
            _finding(
                "CODEC_WRONG", "WARNING", "The file is not H.264 video with AAC sound.", "VIDEO", "A16",
                f"video {m.video_codec or '?'}, audio {m.audio_codec or '?'}", "Render the video again.",
            )
        )  # fmt: skip
    delta = round(m.duration_s - exp.duration_s, 3)
    # An external edit that changed the timing: the cut's stills and pauses no longer line up.
    same_timing = not exp.external or abs(delta) <= SAME_TIMING_S
    stills = exp.intended_stills if same_timing else ()
    pauses = exp.intended_pauses if same_timing else ()
    if abs(delta) <= DURATION_TOL_S:
        pass
    elif exp.external:
        f.append(
            _finding(
                "LENGTH_CHANGED", "INFO", f"The edit in {exp.external} changed the length of the video.",
                "VIDEO", "OWNER", f"file {m.duration_s:.2f} s, cut {exp.duration_s:.2f} s ({delta:+.2f} s)",
                "Nothing to do if this was on purpose.",
            )
        )  # fmt: skip
    else:
        f.append(
            _finding(
                "DURATION_MISMATCH", "WARNING", "The video is not as long as the cut.", "VIDEO", "A16",
                f"file {m.duration_s:.2f} s, cut {exp.duration_s:.2f} s ({delta:+.2f} s)",
                "Render the video again.",
            )
        )  # fmt: skip
    size_ok = (m.width, m.height) == (exp.width, exp.height)
    fps_ok = abs(m.fps - exp.fps) < 0.01
    if not (size_ok and fps_ok):
        f.append(
            _finding(
                "RESOLUTION_WRONG", "WARNING", "The picture size or frame rate is not the profile's.",
                "VIDEO", "A16", f"{m.width}×{m.height} at {m.fps:g} fps, expected "
                f"{exp.width}×{exp.height} at {exp.fps} fps", "Render the video again.",
            )
        )  # fmt: skip
    loud_delta: float | None = None
    if exp.lufs is not None and m.audio_streams:
        loud = m.integrated_lufs
        loud_delta = -99.0 if loud is None else round(loud - exp.lufs, 2)
        if abs(loud_delta) > LOUDNESS_TOL_LU:
            f.append(
                _finding(
                    "LOUDNESS_OUT_OF_RANGE", "WARNING", "The sound is too loud or too quiet.", "AUDIO",
                    "A16", f"{m.integrated_lufs} LUFS, target {exp.lufs} LUFS ±{LOUDNESS_TOL_LU} LU",
                    "Re-render with the sound normalised again (automatic).",
                )
            )  # fmt: skip
        if m.true_peak_dbtp is not None and m.true_peak_dbtp > exp.true_peak + TRUE_PEAK_TOL_DB:
            f.append(
                _finding(
                    "TRUE_PEAK_HIGH", "WARNING", "The loudest moments may distort on some devices.",
                    "AUDIO", "A16", f"true peak {m.true_peak_dbtp} dBTP, limit {exp.true_peak} dBTP",
                    "Re-render with the sound normalised again (automatic).",
                )
            )  # fmt: skip
    black = measure_qc.subtract(m.black, ())
    black_s = measure_qc.longest(black)
    if black_s > BLACK_MAX_S:
        f.append(
            _finding(
                "BLACK_PICTURE", "WARNING", "The picture is black for too long.", "VIDEO", "A16",
                _spans([s for s in black if s[1] - s[0] > BLACK_MAX_S]),
                "Check the scenes at these times in the Video Studio and replace the picture.",
            )
        )  # fmt: skip
    frozen = measure_qc.subtract(m.frozen, stills)
    frozen_s = measure_qc.longest(frozen)
    if frozen_s > FROZEN_MAX_S:
        f.append(
            _finding(
                "FROZEN_PICTURE", "WARNING", "The picture stops moving where it should move.", "VIDEO",
                "A16", _spans([s for s in frozen if s[1] - s[0] > FROZEN_MAX_S]),
                "Check these scenes: a video clip may be too short, or add motion to the picture.",
            )
        )  # fmt: skip
    silent = measure_qc.subtract(m.silent, pauses)
    silence_s = measure_qc.longest(silent)
    if silence_s > SILENCE_MAX_S:
        f.append(
            _finding(
                "SILENCE_GAP", "WARNING", "There is a long silence where the narration should play.",
                "AUDIO", "A15", _spans([s for s in silent if s[1] - s[0] > SILENCE_MAX_S]),
                "Listen to the narration at these times; record or generate it again.",
            )
        )  # fmt: skip
    drift = max(m.av_start_offset_ms, m.av_end_offset_ms) if m.audio_streams else 0.0
    if drift > AV_DRIFT_MAX_MS:
        f.append(
            _finding(
                "AV_DRIFT", "WARNING", "The sound and the picture are out of step.", "VIDEO", "A16",
                f"start {m.av_start_offset_ms:.0f} ms, end {m.av_end_offset_ms:.0f} ms apart",
                "Re-render to join sound and picture again (automatic).",
            )
        )  # fmt: skip
    short_ok = True
    if exp.fmt == "SHORT":
        if m.duration_s > SHORT_MAX_S:
            short_ok = False
            f.append(
                _finding(
                    "SHORT_TOO_LONG", "CRITICAL", "A Short can be at most 3 minutes.", "VIDEO", "A16",
                    f"{m.duration_s:.1f} s", "Shorten the cut to 180 s or less.",
                )
            )  # fmt: skip
        if _shape(m.width, m.height) not in SHORT_SHAPES:
            short_ok = False
            f.append(
                _finding(
                    "SHORT_WRONG_SHAPE", "CRITICAL", "A Short must be upright (9:16) or square (1:1).",
                    "VIDEO", "A16", f"{m.width}×{m.height}", "Render the Short at 1080×1920.",
                )
            )  # fmt: skip
    if exp.watermark_risk:
        f.append(
            _finding(
                "WATERMARK_LIKELY", "WARNING", f"The free plan of {exp.external} adds a watermark.",
                "VIDEO", "OWNER", f"declared plan: free ({exp.external})",
                f"Watch the video for a {exp.external} mark. Export without a watermark (paid plan), "
                "or accept this warning if there is none.",
            )
        )  # fmt: skip
    if exp.external:  # nothing is re-rendered automatically: the owner fixes it in the app
        for x in f:
            x["auto_fixable"] = False
            if x["severity"] != "INFO" and x["code"] != "WATERMARK_LIKELY":
                x["responsible_agent"] = "OWNER"
                x["remediation"] = (
                    f"Fix it in {exp.external} and export again, accept the warning, or go back to "
                    "TubeForge's own cut."
                )
    f.append(
        _finding(
            "CAPTIONS_NOT_CHECKED", "INFO", "Caption timing is checked once captions exist (Phase 10).",
            "VIDEO", "A20", "no caption track yet", "Nothing to do now.",
        )
    )  # fmt: skip
    qc = {
        "duration_s": m.duration_s,
        "duration_delta_s": delta,
        "streams_ok": m.video_streams == 1 and m.audio_streams == 1,
        "resolution_ok": size_ok and fps_ok,
        "codec_ok": (m.video_codec, m.audio_codec) == CODECS,
        "loudness_delta_lu": 0.0 if loud_delta is None else loud_delta,
        "true_peak_dbtp": m.true_peak_dbtp,
        "true_peak_ok": not any(x["code"] == "TRUE_PEAK_HIGH" for x in f),
        "black_s": black_s,
        "frozen_s": frozen_s,
        "silence_gap_s": silence_s,
        "av_drift_ms": round(drift, 1),
        "short_ok": short_ok,
    }
    verdict = _verdict(f, qc, m, threshold)
    if exp.external:
        verdict.fixable = False
        verdict.qc["fixable"] = False
        verdict.qc["external"] = exp.external
    return verdict


def _shape(w: int, h: int) -> tuple[int, int]:
    if w <= 0 or h <= 0:
        return (0, 0)
    from math import gcd

    g = gcd(w, h)
    return (w // g, h // g)


def _verdict(f: list[dict[str, Any]], qc: dict[str, Any], m: measure_qc.Measures, threshold: int) -> Verdict:
    critical = any(x["severity"] == "CRITICAL" for x in f)
    score = max(0, 100 - sum(PENALTY[x["severity"]] for x in f))
    warnings = any(x["severity"] == "WARNING" for x in f)
    result: Literal["PASSED", "WARNING", "FAILED"] = (
        "FAILED" if critical or score < threshold else "WARNING" if warnings else "PASSED"
    )
    blocking = [x for x in f if x["severity"] != "INFO"]
    fixable = bool(blocking) and not critical and all(x["code"] in FIXABLE for x in blocking)
    qc = {**qc, "critical": critical, "score": score, "result": result, "fixable": fixable}
    return Verdict(f, qc, result, critical, score, fixable, m.dump())


def threshold_for(db: Session, channel_id: uuid.UUID) -> int:
    rules = db.get(ChannelPublishingRules, channel_id)
    raw = (rules.min_audit_scores or {}).get("quality") if rules else None
    try:
        value = int(raw) if raw is not None else DEFAULT_THRESHOLD
    except (TypeError, ValueError):
        value = DEFAULT_THRESHOLD
    return max(FLOOR, min(100, value))


# ------------------------------------------------------------------------------------ the job
@dataclass(frozen=True)
class Outcome:
    state: str
    message: str
    report_id: uuid.UUID | None = None


def run_quality_check(
    db: Session,
    data_dir: Path,
    render_id: uuid.UUID,
    *,
    runner: tools.Runner = tools.run,
    now: Any = None,
) -> Outcome:
    """The ``a23.quality_check`` job: audit one finished FINAL render. Commits."""
    clock = now or (lambda: datetime.now(UTC))
    job = db.get(RenderJob, render_id, with_for_update=True, populate_existing=True)
    if job is None or job.state != "QC_CHECK":
        return Outcome(job.state if job else "MISSING", "Nothing to check.")
    started = clock()
    version = db.get_one(TimelineVersion, job.timeline_version_id)
    tl = tlm.parse(version.timeline)
    exp = expected_for(tl, job.preset)
    asset = db.get(MediaAsset, job.output_asset_id) if job.output_asset_id else None
    path = blob_path(data_dir, asset.sha256, asset.mime_type) if asset else data_dir / "missing.mp4"
    subject = asset.sha256 if asset else hashlib.sha256(str(job.id).encode()).hexdigest()
    if asset is None or not path.exists():
        m = measure_qc.Measures(readable=False, error="The rendered file is missing.")
    else:
        m = measure_qc.measure(tools.require(), path, run=runner)
    verdict = evaluate(m, exp, threshold=threshold_for(db, job.channel_id))
    finished = clock()
    run = AgentRun(
        id=uuid7(),
        agent_code=CODE,
        channel_id=job.channel_id,
        project_id=job.project_id,
        input_sha256=subject,
        input={"render_id": str(job.id), "subject_sha256": subject, "expected": _dump(exp)},
        output={"qc": verdict.qc, "findings": verdict.findings, "measures": verdict.measures},
        status="SUCCEEDED",
        duration_ms=int((finished - started).total_seconds() * 1000),
        quality_score=Decimal(verdict.score),
        started_at=started,
        finished_at=finished,
    )
    db.add(run)
    db.flush()
    report = AuditReport(
        id=uuid7(),
        project_id=job.project_id,
        channel_id=job.channel_id,
        audit_type="QUALITY",
        subject_sha256=subject,
        result=verdict.result,
        critical=verdict.critical,
        score=Decimal(verdict.score),
        findings=verdict.findings,
        auditor_agent=CODE,
        agent_run_id=run.id,
    )
    save_report(db, report)
    qc = {**verdict.qc, "audit_report_id": str(report.id)}
    job.qc_report = qc
    if verdict.passed:
        engine.transition(db, RENDER, job.id, "qc_pass", actor=AUDITOR, payload={"qc": qc})
    else:
        failed = ", ".join(x["code"] for x in verdict.findings if x["severity"] != "INFO")
        engine.transition(db, RENDER, job.id, "qc_fail", actor=AUDITOR, reason=failed[:200])
        job.error_detail = f"Quality check failed: {failed}."[:500]
    job.finished_at = finished
    defer_in_transaction(
        db, JOB_AFTER, queue="orchestrator",
        args={"render_id": str(job.id), "project_id": str(job.project_id)},
        queueing_lock=f"after_qc:{job.id}",
    )  # fmt: skip
    db.commit()
    return Outcome(job.state, f"Quality check {verdict.result.lower()} (score {verdict.score})", report.id)


def _dump(exp: Expected) -> dict[str, Any]:
    return {
        "width": exp.width, "height": exp.height, "fps": exp.fps, "duration_s": exp.duration_s,
        "format": exp.fmt, "lufs": exp.lufs, "true_peak": exp.true_peak,
        "intended_stills": [list(s) for s in exp.intended_stills],
        "intended_pauses": [list(s) for s in exp.intended_pauses],
        "external": exp.external, "watermark_risk": exp.watermark_risk,
    }  # fmt: skip


def latest_report(db: Session, project_id: uuid.UUID, subject_sha256: str) -> AuditReport | None:
    return db.scalars(
        select(AuditReport)
        .where(
            AuditReport.project_id == project_id,
            AuditReport.audit_type == "QUALITY",
            AuditReport.subject_sha256 == subject_sha256,
        )
        .order_by(AuditReport.created_at.desc(), AuditReport.id.desc())
        .limit(1)
    ).first()
