"""Free stock photo and video adapters, Pexels and Pixabay (ADR-0020 path B, ADR-0035).

Both are **off by default** (registry rows ``pexels:stock`` and ``pixabay:stock``, Tier F). They only
work after the owner saves their own free API key in Providers and switches the provider on. Rules
from the providers' own API terms (checked 2026-11-29, ADR-0035):

- **Search** on the owner's request only. Each answer is cached for **24 hours** (Pixabay requires it,
  Pexels recommends it) so the same search never asks twice.
- **Download one item, chosen by the owner**, by its id. Never bulk, never automatic, never by an agent.
  The download URL is always read again from the provider's API, never taken from the browser.
- Every request goes to a fixed list of hosts per provider (https only, public addresses only, each
  redirect re-checked), with size and time limits. Search previews go through the API too, so the
  browser never contacts the provider.
- Credits: the photographer and the provider are written into the rights record. The licence allows
  commercial use; attribution is not required but is filled in and recommended.

Paid stock (Shutterstock, Adobe Stock, Storyblocks, Pond5, Getty) exists only as slots
(:data:`PAID_SLOTS`): no adapter, so they cannot be activated and nothing can be bought.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from datetime import timedelta
from typing import Any, Literal, Protocol

import httpx
from sqlalchemy.orm import Session

from tubeforge.gateway import cache
from tubeforge.research.fetcher import user_agent
from tubeforge.research.net import (
    FetchBlockedError,
    Resolver,
    check_peer,
    check_resolution,
    check_url,
    system_resolver,
)
from tubeforge.secrets import SecretBox

Kind = Literal["photo", "video"]
Orientation = Literal["landscape", "portrait"]
CACHE_TTL = timedelta(hours=24)
TIMEOUT_S = 20.0
DOWNLOAD_TIMEOUT_S = 180.0
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_PREVIEW_BYTES = 2 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024  # same limits as your own files (scene_media)
MAX_VIDEO_BYTES = 150 * 1024 * 1024
MAX_REDIRECTS = 3
PER_PAGE = 24
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
VIDEO_TYPES = ("video/mp4", "video/webm")  # WebM: Wikimedia Commons
ITEM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")  # numbers, NASA ids, Openverse UUIDs
MAX_VIDEO_WIDTH = 1920  # a 1080p file is enough for a 1080p render, and smaller to download


class StockError(Exception):
    """The provider could not give us the item (shown to the owner)."""

    def __init__(self, message: str, *, status: int = 502, code: str = "STOCK_UNAVAILABLE") -> None:
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


@dataclass(frozen=True)
class Terms:
    """What the provider's terms say, shown before the owner imports (ADR-0035)."""

    licence_name: str
    licence_url: str
    api_terms_url: str
    summary: str
    not_allowed: tuple[str, ...]
    credit_line: str  # shown under search results ("Photos provided by Pexels")
    credit_url: str


@dataclass(frozen=True)
class StockItem:
    provider: str  # 'pexels' | 'pixabay'
    kind: Kind
    id: str
    page_url: str  # the item's page on the provider's site
    author: str
    author_url: str | None
    preview_url: str  # small picture for the search grid (fetched through the API)
    width: int
    height: int
    description: str = ""
    duration_s: float | None = None
    download_url: str | None = None  # read again from the API at import time
    download_width: int | None = None
    #: The item's own licence when it differs per item (Openverse, Wikimedia: CC0, CC BY 4.0 …).
    licence: str = ""
    licence_url: str = ""
    credit_required: bool = False
    credit_text: str = ""
    track_url: str | None = None  # Unsplash: called when the photo is used (download_location)

    def credit(self) -> str:
        if self.credit_text:
            return self.credit_text
        what = "Video" if self.kind == "video" else "Photo"
        site = PROVIDERS[self.provider].label
        return f"{what} by {self.author} on {site}" if self.author else f"{what} from {site}"

    def public(self) -> dict[str, Any]:
        """Without the download URL (the browser never needs it)."""
        out = asdict(self)
        out.pop("download_url")
        out.pop("download_width")
        out.pop("track_url")
        return out


