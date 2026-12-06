"""Phase 9 step C: A23 quality check — measurements on real defect fixtures, and the rules."""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import pytest
from tubeforge_auditors import a23_quality as a23
from tubeforge_media.render import qc, tools

from tubeforge.content import timeline as tlm

W, H, FPS = 320, 180, 30


def _ffmpeg(*args: str) -> None:
    t = tools.require()
    subprocess.run([t.ffmpeg, "-y", "-loglevel", "error", *args], check=True)  # noqa: S603


def _make(out: Path, video: str, audio: str | None, *, secs: float, extra: tuple[str, ...] = ()) -> Path:
    args = ["-f", "lavfi", "-i", video]
    if audio is not None:
        args += ["-f", "lavfi", "-i", audio]
    args += ["-t", str(secs), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS)]
    if audio is not None:
        args += ["-c:a", "aac", "-ar", "48000", "-ac", "2"]
    _ffmpeg(*args, *extra, str(out))
    return out


MOVING = f"testsrc2=s={W}x{H}:r={FPS}"
TONE = "sine=f=440:sample_rate=48000"


@pytest.fixture(scope="module")
def files(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("qc fixtures")  # a space, like the owner's install path
    out: dict[str, Path] = {}
    out["good"] = _make(d / "good.mp4", MOVING, TONE, secs=6)
    # 1 s picture, 3 s black, 2 s picture
    out["black"] = d / "black.mp4"
    _ffmpeg(
        "-f", "lavfi", "-i", f"{MOVING}:d=1", "-f", "lavfi", "-i", f"color=black:s={W}x{H}:r={FPS}:d=3",
        "-f", "lavfi", "-i", f"{MOVING}:d=2", "-f", "lavfi", "-i", f"{TONE}:d=6",
        "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-map", "3:a",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out["black"]),
    )  # fmt: skip
    out["frozen"] = _make(d / "frozen.mp4", f"color=0x2980b9:s={W}x{H}:r={FPS}", TONE, secs=6)
    # 1 s tone, 4 s silence, 1 s tone
    out["silent"] = d / "silent.mp4"
    _ffmpeg(
        "-f", "lavfi", "-i", f"{MOVING}:d=6", "-f", "lavfi", "-i", f"{TONE}:d=6",
        "-af", "volume=enable='between(t,1,5)':volume=0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-t", "6", str(out["silent"]),
    )  # fmt: skip
    out["mute"] = _make(d / "mute.mp4", MOVING, None, secs=4)
    out["short_long"] = _make(
        d / "short_long.mp4", f"testsrc2=s=90x160:r={FPS}", TONE, secs=181, extra=("-preset", "ultrafast")
    )
    out["landscape"] = _make(d / "landscape.mp4", MOVING, TONE, secs=3)
    out["corrupt"] = d / "corrupt.mp4"
    out["corrupt"].write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2000)
    return out


def measure(path: Path) -> qc.Measures:
    return qc.measure(tools.require(), path, run=tools.run)


def exp(secs: float, *, fmt: str = "LONG", w: int = W, h: int = H, **kw: object) -> a23.Expected:
    return a23.Expected(
        width=w, height=h, fps=FPS, duration_s=secs, fmt=fmt,  # type: ignore[arg-type]
        lufs=None, true_peak=-1.0, **kw,  # type: ignore[arg-type]
    )  # fmt: skip


def codes(v: a23.Verdict) -> set[str]:
    return {f["code"] for f in v.findings if f["severity"] != "INFO"}


# ------------------------------------------------------------------------------- measurements
def test_a_clean_file_passes(files: dict[str, Path]) -> None:
    m = measure(files["good"])
    assert m.readable and (m.width, m.height, m.fps) == (W, H, FPS)
    assert (m.video_codec, m.audio_codec) == ("h264", "aac")
    assert m.black == [] and m.frozen == [] and m.silent == []
    assert m.integrated_lufs is not None and m.true_peak_dbtp is not None
    v = a23.evaluate(m, exp(6.0))
    assert v.passed and v.result == "PASSED" and v.score == 100 and not v.critical
    assert v.qc["streams_ok"] and v.qc["resolution_ok"] and v.qc["short_ok"]
    assert [f["code"] for f in v.findings] == ["CAPTIONS_NOT_CHECKED"]  # INFO only


