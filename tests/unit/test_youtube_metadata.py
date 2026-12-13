"""Phase 12: the videos.insert body comes only from the approved package; privacy is never implicit."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tubeforge.db.models import SeoPackage, UploadJob
from tubeforge.youtube import metadata
from tubeforge.youtube.uploads import iso_seconds


def _job(**kw: Any) -> UploadJob:
    values: dict[str, Any] = {
        "privacy_status": "private", "made_for_kids": False, "contains_synthetic_media": True,
        "publish_at": None, "is_test": False,
    }  # fmt: skip
    return UploadJob(**{**values, **kw})


def _seo(**kw: Any) -> SeoPackage:
    values: dict[str, Any] = {
        "selected_title": "How late meals change deep sleep", "description": "Line one.\n\nSources: …",
        "tags": ["sleep", "deep sleep"], "category_id": "27", "default_language": "en",
        "default_audio_language": "en",
    }  # fmt: skip
    return SeoPackage(**{**values, **kw})


def test_the_body_is_the_approved_package_with_every_status_field_explicit() -> None:
    when = datetime(2026, 12, 20, 13, 0, tzinfo=UTC)
    body = metadata.video_body(_job(publish_at=when), _seo())
    assert body["snippet"] == {
        "title": "How late meals change deep sleep", "description": "Line one.\n\nSources: …",
        "categoryId": "27", "defaultLanguage": "en", "defaultAudioLanguage": "en",
        "tags": ["sleep", "deep sleep"],
    }  # fmt: skip
    assert body["status"] == {
        "privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True,
        "publishAt": "2026-12-20T13:00:00Z",
    }  # fmt: skip
    assert "publishAt" not in metadata.video_body(_job(), _seo())["status"]


@pytest.mark.parametrize("field", ["privacy_status", "made_for_kids", "contains_synthetic_media"])
def test_implicit_status_fields_are_impossible(field: str) -> None:
    with pytest.raises(metadata.MetadataError):
        metadata.status_body(_job(**{field: None}))


def test_a_publish_time_needs_a_private_video_and_limits_are_checked_again() -> None:
    with pytest.raises(metadata.MetadataError, match="private"):
        metadata.status_body(_job(privacy_status="public", publish_at=datetime.now(UTC) + timedelta(days=1)))
    bad = [
        _seo(selected_title=""),
        _seo(selected_title="x" * 101),
        _seo(description="é" * 2501),
        _seo(tags=["t" * 99] * 6),
        _seo(selected_title="Sleep <better>"),
    ]
    for seo in bad:
        with pytest.raises(metadata.MetadataError):
            metadata.video_body(_job(), seo)
    assert metadata.video_body(_job(), _seo(category_id=None, tags=[]))["snippet"]["categoryId"] == "22"


def test_youtube_durations() -> None:
    assert iso_seconds("PT6M30S") == 390
    assert iso_seconds("PT1H2M3.5S") == 3723.5
    assert iso_seconds("P1DT1S") == 86401
    assert iso_seconds("PT") is None and iso_seconds("") is None and iso_seconds("6:30") is None
