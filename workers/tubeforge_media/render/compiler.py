"""Timeline JSON v1 → an MP4, with FFmpeg (VIDEO_PRODUCTION_SPEC §4, Phase 9 step B).

How a render runs:

1. **Pictures** are prepared once with Pillow: cropped to the canvas shape (twice the size when the
   picture moves, so a slow zoom stays sharp).
2. **One segment per scene.** Segment *k* covers the time from scene *k*'s start to scene *k+1*'s
   start, so it holds scene *k*'s transition in (the end of the previous scene blended into this
   one with ``xfade``), the scene itself, its on-screen text and, when they are drawn on the picture,
   its captions (each spoken word lit in turn, an emoji at key moments: ``style``, ADR-0043). Picture
   moves start and end softly (eased, not at a constant speed). A scene with more shots (gap G7)
   shows them one after another, joined by a short dissolve, each picture with its own slow move.
   Every segment is encoded with the same settings, so they join without re-encoding. A finished
   segment is kept with a marker of exactly what it contains: after a crash or a restart, the
   render resumes at the first missing scene (at most one scene's work is lost).
3. **The sound** is mixed in one pass over the whole video: each narration clip at its place, the
   music bed looped under it, faded in and out, and ducked exactly while someone speaks.
4. **Loudness** (final only): two-pass ``loudnorm`` to the channel target (−14 LUFS, −1 dBTP).
5. **Mux**: the segments are joined (``-c copy``) with the sound into one MP4 (``+faststart``).

Segment boundaries sit on the frame grid (``round(t × fps)``), so the picture and the sound never
drift apart however many scenes there are.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from tubeforge.content import timeline as tlm
from tubeforge_media.channel_art import Brand, fit
from tubeforge_media.render import loudness, style
from tubeforge_media.render.profiles import Preset
from tubeforge_media.render.tools import Ffmpeg, RenderError, Runner, script_args

#: Timeline transitions → FFmpeg ``xfade`` transitions.
XFADE = {"fade": "fadeblack", "dissolve": "fade", "wipeleft": "wipeleft", "slideleft": "slideleft"}
DUCK_RAMP_S = 0.3
OVERLAY_FADE_S = 0.25
SHOT_BLEND_S = 0.5  # the dissolve between two shots of the same scene (soft, ADR-0043)
COMPILER_VERSION = "4"  # bump when the generated commands change, so old segments are not reused
FIX_TOL_LU = 0.5  # the automatic fix re-normalises sound further off target than this


@dataclass(frozen=True)
class Source:
    """An input file for the render (already checked for rights by the caller)."""

    path: Path
    duration_s: float | None = None


@dataclass
class Result:
    path: Path
    duration_s: float
    segments: int
    reused_segments: int
    loudness: dict[str, float] = field(default_factory=dict)


Progress = Callable[[int, int], None]  # (segments done, total); may raise to stop the render


# --------------------------------------------------------------------------------------- helpers
def _frames(t: float, fps: int) -> int:
    return round(t * fps)


def _num(x: float) -> str:
    return f"{x:.6f}".rstrip("0").rstrip(".") or "0"


def _key(obj: object) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def prepare_picture(src: Path, out: Path, size: tuple[int, int], background: str) -> Path:
    """Crop a picture to the canvas shape (cover) at ``size``; written once per size."""
    if out.exists():
        return out
    with Image.open(src) as opened:
        im: Image.Image = ImageOps.exif_transpose(opened)
        if im.mode in ("RGBA", "LA", "P"):
            rgba = im.convert("RGBA")
            flat = Image.new("RGB", rgba.size, background)
            flat.paste(rgba, mask=rgba.getchannel("A"))
            im = flat
        fitted = ImageOps.fit(im.convert("RGB"), size, Image.Resampling.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.png")
    fitted.save(tmp, format="PNG", compress_level=1)
    tmp.replace(out)
    return out


#: One caption drawn on the picture, from ``start_s`` for ``duration_s`` (video time).
Caption = style.Styled


def draw_caption(text: str, size: tuple[int, int], out: Path) -> Path:
    """A caption: up to two centred lines of white text with a soft shadow, low on the picture (on a
    Short, above the area YouTube covers with its buttons)."""
    return style.draw_state(text, size, out)


def draw_overlay(clip: tlm.GraphicClip, brand: Brand, size: tuple[int, int], out: Path) -> Path:
    """On-screen text as a transparent full-frame PNG (a lower-third band in the brand colours; at
    the top of the picture when captions are drawn at the bottom)."""
    w, h = size
    params = clip.params or {}
    title = str(params.get("text") or params.get("title") or "").strip()[:80]
    subtitle = str(params.get("subtitle") or "").strip()[:80]
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    if title:
        d = ImageDraw.Draw(img)
        m = int(min(w, h) * 0.05)
        band_h = int(h * (0.16 if w >= h else 0.11)) + (int(h * 0.05) if subtitle else 0)
        top = m if params.get("at") == "top" else h - m - band_h
        dark = Image.new("RGBA", size, (0, 0, 0, 0))
        r, g, b = (int(brand.dark[i : i + 2], 16) for i in (1, 3, 5))
        ImageDraw.Draw(dark).rectangle((0, top, w, top + band_h), fill=(r, g, b, 215))
        img = Image.alpha_composite(img, dark)
        d = ImageDraw.Draw(img)
        bar = max(4, w // 160)
        d.rectangle((m, top + m // 3, m + bar, top + band_h - m // 3), fill=brand.accent)
        text_x = m + bar + m // 2
        max_w = w - text_x - m
        title_h = int(band_h * (0.5 if subtitle else 0.62))
        f = fit(title, "bold", max_w, title_h, max(18, int(h * 0.075)))
        d.text(
            (text_x, top + band_h * (0.36 if subtitle else 0.5)), title, font=f, fill=brand.light, anchor="lm"
        )
        if subtitle:
            fs = fit(subtitle, "regular", max_w, int(band_h * 0.3), max(14, int(h * 0.045)))
            d.text((text_x, top + band_h * 0.76), subtitle, font=fs, fill=brand.light, anchor="lm")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, format="PNG")
    return out


# --------------------------------------------------------------------------------------- video
@dataclass(frozen=True)
class Window:
    """A part of one scene clip that a segment shows: from ``offset_s`` into the clip, ``frames`` long."""

    clip: tlm.VideoClip
    offset_s: float
    frames: int


class _Graph:
    def __init__(self, preset: Preset) -> None:
        self.p = preset
        self.inputs: list[list[str]] = []
        self.chains: list[str] = []

    def add_input(self, args: list[str]) -> int:
        self.inputs.append(args)
        return len(self.inputs) - 1

    def tail(self, frames: int) -> str:
        fps = self.p.fps
        return (
            f"fps={fps},setsar=1,format=yuv420p,"
            f"tpad=stop_mode=clone:stop_duration={_num(frames / fps + 1)},"
            # FFmpeg 7.1: setpts leaves the frame rate unknown and xfade then refuses the input,
            # so the rate is stated again (a no-op for the frames themselves).
            f"trim=end_frame={frames},setpts=PTS-STARTPTS,fps={fps}"
        )

    def piece(
        self,
        span: tlm.ShotSpan,
        offset_frames: int,
        frames: int,
        picture: Path | None,
        source: Source,
        label: str,
    ) -> None:
        """``frames`` of one shot, starting ``offset_frames`` into that shot."""
        p, fps = self.p, self.p.fps
        seconds = frames / fps
        if span.still:
            assert picture is not None
            i = self.add_input(
                ["-loop", "1", "-framerate", str(fps), "-t", _num(seconds + 1), "-i", str(picture)]
            )
            effect = span.effects[0] if span.effects else None
            if effect is None or effect.motion == "none":
                self.chains.append(f"[{i}:v]scale={p.width}:{p.height},{self.tail(frames)}[{label}]")
                return
            a, b = effect.from_, effect.to
            z0, z1 = a.get("zoom", 1.0), b.get("zoom", 1.0)
            x0, x1, y0, y1 = a.get("x", 0.5), b.get("x", 0.5), a.get("y", 0.5), b.get("y", 0.5)
            total = max(1, _frames(span.to_s - span.from_s, fps) - 1)
            p_lin = f"min(1,(on+{offset_frames})/{total})"
            prog = f"(({p_lin})*({p_lin})*(3-2*({p_lin})))"  # eased: starts and ends softly
            zoom = f"{_num(z0)}+({_num(z1 - z0)})*{prog}"
            xs = f"(iw-iw/zoom)*({_num(x0)}+({_num(x1 - x0)})*{prog})"
            ys = f"(ih-ih/zoom)*({_num(y0)}+({_num(y1 - y0)})*{prog})"
            self.chains.append(
                f"[{i}:v]zoompan=z='{zoom}':x='{xs}':y='{ys}':d=1:s={p.width}x{p.height}:fps={fps},"
                f"{self.tail(frames)}[{label}]"
            )
            return
        # a moving clip: cover the canvas; loop it when it is shorter than the time it is shown
        into = offset_frames / fps
        if source.duration_s and source.duration_s > span.in_s + 0.04:
            start = span.in_s + math.fmod(into, source.duration_s - span.in_s)
        else:
            start = span.in_s + into
        i = self.add_input(["-stream_loop", "-1", "-ss", _num(start), "-i", str(source.path)])
        self.chains.append(
            f"[{i}:v]scale={p.width}:{p.height}:force_original_aspect_ratio=increase,"
            f"crop={p.width}:{p.height},{self.tail(frames)}[{label}]"
        )

    def window(
        self,
        win: Window,
        pictures: Mapping[tuple[uuid.UUID, bool], Path],
        sources: Mapping[uuid.UUID, Source],
        label: str,
    ) -> None:
        p, clip, fps = self.p, win.clip, self.p.fps
        if not clip.shots:  # one picture or clip for the whole scene (as before shots existed)
            seconds = win.frames / fps
            if clip.still:
                span = tlm.shot_spans(clip)[0]
                self.piece(
                    span,
                    _frames(win.offset_s, fps),
                    win.frames,
                    _picture(pictures, span),
                    sources[clip.asset_id],
                    label,
                )
                return
            source = sources[clip.asset_id]
            span_s = max(0.04, clip.out_s - clip.in_s)
            if clip.fill == "loop":
                start = clip.in_s + math.fmod(win.offset_s, span_s)
                args = ["-stream_loop", "-1", "-ss", _num(start), "-i", str(source.path)]
            else:
                args = [
                    "-ss",
                    _num(clip.in_s + win.offset_s),
                    "-t",
                    _num(seconds + 0.5),
                    "-i",
                    str(source.path),
                ]
            i = self.add_input(args)
            self.chains.append(
                f"[{i}:v]scale={p.width}:{p.height}:force_original_aspect_ratio=increase,"
                f"crop={p.width}:{p.height},{self.tail(win.frames)}[{label}]"
            )
            return
        # several shots: the part of each shot inside this window, joined by short dissolves
        w0 = _frames(win.offset_s, fps)
        w1 = w0 + win.frames
        spans = tlm.shot_spans(clip)
        parts: list[tuple[tlm.ShotSpan, int, int]] = []  # span, first frame (in the shot), frames
        for n, sp in enumerate(spans):
            a = _frames(sp.from_s, fps)
            b = w1 if n == len(spans) - 1 else _frames(sp.to_s, fps)
            lo, hi = max(a, w0), min(b, w1)
            if hi > lo:
                parts.append((sp, lo - a, hi - lo))
        blend = _frames(SHOT_BLEND_S, fps)
        joins = [min(blend, nxt[2] - 1, cur[2] - 1) for cur, nxt in itertools.pairwise(parts)]
        current, length = "", 0
        for n, (sp, first, frames) in enumerate(parts):
            extra = max(0, joins[n]) if n < len(joins) else 0
            lab = f"{label}p{n}"
            self.piece(sp, first, frames + extra, _picture(pictures, sp), sources[sp.asset_id], lab)
            if not current:
                current, length = lab, frames + extra
                continue
            j = max(0, joins[n - 1])
            out = f"{label}j{n}"
            if j > 0:
                self.chains.append(
                    f"[{current}][{lab}]xfade=transition=fade:duration={_num(j / fps)}:"
                    f"offset={_num((length - j) / fps)}[{out}]"
                )
                length += frames + extra - j
            else:
                self.chains.append(f"[{current}][{lab}]concat=n=2:v=1:a=0[{out}]")
                length += frames + extra
            current = out
        self.chains.append(f"[{current}]null[{label}]")


def _moving(effects: Sequence[tlm.Effect]) -> bool:
    return bool(effects and effects[0].motion != "none")


def _picture(pictures: Mapping[tuple[uuid.UUID, bool], Path], span: tlm.ShotSpan) -> Path | None:
    return pictures.get((span.asset_id, _moving(span.effects))) if span.still else None


@dataclass(frozen=True)
class SegmentPlan:
    index: int
    start_frame: int
    frames: int
    windows: tuple[Window, ...]  # one, or two blended by the transition
    transition: str | None
    blend_frames: int
    overlays: tuple[tuple[tlm.GraphicClip, float, float], ...]  # clip, from s, to s (segment time)
    captions: tuple[tuple[Path, float, float], ...] = ()  # drawn caption states (segment time)

    def key(self, preset: Preset, sources: Mapping[uuid.UUID, Source]) -> str:
        return _key(
            {
                "v": COMPILER_VERSION,
                "preset": preset.key(),
                "start": self.start_frame,
                "frames": self.frames,
                "transition": self.transition,
                "blend": self.blend_frames,
                "windows": [
                    [
                        w.clip.model_dump(mode="json", by_alias=True),
                        w.offset_s,
                        w.frames,
                        [str(sources[sp.asset_id].path) for sp in tlm.shot_spans(w.clip)],
                    ]
                    for w in self.windows
                ],
                "overlays": [[g.model_dump(mode="json"), a, b] for g, a, b in self.overlays],
                "captions": [[p.name, a, b] for p, a, b in self.captions],
            }
        )


def plan_segments(tl: tlm.Timeline, fps: int, captions: Sequence[style.Frame] = ()) -> list[SegmentPlan]:
    """Split the video lane into one segment per scene, on the frame grid."""
    clips = sorted(tl.video.clips, key=lambda c: c.start_s)
    end_frame = _frames(tl.duration_s, fps)
    starts = [_frames(c.start_s, fps) for c in clips] + [end_frame]
    plans: list[SegmentPlan] = []
    for k, clip in enumerate(clips):
        first, last = starts[k], starts[k + 1]
        frames = last - first
        if frames <= 0:
            continue
        trans = clip.transition_in
        blend = 0
        windows: tuple[Window, ...] = (Window(clip, 0.0, frames),)
        kind = XFADE.get(trans.type) if k > 0 else None
        if kind and trans.duration_s > 0:
            blend = min(_frames(trans.duration_s, fps), frames - 1)
            if blend > 0:
                prev = clips[k - 1]
                prev_offset = (first - _frames(prev.start_s, fps)) / fps
                windows = (Window(prev, prev_offset, blend), Window(clip, 0.0, frames))
        if blend <= 0:
            kind = None
        seg_start, seg_end = first / fps, last / fps
        overlays = tuple(
            (
                g,
                round(max(g.start_s, seg_start) - seg_start, 3),
                round(min(g.start_s + g.duration_s, seg_end) - seg_start, 3),
            )
            for g in tl.overlay.clips
            if g.start_s < seg_end - 1 / fps and g.start_s + g.duration_s > seg_start + 1 / fps
        )
        drawn = []
        for c in captions:
            a = max(_frames(c.start_s, fps), first) - first
            b = min(_frames(c.end_s, fps), last) - first
            if b > a:
                drawn.append((c.png, a / fps, b / fps))
        plans.append(SegmentPlan(k, first, frames, windows, kind, blend, overlays, tuple(drawn)))
    return plans


def segment_argv(
    tools: Ffmpeg,
    plan: SegmentPlan,
    preset: Preset,
    sources: Mapping[uuid.UUID, Source],
    pictures: Mapping[tuple[uuid.UUID, bool], Path],
    overlay_png: Mapping[str, Path],
    work: Path,
    out: Path,
) -> list[str]:
    g = _Graph(preset)
    labels = []
    for n, win in enumerate(plan.windows):
        label = f"w{n}"
        g.window(win, pictures, sources, label)
        labels.append(label)
    current = labels[-1]
    if plan.transition and len(labels) == 2:
        dur = plan.blend_frames / preset.fps
        g.chains.append(f"[w0][w1]xfade=transition={plan.transition}:duration={_num(dur)}:offset=0[x]")
        current = "x"
    seconds = plan.frames / preset.fps
    for n, (clip, a, b) in enumerate(plan.overlays):
        i = g.add_input(
            [
                "-loop",
                "1",
                "-framerate",
                str(preset.fps),
                "-t",
                _num(seconds + 1),
                "-i",
                str(overlay_png[clip.id]),
            ]
        )
        # fade only where the text really starts or ends, not where a segment happens to cut it
        seg_start, seg_end = plan.start_frame / preset.fps, (plan.start_frame + plan.frames) / preset.fps
        fade = min(OVERLAY_FADE_S, max(0.0, (b - a) / 3))
        fades = []
        if clip.start_s >= seg_start - 1e-3:
            fades.append(f"fade=t=in:st={_num(a)}:d={_num(fade)}:alpha=1")
        if clip.start_s + clip.duration_s <= seg_end + 1e-3:
            fades.append(f"fade=t=out:st={_num(max(a, b - fade))}:d={_num(fade)}:alpha=1")
        g.chains.append(f"[{i}:v]{','.join(['format=rgba', *fades])}[o{n}]")
        g.chains.append(f"[{current}][o{n}]overlay=0:0:eof_action=repeat:format=auto,format=yuv420p[v{n}]")
        current = f"v{n}"
    if plan.captions:
        listing = _caption_listing(plan, preset, work)
        i = g.add_input(["-f", "concat", "-safe", "0", "-i", str(listing)])
        g.chains.append(f"[{i}:v]fps={preset.fps},format=rgba[cc]")
        g.chains.append(f"[{current}][cc]overlay=0:0:eof_action=pass:format=auto,format=yuv420p[vcc]")
        current = "vcc"
    graph = work / f"seg_{plan.index:05d}.graph"
    graph.write_text(";\n".join(g.chains), encoding="utf-8")
    argv = [tools.ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error"]
    for inp in g.inputs:
        argv += inp
    argv += script_args(tools, graph)
    argv += [
        "-map",
        f"[{current}]",
        "-frames:v",
        str(plan.frames),
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        preset.x264_preset,
        "-crf",
        str(preset.crf),
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(preset.fps),
        "-g",
        str(preset.fps * 2),
        "-bf",
        "2",
        "-video_track_timescale",
        str(preset.fps * 1000),
        "-threads",
        "0",
        str(out),
    ]
    return argv


def _caption_listing(plan: SegmentPlan, preset: Preset, work: Path) -> Path:
    """The caption lane of one segment as an FFmpeg concat list: each drawn state for its time, a
    blank picture between captions (one input, however many words the scene has)."""
    fps = preset.fps
    blank = work / "captions" / f"blank_{preset.width}x{preset.height}.png"
    if not blank.exists():
        blank.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (preset.width, preset.height), (0, 0, 0, 0)).save(blank, format="PNG")
    seconds = plan.frames / fps
    entries: list[tuple[Path, float]] = []
    cursor = 0.0
    for png, a, b in sorted(plan.captions, key=lambda x: x[1]):
        a = max(a, cursor)
        if a - cursor > 0.5 / fps:
            entries.append((blank, a - cursor))
        if b - a > 0.5 / fps:
            entries.append((png, b - a))
            cursor = b
    entries.append((blank, max(1 / fps, seconds - cursor + 1)))
    lines = ["ffconcat version 1.0"]
    for path, d in entries:
        lines += [_concat_line(path), f"duration {_num(d)}"]
    lines.append(_concat_line(entries[-1][0]))  # the concat demuxer needs the last file twice
    out = work / f"seg_{plan.index:05d}.captions.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


# --------------------------------------------------------------------------------------- audio
def _intervals(tl: tlm.Timeline) -> list[tuple[float, float]]:
    spans = sorted((c.start_s, c.start_s + c.duration_s) for c in tl.narration.clips)
    merged: list[tuple[float, float]] = []
    for s, e in spans:
        if merged and s - merged[-1][1] < 2 * DUCK_RAMP_S:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def duck_expression(gain_db: float, duck_db: float, spans: Sequence[tuple[float, float]]) -> str:
    """volume expression: the bed's gain, lowered by ``duck_db`` (with 0.3 s ramps) under narration."""
    base = 10 ** (gain_db / 20)
    if not spans or duck_db == 0:
        return _num(base)
    r = DUCK_RAMP_S
    parts = [
        f"min(1,max(0,(t-{_num(s - r)})/{_num(r)}))*min(1,max(0,({_num(e + r)}-t)/{_num(r)}))"
        for s, e in spans
    ]
    return f"{_num(base)}*pow(10,{_num(duck_db / 20)}*min(1,{'+'.join(parts)}))"