def test_each_defect_fixture_is_detected(files: dict[str, Path]) -> None:
    black = a23.evaluate(measure(files["black"]), exp(6.0))
    assert "BLACK_PICTURE" in codes(black) and black.qc["black_s"] == pytest.approx(3.0, abs=0.15)
    assert not black.passed and not black.critical and not black.fixable

    frozen = a23.evaluate(measure(files["frozen"]), exp(6.0))
    assert codes(frozen) == {"FROZEN_PICTURE"} and frozen.qc["frozen_s"] > 3.0

    silent = a23.evaluate(measure(files["silent"]), exp(6.0))
    assert codes(silent) == {"SILENCE_GAP"}
    assert silent.qc["silence_gap_s"] == pytest.approx(4.0, abs=0.2)

    mute = a23.evaluate(measure(files["mute"]), exp(4.0))
    assert "AUDIO_MISSING" in codes(mute) and mute.critical and mute.result == "FAILED"

    corrupt = a23.evaluate(measure(files["corrupt"]), exp(6.0))
    assert codes(corrupt) == {"FILE_CORRUPT"} and corrupt.critical
    assert corrupt.findings[0]["overridable"] is False


def test_intended_stills_and_pauses_are_not_defects(files: dict[str, Path]) -> None:
    frozen = a23.evaluate(measure(files["frozen"]), exp(6.0, intended_stills=((0.0, 6.0),)))
    assert "FROZEN_PICTURE" not in codes(frozen)
    silent = a23.evaluate(measure(files["silent"]), exp(6.0, intended_pauses=((0.9, 5.1),)))
    assert "SILENCE_GAP" not in codes(silent)
    # a still that covers only part of the frozen run: the rest is still a defect
    part = a23.evaluate(measure(files["frozen"]), exp(6.0, intended_stills=((0.0, 1.0),)))
    assert "FROZEN_PICTURE" in codes(part)


def test_an_external_edit_is_checked_the_same_but_fixed_in_the_app(files: dict[str, Path]) -> None:
    """ADR-0021: a re-imported edit gets the same rules; its length may change; nothing is auto-fixed."""
    good = measure(files["good"])
    longer = a23.evaluate(good, exp(5.0, external="CapCut"))
    assert longer.passed and "DURATION_MISMATCH" not in codes(longer)
    changed = next(f for f in longer.findings if f["code"] == "LENGTH_CHANGED")
    assert changed["severity"] == "INFO" and "CapCut" in changed["message"]
    assert longer.qc["external"] == "CapCut" and longer.qc["fixable"] is False
    # the cut's still only counts while the timing is the same (within 0.5 s)
    frozen = measure(files["frozen"])
    same = a23.evaluate(frozen, exp(6.2, intended_stills=((0.0, 6.0),), external="CapCut"))
    assert "FROZEN_PICTURE" not in codes(same)
    moved = a23.evaluate(frozen, exp(8.0, intended_stills=((0.0, 6.0),), external="CapCut"))
    assert "FROZEN_PICTURE" in codes(moved)
    # a defect: the owner fixes it in the app, never an automatic re-render
    wrong = a23.evaluate(good, exp(6.0, w=1920, h=1080, external="CapCut"))
    (size,) = [f for f in wrong.findings if f["code"] == "RESOLUTION_WRONG"]
    assert not wrong.passed and not wrong.fixable
    assert size["auto_fixable"] is False and size["responsible_agent"] == "OWNER"
    assert "Fix it in CapCut" in size["remediation"]
    # a free plan known to watermark: a warning the owner checks by eye
    marked = a23.evaluate(good, exp(6.0, external="Filmora", watermark_risk=True))
    assert codes(marked) == {"WATERMARK_LIKELY"} and not marked.passed and not marked.critical
    (mark,) = [f for f in marked.findings if f["code"] == "WATERMARK_LIKELY"]
    assert mark["overridable"] and "Filmora" in mark["remediation"]


def test_shorts_rules_are_hard(files: dict[str, Path]) -> None:
    long_short = a23.evaluate(measure(files["short_long"]), exp(181.0, fmt="SHORT", w=90, h=160))
    assert "SHORT_TOO_LONG" in codes(long_short) and long_short.critical
    assert long_short.qc["short_ok"] is False
    wide = a23.evaluate(measure(files["landscape"]), exp(3.0, fmt="SHORT"))
    assert "SHORT_WRONG_SHAPE" in codes(wide) and wide.critical
    assert {f["code"]: f["overridable"] for f in wide.findings}["SHORT_WRONG_SHAPE"] is False


