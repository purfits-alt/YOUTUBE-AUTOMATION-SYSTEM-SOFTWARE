"""Scenes from the owner's own (or licensed) photos and clips (Phase 8 step D3).

The 4 media templates of the registry — ``ken_burns_photo``, ``owner_cam_frame``,
``screen_recording_frame``, ``map_highlight`` — get their keyframe from a file the owner added with a
rights record. Photos are decoded safely (pixel limit, verify). For a video clip the keyframe is a
frame from 1 s in, taken with ffmpeg when it is installed (Phase 9 needs it anyway); without ffmpeg
the scene shows a branded "your clip" card until then. The motion (pan, zoom, the clip itself) is
added by the renderer in Phase 9.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field

from tubeforge_media.channel_art import Brand, fit, text_colour
from tubeforge_media.templates import REGISTRY, SIZES, Frame

MAX_PIXELS = 60_000_000
MEDIA_TEMPLATES = tuple(t.id for t in REGISTRY.values() if t.needs_media)
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
VIDEO_TYPES = {"video/mp4", "video/webm", "video/quicktime"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 150 * 1024 * 1024


class MediaError(ValueError):
    """The file cannot be used (the message is shown to the owner)."""


class MediaParams(BaseModel):
    media_asset_id: str = Field(min_length=36, max_length=36)
    caption: str = Field(default="", max_length=80)


def sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp":
        return "video/quicktime" if data[8:10] == b"qt" else "video/mp4"
    if data[:4] == b"\x1aE\xdf\xa3":
        return "video/webm"
    return None


def decode_image(data: bytes) -> Image.Image:
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(data))
        img.load()
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise MediaError("The picture could not be read. Use a PNG, JPEG or WebP file.") from exc
    return ImageOps.exif_transpose(img).convert("RGB")


def ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def video_frame(data: bytes, suffix: str = ".mp4") -> Image.Image | None:
    """A frame from 1 s into the clip (None without ffmpeg)."""
    exe = ffmpeg()
    if exe is None:
        return None
    with tempfile.TemporaryDirectory(prefix="tubeforge-clip-") as tmp:
        src, out = Path(tmp) / f"clip{suffix}", Path(tmp) / "frame.png"
        src.write_bytes(data)
        argv = [exe, "-v", "error", "-ss", "1", "-i", str(src), "-frames:v", "1", "-y", str(out)]
        done = subprocess.run(argv, capture_output=True, timeout=120, check=False)  # noqa: S603 - argv list
        if done.returncode != 0 or not out.is_file():
            return None
        return decode_image(out.read_bytes())


def _cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.fit(img, size, Image.Resampling.LANCZOS, centering=(0.5, 0.45))


def _caption(canvas: Image.Image, brand: Brand, text: str, boxes: list[tuple[int, int, int, int]]) -> float:
    """A caption strip at the bottom; returns its text contrast."""
    w, h = canvas.size
    strip_h = int(h * (0.12 if w > h else 0.09))
    d = ImageDraw.Draw(canvas)
    d.rectangle((0, h - strip_h, w, h), fill=brand.dark)
    ink, ratio = text_colour(brand.dark, prefer=brand.light)
    f = fit(text, "bold", int(w * 0.86), int(strip_h * 0.6), int(strip_h * 0.5))
    xy = (w / 2, h - strip_h / 2)
    d.text(xy, text, font=f, fill=ink, anchor="mm")
    box = d.textbbox(xy, text, font=f, anchor="mm")
    boxes.append((int(box[0]), int(box[1]), int(box[2]), int(box[3])))
    return ratio


def render(template_id: str, picture: Image.Image | None, brand: Brand, fmt: str, caption: str = "") -> Frame:
    """The keyframe of a media scene."""
    if template_id not in MEDIA_TEMPLATES:
        raise MediaError(f"{template_id!r} is not a media template.")
    size = SIZES.get(fmt, SIZES["LONG"])
    w, h = size
    canvas = Image.new("RGB", size, brand.dark)
    boxes: list[tuple[int, int, int, int]] = []
    ratio = 21.0
    d = ImageDraw.Draw(canvas)
    if picture is None:  # a clip without ffmpeg yet
        ink, ratio = text_colour(brand.dark, prefer=brand.light)
        label = caption or "Your clip"
        f = fit(label, "bold", int(w * 0.8), int(h * 0.2), int(h * 0.12))
        d.text((w / 2, h / 2), label, font=f, fill=ink, anchor="mm")
        box = d.textbbox((w / 2, h / 2), label, font=f, anchor="mm")
        return Frame(canvas, [(int(box[0]), int(box[1]), int(box[2]), int(box[3]))], ratio)
    if template_id in ("ken_burns_photo", "map_highlight"):
        canvas.paste(_cover(picture, size), (0, 0))
        if template_id == "map_highlight":
            r = int(min(w, h) * 0.12)
            d.ellipse(
                (w / 2 - r, h * 0.45 - r, w / 2 + r, h * 0.45 + r),
                outline=brand.accent,
                width=max(6, r // 10),
            )
    else:
        pad = int(min(w, h) * 0.07)
        inner = (pad, pad, w - pad, h - pad - (int(h * 0.12) if caption else 0))
        if template_id == "screen_recording_frame":
            bar = int(min(w, h) * 0.05)
            d.rounded_rectangle(inner, radius=bar // 2, fill=brand.light)
            for i, colour in enumerate(("#E5484D", "#F5A524", "#30A46C")):
                cx = inner[0] + bar * (0.8 + i * 0.8)
                d.ellipse(
                    (cx - bar * 0.25, inner[1] + bar * 0.25, cx + bar * 0.25, inner[1] + bar * 0.75),
                    fill=colour,
                )
            area = (inner[0] + 4, inner[1] + bar, inner[2] - 4, inner[3] - 4)
        else:  # owner_cam_frame
            d.rounded_rectangle(inner, radius=pad // 2, fill=brand.accent)
            area = (inner[0] + 10, inner[1] + 10, inner[2] - 10, inner[3] - 10)
        shot = ImageOps.contain(picture, (area[2] - area[0], area[3] - area[1]), Image.Resampling.LANCZOS)
        canvas.paste(
            shot,
            (
                area[0] + (area[2] - area[0] - shot.width) // 2,
                area[1] + (area[3] - area[1] - shot.height) // 2,
            ),
        )
    if caption:
        ratio = _caption(canvas, brand, caption, boxes)
    return Frame(canvas, boxes, ratio)
