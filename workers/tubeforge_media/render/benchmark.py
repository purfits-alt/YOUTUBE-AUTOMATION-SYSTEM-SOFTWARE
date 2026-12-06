"""Phase 9 step F: measure how fast this PC renders, checks and speaks (VIDEO_PRODUCTION_SPEC §11).

``tubeforge-admin benchmark`` builds a sample cut offline (drawn pictures, a moving clip, narration,
music, transitions, Ken Burns, on-screen text), renders it with the real renderer as a preview and as
a final, runs the real quality-check measurements on the final and, when a voice is installed, speaks
a paragraph. Nothing goes to the database or the internet. Times are scaled to a 10-minute video.
"""

from __future__ import annotations

import json
import os
import platform
import random
import shutil
import subprocess
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from PIL import Image, ImageDraw

from tubeforge.content import timeline as tlm
from tubeforge_media.channel_art import Brand
from tubeforge_media.render import compiler, profiles, qc, tools

BRAND = Brand("Benchmark", "", "#101820", "#F5F5F5", "#FF8800", [])
SCENE_S = 10.0  # a typical scene: narration plus its pause
REFERENCE_S = 600.0  # results are scaled to a 10-minute video
TTS_TEXT = (
    "Sleep is the quiet work of the night. While you rest, your body repairs muscle, sorts memories "
    "and balances the hormones that decide how hungry you feel tomorrow. A late, heavy dinner keeps "
    "your stomach busy, so this work starts later and ends sooner."
)

Kind = Literal["PROXY", "FINAL"]


@dataclass
class Timing:
    job: str
    wall_s: float
    media_s: float
    speed: float  # seconds of media per second of work (above 1: faster than real time)
    ten_minutes_min: float  # estimated minutes for a 10-minute video
    note: str = ""


@dataclass
class Report:
    started_at: str
    machine: dict[str, Any]
    sample_s: float
    fmt: str
    timings: list[Timing] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def dump(self) -> dict[str, Any]:
        return asdict(self)


def _timing(job: str, wall: float, media: float, note: str = "") -> Timing:
    wall = max(wall, 1e-3)
    return Timing(
        job, round(wall, 2), round(media, 2), round(media / wall, 2), round(wall / media * 600 / 60, 1), note
    )


def machine_info(t: tools.Ffmpeg) -> dict[str, Any]:
    return {
        "os": f"{platform.system()} {platform.release()}",
        "cpu": platform.processor() or platform.machine(),
        "cpu_threads": os.cpu_count(),
        "free_ram_mb": tools.available_mb(),
        "ffmpeg_major": t.major,
        "python": platform.python_version(),
    }


# -------------------------------------------------------------------------------- sample media
def _ffmpeg(t: tools.Ffmpeg, *args: str) -> None:
    subprocess.run(  # noqa: S603 - argv list, no shell
        [t.ffmpeg, "-y", "-loglevel", "error", *args], check=True, stdin=subprocess.DEVNULL
    )


def _picture(path: Path, seed: int) -> None:
    """A photo-like picture (gradient, shapes, fine grain) so the encoder has real detail to work on."""
    rng = random.Random(seed)  # noqa: S311 - sample pictures, not security
    w, h = 2400, 1600
    img = Image.linear_gradient("L").resize((w, h)).convert("RGB")
    tint = Image.new("RGB", (w, h), tuple(rng.randrange(40, 220) for _ in range(3)))
    img = Image.blend(img, tint, 0.6)
    draw = ImageDraw.Draw(img)
    for _ in range(60):
        x, y, r = rng.randrange(w), rng.randrange(h), rng.randrange(20, 240)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=tuple(rng.randrange(256) for _ in range(3)))
    noise = Image.effect_noise((w, h), 24).convert("RGB")
    Image.blend(img, noise, 0.15).save(path, quality=90)