def test_size_length_and_loudness_rules(files: dict[str, Path]) -> None:
    m = measure(files["good"])
    assert "RESOLUTION_WRONG" in codes(a23.evaluate(m, exp(6.0, w=1920, h=1080)))
    assert "DURATION_MISMATCH" in codes(a23.evaluate(m, exp(6.5)))
    assert a23.evaluate(m, exp(6.05)).passed  # within ±0.1 s
    assert m.integrated_lufs is not None
    loud = a23.Expected(
        width=W, height=H, fps=FPS, duration_s=6.0, fmt="LONG", lufs=m.integrated_lufs - 3, true_peak=-1.0
    )
    v = a23.evaluate(m, loud)
    assert "LOUDNESS_OUT_OF_RANGE" in codes(v)
    assert v.fixable and not v.critical  # only loudness / peak wrong → the automatic fix
    assert v.qc["loudness_delta_lu"] == pytest.approx(3.0, abs=0.01)
    near = a23.Expected(
        width=W, height=H, fps=FPS, duration_s=6.0, fmt="LONG", lufs=m.integrated_lufs - 0.5,
        true_peak=(m.true_peak_dbtp or 0) + 1,
    )  # fmt: skip
    assert a23.evaluate(m, near).passed


def test_av_drift_and_score() -> None:
    m = qc.Measures(
        readable=True, duration_s=10, video_streams=1, audio_streams=1, width=W, height=H, fps=FPS,
        video_codec="h264", audio_codec="aac", av_start_offset_ms=120,
    )  # fmt: skip
    v = a23.evaluate(m, exp(10.0))
    assert codes(v) == {"AV_DRIFT"} and v.fixable and v.score == 85 and v.result == "WARNING"
    assert a23.evaluate(m, exp(10.0), threshold=90).result == "FAILED"  # the channel's threshold
    m.black = [(1.0, 4.0)]
    both = a23.evaluate(m, exp(10.0))
    assert not both.fixable  # a black picture cannot be fixed by re-rendering


def test_parse_detector_log() -> None:
    log = """
[blackdetect @ 0x1] black_start:2 black_end:5.04 black_duration:3.04
[freezedetect @ 0x2] lavfi.freezedetect.freeze_start: 1.5
[freezedetect @ 0x2] lavfi.freezedetect.freeze_duration: 4
[freezedetect @ 0x2] lavfi.freezedetect.freeze_end: 5.5
[freezedetect @ 0x2] lavfi.freezedetect.freeze_start: 8
[silencedetect @ 0x3] silence_start: -0.01
[silencedetect @ 0x3] silence_end: 3.2 | silence_duration: 3.21
[Parsed_ebur128_3 @ 0x4] Summary:
  Integrated loudness:
    I:         -14.2 LUFS
    Threshold: -24.5 LUFS
  True peak:
    Peak:       -1.3 dBFS
"""
    found = qc.parse_detectors(log, 10.0)
    assert found["black"] == [(2.0, 5.04)]
    assert found["frozen"] == [(1.5, 5.5), (8.0, 10.0)]  # still frozen at the end of the file
    assert found["silent"] == [(0.0, 3.2)]
    assert (found["integrated_lufs"], found["true_peak_dbtp"]) == (-14.2, -1.3)
    assert qc.parse_detectors("I: -inf LUFS", 1.0)["integrated_lufs"] == float("-inf")


def test_span_helpers() -> None:
    assert qc.merge([(3, 4), (0, 1), (0.5, 2)]) == [(0, 2), (3, 4)]
    assert qc.subtract([(0, 10)], [(2, 3), (5, 7)]) == [(0, 2), (3, 5), (7, 10)]
    assert qc.subtract([(1, 2)], [(0, 5)]) == []
    assert qc.complement([(1, 2), (4, 5)], 6) == [(0.0, 1), (2, 4), (5, 6)]
    assert qc.longest([(0, 1.5), (3, 7)]) == 4


def test_expected_from_the_cut() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    tl = tlm.empty("LONG")
    tl.video.clips.extend(
        [
            tlm.VideoClip(id="v1", asset_id=a, still=True, out_s=5, start_s=0, duration_s=5),
            tlm.VideoClip(
                id="v2",
                asset_id=b,
                still=True,
                out_s=5,
                start_s=5,
                duration_s=5,
                effects=tlm.ken_burns("zoom_in"),
            ),
        ]
    )
    tl.narration.clips.append(tlm.AudioClip(id="n1", asset_id=a, out_s=4, start_s=1, duration_s=4))
    tl.duration_s = 10
    e = a23.expected_for(
        tl, {"width": 1920, "height": 1080, "fps": 30, "lufs": -14, "true_peak": -1, "normalise": True}
    )
    assert e.intended_stills == ((0.0, 5.0),)  # the moving picture is not an intended still
    assert e.intended_pauses == ((0.0, 1.0), (5.0, 10.0))
    assert e.lufs == -14 and e.fmt == "LONG"
    proxy = a23.expected_for(tl, {"width": 960, "height": 540, "fps": 30, "normalise": False})
    assert proxy.lufs is None