def audio_argv(
    tools: Ffmpeg,
    tl: tlm.Timeline,
    sources: Mapping[uuid.UUID, Source],
    work: Path,
    out: Path,
    codec: list[str],
) -> list[str]:
    total = tl.duration_s
    inputs: list[list[str]] = []
    chains: list[str] = []
    labels: list[str] = []
    fmt = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
    for n, c in enumerate(tl.narration.clips):
        inputs.append(["-i", str(sources[c.asset_id].path)])
        delay = round(c.start_s * 1000)
        chains.append(
            f"[{len(inputs) - 1}:a]{fmt},atrim=start={_num(c.in_s)}:end={_num(c.out_s)},asetpts=PTS-STARTPTS,"
            f"volume={_num(c.gain_db)}dB,adelay={delay}:all=1[n{n}]"
        )
        labels.append(f"n{n}")
    spans = _intervals(tl)
    for n, m in enumerate(tl.music.clips):
        loop = ["-stream_loop", "-1"] if m.fill == "loop" else []
        inputs.append([*loop, "-ss", _num(m.in_s), "-i", str(sources[m.asset_id].path)])
        expr = duck_expression(m.gain_db, m.duck_db if m.duck_under else 0.0, spans)
        fades = ""
        if m.fade_in_s > 0:
            fades += f",afade=t=in:st=0:d={_num(m.fade_in_s)}"
        if m.fade_out_s > 0:
            fades += f",afade=t=out:st={_num(max(0.0, m.duration_s - m.fade_out_s))}:d={_num(m.fade_out_s)}"
        chains.append(
            f"[{len(inputs) - 1}:a]{fmt},atrim=duration={_num(m.duration_s)},asetpts=PTS-STARTPTS,"
            f"volume='{expr}':eval=frame{fades},adelay={round(m.start_s * 1000)}:all=1[m{n}]"
        )
        labels.append(f"m{n}")
    if not labels:
        inputs.append(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
        chains.append(f"[{len(inputs) - 1}:a]{fmt}[s0]")
        labels.append("s0")
    mix = "".join(f"[{x}]" for x in labels)
    chains.append(
        f"{mix}amix=inputs={len(labels)}:normalize=0:dropout_transition=0,{fmt},"
        f"apad=whole_dur={_num(total)},atrim=duration={_num(total)}[mix]"
    )
    graph = work / "audio.graph"
    graph.write_text(";\n".join(chains), encoding="utf-8")
    argv = [tools.ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error"]
    for inp in inputs:
        argv += inp
    return [*argv, *script_args(tools, graph), "-map", "[mix]", *codec, str(out)]


# --------------------------------------------------------------------------------------- render
def _concat_line(path: Path) -> str:
    return "file '" + path.as_posix().replace("'", "'\\''") + "'"


def _fix_sound(
    tools: Ffmpeg, sound: Path, work: Path, preset: Preset, stats: dict[str, float], *, run: Runner
) -> tuple[Path, dict[str, float]]:
    m = loudness.measure(tools, sound, run=run, lufs=preset.lufs, tp=preset.true_peak, lra=preset.lra)
    off = abs(m.get("input_i", preset.lufs) - preset.lufs) > FIX_TOL_LU
    if not off and m.get("input_tp", preset.true_peak) <= preset.true_peak:
        return sound, {**stats, "fix": 0.0}
    fixed = work / "sound_fixed.m4a"
    again = loudness.normalise(tools, sound, fixed, preset, run=run)
    return fixed, {**stats, "fix": 1.0, "fix_measured_lufs": again.get("measured_lufs", 0.0)}


def render(
    tl: tlm.Timeline,
    sources: Mapping[uuid.UUID, Source],
    brand: Brand,
    preset: Preset,
    tools: Ffmpeg,
    work: Path,
    out: Path,
    *,
    run: Runner,
    progress: Progress | None = None,
    fix: bool = False,
    captions: Sequence[Caption] = (),
) -> Result:
    """Render the timeline to ``out`` (MP4). ``work`` keeps finished segments for a resume.

    ``fix`` (the automatic fix after a failed quality check): the encoded sound is measured again and,
    if it is off target, normalised a second time before sound and picture are joined again."""
    if not tl.video.clips or tl.duration_s <= 0:
        raise RenderError("The cut has no scenes to render.")
    missing = [str(a) for a in _asset_ids(tl) if a not in sources]
    if missing:
        raise RenderError(f"{len(missing)} file(s) of the cut are not available.")
    work.mkdir(parents=True, exist_ok=True)
    size = (preset.width, preset.height)
    pictures: dict[tuple[uuid.UUID, bool], Path] = {}
    for c in tl.video.clips:
        for span in tlm.shot_spans(c):
            if not span.still:
                continue
            moving = _moving(span.effects)
            scale = 2 if moving else 1
            key = (span.asset_id, moving)
            if key not in pictures:
                pictures[key] = prepare_picture(
                    sources[span.asset_id].path,
                    work / "pictures" / f"{span.asset_id}_{size[0] * scale}x{size[1] * scale}.png",
                    (size[0] * scale, size[1] * scale),
                    tl.canvas.background,
                )
    if captions:  # captions sit at the bottom, so on-screen text moves to the top
        texts = [
            g.model_copy(update={"params": {**g.params, "at": "top"}})
            if g.template_id == "lower_third"
            else g
            for g in tl.overlay.clips
        ]
        lanes = list(tl.tracks)
        lanes[1] = tl.overlay.model_copy(update={"clips": texts})
        tl = tl.model_copy(update={"tracks": tuple(lanes)})
    frames = style.caption_frames(
        style.with_emojis(captions), size, style.highlight_colour(brand.accent), work / "captions"
    )
    overlay_png = {
        g.id: draw_overlay(
            g, brand, size, work / "overlays" / f"{_key(g.model_dump(mode='json'))[:16]}_{size[0]}.png"
        )
        for g in tl.overlay.clips
    }
    plans = plan_segments(tl, preset.fps, frames)
    reused = 0
    seg_files: list[Path] = []
    for done, plan in enumerate(plans, start=1):
        seg = work / f"seg_{plan.index:05d}.mp4"
        marker = seg.with_suffix(".done")
        seg_key = plan.key(preset, sources)
        if seg.exists() and marker.exists() and marker.read_text(encoding="utf-8") == seg_key:
            reused += 1
        else:
            marker.unlink(missing_ok=True)
            run(segment_argv(tools, plan, preset, sources, pictures, overlay_png, work, seg))
            marker.write_text(seg_key, encoding="utf-8")
        seg_files.append(seg)
        if progress is not None:
            progress(done, len(plans))
    # sound
    stats: dict[str, float] = {}
    if preset.normalise:
        mix = work / "mix.wav"
        run(audio_argv(tools, tl, sources, work, mix, ["-c:a", "pcm_f32le"]))
        sound = work / "sound.m4a"
        stats = loudness.normalise(tools, mix, sound, preset, run=run)
        if fix:
            sound, stats = _fix_sound(tools, sound, work, preset, stats, run=run)
    else:
        sound = work / "sound.m4a"
        run(
            audio_argv(
                tools,
                tl,
                sources,
                work,
                sound,
                ["-c:a", "aac", "-b:a", f"{preset.audio_kbps}k", "-ar", "48000"],
            )
        )
    # join
    listing = work / "segments.txt"
    listing.write_text("\n".join(_concat_line(s) for s in seg_files) + "\n", encoding="utf-8")
    total_s = sum(p.frames for p in plans) / preset.fps
    tmp = out.with_suffix(".part.mp4")
    run(
        [
            tools.ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-i",
            str(sound),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "-t",
            _num(total_s),
            "-movflags",
            "+faststart",
            str(tmp),
        ]
    )
    tmp.replace(out)
    return Result(out, total_s, len(plans), reused, stats)


def _asset_ids(tl: tlm.Timeline) -> set[uuid.UUID]:
    pictures = {a for _clip, a in tlm.video_files(tl)}
    return pictures | {a.asset_id for a in [*tl.narration.clips, *tl.music.clips]}


def asset_ids(tl: tlm.Timeline) -> set[uuid.UUID]:
    """Every file the render reads (each must have a rights record)."""
    return _asset_ids(tl)
