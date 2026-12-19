"""Related free stock photos for a channel's logo and banner (owner request 2026-12-19, ADR-0046).

The search words come from what the channel is about: the approved blueprint's niche and content
pillars, then the main words of its positioning, then the channel's name. Every connected free site
is asked, most related first (:mod:`stock_match`, the same rule as the video scenes, ADR-0045).

Only photos whose licence needs **no credit line** are used (Pexels, Pixabay, Unsplash, NASA, CC0 and
public-domain Wikimedia/Openverse files): a channel banner has nowhere to show a credit. Each photo is
stored with its own rights record before it is drawn on. No connected site, or nothing related, means
the art is drawn without a photo, as before.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session
from tubeforge_media import scene_media
from tubeforge_media.channel_art import ArtError, Picture, TextBox, generate_channel_art, make_designed_banner

from tubeforge import progress, stock
from tubeforge.assets import Rights, add_asset
from tubeforge.db.models import Channel, ChannelArt
from tubeforge.logging import get_logger
from tubeforge.research.net import FetchBlockedError
from tubeforge.secrets import SecretBox
from tubeforge_agents import stock_match
from tubeforge_agents.stock_media import STOP, TERMS_CHECKED, Found, _find, ready_providers

log = get_logger(__name__)

#: Words that say nothing about what a picture should show.
GENERIC = {"channel", "official", "tv", "studio", "studios", "media", "show", "hub", "daily", "the",
           "own", "your", "you", "our", "my", "every", "real"}  # fmt: skip
MAX_TRIES = 6  # results looked at per photo (a result that needs a credit is passed over)


def brand_terms(blueprint: dict[str, Any], name: str) -> list[str]:
    """Search phrases, strongest first: the niche, each pillar, the positioning's main words, the name."""
    niche = blueprint.get("niche") or {}
    out: list[str] = []
    if isinstance(niche, dict) and niche.get("name"):
        out.append(str(niche["name"]))
    out += [str(p["name"]) for p in blueprint.get("pillars", []) if isinstance(p, dict) and p.get("name")]
    positioning = _words(str(blueprint.get("positioning") or blueprint.get("description") or ""), 4)
    if positioning:
        out.append(positioning)
    named = _words(re.sub(r"([a-z])([A-Z])", r"\1 \2", name), 3)
    if named:
        out.append(named)
    seen: set[str] = set()
    terms = []
    for t in out:
        key = " ".join(t.lower().split())
        if key and key not in seen:
            seen.add(key)
            terms.append(" ".join(t.split())[:80])
    return terms[:6]


def _words(text: str, limit: int) -> str:
    words = [
        w
        for w in re.findall(r"[A-Za-z][A-Za-z'-]+", text)
        if w.lower() not in STOP and w.lower() not in GENERIC and len(w) > 1
    ]
    return " ".join(words[:limit])


def find_pictures(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    channel_id: uuid.UUID,
    blueprint: dict[str, Any],
    name: str,
    *,
    want: int = 2,
    http_for: Callable[[stock.Provider], stock.StockHttp] | None = None,
) -> tuple[list[Picture], str]:
    """Up to ``want`` related photos, each from a different search phrase where possible, stored with
    their rights. Returns the photos and a short note for the owner."""
    providers = [(p, k) for p, k in ready_providers(db, box) if "photo" in p.kinds]
    if not providers:
        return [], "No free stock site is connected, so the art is drawn without a photo."
    terms = brand_terms(blueprint, name)
    if not terms:
        return [], "No words to search for, so the art is drawn without a photo."
    clients: dict[str, stock.StockHttp] = {}

    def client(p: stock.Provider) -> stock.StockHttp:
        if p.name not in clients:
            clients[p.name] = http_for(p) if http_for else stock.StockHttp(p.hosts)
        return clients[p.name]

    look = stock.Look(orientation="landscape", quality=True)
    used: set[tuple[str, str]] = set()
    blocked: set[str] = set()
    errors: list[str] = []
    pictures: list[Picture] = []
    context = [w for t in terms for w in t.lower().split()]
    try:
        remaining = list(terms)
        while remaining and len(pictures) < want:
            picked = None
            for _ in range(MAX_TRIES):
                found = _find(
                    db, providers, client, remaining, ("photo",), look, used, context, blocked, errors
                )
                if found is None:
                    break
                used.add((found.provider.name, found.item.id))
                if found.item.credit_required:
                    continue  # a banner cannot show a credit line
                picked = found
                break
            if picked is None:
                break
            try:
                pictures.append(_store(db, data_dir, channel_id, picked.provider, client, picked))
            except (stock.StockError, FetchBlockedError, scene_media.MediaError) as exc:
                errors.append(str(exc))
            # The next photo comes from the next phrase, so the two banners show different things.
            remaining = [t for t in remaining if t != picked.term] or remaining
    finally:
        for c in clients.values():
            c.close()
    if pictures:
        return pictures, f"Photo: {pictures[0].credit} (searched “{pictures[0].term}”)."
    why = f" ({errors[-1]})" if errors else ""
    return [], f"No related photo without a credit requirement was found{why}; the art is drawn."


