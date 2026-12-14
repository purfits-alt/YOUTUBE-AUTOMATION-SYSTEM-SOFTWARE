"""Phase 9 step B: the FFmpeg renderer without a database (real FFmpeg, small canvases)."""

from __future__ import annotations

import itertools
import subprocess
import uuid
import zipfile
from collections.abc import Sequence
from datetime import UTC, datetime, time
from pathlib import Path

import pytest
from PIL import Image
from tubeforge_media.channel_art import Brand
from tubeforge_media.render import compiler, install, loudness, profiles, tools

from tubeforge.content import timeline as tlm

BRAND = Brand("Calm", "", "#101820", "#F5F5F5", "#FF8800", [])
FPS = 30


# ------------------------------------------------------------------------------------- fixtures
def _ffmpeg(*args: str) -> None:
    t = tools.require()
    subprocess.run([t.ffmpeg, "-y", "-loglevel", "error", *args], check=True)  # noqa: S603


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("in put")  # a space, like the owner's install path
    for n, col in enumerate(("#c0392b", "#27ae60", "#2980b9")):
        Image.new("RGB", (1200, 800), col).save(d / f"p{n}.png")
    for n, (freq, secs) in enumerate(((330, 1.5), (440, 2.0))):
        _ffmpeg(
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={freq}:duration={secs}",
            "-ar",
            "24000",
            "-ac",
            "1",
            str(d / f"n{n}.wav"),
        )
    _ffmpeg("-f", "lavfi", "-i", "anoisesrc=d=4:a=0.05", "-ar", "44100", "-ac", "2", str(d / "music.wav"))
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x240:d=1.2:r=25",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(d / "clip.mp4"),
    )
    return {p.stem: p for p in d.iterdir()}


def cut(media: dict[str, Path], fmt: str = "LONG") -> tuple[tlm.Timeline, dict[uuid.UUID, compiler.Source]]:
    """Three scenes: a zooming picture, a looping video clip with on-screen text, a panning picture."""
    ids = {k: uuid.uuid5(uuid.NAMESPACE_URL, k) for k in ("p0", "clip", "p2", "n0", "n1", "music")}
    sources = {ids[k]: compiler.Source(media[k]) for k in ids}
    speech = [("n0", 1.5), ("n1", 2.0), ("n0", 1.5)]
    trans = [
        tlm.TransitionIn(),
        tlm.TransitionIn(type="dissolve", duration_s=0.4),
        tlm.TransitionIn(type="wipeleft", duration_s=0.3),
    ]
    video, narration = [], []
    for k in range(3):
        length = round(trans[k].duration_s + tlm.LEAD_S + speech[k][1] + tlm.TAIL_S, 3)
        if k == 1:
            video.append(
                tlm.VideoClip(
                    id="s2",
                    scene_id="x2",
                    asset_id=ids["clip"],
                    out_s=1.2,
                    duration_s=length,
                    fill="loop",
                    transition_in=trans[k],
                )
            )
        else:
            video.append(
                tlm.VideoClip(
                    id=f"s{k + 1}",
                    scene_id=f"x{k + 1}",
                    asset_id=ids["p0" if k == 0 else "p2"],
                    still=True,
                    out_s=length,
                    duration_s=length,
                    transition_in=trans[k],
                    effects=tlm.ken_burns("zoom_in" if k == 0 else "pan_right"),
                )
            )
        narration.append(
            tlm.AudioClip(
                id=f"n{k + 1}",
                scene_id=f"x{k + 1}",
                asset_id=ids[speech[k][0]],
                out_s=speech[k][1],
                duration_s=speech[k][1],
            )
        )
    overlay = [
        tlm.GraphicClip(
            id="t2",
            scene_id="x2",
            template_id="lower_third",
            params={"text": "Dawn"},
            duration_s=tlm.OVERLAY_S,
        )
    ]
    music = [
        tlm.AudioClip(
            id="m1",
            asset_id=ids["music"],
            out_s=4,
            duration_s=4,
            gain_db=-16,
            fill="loop",
            duck_under="narration",
            fade_in_s=1,
            fade_out_s=2,
        )
    ]
    tl = tlm.empty("SHORT" if fmt == "SHORT" else "LONG")
    tracks = (
        tl.video.model_copy(update={"clips": video}),
        tl.overlay.model_copy(update={"clips": overlay}),
        tl.narration.model_copy(update={"clips": narration}),
        tl.music.model_copy(update={"clips": music}),
        tl.captions,
    )
    built = tlm.relayout(tl.model_copy(update={"tracks": tracks}))
    assert tlm.check_structure(built) == []
    return built, sources


