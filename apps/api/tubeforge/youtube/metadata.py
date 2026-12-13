"""The ``videos.insert`` body, built only from the approved package (YOUTUBE_API_INTEGRATION §4, §6).

Phase 12 step A. The title, description, tags, category and languages come from the SEO package the owner
approved (its hash is part of the approval, I-5). The three status fields come from the upload job row,
which holds the owner's explicit choices (ADR-0016): they are always sent, never left to YouTube's
defaults. ``publishAt`` is only sent for a private video (Y14; the preflight already refused anything else).

The limits are checked again here, at the last moment before Google sees them, so a package that
somehow passed the SEO checks with a bad field fails before any quota is spent.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from tubeforge.content import seo as rules
from tubeforge.db.models import SeoPackage, UploadJob

#: YouTube's "People & Blogs", used only when the package has no category.
DEFAULT_CATEGORY = "22"


class MetadataError(ValueError):
    """The approved package cannot be sent as it is (INVALID_REQUEST before any call)."""


def rfc3339(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def status_body(job: UploadJob) -> dict[str, Any]:
    """The ``status`` part: the three explicit fields, and the publish time for a scheduled video."""
    for name in ("privacy_status", "made_for_kids", "contains_synthetic_media"):
        if getattr(job, name) is None:  # I-6, checked again here
            raise MetadataError(f"{name} was not chosen")
    status: dict[str, Any] = {
        "privacyStatus": job.privacy_status,
        "selfDeclaredMadeForKids": job.made_for_kids,
        "containsSyntheticMedia": job.contains_synthetic_media,
    }
    if job.publish_at is not None:
        if job.privacy_status != "private":
            raise MetadataError("a publish time needs a private video")
        status["publishAt"] = rfc3339(job.publish_at)
    return status


def video_body(job: UploadJob, seo: SeoPackage) -> dict[str, Any]:
    """``snippet`` + ``status`` for ``videos.insert`` (part=snippet,status)."""
    title = (seo.selected_title or "").strip()
    if not title:
        raise MetadataError("the package has no chosen title")
    if len(title) > rules.TITLE_MAX:
        raise MetadataError(f"the title is longer than {rules.TITLE_MAX} characters")
    if rules.byte_len(seo.description) > rules.DESCRIPTION_MAX_BYTES:
        raise MetadataError(f"the description is longer than {rules.DESCRIPTION_MAX_BYTES} bytes")
    tags = [t for t in (seo.tags or []) if t.strip()]
    if rules.tags_length(tags) > rules.TAGS_MAX_CHARS:
        raise MetadataError(f"the tags are longer than {rules.TAGS_MAX_CHARS} characters")
    for name, text in (("title", title), ("description", seo.description), ("tags", " ".join(tags))):
        if "<" in text or ">" in text:
            raise MetadataError(f"the {name} contains < or >, which YouTube refuses")
    snippet: dict[str, Any] = {
        "title": title,
        "description": seo.description,
        "categoryId": seo.category_id or DEFAULT_CATEGORY,
        "defaultLanguage": seo.default_language,
        "defaultAudioLanguage": seo.default_audio_language,
    }
    if tags:
        snippet["tags"] = tags
    return {"snippet": snippet, "status": status_body(job)}