def _store(
    db: Session,
    data_dir: Path,
    channel_id: uuid.UUID,
    provider: stock.Provider,
    client: Callable[[stock.Provider], stock.StockHttp],
    found: Any,
    chosen_by: str = "TubeForge (channel art photo, owner request 2026-12-19)",
) -> Picture:
    item: stock.StockItem = found.item
    mime, data = stock.download(client(provider), item, found.key)
    if scene_media.sniff(data) not in scene_media.IMAGE_TYPES:
        raise scene_media.MediaError(f"{provider.label} sent a file that is not a picture.")
    image = scene_media.decode_image(data)  # safe decoding before anything stores it
    terms = provider.terms
    licence = item.licence or terms.licence_name
    asset = add_asset(
        db, data_dir, data, mime_type=scene_media.sniff(data) or mime, kind="IMAGE", origin="STOCK_FREE_API",
        rights=Rights(
            basis="STOCK_FREE_LICENCE", licence_name=licence,
            licence_url=item.licence_url or terms.licence_url, commercial_use_allowed=True,
            attribution_required=False, attribution_text=item.credit(),
            source_provider=provider.label, source_url=item.page_url or None, source_asset_id=item.id,
            lineage={"use": "channel art", "provider": provider.code, "author": item.author,
                     "author_url": item.author_url, "search": found.term,
                     "matched": f"{found.fit.found} of {found.fit.of} words" if found.fit.of else "you",
                     "chosen_by": chosen_by,
                     "api_terms": terms.api_terms_url, "terms_checked": TERMS_CHECKED,
                     "fetched_at": datetime.now(UTC).isoformat(), "content_type": mime},
        ),
        created_by=("SYSTEM", "tubeforge_agents.brand_pictures"), channel_id=channel_id,
        width=image.width, height=image.height,
    )  # fmt: skip
    return Picture(
        image=image,
        asset_id=asset.id,
        credit=item.credit(),
        licence=licence,
        provider=provider.label,
        term=found.term,
    )


def draw_channel_art(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    channel_id: uuid.UUID,
    *,
    tagline: str | None = None,
    colours: list[str] | None = None,
    http_for: Callable[[stock.Provider], stock.StockHttp] | None = None,
) -> tuple[list[ChannelArt], str]:
    """The ``media.channel_art`` job: look for related photos, then draw 3 logos and 3 banners.
    A photo is a bonus: when the sites cannot be asked the art is still drawn."""
    from tubeforge_agents.discovery import channel_blueprint

    strategy = channel_blueprint(db, channel_id)
    progress.report(2, "Looking for a related photo on the connected free sites")
    try:
        with db.begin_nested():
            pictures, note = find_pictures(
                db,
                box,
                data_dir,
                channel_id,
                strategy.blueprint if strategy else {},
                db.get_one(Channel, channel_id).name,
                http_for=http_for,
            )
    except Exception as exc:  # never stop the drawing for a photo
        log.warning("channel_art.photo_failed", channel_id=str(channel_id), error=str(exc))
        pictures, note = [], "The free sites could not be asked; the art is drawn without a photo."
    rows = generate_channel_art(db, data_dir, channel_id, tagline=tagline, colours=colours, pictures=pictures)
    return rows, note


def design_banner(
    db: Session,
    box: SecretBox,
    data_dir: Path,
    channel_id: uuid.UUID,
    provider_name: str,
    item_id: str,
    layout: str,
    boxes: list[TextBox],
    align: str = "centre",
    *,
    user_id: str,
    http: stock.StockHttp | None = None,
) -> ChannelArt:
    """The ``media.banner_design`` job: the ONE photo the owner picked on a free site (the same
    search as the images module), stored with its rights, then their banner drawn on it."""
    provider = stock.provider_for(provider_name)
    try:
        key = stock.ready_key(db, box, provider)
    except stock.StockError as exc:
        raise ArtError(exc.message) from exc
    client = http or stock.StockHttp(provider.hosts)
    try:
        progress.report(10, f"Asking {provider.label} for the photo you picked")
        try:
            item = stock.item(db, client, provider, key, "photo", item_id)
        except (stock.StockError, FetchBlockedError) as exc:
            raise ArtError(str(exc)) from exc
        if item.credit_required:
            raise ArtError(
                f"This photo's licence ({item.licence or provider.terms.licence_name}) asks for a credit "
                "line, which a banner cannot show. Pick a photo from a site without that rule "
                "(Pexels, Pixabay, Unsplash, NASA) or a CC0 / public-domain one."
            )
        if not item.download_url:
            raise ArtError(f"{provider.label} has no download for this photo; pick another.")
        progress.report(30, f"Downloading the photo from {provider.label}")
        found = Found(provider, key, "photo", item, "", stock_match.Match(1.0, 0, 0, 0))
        try:
            pic = _store(db, data_dir, channel_id, provider, lambda _p: client, found, chosen_by=user_id)
        except (stock.StockError, FetchBlockedError, scene_media.MediaError) as exc:
            raise ArtError(str(exc)) from exc
    finally:
        if http is None:
            client.close()
    return make_designed_banner(db, data_dir, channel_id, pic, layout, boxes, align)