def small(kind: profiles.Kind, fmt: str = "LONG") -> profiles.Preset:
    """A real preset, shrunk so the tests stay fast."""
    p = profiles.preset_for(kind, {}, fmt)
    w, h = (320, 180) if fmt == "LONG" else (180, 320)
    return profiles.Preset(p.name, p.kind, w, h, FPS, p.crf, "ultrafast", p.audio_kbps, p.normalise)


class Counting:
    """Runs FFmpeg and counts segment renders; can fail once at a given segment (a crash)."""

    def __init__(self, fail_at: int | None = None) -> None:
        self.segments: list[str] = []
        self.fail_at = fail_at

    def __call__(self, argv: Sequence[str]) -> str:
        out = argv[-1]
        if out.endswith(".mp4") and Path(out).name.startswith("seg_"):
            if self.fail_at is not None and len(self.segments) == self.fail_at:
                self.fail_at = None
                raise tools.RenderError("FFmpeg stopped with code 1: simulated crash")
            self.segments.append(Path(out).name)
        return tools.run(argv)


# ---------------------------------------------------------------------------------- pure parts
def test_presets_follow_the_spec() -> None:
    final = profiles.preset_for("FINAL", {"profile": "LONG_1080"}, "LONG")
    assert (final.width, final.height, final.crf, final.x264_preset, final.audio_kbps) == (
        1920,
        1080,
        20,
        "faster",
        192,
    )
    assert final.normalise and final.lufs == -14 and final.true_peak == -1 and final.lra == 11
    proxy = profiles.preset_for("PROXY", {"profile": "LONG_1080"}, "LONG")
    assert (proxy.width, proxy.height, proxy.crf, proxy.x264_preset, proxy.audio_kbps) == (
        960,
        540,
        28,
        "ultrafast",
        96,
    )
    assert not proxy.normalise and proxy.ram_mb < final.ram_mb
    assert profiles.preset_for("FINAL", {"profile": "LONG_720"}, "LONG").height == 720
    short = profiles.preset_for("FINAL", {"profile": "LONG_1080"}, "SHORT")  # a Short is always vertical
    assert (short.width, short.height) == (1080, 1920)
    assert profiles.preset_for("FINAL", {"loudness_lufs": -16}, "LONG").lufs == -16
    assert final.key() == profiles.preset_for("FINAL", {}, "LONG").key() != proxy.key()


def test_segments_sit_on_the_frame_grid(media: dict[str, Path]) -> None:
    tl, _ = cut(media)
    plans = compiler.plan_segments(tl, FPS)
    assert [p.index for p in plans] == [0, 1, 2]
    assert sum(p.frames for p in plans) == round(tl.duration_s * FPS)  # no drift, however many scenes
    assert [p.transition for p in plans] == [None, "fade", "wipeleft"]
    assert plans[1].blend_frames == 12 and len(plans[1].windows) == 2
    prev, this = plans[1].windows
    assert prev.clip.id == "s1" and prev.offset_s == pytest.approx(plans[1].start_frame / FPS)
    assert this.clip.id == "s2" and this.frames == plans[1].frames
    (ov,) = plans[1].overlays  # the on-screen text belongs to scene 2 and ends before scene 3 comes in
    assert ov[0].id == "t2" and 0 < ov[1] < ov[2] <= plans[1].frames / FPS - 0.19
    assert plans[0].overlays == plans[2].overlays == ()


