"""Phase 10 step B: SEO rules (THUMBNAIL_SEO_SPEC §2, acceptance tests §4) and the AI-disclosure assessment
(§3, 15 fixtures)."""

from __future__ import annotations

import pytest
from tubeforge_agents import seo as job
from tubeforge_agents.thumbnails import SceneTime

from tubeforge.content import disclosure as dis
from tubeforge.content import seo as rules
from tubeforge.db.models import VideoProject

ALLOWED = {"9000", "3"}


def codes(issues: list[rules.Issue], level: str = "ERROR") -> set[str]:
    return {i.code for i in issues if i.level == level}


def test_title_limits_and_honesty() -> None:
    assert codes(rules.check_title("x" * 101, allowed_numbers=set())) == {"TOO_LONG"}
    assert codes(rules.check_title("x" * 100, allowed_numbers=set())) == set()
    assert codes(rules.check_title("x" * 80, allowed_numbers=set()), "WARN") == {"LONG"}
    assert "ANGLE_BRACKETS" in codes(rules.check_title("Sleep <better>", allowed_numbers=set()))
    assert "MISLEADING" in codes(rules.check_title("Sleep better (NOT CLICKBAIT)", allowed_numbers=set()))
    assert "MISLEADING" in codes(rules.check_title("This will go viral", allowed_numbers=set()))
    assert "NUMBER_NOT_IN_VIDEO" in codes(rules.check_title("5 tricks for sleep", allowed_numbers=ALLOWED))
    assert codes(rules.check_title("Where my 9,000 rupees went", allowed_numbers=ALLOWED)) == set()
    shout = rules.check_title("Why NASA says SLEEP matters", allowed_numbers=set())
    assert [i.message for i in shout if i.code == "ALL_CAPS"] == [
        "Words in capitals read as shouting: SLEEP."
    ]


def test_description_counts_bytes_not_letters() -> None:
    urdu = "ب" * 2500 + "x"  # 1 700 characters would fit, but 2 bytes each: 5001 bytes
    assert len(urdu) < 5000 and rules.byte_len(urdu) == 5001
    assert codes(rules.check_description(urdu)) == {"TOO_LONG"}
    assert codes(rules.check_description("ب" * 2500)) == set()
    assert rules.byte_len(rules.cut_bytes(urdu, 5000)) <= 5000
    assert rules.cut_bytes("aéb", 2) == "a"  # never half a letter
    assert "ANGLE_BRACKETS" in codes(rules.check_description("<b>bold</b>"))


def test_tags_are_counted_the_way_youtube_counts_them() -> None:
    assert rules.tags_length(["Foo Baz"]) == 9  # the quotes around a tag with a space count
    assert rules.tags_length(["sleep", "Foo Baz"]) == 5 + 1 + 9  # and the comma between tags
    many = ["sleep science tips"] * 30
    assert rules.tags_length(many) > 500 and "TOO_LONG" in codes(rules.check_tags(many))
    assert codes(rules.check_tags(["a", "b"]), "WARN") == {"COUNT"}
    assert rules.clean_tag(" late, <dinner> ") == "late dinner"
    assert rules.clean_hashtag("#calm science") == "#CalmScience"
    assert codes(rules.check_hashtags(["#a", "#b", "#c", "#d"]), "WARN") == {"MANY"}
    assert codes(rules.check_hashtags(["#two words"])) == {"FORMAT"}


