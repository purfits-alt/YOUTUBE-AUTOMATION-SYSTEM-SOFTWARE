"""More free stock sources (ADR-0037): Unsplash, Wikimedia Commons, NASA, Openverse (no network)."""
# ruff: noqa: E501  (recorded provider answers)

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from tubeforge import stock
from tubeforge.stock.sources import commons_licence

PUBLIC = ["93.184.216.34"]


def http_for(name: str, handler: Callable[[httpx.Request], httpx.Response]) -> stock.StockHttp:
    return stock.StockHttp(
        stock.PROVIDERS[name].hosts, transport=httpx.MockTransport(handler), resolver=lambda h, p: PUBLIC
    )


def js(data: object) -> httpx.Response:
    return httpx.Response(200, content=json.dumps(data), headers={"content-type": "application/json"})


UNSPLASH = {
    "id": "Dwu85P9SOIk", "width": 6000, "height": 4000, "alt_description": "misty pine forest",
    "urls": {"raw": "https://images.unsplash.com/photo-1?ixid=abc", "small": "https://images.unsplash.com/photo-1?w=400"},
    "user": {"name": "Jane Doe", "links": {"html": "https://unsplash.com/@jane"}},
    "links": {"html": "https://unsplash.com/photos/Dwu85P9SOIk", "download_location": "https://api.unsplash.com/photos/Dwu85P9SOIk/download?ixid=abc"},
}  # fmt: skip


def test_unsplash_uses_client_id_utm_links_and_calls_download_location() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path == "/search/photos":
            return js({"total": 1, "results": [UNSPLASH]})
        if req.url.path.endswith("/download"):
            return js({"url": "https://images.unsplash.com/photo-1"})
        if req.url.path == "/photos/Dwu85P9SOIk":
            return js(UNSPLASH)
        return httpx.Response(
            200, content=b"\xff\xd8\xff" + b"0" * 100, headers={"content-type": "image/jpeg"}
        )

    with http_for("unsplash", handler) as http:
        out = stock.Unsplash().search(
            http, "u-key", "photo", "forest", 1, stock.Look(orientation="landscape")
        )
        assert stock.Unsplash().search(http, "u-key", "video", "forest", 1)["items"] == []  # photos only
        item = stock.Unsplash().item(http, "u-key", "photo", "Dwu85P9SOIk")
        stock.download(http, item, "u-key")
    assert (
        seen[0].headers["authorization"] == "Client-ID u-key"
        and seen[0].url.params["orientation"] == "landscape"
    )
    (found,) = out["items"]
    assert stock.StockItem(**found).credit() == "Photo by Jane Doe on Unsplash"
    assert "utm_source=tubeforge" in found["page_url"] and "utm_source=tubeforge" in (
        found["author_url"] or ""
    )
    assert "track_url" not in found and item.download_url and "w=2400" in item.download_url
    asked = [r.url.path for r in seen]
    assert "/photos/Dwu85P9SOIk/download" in asked  # Unsplash is told the photo is used
    assert (
        next(r for r in seen if r.url.path.endswith("/download")).headers["authorization"]
        == "Client-ID u-key"
    )


@pytest.mark.parametrize(
    ("licence", "expected"),
    [("CC BY 4.0", ("CC BY 4.0", True)), ("CC0", ("CC0", False)), ("Public domain", ("Public domain", False)),
     ("CC BY-SA 4.0", None), ("CC BY-NC 2.0", None), ("GFDL", None), ("", None)],
)  # fmt: skip
def test_commons_keeps_only_public_domain_cc0_and_cc_by(licence: str, expected: object) -> None:
    assert commons_licence({"LicenseShortName": {"value": licence}}) == expected