# ------------------------------------------------------------------------------------ HTTP client
class StockHttp:
    """The only HTTP client for stock providers: allowlisted hosts, public addresses, size limits."""

    def __init__(
        self,
        hosts: Iterable[str],
        *,
        transport: httpx.BaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        self._hosts = tuple(hosts)
        self._resolver = resolver
        self._http = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(TIMEOUT_S),
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": user_agent()},  # with contact details, as Wikimedia asks
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> StockHttp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def get(
        self,
        url: str,
        *,
        accept: tuple[str, ...],
        max_bytes: int,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, str | int] | None = None,
        timeout_s: float = TIMEOUT_S,
    ) -> tuple[str, bytes, httpx.Headers]:
        """(content type, body, headers) of a 200 answer; raises StockError or FetchBlockedError."""
        # Keep the URL's own query (preview sizes); only add parameters when there are some.
        request_url = str(httpx.URL(url).copy_merge_params(dict(params))) if params else url
        for _hop in range(MAX_REDIRECTS + 1):
            checked = check_url(request_url, self._hosts)
            check_resolution(checked.host, self._resolver)
            try:
                with self._http.stream(
                    "GET", checked.url, headers=dict(headers or {}), timeout=timeout_s
                ) as resp:
                    check_peer(resp)
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise StockError("The provider sent a redirect without a target.")
                        request_url = str(httpx.URL(checked.url).join(location))
                        headers = None  # never send the key to the next host
                        continue
                    if resp.status_code != 200:
                        raise _status_error(resp.status_code)
                    media = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                    if media not in accept:
                        raise StockError(f"The provider sent an unexpected file type ({media or 'none'}).")
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise StockError(_too_big(max_bytes), status=413, code="TOO_LARGE")
                    body = bytearray()
                    for chunk in resp.iter_bytes():
                        body += chunk
                        if len(body) > max_bytes:
                            raise StockError(_too_big(max_bytes), status=413, code="TOO_LARGE")
                    return media, bytes(body), resp.headers
            except httpx.TimeoutException as exc:
                raise StockError("The provider took too long to answer; try again.") from exc
            except httpx.HTTPError as exc:
                raise StockError(f"Could not reach the provider ({type(exc).__name__}).") from exc
        raise FetchBlockedError("Too many redirects (more than 3).")


def _too_big(limit: int) -> str:
    return f"The file is larger than {limit // (1024 * 1024)} MB."


def _status_error(status: int) -> StockError:
    if status in (401, 403):
        return StockError(
            "The provider refused the API key. Check the key in Providers.", status=409, code="STOCK_KEY"
        )
    if status == 404:
        return StockError("The provider no longer has this item.", status=404, code="NOT_FOUND")
    if status == 429:
        return StockError(
            "The provider's free limit is used up for now; try again later.",
            status=429,
            code="RATE_LIMITED",
        )
    if status == 400:
        return StockError(
            "The provider did not accept the search (or the key).", status=422, code="STOCK_QUERY"
        )
    return StockError(f"The provider answered HTTP {status}.")


def _json(http: StockHttp, url: str, **kw: Any) -> Any:
    _media, body, _h = http.get(url, accept=("application/json",), max_bytes=MAX_JSON_BYTES, **kw)
    try:
        return json.loads(body)
    except ValueError as exc:
        raise StockError("The provider sent an answer that could not be read.") from exc


# ------------------------------------------------------------------------------------- adapters
@dataclass(frozen=True)
class Look:
    """What results to prefer (owner request 2026-11-29: "luxury" pictures, videos first).

    ``quality`` asks the provider for its best results: Pexels large photos and Full HD videos;
    Pixabay Editor's Choice, most popular first, at least 1920 px (1280 px for videos).
    ``orientation`` follows the video format (landscape for long videos, portrait for Shorts)."""

    orientation: Orientation | None = None
    quality: bool = False
    relaxed: bool = False  # Pixabay: drop Editor's Choice when it found nothing

    def key(self) -> dict[str, Any]:
        return {"orientation": self.orientation, "quality": self.quality, "relaxed": self.relaxed}