@pytest.mark.parametrize(
    ("chapters", "code"),
    [
        ([(5, "Intro"), (20, "Middle"), (40, "End")], "NO_ZERO"),
        ([(0, "Intro"), (5, "Middle"), (40, "End")], "TOO_SHORT"),
        ([(0, "Intro"), (20, "Middle"), (95, "End")], "AFTER_END"),
        ([(0, "Intro"), (30, "End")], "TOO_FEW"),
        ([(0, "Intro"), (40, "Middle"), (20, "End")], "ORDER"),
        ([(0, "Intro"), (20, ""), (40, "End")], "TITLE"),
        ([(0, "Intro"), (20, "Middle"), (85, "End")], "TOO_SHORT"),  # the last one runs only 5 s
    ],
)
def test_chapters_follow_youtube_rules_against_the_final_video(
    chapters: list[tuple[int, str]], code: str
) -> None:
    found = rules.check_chapters([rules.Chapter(s, t) for s, t in chapters], duration_s=90, fmt="LONG")
    assert code in codes(found)


def test_good_chapters_and_shorts() -> None:
    good = [rules.Chapter(0, "Intro"), rules.Chapter(20, "Why"), rules.Chapter(60, "What to do")]
    assert rules.check_chapters(good, duration_s=90, fmt="LONG") == []
    assert codes(rules.check_chapters(good, duration_s=90, fmt="SHORT")) == {"SHORTS"}
    assert rules.chapters_text(good) == "0:00 Intro\n0:20 Why\n1:00 What to do"
    assert rules.stamp(3725) == "1:02:05"


def scenes(*starts: float, end: float) -> list[SceneTime]:
    bounds = [*starts, end]
    return [SceneTime(i + 1, s, bounds[i + 1] - s, f"Scene {i + 1} words.", "") for i, s in enumerate(starts)]


def test_chapter_times_come_from_the_cut_and_short_ones_are_joined() -> None:
    cut = scenes(0, 4, 30, 33, 70, end=90)
    picks = [
        (1, "Hook"),
        (2, "Too soon"),
        (3, "Why"),
        (4, "Also too soon"),
        (5, "What to do"),
        (9, "No scene"),
    ]
    chapters, why = job.chapters_from_scenes(picks, cut, 90)
    assert [(c.start_s, c.title) for c in chapters] == [(0, "Hook"), (30, "Why"), (70, "What to do")]
    assert why == []
    assert rules.check_chapters(chapters, duration_s=90, fmt="LONG") == []
    few, why = job.chapters_from_scenes([(1, "A"), (2, "B")], scenes(0, 30, end=50), 50)
    assert few == [] and "fewer than 3" in why[0]


def project(fmt: str = "LONG") -> VideoProject:
    return VideoProject(
        working_title="Where my 9,000 rupees went",
        format=fmt,
        packaging_promise={"title_idea": "Where my 9,000 rupees went", "promise_statement": "Find the leak."},
    )


def test_a19_answer_is_cleaned_in_code() -> None:
    raw = {
        "title_options": [
            "Where my 9,000 rupees went in one month",
            "where my 9,000 rupees went in one month",  # a repeat
            "5 SHOCKING money mistakes",  # bait and a number the video does not say
            "x" * 120,
            "The leak in my student budget",
        ],
        "summary": "A student tracks every rupee. See https://made.up/link for more.",
        "body": "We look at <b>food</b>, transport and subscriptions.",
        "tags": [
            "budget",
            "student money",
            "budget",
            "Not clickbait",
            *[f"tag number {i}" for i in range(40)],
        ],
        "hashtags": ["#budget", "student money", "#budget", "#tips", "#more"],
        "chapters": [
            {"scene": 1, "title": "The month"},
            {"scene": 2, "title": "Where it went"},
            {"scene": 3, "title": "How to stop it"},
        ],
        "category_hint": "Education",
        "made_for_kids_hint": {"value": False, "reason": "For students."},
    }
    pkg = job.clean_package(
        raw, project=project(), scenes=scenes(0, 30, 60, end=95), duration_s=95, allowed=ALLOWED
    )
    assert pkg.title_options == ["Where my 9,000 rupees went in one month", "The leak in my student budget"]
    assert any("Title 3" in d for d in pkg.dropped) and any("Title 4" in d for d in pkg.dropped)
    assert "https://" not in pkg.summary and "<" not in pkg.body
    assert pkg.tags[:2] == ["budget", "student money"] and "Not clickbait" not in pkg.tags
    assert len(pkg.tags) <= 15 and rules.tags_length(pkg.tags) <= 500
    assert pkg.hashtags == ["#budget", "#StudentMoney", "#tips"]
    assert [c.start_s for c in pkg.chapters] == [0, 30, 60]
    titles = job.code_titles(project(), pkg.title_options, ALLOWED)
    assert titles == ["Where my 9,000 rupees went"]
    short = job.clean_package(
        raw, project=project("SHORT"), scenes=scenes(0, end=40), duration_s=40, allowed=ALLOWED
    )
    assert short.chapters == []


