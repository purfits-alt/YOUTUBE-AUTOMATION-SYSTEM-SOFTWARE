"""Automatic sound choice from a channel's words and a scene's words (Phase 15S step S4, local rules)."""

from __future__ import annotations

import uuid
from decimal import Decimal

from tubeforge_agents import sound_style
from tubeforge_media.music import MOODS

from tubeforge.db.models import Scene


def test_a_channels_niche_and_tone_choose_a_mood_and_ambience() -> None:
    s = sound_style.suggest_style
    assert s("Creepy haunted houses: true stories, dark and scary") == {
        "mood": "FEAR_HORROR", "ambience": ["NIGHT"], "scene_sounds": True,  # "dark" → night sounds
    }  # fmt: skip
    assert s("Sleep and meditation sounds: rain on a tent")["mood"] == "RELAXING"
    assert s("Sleep and meditation sounds: rain on a tent")["ambience"] == ["RAIN"]
    assert s("Wildlife of the ocean: whales, sharks and coral reefs")["mood"] == "CALM_DOCUMENTARY"
    assert s("Wildlife of the ocean: whales, sharks and coral reefs")["ambience"] == ["OCEAN"]
    assert s("AI tools and software explained")["mood"] == "TECH"
    assert s("Ancient empires and the battles that made them")["mood"] == "MYSTERY"  # "ancient" first
    assert s("Student budgets")["mood"] == "CALM_DOCUMENTARY"  # nothing matched: a calm default
    # The niche decides before the tone and the channel's name.
    assert s("Rainforest wildlife", "calm curious", "Space Facts Daily")["mood"] == "CALM_DOCUMENTARY"
    assert s("Student budgets", "warm", "Space Facts Daily")["mood"] == "INSPIRING"
    assert s("Faith and reflection")["mood"] == "CALM_DOCUMENTARY"  # "ai" only as a whole word
    for words in ("kids", "luxury cars", "gaming", "love stories", "cooking", "news"):
        assert s(words)["mood"] in MOODS


def _scene(pos: int, text: str) -> Scene:
    return Scene(id=uuid.uuid4(), storyboard_id=uuid.uuid4(), position=pos, narration=text,
                 visual_instruction="", on_screen_text=None, duration_s=Decimal(5))  # fmt: skip


def test_each_scene_gets_the_sound_its_words_suggest_joined_per_sound() -> None:
    scenes = [
        _scene(1, "We walk into the forest at dawn."),
        _scene(2, "Our budget grew by ten percent."),
        _scene(3, "Then the rain starts."),
        _scene(4, "Deeper in the forest, it is quiet."),
    ]
    picks = sound_style.scene_picks(scenes, skip=set())
    assert picks == {"FOREST": [str(scenes[0].id), str(scenes[3].id)], "RAIN": [str(scenes[2].id)]}
    # A sound already under the whole video is not added again for a scene: the next one its words
    # suggest is used ("dawn" → morning songbirds), or none.
    assert sound_style.scene_picks(scenes, skip={"FOREST"}) == {
        "SONGBIRDS": [str(scenes[0].id)], "RAIN": [str(scenes[2].id)],
    }  # fmt: skip
