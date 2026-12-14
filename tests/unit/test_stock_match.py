"""Scoring stock results against the words they should show (owner request 2026-12-14)."""

from __future__ import annotations

from tubeforge_agents.stock_match import best, described_by, match, words


def test_words_drop_filler_and_trim_endings() -> None:
    assert words("A close up photo of sleeping leopards in the snow") == ["sleep", "leopard", "snow"]
    assert words("Late-night dinners") == ["late", "night", "dinner"]


def test_page_address_counts_when_there_is_no_description() -> None:
    clip = {"description": "", "page_url": "https://www.pexels.com/video/woman-sleeping-in-bed-856789/"}
    assert {"woman", "sleep", "bed"} <= described_by(clip)


def test_half_of_the_focus_words_make_a_result_related() -> None:
    focus = words("snow leopard mountain")
    assert match({"description": "snow leopard, big cat"}, focus).related
    assert not match({"description": "mountain lake"}, focus).related  # 1 of 3
    assert match({"description": "office desk"}, focus).found == 0


def test_the_best_fit_wins_and_the_scene_breaks_ties() -> None:
    items = [
        {"id": "1", "description": "cat on a sofa"},
        {"id": "2", "description": "cat sleeping"},
        {"id": "3", "description": "cat sleeping at night in bed"},
    ]
    top = best(items, words("sleeping cat"), words("A cat sleeps in bed at night"))
    assert top is not None and top[0]["id"] == "3" and top[1].score == 1.0
    assert best([], words("cat")) is None
