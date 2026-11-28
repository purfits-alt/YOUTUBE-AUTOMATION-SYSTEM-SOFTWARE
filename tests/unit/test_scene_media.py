"""Scenes from the owner's own photos and clips (Phase 8 step D3)."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from tubeforge_media import channel_art as ca
from tubeforge_media import scene_media as sm


def photo(w: int = 1200, h: int = 800) -> bytes:
    img = Image.new("RGB", (w, h), "#3A7D44")
    for x in range(0, w, 50):
        img.paste((200, 180, 60), (x, 0, x + 10, h))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()


BRAND = ca.brand_from({}, "Calm Science", None)


@pytest.mark.parametrize("fmt", ["LONG", "SHORT"])
@pytest.mark.parametrize("template_id", sm.MEDIA_TEMPLATES)
def test_every_media_template_draws_the_owner_picture(template_id: str, fmt: str) -> None:
    pic = sm.decode_image(photo())
    frame = sm.render(template_id, pic, BRAND, fmt, caption="Morning in the valley")
    assert frame.image.size == sm.SIZES[fmt]
    assert frame.text_contrast >= ca.MIN_CONTRAST and frame.text_boxes
    w, h = frame.image.size
    assert all(0 <= x0 <= x1 <= w and 0 <= y0 <= y1 <= h for x0, y0, x1, y1 in frame.text_boxes)
    green = frame.image.getpixel((w // 2, h // 3))
    assert isinstance(green, tuple) and (green[1] > green[0] or green[0] > 150)  # the photo is in the frame


def test_clip_without_ffmpeg_gets_a_card_and_bad_files_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sm, "ffmpeg", lambda: None)
    assert sm.video_frame(b"\x00\x00\x00\x18ftypmp42....") is None
    card = sm.render("owner_cam_frame", None, BRAND, "LONG", caption="My workshop")
    assert card.text_boxes and card.text_contrast >= ca.MIN_CONTRAST
    with pytest.raises(sm.MediaError, match="could not be read"):
        sm.decode_image(b"\xff\xd8\xffnot really a jpeg")
    with pytest.raises(sm.MediaError, match="not a media template"):
        sm.render("kinetic_title", None, BRAND, "LONG")
    assert sm.sniff(photo()) == "image/jpeg"
    assert (
        sm.sniff(b"\x00\x00\x00\x18ftypmp42") == "video/mp4"
        and sm.sniff(b"\x00\x00\x00\x14ftypqt  ") == "video/quicktime"
    )
    assert sm.sniff(b"\x1aE\xdf\xa3webm") == "video/webm" and sm.sniff(b"GIF89a") is None