ANY: Look = Look()


class Adapter(Protocol):
    def search(
        self, http: StockHttp, key: str, kind: Kind, query: str, page: int, look: Look = ANY
    ) -> dict[str, Any]: ...

    def item(self, http: StockHttp, key: str, kind: Kind, item_id: str) -> StockItem: ...


def _int(v: Any) -> int:
    return int(v) if isinstance(v, int | float) else 0


def _str(v: Any) -> str:
    return v if isinstance(v, str) else ""


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _https(v: Any) -> str | None:
    return v if isinstance(v, str) and v.startswith("https://") else None


class Pexels:
    """https://www.pexels.com/api/documentation/ — key in the ``Authorization`` header."""

    API = "https://api.pexels.com"

    def _photo(self, p: Mapping[str, Any]) -> StockItem:
        src = _dict(p.get("src"))
        return StockItem(
            provider="pexels", kind="photo", id=str(p.get("id", "")), page_url=_str(p.get("url")),
            author=_str(p.get("photographer")), author_url=_https(p.get("photographer_url")),
            preview_url=_str(src.get("medium") or src.get("small")), width=_int(p.get("width")),
            height=_int(p.get("height")), description=_str(p.get("alt"))[:200],
            download_url=_https(src.get("large2x") or src.get("large") or src.get("original")),
        )  # fmt: skip

    def _video(self, v: Mapping[str, Any]) -> StockItem:
        user = _dict(v.get("user"))
        files = [
            f for f in v.get("video_files") or []
            if isinstance(f, dict) and f.get("file_type") == "video/mp4" and _https(f.get("link"))
            and _int(f.get("width")) <= MAX_VIDEO_WIDTH
        ]  # fmt: skip
        best = max(files, key=lambda f: _int(f.get("width")), default=None)
        return StockItem(
            provider="pexels", kind="video", id=str(v.get("id", "")), page_url=_str(v.get("url")),
            author=_str(user.get("name")), author_url=_https(user.get("url")),
            preview_url=_str(v.get("image")), width=_int(v.get("width")), height=_int(v.get("height")),
            duration_s=float(v["duration"]) if isinstance(v.get("duration"), int | float) else None,
            download_url=_https(best.get("link")) if best else None,
            download_width=_int(best.get("width")) if best else None,
        )  # fmt: skip

    def search(
        self, http: StockHttp, key: str, kind: Kind, query: str, page: int, look: Look = ANY
    ) -> dict[str, Any]:
        path = "/v1/search" if kind == "photo" else "/videos/search"
        params: dict[str, str | int] = {"query": query, "per_page": PER_PAGE, "page": page}
        if look.orientation:
            params["orientation"] = look.orientation
        if look.quality:  # Pexels sizes: photos large = 24 MP+, videos medium = Full HD
            params["size"] = "large" if kind == "photo" else "medium"
        data = _json(http, self.API + path, headers={"Authorization": key}, params=params)
        rows = data.get("photos" if kind == "photo" else "videos") or []
        items = [self._photo(r) if kind == "photo" else self._video(r) for r in rows if isinstance(r, dict)]
        return {"total": _int(data.get("total_results")), "items": [i.public() for i in items]}

    def item(self, http: StockHttp, key: str, kind: Kind, item_id: str) -> StockItem:
        path = f"/v1/photos/{item_id}" if kind == "photo" else f"/videos/videos/{item_id}"
        data = _json(http, self.API + path, headers={"Authorization": key})
        if not isinstance(data, dict):
            raise StockError("The provider sent an answer that could not be read.")
        return self._photo(data) if kind == "photo" else self._video(data)


