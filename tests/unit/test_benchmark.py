"""Phase 9 step F: the benchmark renders, checks and reports with the real FFmpeg (small sizes)."""

from __future__ import annotations

import json
from pathlib import Path

from tubeforge_media.render import benchmark as bench

from tubeforge.content import timeline as tlm


def test_the_sample_cut_is_like_a_real_one(tmp_path: Path) -> None:
    media = {k: tmp_path / f"{k}.x" for k in ("p0", "p1", "speech", "music", "clip")}
    tl, sources = bench.build_cut(media, 8, "LONG")
    assert tlm.check_structure(tl) == []
    clips = tl.video.clips
    assert len(clips) == 8 and sum(1 for c in clips if not c.still) == 2  # every fourth is a clip
    assert {c.transition_in.type for c in clips[1:]} == {"fade", "dissolve", "wipeleft", "slideleft"}
    assert len(tl.narration.clips) == 8 and len(tl.overlay.clips) == 4 and tl.music.clips
    assert 75 <= tl.duration_s <= 85 and set(sources) == {c.asset_id for c in clips} | {
        c.asset_id for c in tl.narration.clips + tl.music.clips
    }


def test_benchmark_times_the_preview_the_final_and_the_check(tmp_path: Path) -> None:
    said: list[str] = []
    report, path = bench.run(tmp_path, minutes=0.35, tts=False, shrink=bench.tiny, say=said.append)
    jobs = [t.job for t in report.timings]
    assert jobs == ["Preview render", "Final render", "Quality check"]
    for t in report.timings:
        assert t.wall_s > 0 and t.speed > 0 and t.ten_minutes_min > 0
        assert abs(t.media_s - report.sample_s) < 1.0
    assert report.skipped == ["Voice: skipped (--skip-voice)"]
    assert report.machine["cpu_threads"] and report.machine["ffmpeg_major"] >= 4
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert path.parent == tmp_path / "benchmarks" and saved["timings"][1]["job"] == "Final render"
    assert not list((tmp_path / "tmp").glob("benchmark-*"))  # the sample files are removed
    text = bench.table(report)
    assert "Final render" in text and "For a 10-minute video" in text
    assert any("Rendering the final video" in s for s in said)
