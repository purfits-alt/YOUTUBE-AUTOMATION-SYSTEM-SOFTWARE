"""Pick a sharp, well-lit frame of the owner's final video for a thumbnail (THUMBNAIL_SEO_SPEC §1.2).

FFmpeg takes a still at a few moments around the wanted time; the sharpest one that is neither nearly
black nor washed out wins. Nothing sharp enough → None (the composer uses the brand background).
"""

from __future__ import annotations

import statistics
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

from tubeforge_media.render import tools

#: Offsets (s) tried around the wanted moment.
OFFSETS = (0.0, 0.5, -0.5, 1.2, -1.2)
MIN_SHARPNESS = 25.0
DARK, BRIGHT = 0.07, 0.93


@dataclass(frozen=True)
class Frame:
    image: Image.Image
    time_s: float
    sharpness: float


def sharpness(img: Image.Image) -> float:
    """Variance of the edges of a 640-wide grey copy: higher is sharper."""
    grey = img.convert("L")
    if grey.width > 640:
        grey = grey.resize((640, max(1, round(grey.height * 640 / grey.width))), Image.Resampling.BILINEAR)
    edges = grey.filter(ImageFilter.FIND_EDGES)
    return float(ImageStat.Stat(edges).var[0])


def brightness(img: Image.Image) -> float:
    return float(ImageStat.Stat(img.convert("L")).mean[0]) / 255


def usable(img: Image.Image) -> bool:
    return DARK < brightness(img) < BRIGHT


def _grab(ff: tools.Ffmpeg, video: Path, t: float, out: Path) -> Image.Image | None:
    try:
        tools.run(
            [ff.ffmpeg, "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-y", str(out)],
            timeout_s=120,
        )
        with Image.open(out) as img:
            return img.convert("RGB")
    except (tools.RenderError, OSError):
        return None


def pick_frame(video: Path, want_s: float, duration_s: float) -> Frame | None:
    """The best frame near ``want_s`` (clamped inside the video), or None."""
    ff = tools.find()
    if ff is None or duration_s <= 0:
        return None
    candidates: list[Frame] = []
    with tempfile.TemporaryDirectory(prefix="tf-thumb-") as tmp:
        for i, off in enumerate(OFFSETS):
            t = min(max(0.05, want_s + off), max(0.05, duration_s - 0.1))
            if any(abs(c.time_s - t) < 0.2 for c in candidates):
                continue
            img = _grab(ff, video, t, Path(tmp) / f"f{i}.png")
            if img is None or not usable(img):
                continue
            candidates.append(Frame(img, round(t, 2), sharpness(img)))
    if not candidates:
        return None
    best = max(candidates, key=lambda c: c.sharpness)
    if best.sharpness < MIN_SHARPNESS and statistics.mean(c.sharpness for c in candidates) < MIN_SHARPNESS:
        return None
    return best
