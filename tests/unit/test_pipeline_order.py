"""Owner rule 2026-12-14: a video follows the pipeline station by station; no stage is skipped.

The project state machine is the only way a video moves, so these tests read its edges: every move
forward goes to the same station or the next one. Thumbnails & SEO sit right after Render because
the thumbnails are drawn from frames of the finished video, and the final checks need a package.
"""

from __future__ import annotations

from tubeforge.api.v1.pipeline import STATION_INDEX, STATION_OF, STATIONS
from tubeforge.orchestrator.machines import PROJECT

#: The one move that lands more than one station ahead: an external edit started from packaging is
#: cancelled back to packaging. The video already passed render and packaging before it left, and
#: keeps its final video (Phase 9 step E).
RETURNS = {("EXTERNAL_EDITING", "PACKAGING", "back_to_packaging")}


def test_every_station_is_built_up_to_upload() -> None:
    keys = [s.key for s in STATIONS]
    built = [s.key for s in STATIONS if s.built]
    assert built == keys[: keys.index("upload") + 1]  # analytics comes in Phase 13


def test_no_move_skips_a_station() -> None:
    skips = []
    for edge in PROJECT.edges:
        for source in edge.source:
            if source not in STATION_OF or edge.target not in STATION_OF:
                continue  # PAUSED / FAILED / CANCELLED keep their station (resume_to_state)
            if STATION_OF[edge.target] > STATION_OF[source] + 1 and (
                (source, edge.target, edge.event) not in RETURNS
            ):
                skips.append((source, edge.target, edge.event))
    assert skips == []


def test_thumbnails_come_right_after_render_and_before_the_final_checks() -> None:
    assert STATION_INDEX["package"] == STATION_INDEX["render"] + 1
    assert STATION_INDEX["audit"] == STATION_INDEX["package"] + 1
    into_audit = [e for e in PROJECT.edges if e.target == "QC_AUDIT"]
    assert [sorted(e.source) for e in into_audit] == [["PACKAGING"]]
    # Leaving packaging for the final checks needs three passing thumbnails and a chosen one.
    (ready,) = into_audit
    assert "package_complete" in ready.guards


def test_every_tubeforge_station_names_the_jobs_that_do_its_work() -> None:
    for s in STATIONS:
        if s.built and s.who == "TUBEFORGE" and not s.tracked_by_upload:
            assert s.jobs, s.key