class Pixabay:
    """https://pixabay.com/api/docs/ — key as the ``key`` query parameter; safe search always on."""

    API = "https://pixabay.com/api/"

    def _photo(self, h: Mapping[str, Any]) -> StockItem:
        return StockItem(
            provider="pixabay", kind="photo", id=str(h.get("id", "")), page_url=_str(h.get("pageURL")),
            author=_str(h.get("user")), author_url=_user_page(h), preview_url=_str(h.get("webformatURL")),
            width=_int(h.get("imageWidth")), height=_int(h.get("imageHeight")),
            description=_str(h.get("tags"))[:200], download_url=_https(h.get("largeImageURL")),
        )  # fmt: skip

    def _video(self, h: Mapping[str, Any]) -> StockItem:
        videos = _dict(h.get("videos"))
        sizes = [
            v for v in (videos.get(s) for s in ("large", "medium", "small", "tiny"))
            if isinstance(v, dict) and _https(v.get("url")) and 0 < _int(v.get("width")) <= MAX_VIDEO_WIDTH
        ]  # fmt: skip
        best = max(sizes, key=lambda v: _int(v.get("width")), default=None)
        thumb = next(
            (_str(v.get("thumbnail")) for v in videos.values() if isinstance(v, dict) and v.get("thumbnail")),
            "",
        )
        return StockItem(
            provider="pixabay", kind="video", id=str(h.get("id", "")), page_url=_str(h.get("pageURL")),
            author=_str(h.get("user")), author_url=_user_page(h), preview_url=thumb,
            width=_int(best.get("width")) if best else 0, height=_int(best.get("height")) if best else 0,
            description=_str(h.get("tags"))[:200],
            duration_s=float(h["duration"]) if isinstance(h.get("duration"), int | float) else None,
            download_url=_https(best.get("url")) if best else None,
            download_width=_int(best.get("width")) if best else None,
        )  # fmt: skip

    def _get(self, http: StockHttp, key: str, kind: Kind, params: dict[str, str | int]) -> list[Any]:
        url = self.API if kind == "photo" else self.API + "videos/"
        extra: dict[str, str | int] = {"image_type": "photo"} if kind == "photo" else {}
        data = _json(http, url, params={"key": key, "safesearch": "true", **extra, **params})
        hits = data.get("hits") if isinstance(data, dict) else None
        self._total = _int(data.get("totalHits")) if isinstance(data, dict) else 0
        return [h for h in hits or [] if isinstance(h, dict)]

    def search(
        self, http: StockHttp, key: str, kind: Kind, query: str, page: int, look: Look = ANY
    ) -> dict[str, Any]:
        params: dict[str, str | int] = {"q": query[:100], "per_page": PER_PAGE, "page": page}
        if look.orientation:
            params["orientation"] = "horizontal" if look.orientation == "landscape" else "vertical"
        if look.quality:
            side = "min_width" if look.orientation != "portrait" else "min_height"
            params[side] = 1920 if kind == "photo" else 1280
            params["order"] = "popular"
            if not look.relaxed:
                params["editors_choice"] = "true"
        hits = self._get(http, key, kind, params)
        items = [self._photo(h) if kind == "photo" else self._video(h) for h in hits]
        return {"total": self._total, "items": [i.public() for i in items]}

    def item(self, http: StockHttp, key: str, kind: Kind, item_id: str) -> StockItem:
        hits = self._get(http, key, kind, {"id": item_id})
        if not hits:
            raise StockError("The provider no longer has this item.", status=404, code="NOT_FOUND")
        return self._photo(hits[0]) if kind == "photo" else self._video(hits[0])


def _user_page(h: Mapping[str, Any]) -> str | None:
    user, uid = _str(h.get("user")), h.get("user_id")
    return f"https://pixabay.com/users/{user}-{uid}/" if user and isinstance(uid, int) else None


# ------------------------------------------------------------------------------- the registry
from tubeforge.stock.sources import (  # noqa: E402 - the adapters use the helpers above
    OPENVERSE_FILE_HOSTS,
    Nasa,
    Openverse,
    Unsplash,
    WikimediaCommons,
)