def make_media(t: tools.Ffmpeg, folder: Path, scenes: int) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    for n in range(min(scenes, 6)):  # pictures repeat after six, as stock and drawings do
        out[f"p{n}"] = folder / f"picture-{n}.jpg"
        _picture(out[f"p{n}"], n)
    speech_s = SCENE_S - tlm.LEAD_S - tlm.TAIL_S - 0.4
    out["speech"] = folder / "narration.wav"
    _ffmpeg(
        t, "-f", "lavfi", "-i", f"sine=frequency=220:duration={speech_s}", "-af", "tremolo=f=4:d=0.7",
        "-ar", "24000", "-ac", "1", str(out["speech"]),
    )  # fmt: skip
    out["music"] = folder / "music.wav"
    _ffmpeg(
        t, "-f", "lavfi", "-i", "anoisesrc=d=30:c=pink:a=0.1", "-ar", "44100", "-ac", "2", str(out["music"])
    )
    out["clip"] = folder / "clip.mp4"
    _ffmpeg(
        t, "-f", "lavfi", "-i", "testsrc2=s=1920x1080:d=6:r=30", "-c:v", "libx264", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", str(out["clip"]),
    )  # fmt: skip
    return out


def build_cut(
    media: dict[str, Path], scenes: int, fmt: Literal["LONG", "SHORT"]
) -> tuple[tlm.Timeline, dict[uuid.UUID, compiler.Source]]:
    """A cut like the ones TubeForge assembles: pictures with motion, every fourth scene a video clip,
    a transition between scenes, on-screen text, narration and ducked music."""
    ids = {k: uuid.uuid5(uuid.NAMESPACE_URL, f"benchmark/{k}") for k in media}
    sources = {ids[k]: compiler.Source(media[k]) for k in media}
    speech_s = SCENE_S - tlm.LEAD_S - tlm.TAIL_S - 0.4
    motions = ("zoom_in", "pan_right", "zoom_out", "pan_left")
    kinds = ("fade", "dissolve", "wipeleft", "slideleft")
    pictures = sorted(k for k in media if k.startswith("p"))
    video: list[tlm.VideoClip] = []
    narration: list[tlm.AudioClip] = []
    overlay: list[tlm.GraphicClip] = []
    for k in range(scenes):
        trans = tlm.TransitionIn() if k == 0 else tlm.TransitionIn(type=kinds[k % 4], duration_s=0.4)
        length = round(trans.duration_s + tlm.LEAD_S + speech_s + tlm.TAIL_S, 3)
        if k % 4 == 3:
            video.append(
                tlm.VideoClip(
                    id=f"v{k}", scene_id=f"s{k}", asset_id=ids["clip"], out_s=6, duration_s=length,
                    fill="loop", transition_in=trans,
                )
            )  # fmt: skip
        else:
            video.append(
                tlm.VideoClip(
                    id=f"v{k}", scene_id=f"s{k}", asset_id=ids[pictures[k % len(pictures)]], still=True,
                    out_s=length, duration_s=length, transition_in=trans,
                    effects=tlm.ken_burns(motions[k % 4]),  # type: ignore[arg-type]
                )
            )  # fmt: skip
        narration.append(
            tlm.AudioClip(
                id=f"n{k}", scene_id=f"s{k}", asset_id=ids["speech"], out_s=speech_s, duration_s=speech_s
            )
        )
        if k % 2 == 0:
            overlay.append(
                tlm.GraphicClip(
                    id=f"t{k}", scene_id=f"s{k}", template_id="lower_third",
                    params={"text": f"Scene {k + 1}"}, duration_s=tlm.OVERLAY_S,
                )
            )  # fmt: skip
    music = [
        tlm.AudioClip(
            id="m1", asset_id=ids["music"], out_s=30, duration_s=30, gain_db=-16, fill="loop",
            duck_under="narration", fade_in_s=1, fade_out_s=2,
        )
    ]  # fmt: skip
    tl = tlm.empty(fmt)
    tracks = (
        tl.video.model_copy(update={"clips": video}),
        tl.overlay.model_copy(update={"clips": overlay}),
        tl.narration.model_copy(update={"clips": narration}),
        tl.music.model_copy(update={"clips": music}),
        tl.captions,
    )
    built = tlm.relayout(tl.model_copy(update={"tracks": tracks}))
    problems = tlm.check_structure(built)
    if problems:
        raise ValueError(f"benchmark cut is not valid: {problems}")
    return built, sources


