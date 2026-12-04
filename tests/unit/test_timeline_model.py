"""Timeline JSON v1 (Phase 9 step A): layout, structure checks, edit operations, content hash."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tubeforge.content import timeline as tlm

ROOT = Path(__file__).resolve().parents[2]
A = uuid.UUID(int=1)


def cut(speech: list[float], *, fmt: str = "LONG", music: bool = True) -> tlm.Timeline:
    """A timeline like A16 makes: one picture + one narration per scene, dissolves after scene 1."""
    tl = tlm.empty("LONG" if fmt == "LONG" else "SHORT")
    video, narr = [], []
    for i, s in enumerate(speech, start=1):
        trans = tlm.TransitionIn(type="cut") if i == 1 else tlm.TransitionIn(type="dissolve", duration_s=0.4)
        length = trans.duration_s + tlm.LEAD_S + s + tlm.TAIL_S
        video.append(
            tlm.VideoClip(
                id=f"s{i}",
                scene_id=f"sc{i}",
                asset_id=A,
                still=True,
                out_s=length,
                duration_s=length,
                effects=tlm.ken_burns("zoom_in"),
                transition_in=trans,
            )
        )
        narr.append(tlm.AudioClip(id=f"n{i}", scene_id=f"sc{i}", asset_id=A, out_s=s, duration_s=s))
    bed = [tlm.AudioClip(id="m1", asset_id=A, out_s=30, duration_s=30, gain_db=-18, duck_under="narration")]
    tracks = (
        tl.video.model_copy(update={"clips": video}),
        tl.overlay,
        tl.narration.model_copy(update={"clips": narr}),
        tl.music.model_copy(update={"clips": bed if music else []}),
        tl.captions,
    )
    return tlm.relayout(tl.model_copy(update={"tracks": tracks}))


def test_layout_puts_scenes_back_to_back_with_transitions_overlapping() -> None:
    tl = cut([3.0, 2.0, 4.0])
    starts = [c.start_s for c in tl.video.clips]
    assert starts == [0.0, 3.4, 6.2]  # scene 1 lasts 0.3 + 3.0 + 0.5; the dissolve overlaps 0.4 s
    assert [n.start_s for n in tl.narration.clips] == [0.3, 4.1, 6.9]
    assert tl.duration_s == pytest.approx(6.2 + 0.4 + 0.3 + 4.0 + 0.5)
    assert tl.music.clips[0].duration_s == tl.duration_s  # the bed runs under the whole video
    assert tlm.check_structure(tl) == []


def test_meta_is_not_part_of_the_hash_but_every_edit_is() -> None:
    tl = cut([3.0, 2.0])
    noted = tl.model_copy(update={"meta": tlm.Meta(made_by="A16", note="hello")})
    assert tlm.content_sha256(tl) == tlm.content_sha256(noted)
    shorter = tlm.apply_ops(tl, tlm.parse_ops([{"op": "set_pause_after", "clip_id": "s1", "pause_s": 0.1}]))
    assert tlm.content_sha256(shorter) != tlm.content_sha256(tl)
    assert tlm.parse(json.loads(json.dumps(tl.dump()))) == tl  # round trip through JSON


def test_trim_the_intro_shortens_its_pause_but_never_cuts_the_narration() -> None:
    tl = cut([3.0, 2.0])
    trimmed = tlm.apply_ops(tl, tlm.parse_ops([{"op": "set_pause_after", "clip_id": "s1", "pause_s": 0.1}]))
    assert trimmed.video.clips[0].duration_s == pytest.approx(0.3 + 3.0 + 0.1)
    assert trimmed.duration_s == pytest.approx(tl.duration_s - 0.4)
    with pytest.raises(tlm.EditError, match=r"at least 3\.4 s"):
        tlm.apply_ops(tl, tlm.parse_ops([{"op": "set_duration", "clip_id": "s1", "duration_s": 2.0}]))
    assert tlm.check_structure(trimmed) == []


def test_remove_move_transition_motion_gain_music_and_overlay() -> None:
    tl = cut([3.0, 2.0, 4.0])
    ops = tlm.parse_ops([
        {"op": "move_scene", "clip_id": "s3", "to_position": 1},
        {"op": "remove_scene", "clip_id": "s2"},
        {"op": "set_transition", "clip_id": "s1", "type": "slideleft", "duration_s": 0.8},
        {"op": "set_motion", "clip_id": "s3", "motion": "pan_left"},
        {"op": "set_gain", "clip_id": "n1", "gain_db": -3},
        {"op": "set_music", "gain_db": -22, "duck_db": -14},
        {"op": "set_overlay_text", "clip_id": "s1", "text": "Late dinners"},
    ])  # fmt: skip
    out = tlm.apply_ops(tl, ops)
    assert [c.id for c in out.video.clips] == ["s3", "s1"]
    assert out.video.clips[0].transition_in.type == "cut"  # the first scene never has a transition
    assert (
        out.video.clips[1].transition_in.type == "slideleft"
        and out.video.clips[1].duration_s >= 0.8 + 0.3 + 3.0
    )
    assert out.video.clips[0].effects[0].motion == "pan_left"
    assert [n.id for n in out.narration.clips] == ["n3", "n1"] and out.narration.clips[1].gain_db == -3
    assert (out.music.clips[0].gain_db, out.music.clips[0].duck_db) == (-22, -14)
    assert out.overlay.clips[0].params == {"text": "Late dinners"} and out.overlay.clips[0].scene_id == "sc1"
    assert tlm.check_structure(out) == []
    with pytest.raises(tlm.EditError, match="first scene"):
        tlm.apply_ops(out, tlm.parse_ops([{"op": "set_transition", "clip_id": "s3", "type": "fade"}]))
    with pytest.raises(tlm.EditError, match="not valid"):
        tlm.parse_ops([{"op": "delete_everything"}])
    with pytest.raises(tlm.EditError, match="no scene clip"):
        tlm.apply_ops(out, tlm.parse_ops([{"op": "remove_scene", "clip_id": "s9"}]))


def test_structure_checks_catch_overlaps_cut_narration_and_long_shorts() -> None:
    tl = cut([3.0, 2.0])
    bad = tl.model_copy(
        update={"tracks": (tl.video.model_copy(update={"clips": [
            tl.video.clips[0].model_copy(update={"duration_s": 1.0}), tl.video.clips[1]]}), *tl.tracks[1:])}
    )  # fmt: skip
    codes = {p.code for p in tlm.check_structure(bad)}
    assert {"NARRATION_CUT", "GAP"} <= codes
    long_short = cut([60.0, 60.0, 61.0], fmt="SHORT")
    assert "TOO_LONG" in {p.code for p in tlm.check_structure(long_short)}
    assert tlm.check_structure(cut([60.0, 60.0], fmt="SHORT")) == []


@settings(max_examples=60, deadline=None)
@given(
    speech=st.lists(st.floats(min_value=0.5, max_value=30), min_size=1, max_size=12),
    pauses=st.lists(st.floats(min_value=0.1, max_value=3), min_size=1, max_size=12),
)
def test_any_pause_edits_keep_the_timeline_valid(speech: list[float], pauses: list[float]) -> None:
    tl = cut(speech)
    ops = [
        {"op": "set_pause_after", "clip_id": f"s{(i % len(speech)) + 1}", "pause_s": round(p, 3)}
        for i, p in enumerate(pauses)
    ]
    out = tlm.apply_ops(tl, tlm.parse_ops(ops))
    assert tlm.check_structure(out) == []
    assert tlm.apply_ops(tl, tlm.parse_ops(ops)) == out  # deterministic


def test_the_shared_json_schema_is_current() -> None:
    path = ROOT / "packages" / "shared" / "schemas" / "timeline.json"
    expected = tlm.json_schema()
    assert json.loads(path.read_text(encoding="utf-8")) == expected, (
        "Run: uv run python tools/gen_timeline_schema.py"
    )