@dataclass(frozen=True)
class Provider:
    name: str  # 'pexels'
    code: str  # provider_registry code
    label: str
    hosts: tuple[str, ...]  # every host requests may go to
    terms: Terms
    make: Callable[[], Adapter] = field(repr=False)
    kinds: tuple[Kind, ...] = ("photo", "video")
    needs_key: bool = True
    key_url: str = ""  # where the owner gets the free key


PROVIDERS: dict[str, Provider] = {
    "pexels": Provider(
        name="pexels",
        code="pexels:stock",
        label="Pexels",
        hosts=("api.pexels.com", "images.pexels.com", "videos.pexels.com"),
        terms=Terms(
            licence_name="Pexels License",
            licence_url="https://www.pexels.com/license/",
            api_terms_url="https://www.pexels.com/api/documentation/",
            summary="Free to use, also commercially. Attribution is not required but appreciated.",
            not_allowed=(
                "Selling unaltered copies (for example as a poster or print)",
                "Putting it on other stock or wallpaper sites",
                "Showing identifiable people in a bad light, or implying they endorse you",
                "Using it in your trademark or business name; people in political contexts",
            ),
            credit_line="Photos and videos provided by Pexels",
            credit_url="https://www.pexels.com",
        ),
        make=Pexels,
        key_url="https://www.pexels.com/api/",
    ),
    "pixabay": Provider(
        name="pixabay",
        code="pixabay:stock",
        label="Pixabay",
        hosts=("pixabay.com", "cdn.pixabay.com"),
        terms=Terms(
            licence_name="Pixabay Content License",
            licence_url="https://pixabay.com/service/license-summary/",
            api_terms_url="https://pixabay.com/api/docs/",
            summary="Free to use, also commercially. Attribution is not required.",
            not_allowed=(
                "Selling or sharing it unchanged, on its own (standalone)",
                "Using recognisable brands or logos in it commercially",
                "Showing recognisable people in an immoral, illegal or misleading way",
                "Bulk copying; training AI models with it",
            ),
            credit_line="Images and videos from Pixabay",
            credit_url="https://pixabay.com",
        ),
        make=Pixabay,
        key_url="https://pixabay.com/api/docs/",
    ),
    "unsplash": Provider(
        name="unsplash",
        code="unsplash:stock",
        label="Unsplash",
        hosts=("api.unsplash.com", "images.unsplash.com"),
        terms=Terms(
            licence_name="Unsplash License",
            licence_url="https://unsplash.com/license",
            api_terms_url="https://help.unsplash.com/en/articles/2511245-unsplash-api-guidelines",
            summary="Free to use, also commercially. Credit is not required by the licence; TubeForge "
            "records 'Photo by … on Unsplash' and tells Unsplash when a photo is used, as its API asks.",
            not_allowed=(
                "Selling photos without significant change (prints, merchandise)",
                "Building a similar or competing photo service",
                "Implying endorsement by people or brands in the photo",
            ),
            credit_line="Photos from Unsplash",
            credit_url="https://unsplash.com/?utm_source=tubeforge&utm_medium=referral",
        ),
        make=Unsplash,
        kinds=("photo",),
        key_url="https://unsplash.com/developers",
    ),
    "wikimedia": Provider(
        name="wikimedia",
        code="wikimedia:stock",
        label="Wikimedia Commons",
        hosts=("commons.wikimedia.org", "upload.wikimedia.org"),
        terms=Terms(
            licence_name="Per file: public domain, CC0 or CC BY (others are not used)",
            licence_url="https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia",
            api_terms_url="https://foundation.wikimedia.org/wiki/Policy:User-Agent_policy",
            summary="Free files with their own licence. TubeForge uses only public domain, CC0 and CC BY; "
            "CC BY needs the credit line, which is recorded with the file (put it in the description).",
            not_allowed=(
                "Files under NonCommercial, NoDerivatives or ShareAlike licences (skipped)",
                "Dropping the credit of a CC BY file",
                "Using logos, trademarks or recognisable people to imply endorsement",
            ),
            credit_line="Files from Wikimedia Commons, each with its own licence",
            credit_url="https://commons.wikimedia.org",
        ),
        make=WikimediaCommons,
        needs_key=False,
    ),
    "nasa": Provider(
        name="nasa",
        code="nasa:stock",
        label="NASA Image and Video Library",
        hosts=("images-api.nasa.gov", "images-assets.nasa.gov"),
        terms=Terms(
            licence_name="NASA media (generally not copyrighted in the US)",
            licence_url="https://www.nasa.gov/nasa-brand-center/images-and-media/",
            api_terms_url="https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf",
            summary="NASA's own photos and videos, generally free to use. Items marked as someone else's are "
            "skipped. Credit 'NASA' is recorded.",
            not_allowed=(
                "Using the NASA logo or insignia, or implying NASA endorses you or a product",
                "Using identifiable people (astronauts, staff) to promote something",
            ),
            credit_line="Images and videos courtesy of NASA",
            credit_url="https://images.nasa.gov",
        ),
        make=Nasa,
        needs_key=False,
    ),
    "openverse": Provider(
        name="openverse",
        code="openverse:stock",
        label="Openverse",
        hosts=("api.openverse.org", *OPENVERSE_FILE_HOSTS),
        terms=Terms(
            licence_name="Per image: CC0, Public Domain Mark or CC BY (others are not used)",
            licence_url="https://creativecommons.org/licenses/",
            api_terms_url="https://docs.openverse.org/terms_of_service.html",
            summary="Openly licensed photos from many collections. TubeForge keeps only CC0, public "
            "domain and CC BY (credit recorded). Check the source page: collections sometimes mislabel "
            "licences.",
            not_allowed=(
                "Images under NonCommercial, NoDerivatives or ShareAlike licences (skipped)",
                "Dropping the credit of a CC BY image",
            ),
            credit_line="Openly licensed images found with Openverse",
            credit_url="https://openverse.org",
        ),
        make=Openverse,
        kinds=("photo",),
        needs_key=False,
    ),
}

