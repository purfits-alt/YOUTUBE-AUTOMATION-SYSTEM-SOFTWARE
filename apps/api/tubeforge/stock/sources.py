"""More free stock sources (owner request 2026-11-29: "Pexels keys paused, Pixabay done — add all other
free sites like Unsplash"), ADR-0037. Terms checked on the providers' own pages 2026-11-29.

- **Unsplash** (photos, the owner's free key, header ``Authorization: Client-ID …``): Unsplash License,
  commercial use, no credit required but the API guidelines ask apps to credit the photographer and
  Unsplash, use the returned image URLs, and call ``links.download_location`` whenever a photo is
  used (we do, at import). Demo limit 50 requests per hour.
- **Openverse** (photos, no key): openly licensed media. Only ``license_type=commercial,modification``
  is asked for, and only CC0, the Public Domain Mark and CC BY are kept (CC BY needs credit, which is
  recorded); anything else is dropped. Files only from a few known hosts.
- **Wikimedia Commons** (photos and WebM videos, no key, MediaWiki Action API): every file's licence
  is read from its metadata; only public domain, CC0 and CC BY are kept. A User-Agent with contact
  details is sent, as Wikimedia asks.
- **NASA Image and Video Library** (photos and MP4 videos, no key): NASA media is generally not
  copyrighted; items marked as someone else's (a non-NASA photographer or creator, "©" or
  "copyright" in the text) are skipped; NASA logos and implied endorsement are not allowed.
"""
# ruff: noqa: E501  (table-style constructors, kept on one line per field group)

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, ClassVar
from urllib.parse import quote

from tubeforge.stock import (
    ANY,
    MAX_VIDEO_WIDTH,
    PER_PAGE,
    Kind,
    Look,
    StockError,
    StockHttp,
    StockItem,
    _dict,
    _https,
    _int,
    _json,
    _str,
)

UTM = "utm_source=tubeforge&utm_medium=referral"


def _utm(url: str | None) -> str | None:
    if not url:
        return None
    return url + ("&" if "?" in url else "?") + UTM


# ------------------------------------------------------------------------------------------ Unsplash
class Unsplash:
    """https://unsplash.com/documentation — photos only."""

    API = "https://api.unsplash.com"

    def _photo(self, p: Mapping[str, Any]) -> StockItem:
        urls, user, links = _dict(p.get("urls")), _dict(p.get("user")), _dict(p.get("links"))
        name = _str(user.get("name"))
        raw = _https(urls.get("raw"))
        width = _int(p.get("width"))
        target = min(width or 2400, 2400)
        return StockItem(
            provider="unsplash", kind="photo", id=_str(p.get("id")), page_url=_utm(_str(links.get("html"))) or "",
            author=name, author_url=_utm(_https(_dict(user.get("links")).get("html"))),
            preview_url=_str(urls.get("small") or urls.get("thumb")), width=width, height=_int(p.get("height")),
            description=_str(p.get("alt_description") or p.get("description"))[:200],
            download_url=f"{raw}&w={target}&q=85&fm=jpg" if raw and "?" in raw else (f"{raw}?w={target}&q=85&fm=jpg" if raw else None),
            download_width=target,
            credit_text=f"Photo by {name} on Unsplash" if name else "Photo from Unsplash",
            track_url=_https(links.get("download_location")),
        )  # fmt: skip

    def _headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Client-ID {key}", "Accept-Version": "v1"}

    def search(
        self, http: StockHttp, key: str, kind: Kind, query: str, page: int, look: Look = ANY
    ) -> dict[str, Any]:
        if kind != "photo":
            return {"total": 0, "items": []}
        params: dict[str, str | int] = {"query": query, "per_page": min(PER_PAGE, 30), "page": page,
                                        "content_filter": "high"}  # fmt: skip
        if look.orientation:
            params["orientation"] = look.orientation
        data = _json(http, self.API + "/search/photos", headers=self._headers(key), params=params)
        rows = data.get("results") if isinstance(data, dict) else None
        items = [self._photo(r) for r in rows or [] if isinstance(r, dict)]
        return {"total": _int(_dict(data).get("total")), "items": [i.public() for i in items]}

    def item(self, http: StockHttp, key: str, kind: Kind, item_id: str) -> StockItem:
        if kind != "photo":
            raise StockError("Unsplash has photos only.", status=422, code="STOCK_QUERY")
        data = _json(http, f"{self.API}/photos/{quote(item_id, safe='')}", headers=self._headers(key))
        if not isinstance(data, dict):
            raise StockError("The provider sent an answer that could not be read.")
        return self._photo(data)

    def track(self, http: StockHttp, key: str, item: StockItem) -> None:
        """Unsplash asks apps to call ``download_location`` whenever a photo is used."""
        if item.track_url:
            _json(http, item.track_url, headers=self._headers(key))


