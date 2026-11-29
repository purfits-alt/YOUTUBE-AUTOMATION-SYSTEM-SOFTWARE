"""One stock photo or video the owner picked, made into a scene (Phase 8 step D4, ADR-0035).

The item is read again from the provider's API by its id (the download address never comes from the
browser), that one file is downloaded, checked like the owner's own files (type, size, safe decoding),
stored with its rights record, and the scene is drawn from it with the channel's brand.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from sqlalchemy.orm import Session

from tubeforge import progress, stock
from tubeforge.assets import Rights, add_asset
from tubeforge.db.models import Scene, Storyboard, VideoProject
from tubeforge.secrets import SecretBox
from tubeforge_agents.storyboard import OWNER_EDIT_STATES, SceneEditError, attach_media

TERMS_CHECKED = "2026-11-29"


def import_for_scene(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    scene_id: uuid.UUID,
    provider_name: str,
    kind: str,
    item_id: str,
    template_id: str,
    caption: str = "",
    *,
    user_id: str,
    http: stock.StockHttp | None = None,
) -> Scene:
    from tubeforge_media import scene_media

    if kind not in ("photo", "video"):
        raise SceneEditError("Choose a photo or a video.")
    scene = db.get_one(Scene, scene_id)
    project = db.get_one(VideoProject, db.get_one(Storyboard, scene.storyboard_id).project_id)
    if project.state not in OWNER_EDIT_STATES:
        raise SceneEditError(f"Scenes cannot be changed while the project is {project.state}.")
    provider = stock.provider_for(provider_name)
    key = stock.ready_key(db, box, provider)
    own_http = http is None
    client = http or stock.StockHttp(provider.hosts)
    try:
        progress.report(10, f"Asking {provider.label} for the {kind} you picked")
        item = stock.item(db, client, provider, key, cast(stock.Kind, kind), item_id)
        progress.report(30, f"Downloading the {kind} from {provider.label}")
        mime, data = stock.download(client, item)
    finally:
        if own_http:
            client.close()
    sniffed = scene_media.sniff(data)
    allowed = scene_media.IMAGE_TYPES if kind == "photo" else {"video/mp4"}
    if sniffed not in allowed:
        raise SceneEditError(f"{provider.label} sent a file that is not a usable {kind}.")
    if kind == "photo":
        scene_media.decode_image(data)  # safe decoding before anything stores it
    terms = provider.terms
    asset = add_asset(
        db, data_dir, data, mime_type=sniffed, kind="IMAGE" if kind == "photo" else "VIDEO_CLIP",
        origin="STOCK_FREE_API",
        rights=Rights(
            basis="STOCK_FREE_LICENCE", licence_name=terms.licence_name, licence_url=terms.licence_url,
            commercial_use_allowed=True, attribution_required=False, attribution_text=item.credit(),
            source_provider=provider.label, source_url=item.page_url or None, source_asset_id=item.id,
            lineage={"use": "scene media", "scene_id": str(scene.id), "provider": provider.code,
                     "author": item.author, "author_url": item.author_url, "chosen_by": user_id,
                     "api_terms": terms.api_terms_url, "terms_checked": TERMS_CHECKED,
                     "fetched_at": datetime.now(UTC).isoformat(), "content_type": mime},
        ),
        created_by=("USER", user_id), channel_id=project.channel_id, project_id=project.id,
        width=item.download_width or item.width or None, height=item.height or None,
        duration_s=item.duration_s,
    )  # fmt: skip
    progress.report(60, f"Drawing scene {scene.position}")
    return attach_media(db, data_dir, scene.id, asset.id, template_id, caption)