#: Paid stock slots (ADR-0020 path C): interface only. No adapter exists, so a slot can never be
#: activated and nothing can be bought; buy on the provider's site and import with proof instead.
PAID_SLOTS: dict[str, str] = {
    "shutterstock:stock": "Shutterstock",
    "adobe:stock": "Adobe Stock",
    "storyblocks:stock": "Storyblocks",
    "pond5:stock": "Pond5",
    "getty:stock": "Getty Images / iStock",
}
#: Paid stock providers that have a real adapter (none). The two-step activation refuses the others.
PAID_ADAPTERS: frozenset[str] = frozenset()


class PaidStockProvider(Protocol):
    """The interface a paid stock adapter must implement (ADR-0020 path C). Every purchase needs the
    price shown and a separate owner confirmation, within the monthly stock budget (default 0)."""

    def search(self, query: str, kind: Kind, page: int) -> dict[str, Any]: ...

    def quote_licence(self, item_id: str, licence_type: str) -> tuple[int, str]: ...

    def licence_and_download(self, item_id: str, licence_type: str, confirmed_by: str) -> bytes: ...


def provider_for(name: str) -> Provider:
    try:
        return PROVIDERS[name]
    except KeyError as exc:
        raise StockError("No such stock provider.", status=404, code="NOT_FOUND") from exc


# ---------------------------------------------------------------------------- what callers use
def search(
    db: Session,
    http: StockHttp,
    provider: Provider,
    key: str,
    kind: Kind,
    query: str,
    page: int,
    look: Look = ANY,
) -> tuple[dict[str, Any], bool]:
    """Search results (cached 24 h); returns (result, from_cache). The key is never in the cache key.
    A quality search on Pixabay that finds nothing in Editor's Choice asks once more without it."""
    query = " ".join(query.split())[:100]
    ck = cache.cache_key(
        provider.code, "stock-search-v2", {"kind": kind, "q": query.lower(), "page": page, **look.key()}
    )
    hit = cache.get(db, ck)
    if hit is not None:
        return hit, True
    result = metered(
        db, provider, lambda: provider.make().search(http, key, kind, query, page, look), task="stock.search"
    )
    if not result["items"] and provider.name == "pixabay" and look.quality and not look.relaxed:
        return search(db, http, provider, key, kind, query, page, replace(look, relaxed=True))
    for item in result["items"]:
        item["preview_url"] = item["preview_url"] if _allowed(item["preview_url"], provider) else ""
    cache.put(db, ck, provider.code, result, ttl=CACHE_TTL)
    return result, False