# ----------------------------------------------------------------------------------------- Openverse
#: Openverse licences TubeForge keeps (commercial use and changes allowed, not share-alike).
OPENVERSE_OK = {"cc0": "CC0 1.0", "pdm": "Public Domain Mark 1.0", "by": "CC BY"}
#: Hosts Openverse files may come from (others are skipped; the API host serves the thumbnails).
OPENVERSE_FILE_HOSTS = (
    "live.staticflickr.com",
    "upload.wikimedia.org",
    "images.rawpixel.com",
    "images.nappy.co",
)


class Openverse:
    """https://api.openverse.org/v1/ — openly licensed images, no key (anonymous rate limits)."""

    API = "https://api.openverse.org/v1/images/"

    def _photo(self, r: Mapping[str, Any]) -> StockItem | None:
        lic = _str(r.get("license")).lower()
        if lic not in OPENVERSE_OK:
            return None
        version = _str(r.get("license_version"))
        name = f"{OPENVERSE_OK[lic]}{(' ' + version) if lic == 'by' and version else ''}"
        creator, title = _str(r.get("creator")), _str(r.get("title"))
        rid = _str(r.get("id"))
        return StockItem(
            provider="openverse", kind="photo", id=rid, page_url=_str(r.get("foreign_landing_url")),
            author=creator, author_url=_https(r.get("creator_url")),
            preview_url=f"{self.API}{rid}/thumb/" if rid else "", width=_int(r.get("width")),
            height=_int(r.get("height")), description=title[:200], download_url=_https(r.get("url")),
            licence=name, licence_url=_str(r.get("license_url")), credit_required=lic == "by",
            credit_text=(_str(r.get("attribution")) or f"“{title}” by {creator}, {name}")[:300],
        )  # fmt: skip

    def search(
        self, http: StockHttp, key: str, kind: Kind, query: str, page: int, look: Look = ANY
    ) -> dict[str, Any]:
        if kind != "photo":
            return {"total": 0, "items": []}
        params: dict[str, str | int] = {"q": query, "page": page, "page_size": 20, "mature": "false",
                                        "license_type": "commercial,modification", "license": "cc0,pdm,by"}  # fmt: skip
        if look.quality:
            params["size"] = "large"
        if look.orientation:
            params["aspect_ratio"] = "wide" if look.orientation == "landscape" else "tall"
        data = _json(http, self.API, params=params)
        rows = _dict(data).get("results") or []
        items = [i for i in (self._photo(r) for r in rows if isinstance(r, dict)) if i is not None]
        return {"total": _int(_dict(data).get("result_count")), "items": [i.public() for i in items]}

    def item(self, http: StockHttp, key: str, kind: Kind, item_id: str) -> StockItem:
        if kind != "photo" or not re.fullmatch(r"[0-9a-f-]{36}", item_id):
            raise StockError("Not an Openverse image id.", status=422, code="STOCK_QUERY")
        found = self._photo(_dict(_json(http, f"{self.API}{item_id}/")))
        if found is None:
            raise StockError("This image's licence does not allow commercial use with changes.", status=422,
                             code="STOCK_QUERY")  # fmt: skip
        return found


