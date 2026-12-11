"""A20 caption rules (Phase 10 step C): splitting, timing on the voice, checks, sync, SRT/VTT."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path

import pytest
from tubeforge_media import speech as sp
from tubeforge_media.render.tools import Ffmpeg

from tubeforge.content import captions as cap
from tubeforge.content.captions import Cue, Segment, Span

TEXT = (
    "Students spend most of their money on food. Rent comes second, and books are a distant third, "
    "according to the survey we read. That is surprising!"
)


def test_wrap_and_chunk_keep_two_lines_of_42() -> None:
    long = " ".join(["word"] * 60)
    for c in cap.chunk(long):
        lines = c.split("\n")
        assert len(lines) <= cap.LINES_MAX and all(len(x) <= cap.LINE_MAX for x in lines)
    assert cap.chunk("") == [] and cap.chunk("  <b>Hi</b>  ") == ["bHi/b"]
    assert cap.wrap("a " * 3) == ["a a a"]


def test_chunk_prefers_sentences_and_balances_lines() -> None:
    parts = cap.chunk(TEXT)
    assert parts[0] == "Students spend most of\ntheir money on food."
    assert parts[-1] == "That is surprising!"
    assert all(len(p.replace("\n", " ")) <= 84 for p in parts)
    assert cap.chunk("Hi. Yes.") == ["Hi. Yes."]  # a tiny cue is never left alone


def test_chunk_handles_urdu_full_stop() -> None:
    urdu = (
        "یہ پہلا جملہ ہے جو کافی لمبا ہے اور اس میں بہت سے الفاظ ہیں۔ یہ دوسرا جملہ ہے جو بھی کافی لمبا ہے۔"
    )
    parts = cap.chunk(urdu)
    assert len(parts) == 2 and parts[0].endswith("۔")


def test_align_follows_the_speech_and_skips_pauses() -> None:
    seg = Segment(1, 2.0, 12.0, TEXT, (Span(2.3, 6.0), Span(6.8, 11.5)))
    cues = cap.align(seg)
    assert cues[0].start_s == pytest.approx(2.3)  # starts with the voice, not with the clip
    assert cues[-1].end_s == pytest.approx(11.5)
    assert all(a.end_s <= b.start_s + 1e-9 for a, b in pairwise(cues))
    # without measured speech the clip's own time is used
    plain = cap.align(Segment(1, 0.0, 6.0, "One short line. Then another short line."))
    assert plain[0].start_s == 0.0 and plain[-1].end_s == pytest.approx(6.0)


def test_build_never_overlaps_and_stops_at_the_end() -> None:
    a = Segment(1, 0.0, 5.0, "First scene words here.", (Span(0.5, 5.0),))
    b = Segment(2, 4.9, 9.0, "Second scene words here.", (Span(4.9, 9.0),))
    cues = cap.build([b, a], duration_s=8.0)
    assert [c.start_s for c in cues] == sorted(c.start_s for c in cues)
    assert all(x.end_s <= y.start_s for x, y in pairwise(cues))
    assert cues[-1].end_s <= 8.0
    assert cap.check_cues(cues, duration_s=8.0) == [] or not cap.has_errors(
        cap.check_cues(cues, duration_s=8.0)
    )


@pytest.mark.parametrize(
    ("cues", "code", "level"),
    [
        ([], "NO_CUES", "ERROR"),
        ([Cue(0, 2, " ")], "EMPTY", "ERROR"),
        ([Cue(2, 1, "x")], "TIMES", "ERROR"),
        ([Cue(0, 3, "a"), Cue(2, 4, "b")], "OVERLAP", "ERROR"),
        ([Cue(9, 12, "late")], "AFTER_END", "ERROR"),
        ([Cue(0, 2, "a <script>")], "ANGLE_BRACKETS", "ERROR"),
        ([Cue(0, 2, "one\ntwo\nthree")], "LINES", "WARN"),
        ([Cue(0, 3, "x" * 43)], "LINE_LONG", "WARN"),
        ([Cue(0, 0.3, "hi")], "SHORT", "WARN"),
        ([Cue(0, 8, "slow")], "LONG", "WARN"),
        ([Cue(0, 1, "far too many words for one second")], "FAST", "WARN"),
    ],
)
def test_check_cues(cues: list[Cue], code: str, level: str) -> None:
    issues = cap.check_cues(cues, duration_s=10)
    assert any(i.code == code and i.level == level for i in issues), issues


def test_sync_check_pass_offset_silence_and_missing() -> None:
    segs = [Segment(1, 0.0, 5.0, "", (Span(0.5, 4.5),)), Segment(2, 5.0, 10.0, "", (Span(5.4, 9.5),))]
    good = [Cue(0.5, 4.5, "one"), Cue(5.4, 9.5, "two")]
    ok = cap.sync_check(good, segs)
    assert ok.status == "PASS" and ok.checked == 2 and ok.max_offset_ms == 0
    within = cap.sync_check([Cue(0.68, 4.5, "one"), Cue(5.4, 9.5, "two")], segs)
    assert within.status == "PASS" and within.max_offset_ms == 180
    late = cap.sync_check([Cue(0.5, 4.5, "one"), Cue(5.9, 9.5, "two")], segs)
    assert late.status == "FAIL" and late.failed[0]["code"] == "OFFSET" and late.failed[0]["offset_ms"] == 500
    assert "after the voice in scene 2" in late.failed[0]["message"]
    silent = cap.sync_check([*good, Cue(9.6, 9.9, "nobody")], segs)
    assert any(f["code"] == "SILENCE" and f["cue"] == 3 for f in silent.failed)
    missing = cap.sync_check([Cue(0.5, 4.5, "one")], segs)
    assert any(f["code"] == "MISSING" and f["scene"] == 2 for f in missing.failed)
    assert cap.sync_check(good, [Segment(1, 0, 5, "")]).status == "NOT_MEASURED"


def test_srt_and_vtt_round_trip_with_urdu() -> None:
    cues = [Cue(0.5, 2.25, "Hello there"), Cue(3723.004, 3725.5, "یہ دوسرا جملہ\nہے")]
    srt = cap.to_srt(cues)
    assert "01:02:03,004 --> 01:02:05,500" in srt and srt.startswith("1\n00:00:00,500")
    assert cap.parse(srt) == cues
    vtt = cap.to_vtt(cues)
    assert vtt.startswith("WEBVTT\n\n00:00:00.500 --> 00:00:02.250")
    assert cap.parse(vtt) == cues
    assert cap.parse("\ufeff1\r\n00:00:01,000 --> 00:00:02,000\r\nHi\r\n") == [Cue(1.0, 2.0, "Hi")]


def test_parse_names_the_bad_line() -> None:
    with pytest.raises(ValueError, match="Line 2"):
        cap.parse("1\nnot a time\nHello\n")


def test_segment_json_round_trip() -> None:
    seg = Segment(2, 1.0, 4.0, "text", (Span(1.2, 3.9),))
    back = Segment.from_json(seg.as_json())
    assert back.speech == seg.speech and back.scene == 2 and back.onset_s == 1.2


def test_speech_spans_from_silencedetect_log() -> None:
    log = (
        "[silencedetect @ 0x1] silence_start: 0\n"
        "[silencedetect @ 0x1] silence_end: 0.512 | silence_duration: 0.512\n"
        "[silencedetect @ 0x1] silence_start: 3.5\n"
        "[silencedetect @ 0x1] silence_end: 4.1 | silence_duration: 0.6\n"
        "[silencedetect @ 0x1] silence_start: 7.02\n"
    )
    silences = sp.parse_silences(log)
    assert silences[0] == Span(0.0, 0.512) and silences[-1].start_s == 7.02
    assert sp.speech_from_silences(silences, 8.0) == [Span(0.512, 3.5), Span(4.1, 7.02)]
    assert sp.speech_from_silences([], 2.0) == [Span(0.0, 2.0)]
    ran: list[list[str]] = []

    def runner(argv: Sequence[str]) -> str:
        ran.append(list(argv))
        return log

    out = sp.speech_spans(
        Ffmpeg("C:/Program Files/ffmpeg.exe", "ffprobe", 7), Path("a b.wav"), 8.0, runner=runner
    )
    assert out[0] == Span(0.512, 3.5)
    assert ran[0][0] == "C:/Program Files/ffmpeg.exe" and "a b.wav" in ran[0]