def test_music_ducks_exactly_under_the_narration() -> None:
    expr = compiler.duck_expression(-18, -10, [(1.0, 3.0), (3.2, 5.0), (9.0, 10.0)])
    merged = compiler._intervals(
        tlm.relayout(tlm.empty("LONG"))  # empty timeline → no spans
    )
    assert merged == []
    assert expr.count("min(1,max(0,") == 6  # three spans, each with a ramp in and out
    assert compiler.duck_expression(-18, 0, [(1, 2)]) == compiler._num(10 ** (-18 / 20))  # no ducking

    def level(t: float) -> float:
        import math

        safe = expr.replace("pow", "math.pow").replace("min", "min").replace("max", "max")
        return float(eval(safe, {"math": math, "min": min, "max": max, "t": t}))  # noqa: S307 - our own expression

    base = 10 ** (-18 / 20)
    assert level(0.0) == pytest.approx(base, rel=1e-5)
    assert level(2.0) == pytest.approx(base * 10 ** (-10 / 20), rel=1e-5)  # fully ducked while speaking
    assert level(0.85) == pytest.approx(base * 10 ** (-10 / 20 * 0.5), rel=1e-3)  # half-way down the ramp
    assert level(7.0) == pytest.approx(base, rel=1e-5)


def test_night_window_and_free_memory() -> None:
    tz = "Europe/Berlin"
    at = datetime(2026, 12, 4, 0, 30, tzinfo=UTC)  # 01:30 in Berlin
    assert tools.in_window(at, time(1), time(7), tz)
    assert not tools.in_window(datetime(2026, 12, 4, 12, tzinfo=UTC), time(1), time(7), tz)
    assert tools.in_window(datetime(2026, 12, 4, 22, 30, tzinfo=UTC), time(23), time(5), tz)  # over midnight
    nxt = tools.next_window_start(datetime(2026, 12, 4, 12, tzinfo=UTC), time(1), tz)
    assert nxt.astimezone(UTC) == datetime(2026, 12, 5, 0, 0, tzinfo=UTC)
    free = tools.available_mb()
    assert free is None or free > 0


def test_loudness_report_is_read_from_the_log() -> None:
    log = (
        'noise\n[Parsed_loudnorm_0 @ 0x1]\n{\n "input_i" : "-23.10",\n "input_tp" : "-5.00",\n'
        ' "input_lra" : "3.10",\n "input_thresh" : "-33.40",\n "target_offset" : "0.20"\n}\n'
    )
    got = loudness._parse(log)
    assert got["input_i"] == -23.1 and got["target_offset"] == 0.2
    with pytest.raises(tools.RenderError):
        loudness._parse("no json here")


def test_fetch_ffmpeg_keeps_only_the_programs(tmp_path: Path) -> None:
    archive = tmp_path / "build.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("ffmpeg-x/bin/ffmpeg.exe", b"MZ ffmpeg")
        z.writestr("ffmpeg-x/bin/ffprobe.exe", b"MZ ffprobe")
        z.writestr("ffmpeg-x/bin/ffplay.exe", b"MZ ffplay")
        z.writestr("ffmpeg-x/LICENSE", b"GPL")
        z.writestr("../evil/ffmpeg.exe", b"no")  # a path out of the folder is never written
    out = install.unpack(archive, tmp_path / "ffmpeg")
    assert sorted(p.name for p in out) == ["LICENSE.txt", "ffmpeg.exe", "ffprobe.exe"]
    assert sorted(p.name for p in (tmp_path / "ffmpeg").iterdir()) == [
        "LICENSE.txt",
        "ffmpeg.exe",
        "ffprobe.exe",
    ]
    assert not (tmp_path / "evil").exists()
    broken = tmp_path / "broken.zip"
    with zipfile.ZipFile(broken, "w") as z:
        z.writestr("x/bin/ffmpeg.exe", b"MZ")
    with pytest.raises(ValueError, match="incomplete"):
        install.unpack(broken, tmp_path / "other")
    assert (
        install.WINDOWS_BUILD.url.startswith("https://github.com/")
        and len(install.WINDOWS_BUILD.sha256) == 64
    )