# ---------------------------------------------------------------------------------- Wikimedia Commons
def _plain(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


def commons_licence(meta: Mapping[str, Any]) -> tuple[str, bool] | None:
    """(licence name, credit needed) when the file may be used commercially with changes, else None."""

    def v(k: str) -> str:
        return _plain(_str(_dict(meta.get(k)).get("value")))

    short = v("LicenseShortName")
    low = short.lower()
    if not short or any(x in low for x in ("nc", "nd", "sa", "gfdl", "fair use", "non-free")):
        return None
    if low in ("public domain", "pd") or low.startswith(("pd-", "public domain", "cc0", "cc-zero")):
        return short, False
    if re.fullmatch(r"cc[ -]by(?:[ -]\d\.\d)?", low):
        return short, True
    return None


class WikimediaCommons:
    """https://commons.wikimedia.org/w/api.php — files with their licences, no key."""

    API = "https://commons.wikimedia.org/w/api.php"
    PROPS: ClassVar[dict[str, str | int]] = {"prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1920,
             "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|ObjectName|AttributionRequired"}  # fmt: skip

    def _file(self, page: Mapping[str, Any], kind: Kind) -> StockItem | None:
        info = next(iter(page.get("imageinfo") or []), None)
        if not isinstance(info, dict):
            return None
        meta = _dict(info.get("extmetadata"))
        lic = commons_licence(meta)
        mime = _str(info.get("mime"))
        if lic is None or (kind == "photo" and mime not in ("image/jpeg", "image/png", "image/webp")):
            return None
        if kind == "video" and mime != "video/webm":
            return None
        width = _int(info.get("width"))
        if kind == "video" and width > MAX_VIDEO_WIDTH:
            return None  # TubeForge needs at most 1080p; Commons keeps originals only
        artist = _plain(_str(_dict(meta.get("Artist")).get("value")))[:120]
        title = _plain(_str(_dict(meta.get("ObjectName")).get("value"))) or _str(page.get("title"))
        name, credit = lic
        return StockItem(
            provider="wikimedia", kind=kind, id=str(page.get("pageid", "")), page_url=_str(info.get("descriptionurl")),
            author=artist, author_url=None,
            preview_url=_str(info.get("thumburl")) if kind == "photo" else "",
            width=width, height=_int(info.get("height")), description=title[:200],
            download_url=_https(info.get("thumburl") if kind == "photo" and width > 1920 else info.get("url")),
            download_width=min(width, 1920) if kind == "photo" else width,
            duration_s=float(info["duration"]) if isinstance(info.get("duration"), int | float) else None,
            licence=name, licence_url=_plain(_str(_dict(meta.get("LicenseUrl")).get("value"))),
            credit_required=credit,
            credit_text=f"“{title}” by {artist or 'unknown author'}, {name}, via Wikimedia Commons"[:300],
        )  # fmt: skip

    def search(
        self, http: StockHttp, key: str, kind: Kind, query: str, page: int, look: Look = ANY
    ) -> dict[str, Any]:
        ftype = "bitmap" if kind == "photo" else "video"
        params: dict[str, str | int] = {
            "action": "query", "format": "json", "formatversion": 2, "generator": "search",
            "gsrnamespace": 6, "gsrsearch": f"filetype:{ftype} {query}", "gsrlimit": 20,
            "gsroffset": (page - 1) * 20, **self.PROPS,
        }  # fmt: skip
        data = _dict(_json(http, self.API, params=params))
        pages = _dict(data.get("query")).get("pages") or []
        items = [i for i in (self._file(p, kind) for p in pages if isinstance(p, dict)) if i is not None]
        if look.quality and kind == "photo":
            items = [i for i in items if i.width >= 1920 or i.height >= 1920]
        return {"total": len(items), "items": [i.public() for i in items]}

    def item(self, http: StockHttp, key: str, kind: Kind, item_id: str) -> StockItem:
        if not item_id.isdigit():
            raise StockError("Not a Wikimedia Commons file id.", status=422, code="STOCK_QUERY")
        params: dict[str, str | int] = {"action": "query", "format": "json", "formatversion": 2,
                                        "pageids": item_id, **self.PROPS}  # fmt: skip
        pages = _dict(_dict(_json(http, self.API, params=params)).get("query")).get("pages") or []
        found = self._file(pages[0], kind) if pages and isinstance(pages[0], dict) else None
        if found is None:
            raise StockError("This file's licence does not allow commercial use with changes.", status=422,
                             code="STOCK_QUERY")  # fmt: skip
        return found


# ----------------------------------------------------------------------------------------------- NASA
NASA_THIRD_PARTY = re.compile(r"©|\(c\)|copyright", re.IGNORECASE)


class Nasa:
    """https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf — NASA's own photos and videos."""

    API = "https://images-api.nasa.gov"

    def _entry(self, it: Mapping[str, Any], kind: Kind) -> StockItem | None:
        data = _dict(next(iter(it.get("data") or []), {}))
        nid = _str(data.get("nasa_id"))
        if not nid or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", nid):
            return None
        who = " ".join(_str(data.get(k)) for k in ("photographer", "secondary_creator")).strip()
        text = " ".join(_str(data.get(k)) for k in ("title", "description", "description_508"))
        if (who and "nasa" not in who.lower()) or NASA_THIRD_PARTY.search(text + " " + who):
            return None  # marked as someone else's work
        thumb = next((_str(link.get("href")) for link in it.get("links") or [] if isinstance(link, dict)), "")
        return StockItem(
            provider="nasa", kind=kind, id=nid, page_url=f"https://images.nasa.gov/details/{quote(nid)}",
            author=who or "NASA", author_url=None, preview_url=thumb, width=0, height=0,
            description=_str(data.get("title"))[:200], credit_text=f"{'Video' if kind == 'video' else 'Image'}: NASA",
        )  # fmt: skip

    def search(
        self, http: StockHttp, key: str, kind: Kind, query: str, page: int, look: Look = ANY
    ) -> dict[str, Any]:
        params: dict[str, str | int] = {"q": query, "media_type": "image" if kind == "photo" else "video",
                                        "page": page, "page_size": PER_PAGE}  # fmt: skip
        coll = _dict(_dict(_json(http, self.API + "/search", params=params)).get("collection"))
        items = [
            i for i in (self._entry(x, kind) for x in coll.get("items") or [] if isinstance(x, dict)) if i
        ]
        return {
            "total": _int(_dict(coll.get("metadata")).get("total_hits")),
            "items": [i.public() for i in items],
        }

    def item(self, http: StockHttp, key: str, kind: Kind, item_id: str) -> StockItem:
        found = self.search(http, key, kind, f'"{item_id}"', 1)
        match = next((StockItem(**x) for x in found["items"] if x["id"] == item_id), None)
        if match is None:
            raise StockError("NASA no longer has this item (or it is marked as someone else's).",
                             status=404, code="NOT_FOUND")  # fmt: skip
        files = _dict(_json(http, f"{self.API}/asset/{quote(item_id, safe='')}")).get("collection")
        hrefs = [_str(x.get("href")) for x in _dict(files).get("items") or [] if isinstance(x, dict)]
        if kind == "photo":
            pick = next(
                (
                    h
                    for suffix in ("~large.jpg", "~orig.jpg", "~medium.jpg")
                    for h in hrefs
                    if h.endswith(suffix)
                ),
                None,
            )
        else:
            pick = next(
                (
                    h
                    for suffix in ("~medium.mp4", "~small.mp4", "~orig.mp4")
                    for h in hrefs
                    if h.endswith(suffix)
                ),
                None,
            )
        pick = pick.replace("http://", "https://", 1) if pick else None
        return StockItem(**{**match.public(), "download_url": pick, "download_width": None,
                            "credit_text": match.credit_text})  # fmt: skip
