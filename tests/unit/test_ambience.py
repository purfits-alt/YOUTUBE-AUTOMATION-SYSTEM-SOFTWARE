"""Nature and ambience sounds made by TubeForge (Phase 15S step S2, owner request 2026-12-26)."""

from __future__ import annotations

import io
import wave

import numpy as np
import pytest
from tubeforge_media import ambience, music


def _samples(data: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(data)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, ambience.RATE)
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32767


def test_the_owners_list_of_sounds_is_there_each_a_separate_item() -> None:
    wanted = {"FOREST", "JUNGLE", "SONGBIRDS", "SPARROWS", "OWL", "CRICKETS", "INSECTS", "WIND_TREES",
              "WATERFALL", "RIVER", "RAIN", "THUNDER", "OCEAN", "CAMPFIRE", "NIGHT"}  # fmt: skip
    assert set(ambience.SOUNDS) == wanted
    assert {s.group for s in ambience.SOUNDS.values()} <= {
        "NATURE",
        "WATER",
        "WEATHER",
        "ANIMALS",
        "FIRE",
        "NIGHT",
    }


@pytest.mark.parametrize("sound", sorted(ambience.SOUNDS))
def test_every_sound_is_quiet_loops_without_a_seam_and_is_deterministic(sound: str) -> None:
    data = ambience.make(sound, 20, seed=4)
    assert music.sniff(data) == "audio/wav" and music.wav_seconds(data) == 20.0
    x = _samples(data)
    rms_db = 20 * np.log10(np.sqrt(np.mean(x**2)))
    assert -27 < rms_db < -23  # about −24 dBFS: under the narration and the music
    assert np.max(np.abs(x)) <= 0.91  # turned down, never clipped
    # Looping: the jump from the last sample back to the first is no bigger than a step the sound
    # makes anyway (a seam would be a click, a jump from noise to silence or the reverse).
    steps = np.abs(np.diff(x))
    assert abs(x[0] - x[-1]) <= np.max(steps)
    assert abs(x[0] - x[-1]) <= 4 * np.mean(steps) + 0.02
    assert ambience.make(sound, 20, seed=4) == data
    assert ambience.make(sound, 20, seed=5) != data


def test_sounds_differ_in_character() -> None:
    """Rain is bright, an ocean is low: the spectra differ, so they are not the same noise."""

    def centroid(sound: str) -> float:
        x = _samples(ambience.make(sound, 10))
        mag = np.abs(np.fft.rfft(x))
        f = np.fft.rfftfreq(len(x), 1 / ambience.RATE)
        return float(np.sum(f * mag) / np.sum(mag))

    assert centroid("RAIN") > centroid("OCEAN") * 1.5
    assert centroid("CRICKETS") > 3000 > centroid("OWL") + 2000
    with pytest.raises(ValueError, match="unknown sound"):
        ambience.make("DRAGON")


def test_scene_words_suggest_sounds() -> None:
    assert ambience.suggest("Waves crash on the beach at sunset.")[0] == "OCEAN"
    assert ambience.suggest("Rain falls on the old forest.")[:2] == ["FOREST", "RAIN"]
    assert "NIGHT" in ambience.suggest("At night the camp goes quiet.")
    assert ambience.suggest("Our quarterly revenue grew 12 percent.") == []
