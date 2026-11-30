"""Phase 8 step D4: Pexels and Pixabay adapters, and the stock HTTP guard (no network)."""
# ruff: noqa: E501  (recorded provider answers, table-style requests)

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from tubeforge import stock
from tubeforge.research.net import FetchBlockedError

PUBLIC = ["93.184.216.34"]


def http_for(name: str, handler: Callable[[httpx.Request], httpx.Response]) -> stock.StockHttp:
    return stock.StockHttp(
        stock.PROVIDERS[name].hosts, transport=httpx.MockTransport(handler), resolver=lambda h, p: PUBLIC
    )


def js(data: object, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=json.dumps(data), headers={"content-type": "application/json"})


PEXELS_PHOTO = {
    "id": 2014422, "width": 3024, "height": 3024, "url": "https://www.pexels.com/photo/2014422/",
    "photographer": "Joey Farina", "photographer_url": "https://www.pexels.com/@joey",
    "alt": "Brown rocks during golden hour",
    "src": {"original": "https://images.pexels.com/photos/2014422/a.jpeg",
            "large2x": "https://images.pexels.com/photos/2014422/a.jpeg?w=1880",
            "medium": "https://images.pexels.com/photos/2014422/a.jpeg?h=350"},
}  # fmt: skip
PEXELS_VIDEO = {
    "id": 857251, "width": 3840, "height": 2160, "duration": 12, "url": "https://www.pexels.com/video/857251/",
    "image": "https://images.pexels.com/videos/857251/x.jpeg", "user": {"name": "Pixabay", "url": "https://www.pexels.com/@pixabay"},
    "video_files": [
        {"file_type": "video/mp4", "width": 3840, "height": 2160, "link": "https://videos.pexels.com/v/4k.mp4"},
        {"file_type": "video/mp4", "width": 1920, "height": 1080, "link": "https://videos.pexels.com/v/hd.mp4"},
        {"file_type": "video/mp4", "width": 1280, "height": 720, "link": "https://videos.pexels.com/v/720.mp4"},
        {"file_type": "video/webm", "width": 1920, "height": 1080, "link": "https://videos.pexels.com/v/hd.webm"},
    ],
}  # fmt: skip


def test_pexels_search_sends_the_key_in_the_header_and_hides_download_urls() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return js({"total_results": 1, "photos": [PEXELS_PHOTO]})

    with http_for("pexels", handler) as http:
        out = stock.Pexels().search(http, "pexels-key", "photo", "desert rocks", 1)
    (req,) = seen
    assert req.url.host == "api.pexels.com" and req.url.path == "/v1/search"
    assert req.headers["authorization"] == "pexels-key" and "pexels-key" not in str(req.url)
    assert req.url.params["query"] == "desert rocks" and req.url.params["per_page"] == str(stock.PER_PAGE)
    (item,) = out["items"]
    assert out["total"] == 1 and "download_url" not in item
    assert item["author"] == "Joey Farina" and item["preview_url"].endswith("h=350")
    assert stock.StockItem(**item).credit() == "Photo by Joey Farina on Pexels"


def test_pexels_video_picks_the_largest_mp4_up_to_1080p() -> None:
    with http_for("pexels", lambda r: js(PEXELS_VIDEO)) as http:
        item = stock.Pexels().item(http, "k", "video", "857251")
    assert item.download_url == "https://videos.pexels.com/v/hd.mp4" and item.download_width == 1920
    assert item.duration_s == 12 and item.credit() == "Video by Pixabay on Pexels"


def test_pixabay_uses_the_key_parameter_safe_search_and_item_ids() -> None:
    seen: list[httpx.Request] = []
    hit = {
        "id": 195893, "pageURL": "https://pixabay.com/en/blossom-bloom-flower-195893/", "tags": "blossom, bloom",
        "webformatURL": "https://pixabay.com/get/35bbf209_640.jpg", "largeImageURL": "https://pixabay.com/get/ed6a_1280.jpg",
        "imageWidth": 4000, "imageHeight": 2250, "user": "Josch13", "user_id": 48777,
    }  # fmt: skip

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return js({"totalHits": 500, "hits": [hit]})

    with http_for("pixabay", handler) as http:
        out = stock.Pixabay().search(http, "pix-key", "photo", "flower", 2)
        item = stock.Pixabay().item(http, "pix-key", "photo", "195893")
    assert seen[0].url.params["key"] == "pix-key" and seen[0].url.params["safesearch"] == "true"
    assert seen[0].url.params["image_type"] == "photo" and seen[0].url.params["page"] == "2"
    assert seen[1].url.params["id"] == "195893" and "q" not in seen[1].url.params
    assert out["total"] == 500 and out["items"][0]["author_url"] == "https://pixabay.com/users/Josch13-48777/"
    assert item.download_url == hit["largeImageURL"] and item.credit() == "Photo by Josch13 on Pixabay"