# -------------------------------------------------------------------------------- real renders
def test_proxy_render_is_complete_and_resumes_after_a_crash(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = cut(media)
    t = tools.require()
    work, out = tmp_path / "work dir", tmp_path / "proxy.mp4"
    crash = Counting(fail_at=1)
    seen: list[tuple[int, int]] = []
    with pytest.raises(tools.RenderError, match="simulated crash"):
        compiler.render(
            tl,
            sources,
            BRAND,
            small("PROXY"),
            t,
            work,
            out,
            run=crash,
            progress=lambda d, n: seen.append((d, n)),
        )
    assert seen == [(1, 3)] and crash.segments == ["seg_00000.mp4"] and not out.exists()

    again = Counting()
    result = compiler.render(tl, sources, BRAND, small("PROXY"), t, work, out, run=again)
    assert again.segments == ["seg_00001.mp4", "seg_00002.mp4"]  # scene 1 was kept
    assert result.reused_segments == 1 and result.segments == 3
    info = tools.probe(t, out)
    streams = {s["codec_type"]: s for s in info["streams"]}
    assert set(streams) == {"video", "audio"}
    assert (streams["video"]["width"], streams["video"]["height"]) == (320, 180)
    assert streams["video"]["codec_name"] == "h264" and streams["audio"]["codec_name"] == "aac"
    assert int(streams["audio"]["sample_rate"]) == 48000 and streams["audio"]["channels"] == 2
    assert float(info["format"]["duration"]) == pytest.approx(tl.duration_s, abs=0.1)

    # Nothing changed → nothing is rendered again; a changed scene renders only that scene.
    third = Counting()
    compiler.render(tl, sources, BRAND, small("PROXY"), t, work, out, run=third)
    assert third.segments == []
    s3 = tl.video.clips[2].model_copy(update={"effects": tlm.ken_burns("zoom_out")})
    changed = tl.model_copy(
        update={"tracks": (tl.video.model_copy(update={"clips": [*tl.video.clips[:2], s3]}), *tl.tracks[1:])}
    )
    fourth = Counting()
    compiler.render(changed, sources, BRAND, small("PROXY"), t, work, out, run=fourth)
    assert fourth.segments == ["seg_00002.mp4"]


def test_final_render_meets_the_loudness_target(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = cut(media)
    t = tools.require()
    preset = small("FINAL")
    result = compiler.render(
        tl, sources, BRAND, preset, t, tmp_path / "w", tmp_path / "final.mp4", run=tools.run
    )
    measured = loudness.measure(t, result.path, run=tools.run)
    assert measured["input_i"] == pytest.approx(preset.lufs, abs=1.0)
    assert measured["input_tp"] <= preset.true_peak + 0.5
    assert result.loudness["target_lufs"] == -14
    assert tools.probe_duration(t, result.path) == pytest.approx(tl.duration_s, abs=0.1)


def test_renders_are_deterministic_and_shorts_are_vertical(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = cut(media, "SHORT")
    t = tools.require()
    a = compiler.render(
        tl, sources, BRAND, small("PROXY", "SHORT"), t, tmp_path / "a", tmp_path / "a.mp4", run=tools.run
    )
    b = compiler.render(
        tl, sources, BRAND, small("PROXY", "SHORT"), t, tmp_path / "b", tmp_path / "b.mp4", run=tools.run
    )
    pa, pb = tools.probe(t, a.path), tools.probe(t, b.path)
    for p in (pa, pb):
        video = next(s for s in p["streams"] if s["codec_type"] == "video")
        assert (video["width"], video["height"]) == (180, 320)
    assert pa["format"]["duration"] == pb["format"]["duration"]
    assert [s["codec_name"] for s in pa["streams"]] == [s["codec_name"] for s in pb["streams"]]
    frames = [s.get("nb_frames") for s in pa["streams"] if s["codec_type"] == "video"]
    assert frames == [s.get("nb_frames") for s in pb["streams"] if s["codec_type"] == "video"]


def test_missing_files_and_empty_cuts_are_refused(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = cut(media)
    t = tools.require()
    some = dict(list(sources.items())[1:])
    with pytest.raises(tools.RenderError, match="not available"):
        compiler.render(tl, some, BRAND, small("PROXY"), t, tmp_path / "w", tmp_path / "o.mp4", run=tools.run)
    with pytest.raises(tools.RenderError, match="no scenes"):
        compiler.render(
            tlm.empty("LONG"), {}, BRAND, small("PROXY"), t, tmp_path / "w", tmp_path / "o.mp4", run=tools.run
        )


def test_filter_graph_file_option_per_ffmpeg_version(tmp_path: Path) -> None:
    graph = tmp_path / "a graph.txt"
    for major, option in (
        (6, "-filter_complex_script"),
        (7, "-filter_complex_script"),
        (8, "-/filter_complex"),
    ):
        t = tools.Ffmpeg("ffmpeg", "ffprobe", major)
        assert tools.script_args(t, graph) == [option, str(graph)]


# ------------------------------------------------------------- gap G7: shots and drawn captions
def _frame(t: tools.Ffmpeg, video: Path, at: float, out: Path) -> Image.Image:
    subprocess.run(  # noqa: S603
        [
            t.ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{at:.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            str(out),
        ],
        check=True,
    )
    return Image.open(out).convert("RGB")


def _with_shots(
    media: dict[str, Path], fmt: str = "LONG"
) -> tuple[tlm.Timeline, dict[uuid.UUID, compiler.Source]]:
    """Scene 1 (red, ~2.3 s) gets a green picture from 0.9 s and the test clip from 1.6 s."""
    tl, sources = cut(media, fmt)
    green = uuid.uuid5(uuid.NAMESPACE_URL, "p1")
    clip_id = uuid.uuid5(uuid.NAMESPACE_URL, "clip")
    sources = {**sources, green: compiler.Source(media["p1"])}
    first = tl.video.clips[0].model_copy(
        update={
            "effects": [],
            "shots": [
                tlm.Shot(asset_id=green, at_s=0.9),
                tlm.Shot(asset_id=clip_id, at_s=1.6, still=False),
            ],
        }
    )
    return tl.model_copy(
        update={
            "tracks": (tl.video.model_copy(update={"clips": [first, *tl.video.clips[1:]]}), *tl.tracks[1:])
        }
    ), sources


def test_a_long_scene_shows_each_of_its_shots_in_turn(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = _with_shots(media)
    t = tools.require()
    out = compiler.render(
        tl, sources, BRAND, small("PROXY"), t, tmp_path / "w", tmp_path / "o.mp4", run=tools.run
    )
    assert tools.probe_duration(t, out.path) == pytest.approx(tl.duration_s, abs=0.1)
    red = _frame(t, out.path, 0.3, tmp_path / "a.png").getpixel((160, 90))
    green = _frame(t, out.path, 1.35, tmp_path / "b.png").getpixel((160, 90))
    assert isinstance(red, tuple) and isinstance(green, tuple)
    assert red[0] > 150 and red[1] < 100  # the scene's own picture
    assert green[1] > 120 and green[0] < 100  # then the second shot
    # a changed shot renders that scene again (and the next one, which dissolves out of it); scene 3 is kept
    moved = tl.video.clips[0].model_copy(
        update={"shots": [tlm.Shot(asset_id=tl.video.clips[0].shots[0].asset_id, at_s=1.0)]}
    )
    again = Counting()
    changed = tl.model_copy(
        update={
            "tracks": (tl.video.model_copy(update={"clips": [moved, *tl.video.clips[1:]]}), *tl.tracks[1:])
        }
    )
    compiler.render(
        changed, sources, BRAND, small("PROXY"), t, tmp_path / "w", tmp_path / "o2.mp4", run=again
    )
    assert again.segments == ["seg_00000.mp4", "seg_00001.mp4"]


def test_shots_work_in_shorts_and_every_file_is_listed(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = _with_shots(media, "SHORT")
    t = tools.require()
    out = compiler.render(
        tl, sources, BRAND, small("PROXY", "SHORT"), t, tmp_path / "w", tmp_path / "o.mp4", run=tools.run
    )
    assert tools.probe_duration(t, out.path) == pytest.approx(tl.duration_s, abs=0.1)
    assert compiler.asset_ids(tl) == set(sources)  # the shots' files are read (and rights-checked)
    with pytest.raises(tools.RenderError, match="not available"):
        missing = {k: v for k, v in sources.items() if k != uuid.uuid5(uuid.NAMESPACE_URL, "p1")}
        compiler.render(
            tl, missing, BRAND, small("PROXY", "SHORT"), t, tmp_path / "x", tmp_path / "x.mp4", run=tools.run
        )


def test_captions_are_drawn_low_on_the_picture(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = cut(media)
    t = tools.require()
    plain = compiler.render(
        tl, sources, BRAND, small("PROXY"), t, tmp_path / "a", tmp_path / "a.mp4", run=tools.run
    )
    words = [compiler.Caption(0.2, 1.6, "Late meals\nkeep you awake")]
    drawn = compiler.render(
        tl,
        sources,
        BRAND,
        small("PROXY"),
        t,
        tmp_path / "b",
        tmp_path / "b.mp4",
        run=tools.run,
        captions=words,
    )
    a = _frame(t, plain.path, 1.0, tmp_path / "a.png")
    b = _frame(t, drawn.path, 1.0, tmp_path / "b.png")
    bottom = (40, 120, 280, 170)
    top = (40, 5, 280, 60)
    diff_bottom = sum(
        abs(x - y) for x, y in zip(a.crop(bottom).tobytes(), b.crop(bottom).tobytes(), strict=True)
    )
    diff_top = sum(abs(x - y) for x, y in zip(a.crop(top).tobytes(), b.crop(top).tobytes(), strict=True))
    assert diff_bottom > 5 * diff_top + 1000  # the caption is at the bottom; the top is untouched
    # after the caption ends the picture is the same again
    c, d = _frame(t, plain.path, 2.1, tmp_path / "c.png"), _frame(t, drawn.path, 2.1, tmp_path / "d.png")
    assert (
        sum(abs(x - y) for x, y in zip(c.crop(bottom).tobytes(), d.crop(bottom).tobytes(), strict=True))
        < diff_bottom / 20
    )


def test_caption_and_on_screen_text_drawings(tmp_path: Path) -> None:
    cap = compiler.draw_caption("Late meals\nkeep you awake", (640, 360), tmp_path / "c.png")
    with Image.open(cap) as im:
        alpha = im.getchannel("A")
        assert alpha.crop((0, 0, 640, 200)).getbbox() is None  # nothing in the upper part
        assert alpha.crop((0, 200, 640, 360)).getbbox() is not None
    top = tlm.GraphicClip(
        id="t", template_id="lower_third", params={"text": "Dawn", "at": "top"}, duration_s=2
    )
    with Image.open(compiler.draw_overlay(top, BRAND, (640, 360), tmp_path / "t.png")) as im:
        alpha = im.getchannel("A")
        assert alpha.crop((0, 0, 640, 120)).getbbox() is not None
        assert alpha.crop((0, 240, 640, 360)).getbbox() is None


# ------------------------------------------------- ADR-0043: word highlight, emojis, eased moves
def test_each_spoken_word_lights_up_in_turn(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = cut(media)
    t = tools.require()
    words = [compiler.Caption(0.2, 1.6, "Late meals\nkeep you awake")]
    drawn = compiler.render(
        tl, sources, BRAND, small("PROXY"), t, tmp_path / "b", tmp_path / "b.mp4",
        run=tools.run, captions=words,
    )  # fmt: skip
    first = _frame(t, drawn.path, 0.3, tmp_path / "f1.png")  # "Late" is lit
    later = _frame(t, drawn.path, 1.6, tmp_path / "f2.png")  # "awake" is lit
    bottom = (40, 120, 280, 170)
    moved = sum(
        abs(x - y) for x, y in zip(first.crop(bottom).tobytes(), later.crop(bottom).tobytes(), strict=True)
    )
    assert moved > 1000  # the highlight moved from the first word to the last
    # one caption input per scene, however many words it has
    listings = sorted((tmp_path / "b").glob("seg_*.captions.txt"))
    assert listings and "ffconcat version 1.0" in listings[0].read_text(encoding="utf-8")


def test_picture_moves_start_and_end_softly(media: dict[str, Path], tmp_path: Path) -> None:
    tl, sources = cut(media)
    compiler.render(tl, sources, BRAND, small("PROXY"), tools.require(), tmp_path / "w", tmp_path / "o.mp4",
                    run=tools.run)  # fmt: skip
    graph = (tmp_path / "w" / "seg_00000.graph").read_text(encoding="utf-8")  # the zooming picture
    assert "zoompan" in graph and "*(3-2*(" in graph  # smoothstep: no sudden start or stop


def test_emojis_only_at_key_moments_and_they_pop_in(tmp_path: Path) -> None:
    from tubeforge_media.render import style

    assert style.emoji_for("Save money every month") == "1f4b0"
    assert style.emoji_for("Once upon a time") == "23f0"  # "time", not "up" inside "upon"
    assert style.emoji_for("The kitchen table") is None
    caps = [
        compiler.Caption(0.5, 2, "Money at the start"),  # too early: never on the first words
        compiler.Caption(3, 2, "Save money"),
        compiler.Caption(8, 2, "A clever trick"),  # within 15 s of the last emoji
        compiler.Caption(19, 2, "A clever trick"),
    ]
    assert [c.emoji for c in style.with_emojis(caps)] == [None, "1f4b0", None, "1f4a1"]
    assert all(style.emoji_path(code).exists() for _stems, code in style.EMOJI_WORDS)
    frames = style.caption_frames(style.with_emojis(caps), (640, 360), style.GOLD, tmp_path)
    pop = [f for f in frames if 3 <= f.start_s < 3.2]
    assert len(pop) >= 3 and len({f.png for f in pop}) >= 3  # small → too big → its size
    # every word has its own state, and the states follow each other without gaps
    two = [f for f in frames if 8 <= f.start_s < 10]
    assert len(two) == 3 and all(abs(a.end_s - b.start_s) < 1e-9 for a, b in itertools.pairwise(two))


def test_the_lit_word_is_drawn_in_the_highlight_colour(tmp_path: Path) -> None:
    from tubeforge_media.render import style

    assert style.highlight_colour("#FF8800") == (255, 136, 0)
    assert style.highlight_colour("#101820") == style.GOLD  # too dark to read on a picture
    with Image.open(style.draw_state("Late meals", (640, 360), tmp_path / "a.png", lit=1)) as im:
        rgba = im.convert("RGBA")
        raw = rgba.tobytes()
        px = [raw[i : i + 4] for i in range(0, len(raw), 4)]
        golden = [p for p in px if p[3] > 250 and p[0] > 240 and 180 < p[1] < 230 and p[2] < 120]
        assert len(golden) > 50
        assert rgba.getchannel("A").crop((0, 0, 640, 200)).getbbox() is None  # low on the picture
    with Image.open(style.draw_state("Save money", (640, 360), tmp_path / "p.png")) as im:
        plain = im.getchannel("A").getbbox()
    with Image.open(style.draw_state("Save money", (640, 360), tmp_path / "e.png", emoji="1f4b0")) as im:
        with_emoji = im.getchannel("A").getbbox()
    assert plain and with_emoji and with_emoji[1] < plain[1] - 10  # the emoji sits above the words