def _allowed(url: str, provider: Provider) -> bool:
    try:
        check_url(url, provider.hosts)
    except FetchBlockedError:
        return False
    return True


def preview(http: StockHttp, provider: Provider, url: str) -> tuple[str, bytes]:
    """A search preview picture, fetched by the API so the browser never contacts the provider."""
    media, body, _ = http.get(url, accept=IMAGE_TYPES, max_bytes=MAX_PREVIEW_BYTES)
    return media, body


def item(db: Session, http: StockHttp, provider: Provider, key: str, kind: Kind, item_id: str) -> StockItem:
    """The item as the provider describes it now (its download URL is never taken from the browser)."""
    if not ITEM_ID.fullmatch(item_id) or ".." in item_id:
        raise StockError("Not a valid item id.", status=422, code="STOCK_QUERY")
    return metered(db, provider, lambda: provider.make().item(http, key, kind, item_id), task="stock.import")


def download(http: StockHttp, item: StockItem, key: str = "") -> tuple[str, bytes]:
    """The one file chosen (image ≤ 20 MB, MP4/WebM ≤ 150 MB). Unsplash is told the photo is used."""
    if not item.download_url:
        raise StockError("The provider has no downloadable file of a usable size for this item.")
    if item.provider == "unsplash" and item.track_url:
        Unsplash().track(http, key, item)
    if item.kind == "photo":
        return http.get(item.download_url, accept=IMAGE_TYPES, max_bytes=MAX_IMAGE_BYTES)[:2]
    media, body, _ = http.get(
        item.download_url, accept=VIDEO_TYPES, max_bytes=MAX_VIDEO_BYTES, timeout_s=DOWNLOAD_TIMEOUT_S
    )
    return media, body


# ------------------------------------------------------------------ switched on, key, free limits
def ready_key(db: Session, box: SecretBox, provider: Provider) -> str:
    """The owner's key for a provider that is switched on, else a StockError saying what to do."""
    from tubeforge.db.models import ProviderRegistry
    from tubeforge.gateway import registry

    row = db.get(ProviderRegistry, provider.code)
    if row is None or not row.enabled:
        raise StockError(
            f"{provider.label} is off. Switch it on in Visual Studio"
            + (" with your free key." if provider.needs_key else " (no key needed)."),
            status=409, code="STOCK_OFF",
        )  # fmt: skip
    if not provider.needs_key:
        return ""
    key = registry.api_key(db, box, provider.code)
    if not key:
        raise StockError(
            f"Add your free {provider.label} API key in Cost & Usage › Providers first.",
            status=409, code="STOCK_KEY",
        )  # fmt: skip
    return key


def metered[T](db: Session, provider: Provider, call: Callable[[], T], *, task: str) -> T:
    """One API request, counted against the provider's free limits (Cost & Usage shows it)."""
    from tubeforge.gateway import limits

    try:
        res = limits.reserve(db, provider.code, {"REQUESTS": 1}, task=task)
    except limits.LimitReached as exc:
        raise StockError(
            f"The free {provider.label} limit is used up until {exc.resets_at:%Y-%m-%d %H:%M} UTC.",
            status=429, code="RATE_LIMITED",
        ) from exc  # fmt: skip
    try:
        out = call()
    except Exception:
        limits.settle(db, res, {"REQUESTS": 1})  # the request was still sent
        raise
    limits.settle(db, res, {"REQUESTS": 1})
    return out