def test_pixabay_video_skips_sizes_above_1080p() -> None:
    hit = {
        "id": 125, "pageURL": "https://pixabay.com/videos/id-125/", "duration": 12, "user": "Coverr", "user_id": 1,
        "videos": {
            "large": {"url": "https://cdn.pixabay.com/video/large.mp4", "width": 3840, "height": 2160, "thumbnail": "https://cdn.pixabay.com/video/l.jpg"},
            "medium": {"url": "https://cdn.pixabay.com/video/medium.mp4", "width": 1920, "height": 1080, "thumbnail": "https://cdn.pixabay.com/video/m.jpg"},
            "small": {"url": "https://cdn.pixabay.com/video/small.mp4", "width": 1280, "height": 720},
        },
    }  # fmt: skip
    with http_for("pixabay", lambda r: js({"totalHits": 1, "hits": [hit]})) as http:
        item = stock.Pixabay().item(http, "k", "video", "125")
    assert item.download_url == "https://cdn.pixabay.com/video/medium.mp4" and item.width == 1920
    assert item.preview_url.startswith("https://cdn.pixabay.com/")


def test_the_http_guard_allows_only_the_providers_hosts_and_public_addresses() -> None:
    with http_for("pexels", lambda r: js({})) as http:
        for bad in (
            "https://evil.example/x.jpg",
            "http://images.pexels.com/x.jpg",
            "https://pixabay.com/get/x.jpg",  # another provider's host
            "https://127.0.0.1/x.jpg",
        ):
            with pytest.raises(FetchBlockedError):
                http.get(bad, accept=stock.IMAGE_TYPES, max_bytes=1000)
    private = stock.StockHttp(
        stock.PROVIDERS["pexels"].hosts, transport=httpx.MockTransport(lambda r: js({})),
        resolver=lambda h, p: ["10.0.0.5"],
    )  # fmt: skip
    with private, pytest.raises(FetchBlockedError, match="private"):
        private.get("https://images.pexels.com/x.jpg", accept=stock.IMAGE_TYPES, max_bytes=1000)


def test_a_redirect_to_another_host_is_refused_and_never_carries_the_key() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.host == "api.pexels.com":
            return httpx.Response(302, headers={"location": "https://images.pexels.com/p.jpg"})
        return httpx.Response(200, content=b"\xff\xd8\xff..", headers={"content-type": "image/jpeg"})

    with http_for("pexels", handler) as http:
        media, _body, _ = http.get(
            "https://api.pexels.com/x",
            accept=stock.IMAGE_TYPES,
            max_bytes=1000,
            headers={"Authorization": "k"},
        )
        assert media == "image/jpeg" and "authorization" not in seen[1].headers
        http.get("https://images.pexels.com/p.jpg?w=1880&h=350", accept=stock.IMAGE_TYPES, max_bytes=1000)
        assert seen[-1].url.params["w"] == "1880"  # the URL's own query is kept
    with (
        http_for(
            "pexels", lambda r: httpx.Response(302, headers={"location": "https://evil.example/"})
        ) as http,
        pytest.raises(FetchBlockedError),
    ):
        http.get("https://api.pexels.com/x", accept=stock.IMAGE_TYPES, max_bytes=1000)


@pytest.mark.parametrize(
    ("status", "code"), [(401, "STOCK_KEY"), (403, "STOCK_KEY"), (404, "NOT_FOUND"), (429, "RATE_LIMITED"), (500, "STOCK_UNAVAILABLE")]
)  # fmt: skip
def test_provider_errors_become_plain_messages(status: int, code: str) -> None:
    with http_for("pexels", lambda r: js({}, status)) as http, pytest.raises(stock.StockError) as err:
        stock.Pexels().search(http, "k", "photo", "x", 1)
    assert err.value.code == code


def test_files_are_size_and_type_limited() -> None:
    big = httpx.Response(200, content=b"\xff\xd8\xff" + b"0" * 5000, headers={"content-type": "image/jpeg"})
    html = httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"})
    with http_for("pexels", lambda r: big) as http, pytest.raises(stock.StockError, match="larger"):
        http.get("https://images.pexels.com/x.jpg", accept=stock.IMAGE_TYPES, max_bytes=1000)
    with http_for("pexels", lambda r: html) as http, pytest.raises(stock.StockError, match="file type"):
        http.get("https://images.pexels.com/x.jpg", accept=stock.IMAGE_TYPES, max_bytes=1000)
    item = stock.StockItem("pexels", "video", "1", "", "", None, "", 0, 0)
    with http_for("pexels", lambda r: big) as http, pytest.raises(stock.StockError, match="no downloadable"):
        stock.download(http, item)


def test_paid_stock_has_slots_but_no_adapter() -> None:
    assert (
        set(stock.PAID_SLOTS) >= {"shutterstock:stock", "adobe:stock"} and frozenset() == stock.PAID_ADAPTERS
    )
    assert {"pexels:stock", "pixabay:stock", "unsplash:stock"} <= {p.code for p in stock.PROVIDERS.values()}
    for p in stock.PROVIDERS.values():  # each provider's hosts are its own
        assert p.hosts and all("." in h and "/" not in h for h in p.hosts)
        assert p.terms.licence_url.startswith("https://") and p.terms.not_allowed


def test_the_look_never_hides_the_search_words_in_the_cache_key() -> None:
    look = stock.Look(orientation="landscape", quality=True)
    assert set(look.key()).isdisjoint({"kind", "q", "page"})  # a collision once mixed up searches