def test_the_description_keeps_its_parts_and_fits_5000_bytes() -> None:
    pkg = job.Package(
        title_options=["T"],
        summary="What the video shows.",
        body="ب" * 4000,
        tags=[],
        hashtags=["#budget"],
        chapters=[rules.Chapter(0, "Intro"), rules.Chapter(30, "Why"), rules.Chapter(60, "Fix")],
    )
    text = job.build_description(
        pkg,
        sources=[("Bank study", "https://example.org/study")],
        credits=["Music by A (CC BY 4.0)"],
        fmt="LONG",
    )
    assert rules.byte_len(text) <= 5000
    assert text.startswith("What the video shows.")
    for part in (
        "Chapters\n0:00 Intro\n0:30 Why\n1:00 Fix",
        "Sources\n- Bank study: https://example.org/study",
        "Credits\n- Music by A (CC BY 4.0)",
        "#budget",
    ):
        assert part in text
    assert rules.check_description(text) == []


V = dis.Element  # shorthand for the fixtures


@pytest.mark.parametrize(
    ("elements", "external", "expected"),
    [
        ([V("narration", "OWNER_RECORDING")], None, False),
        ([V("narration", "VOICE_CLONE")], None, False),  # the owner's own clone: no label (Help 14328491)
        ([V("narration", "TTS")], None, False),
        ([V("video", "PROCEDURAL"), V("graphics", "GRAPHIC")], None, False),
        ([V("video", "RENDER")], None, False),
        ([V("video", "STOCK_FREE_API")], None, False),
        ([V("video", "STOCK_MANUAL_IMPORT"), V("music", "STOCK_FREE_API")], None, False),
        ([V("video", "CC0_IMPORT")], None, False),
        ([V("video", "OWNER_UPLOAD")], None, False),
        ([V("video", "AI_IMAGE", style="photo")], None, True),
        ([V("video", "AI_IMAGE")], None, True),  # style unknown: treated as realistic
        ([V("video", "AI_IMAGE", style="illustration")], None, False),
        ([V("video", "AI_IMAGE", style="cartoon", depicts_real_person=True)], None, True),
        ([V("video", "RENDER"), V("narration", "TTS")], "REALISTIC", True),
        ([V("video", "RENDER"), V("narration", "VOICE_CLONE")], "NOT_REALISTIC", False),
    ],
)
def test_disclosure_fixtures(
    elements: list[dis.Element], external: dis.AiContent | None, expected: bool
) -> None:
    result = dis.assess(elements, external_ai=external)
    assert result.recommended_value is expected
    assert result.reasons and all(r.rule_ref for r in result.reasons)
    assert any(r.trigger for r in result.reasons) is expected


def test_disclosure_lists_each_kind_once_and_says_why() -> None:
    result = dis.assess(
        [V("narration", "VOICE_CLONE"), V("narration", "VOICE_CLONE"), V("video", "PROCEDURAL")]
    )
    assert [r.element for r in result.reasons] == [
        "Narration in your own cloned voice",
        "Motion graphics, charts and on-screen text drawn by TubeForge",
    ]
    clone = result.reasons[0]
    assert clone.realistic and not clone.trigger and "14328491" in clone.rule_ref