def test_commons_reads_each_files_licence_and_credit() -> None:
    def page(pid: int, lic: str, mime: str = "image/jpeg", width: int = 4000) -> dict[str, object]:
        return {"pageid": pid, "title": f"File:{pid}.jpg", "imageinfo": [{
            "url": f"https://upload.wikimedia.org/{pid}.jpg", "thumburl": f"https://upload.wikimedia.org/thumb/{pid}.jpg",
            "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{pid}.jpg", "width": width, "height": width // 2, "mime": mime,
            "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": "<a href='x'>Ann Smith</a>"},
                            "ObjectName": {"value": "Alpine lake"}, "LicenseUrl": {"value": "https://creativecommons.org/licenses/by/4.0"}},
        }]}  # fmt: skip

    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return js(
            {"query": {"pages": [page(1, "CC BY 4.0"), page(2, "CC BY-SA 3.0"), page(3, "CC0", width=800)]}}
        )

    with http_for("wikimedia", handler) as http:
        out = stock.WikimediaCommons().search(http, "", "photo", "alpine lake", 1, stock.Look(quality=True))
    assert seen[0].url.params["gsrsearch"] == "filetype:bitmap alpine lake"
    assert "TubeForge/" in seen[0].headers["user-agent"]  # Wikimedia asks for an identifying User-Agent
    (item,) = out["items"]  # share-alike dropped; the small CC0 file is below the quality size
    got = stock.StockItem(**item)
    assert got.licence == "CC BY 4.0" and got.credit_required and got.author == "Ann Smith"
    assert got.credit() == "“Alpine lake” by Ann Smith, CC BY 4.0, via Wikimedia Commons"


def test_nasa_skips_third_party_items_and_picks_the_files() -> None:
    def entry(nid: str, who: str = "", desc: str = "") -> dict[str, object]:
        return {"data": [{"nasa_id": nid, "title": f"Launch {nid}", "description": desc, "photographer": who}],
                "links": [{"href": f"https://images-assets.nasa.gov/image/{nid}/{nid}~thumb.jpg"}]}  # fmt: skip

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/search":
            return js({"collection": {"metadata": {"total_hits": 3}, "items": [
                entry("KSC-1", "NASA/Kim Shiflett"), entry("X-2", "Getty Images"), entry("Y-3", desc="© Someone")]}})  # fmt: skip
        if req.url.path == "/asset/KSC-1":
            return js({"collection": {"items": [{"href": "http://images-assets.nasa.gov/image/KSC-1/KSC-1~orig.jpg"},
                                                {"href": "http://images-assets.nasa.gov/image/KSC-1/KSC-1~large.jpg"}]}})  # fmt: skip
        return httpx.Response(404)

    with http_for("nasa", handler) as http:
        out = stock.Nasa().search(http, "", "photo", "rocket launch", 1)
        item = stock.Nasa().item(http, "", "photo", "KSC-1")
    assert [i["id"] for i in out["items"]] == ["KSC-1"]  # someone else's work is skipped
    assert item.download_url == "https://images-assets.nasa.gov/image/KSC-1/KSC-1~large.jpg"
    assert item.credit() == "Image: NASA"


def test_openverse_asks_for_commercial_licences_and_keeps_cc0_pdm_by_only() -> None:
    seen: list[httpx.Request] = []
    rows = [
        {"id": "a" * 8 + "-1111-2222-3333-" + "b" * 12, "title": "Sunset", "creator": "Lee", "license": "by", "license_version": "2.0",
         "license_url": "https://creativecommons.org/licenses/by/2.0/", "url": "https://live.staticflickr.com/1/sunset.jpg",
         "foreign_landing_url": "https://www.flickr.com/photos/lee/1", "width": 4000, "height": 3000},
        {"id": "c" * 8 + "-1111-2222-3333-" + "d" * 12, "title": "Shared", "license": "by-sa", "url": "https://live.staticflickr.com/2.jpg"},
    ]  # fmt: skip

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return js({"result_count": 2, "results": rows})

    with http_for("openverse", handler) as http:
        out = stock.Openverse().search(
            http, "", "photo", "sunset", 1, stock.Look(orientation="landscape", quality=True)
        )
    params = seen[0].url.params
    assert params["license_type"] == "commercial,modification" and params["license"] == "cc0,pdm,by"
    assert params["size"] == "large" and params["aspect_ratio"] == "wide"
    (item,) = out["items"]
    assert (
        item["licence"] == "CC BY 2.0" and item["credit_required"] and item["preview_url"].endswith("/thumb/")
    )


def test_the_new_sources_are_registered_off_with_their_kinds_and_keys() -> None:
    p = stock.PROVIDERS
    assert list(p) == ["pexels", "pixabay", "unsplash", "wikimedia", "nasa", "openverse"]
    assert p["unsplash"].kinds == ("photo",) and p["unsplash"].needs_key
    assert not p["wikimedia"].needs_key and not p["nasa"].needs_key and not p["openverse"].needs_key
    assert (
        "video" in p["wikimedia"].kinds and "video" in p["nasa"].kinds and p["openverse"].kinds == ("photo",)
    )
    assert stock.ITEM_ID.fullmatch("as11-40-5874") and not stock.ITEM_ID.fullmatch("../x")
