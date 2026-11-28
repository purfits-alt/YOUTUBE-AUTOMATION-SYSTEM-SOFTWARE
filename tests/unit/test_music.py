"""TubeForge-made music beds and music file checks (Phase 8 step D, owner request 2026-11-28)."""

from __future__ import annotations

import io
import wave

import numpy as np
import pytest
from tubeforge_media import music


@pytest.mark.parametrize("mood", sorted(music.MOODS))
def test_every_mood_makes_an_original_bed_that_sits_under_the_narration(mood: str) -> None:
    data = music.bed(mood, 20, seed=3)
    assert music.sniff(data) == "audio/wav" and music.wav_seconds(data) == 20.0
    with wave.open(io.BytesIO(data)) as w:
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32767
    rms_db = 20 * np.log10(np.sqrt(np.mean(samples**2)))
    assert -20 < rms_db < -16  # about −18 dBFS: quiet enough to duck under the voice
    assert np.max(np.abs(samples)) < 0.96 and abs(samples[0]) < 0.01 and abs(samples[-1]) < 0.01  # fades
    assert music.bed(mood, 20, seed=3) == data  # deterministic


def test_moods_differ_and_files_are_recognised() -> None:
    assert music.bed("CALM_DOCUMENTARY", 10) != music.bed("UPBEAT", 10)
    assert music.sniff(b"ID3\x04rest") == "audio/mpeg" and music.sniff(b"\xff\xfb\x90rest") == "audio/mpeg"
    assert music.sniff(b"OggS....") == "audio/ogg" and music.sniff(b"%PDF-1.7") is None
    with pytest.raises(ValueError, match="unknown mood"):
        music.bed("DUBSTEP")