# ------------------------------------------------------------------------------------- the run
def run(
    data_dir: Path,
    *,
    minutes: float = 2.0,
    fmt: Literal["LONG", "SHORT"] = "LONG",
    tts: bool = True,
    shrink: Callable[[profiles.Preset], profiles.Preset] | None = None,
    say: Callable[[str], None] = print,
) -> tuple[Report, Path]:
    """Render, check and speak; save the report in ``<data>/benchmarks``. ``shrink`` (tests only)
    makes the presets smaller so the run stays quick."""
    t = tools.require()
    scenes = max(2, round(minutes * 60 / SCENE_S))
    stamp = datetime.now(UTC)
    report = Report(stamp.isoformat(timespec="seconds"), machine_info(t), 0.0, fmt)
    work = data_dir / "tmp" / f"benchmark-{stamp:%Y%m%d-%H%M%S}"
    try:
        say(f"Preparing a sample video of {scenes} scenes (about {scenes * SCENE_S / 60:.1f} minutes)…")
        media = make_media(t, work / "media", scenes)
        tl, sources = build_cut(media, scenes, fmt)
        report.sample_s = round(tl.duration_s, 2)
        final_out: Path | None = None
        for kind in ("PROXY", "FINAL"):
            preset = profiles.preset_for(kind, {}, fmt)
            if shrink:
                preset = shrink(preset)
            out = work / f"{kind.lower()}.mp4"
            what = "preview" if kind == "PROXY" else "final video"
            say(f"Rendering the {what} ({preset.width}x{preset.height})…")
            began = time.perf_counter()
            result = compiler.render(
                tl, sources, BRAND, preset, t, work / f"segments-{kind}", out, run=tools.run
            )
            label = "Preview render" if kind == "PROXY" else "Final render"
            report.timings.append(
                _timing(
                    label, time.perf_counter() - began, result.duration_s, f"{preset.width}x{preset.height}"
                )
            )
            if kind == "FINAL":
                final_out = out
        if final_out is not None:
            say("Running the quality check on the final video…")
            began = time.perf_counter()
            m = qc.measure(t, final_out, run=tools.run)
            report.timings.append(_timing("Quality check", time.perf_counter() - began, m.duration_s))
        if tts:
            _speak(data_dir, report, say)
        else:
            report.skipped.append("Voice: skipped (--skip-voice)")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    folder = data_dir / "benchmarks"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"benchmark-{stamp:%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report.dump(), indent=2), encoding="utf-8")
    return report, path


def _speak(data_dir: Path, report: Report, say: Callable[[str], None]) -> None:
    """Speak one paragraph with the first installed voice (Kokoro first, then Piper)."""
    import io
    import wave

    from tubeforge_media.tts import engines, registry

    voices = sorted(registry.voices().values(), key=lambda v: (v.engine != "kokoro", v.id))
    voice = next((v for v in voices if engines.installed(data_dir, v)), None)
    if voice is None:
        report.skipped.append("Voice: no voice installed (setup installs them)")
        return
    say(f"Speaking a paragraph with {voice.label}…")
    began = time.perf_counter()
    try:
        audio = engines.speak(data_dir, voice, TTS_TEXT)
    except Exception as exc:
        report.skipped.append(f"Voice: {voice.label} failed ({exc})"[:300])
        return
    wall = time.perf_counter() - began
    with wave.open(io.BytesIO(audio)) as w:
        seconds = w.getnframes() / float(w.getframerate())
    report.timings.append(_timing("Narration (TTS)", wall, seconds, voice.label))


def table(report: Report) -> str:
    lines = [
        f"Sample: {report.sample_s:.0f} s of {report.fmt.lower()} video · "
        f"{report.machine['cpu_threads']} CPU threads · free RAM {report.machine['free_ram_mb']} MB",
        "",
        f"{'Job':<18} {'Took':>9} {'Speed':>8}   For a 10-minute video",
    ]
    for x in report.timings:
        lines.append(
            f"{x.job:<18} {x.wall_s:>8.1f}s {x.speed:>7.2f}x   about {x.ten_minutes_min:.0f} min  {x.note}"
        )
    lines += [f"({s})" for s in report.skipped]
    return "\n".join(lines)


def tiny(preset: profiles.Preset) -> profiles.Preset:
    """Tests: the same preset at a small size."""
    w, h = (320, 180) if preset.width >= preset.height else (180, 320)
    return replace(preset, width=w, height=h, x264_preset="ultrafast")
