"""AI-disclosure assessment: should ``containsSyntheticMedia`` be true? (THUMBNAIL_SEO_SPEC §3, F4/Y7).

Decided in code from what is really in the final video, not by a model: every element is listed with
whether it is *realistic* synthetic or altered content and whether that needs the label. YouTube asks
for the label only for realistic content that could be mistaken for real: a real person made to say
or do something, real events or places altered, a realistic scene that did not happen. The owner's own
voice clone, text-to-speech, animation, motion graphics, charts, colour filters and real stock footage
do not need it (YouTube Help 14328491). The owner confirms or changes the value before upload.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

HELP = "YouTube Help 14328491"
AiContent = Literal["NONE", "NOT_REALISTIC", "REALISTIC"]
NON_REALISTIC_STYLES = {
    "illustration",
    "cartoon",
    "anime",
    "flat",
    "drawing",
    "painting",
    "3d_cartoon",
    "icon",
}


@dataclass(frozen=True)
class Reason:
    element: str
    realistic: bool  # realistic synthetic or altered content
    trigger: bool  # needs the label
    rule_ref: str


@dataclass(frozen=True)
class Assessment:
    recommended_value: bool
    reasons: list[Reason] = field(default_factory=list)

    def reasons_json(self) -> list[dict[str, Any]]:
        return [asdict(r) for r in self.reasons]


@dataclass(frozen=True)
class Element:
    """One thing found in the final video: where it came from and how it was made."""

    lane: Literal["video", "narration", "music", "graphics"]
    origin: str  # media_assets.origin, or GRAPHIC for an overlay template
    style: str | None = None  # AI pictures: the style asked for (illustration, photo, …)
    depicts_real_person: bool = False


def _reason(e: Element) -> Reason:
    o = e.origin
    if e.lane == "narration":
        if o == "VOICE_CLONE":
            return Reason("Narration in your own cloned voice", True, False,
                          f"{HELP}: cloning one's own voice for voice-overs needs no label")  # fmt: skip
        if o == "TTS":
            return Reason("Narration by a text-to-speech voice", False, False,
                          f"{HELP}: a generic synthetic voice that depicts no real person")  # fmt: skip
        return Reason("Narration recorded in your own voice", False, False, "Not synthetic")
    if e.lane == "music":
        return Reason("Background music", False, False, "Music is not realistic altered footage")
    if e.lane == "graphics" or o in ("PROCEDURAL", "RENDER"):
        return Reason("Motion graphics, charts and on-screen text drawn by TubeForge", False, False,
                      f"{HELP}: clearly unrealistic or animated content")  # fmt: skip
    if o == "AI_IMAGE":
        style = (e.style or "").lower()
        if style in NON_REALISTIC_STYLES and not e.depicts_real_person:
            return Reason(f"AI picture in a {style} style", False, False,
                          f"{HELP}: clearly unrealistic or animated content")  # fmt: skip
        return Reason("Realistic AI picture", True, True,
                      f"{HELP}: a realistic scene that did not happen, "
                          "or a real person, place or event")  # fmt: skip
    if o in ("STOCK_FREE_API", "STOCK_PAID_API", "STOCK_MANUAL_IMPORT", "CC0_IMPORT"):
        return Reason("Licensed stock footage or photos, not altered", False, False,
                      "Real footage used as it is")  # fmt: skip
    if o in ("OWNER_UPLOAD", "OWNER_RECORDING"):
        return Reason("Your own footage or photos", False, False, "Real footage used as it is")
    return Reason(f"Other file ({o.lower()})", False, False, "Not synthetic")


def assess(
    elements: Iterable[Element], *, external_ai: AiContent | None = None, ai_note: str = ""
) -> Assessment:
    """The recommended value and one reason per kind of element (duplicates folded)."""
    reasons: list[Reason] = []
    seen: set[str] = set()
    for e in elements:
        r = _reason(e)
        if r.element not in seen:
            seen.add(r.element)
            reasons.append(r)
    if external_ai == "REALISTIC":
        note = f" ({ai_note[:120]})" if ai_note else ""
        reasons.append(Reason(f"Realistic AI content added in another app{note}", True, True,
                              "Your declaration when the edited video came back"))  # fmt: skip
    elif external_ai == "NOT_REALISTIC":
        reasons.append(Reason("Unrealistic AI effects added in another app", False, False,
                              f"{HELP}: clearly unrealistic content; your declaration"))  # fmt: skip
    return Assessment(recommended_value=any(r.trigger for r in reasons), reasons=reasons)
