"""Stock first in scenes (owner request 2026-11-29, ADR-0036): videos, then quality photos, then drawn."""
# ruff: noqa: E501  (recorded provider answers)

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from tubeforge_agents.stock_media import beat_terms, extra_needed, fill_scenes, keywords, search_terms

from tests.integration.conftest import Env
from tests.integration.test_agents_providers_api import path
from tests.integration.test_storyboard_api import project_with_storyboard
from tests.unit.test_scene_media import photo
from tests.unit.test_stock import PUBLIC
from tubeforge import stock
from tubeforge.db.models import AssetRights, MediaAsset, ProviderRegistry, Scene
from tubeforge.gateway import registry

pytestmark = pytest.mark.integration
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 4000


def _slug(about: str) -> str:
    return "-".join(about.lower().split()) + "-" if about else ""


def _video(i: int, about: str = "") -> dict[str, Any]:
    """A Pexels clip; like the real site it has no description, only words in its page address."""
    return {
        "id": i, "width": 1920, "height": 1080, "duration": 9, "url": f"https://www.pexels.com/video/{_slug(about)}{i}/",
        "image": f"https://images.pexels.com/videos/{i}/thumb.jpeg", "user": {"name": f"Filmer {i}", "url": "https://www.pexels.com/@f"},
        "video_files": [{"file_type": "video/mp4", "width": 1920, "height": 1080, "link": f"https://videos.pexels.com/v/{i}.mp4"}],
    }  # fmt: skip


def _photo(i: int, about: str = "") -> dict[str, Any]:
    return {
        "id": i, "width": 6000, "height": 4000, "url": f"https://www.pexels.com/photo/{i}/", "photographer": f"Photographer {i}",
        "photographer_url": "https://www.pexels.com/@p", "alt": about,
        "src": {"large2x": f"https://images.pexels.com/photos/{i}/a.jpeg?w=1880", "medium": f"https://images.pexels.com/photos/{i}/a.jpeg?h=350"},
    }  # fmt: skip


class FakePexels:
    """api.pexels.com with 3 videos for most searches (none for 'only photos'), and 3 photos, each
    showing what was searched for; searches in ``unrelated`` find only office pictures."""

    def __init__(self, status: int = 200, unrelated: tuple[str, ...] = ()) -> None:
        self.status = status
        self.unrelated = unrelated
        self.requests: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        js = {"content-type": "application/json"}
        if req.url.host == "api.pexels.com":
            if self.status != 200:
                return httpx.Response(self.status)
            q = req.url.params.get("query", "")
            about = "office desk laptop" if any(u in q.lower() for u in self.unrelated) else q
            if req.url.path == "/videos/search":
                vids = [] if "only photos" in q else [_video(i, about) for i in (9001, 9002, 9003)]
                return httpx.Response(
                    200, content=json.dumps({"total_results": len(vids), "videos": vids}), headers=js
                )
            if req.url.path == "/v1/search":
                return httpx.Response(
                    200,
                    content=json.dumps(
                        {"total_results": 3, "photos": [_photo(i, about) for i in (501, 502, 503)]}
                    ),
                    headers=js,
                )
            if req.url.path.startswith("/videos/videos/"):
                return httpx.Response(
                    200, content=json.dumps(_video(int(req.url.path.rsplit("/", 1)[1]))), headers=js
                )
            if req.url.path.startswith("/v1/photos/"):
                return httpx.Response(
                    200, content=json.dumps(_photo(int(req.url.path.rsplit("/", 1)[1]))), headers=js
                )
            return httpx.Response(404)
        if req.url.host == "videos.pexels.com":
            return httpx.Response(200, content=MP4, headers={"content-type": "video/mp4"})
        return httpx.Response(200, content=photo(1280, 720), headers={"content-type": "image/jpeg"})

    def http(self, hosts: Any, **_: Any) -> stock.StockHttp:
        return _Real(hosts, transport=httpx.MockTransport(self), resolver=lambda h, p: PUBLIC)


_Real = stock.StockHttp


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def pexels(monkeypatch: pytest.MonkeyPatch) -> FakePexels:
    fake = FakePexels()
    monkeypatch.setattr(stock, "StockHttp", fake.http)
    return fake


def _connect(db: Session, box: Any) -> None:
    registry.set_family_key(db, box, "pexels", "p" * 40)
    db.get_one(ProviderRegistry, "pexels:stock").enabled = True
    db.commit()


def test_stock_first_gives_videos_then_photos_and_keeps_charts_drawn(
    owner_client: tuple[TestClient, dict[str, str]], pexels: FakePexels, db: Session
) -> None:
    client, _h = owner_client
    box = client.app.state.secret_box  # type: ignore[attr-defined]
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, scenes = project_with_storyboard(db)
    scenes[1].template_params = {**scenes[1].template_params, "_stock_search_terms": ["only photos please"]}
    extra = Scene(
        id=uuid.uuid4(), storyboard_id=scenes[0].storyboard_id, position=4, narration="Sleep fell by 30 %.",
        visual_instruction="Bar chart", duration_s=scenes[0].duration_s, style="chart", is_hook=False,
        template_id="bar_chart", template_params={"_stock_search_terms": ["sleep chart"]},
    )  # fmt: skip
    db.add(extra)
    db.commit()
    all_scenes = [*scenes, extra]

    # Nothing happens until a provider is connected.
    assert fill_scenes(db, box, data_dir, project, all_scenes).videos == 0 and pexels.requests == []
    _connect(db, box)
    result = fill_scenes(db, box, data_dir, project, all_scenes)
    db.commit()
    assert (result.videos, result.photos, result.kept) == (2, 1, 1)
    assert "chart" in result.notes[4] and extra.template_id == "bar_chart"  # research numbers stay drawn

    searches = [r for r in pexels.requests if r.url.path.endswith("/search")]
    assert searches[0].url.path == "/videos/search"  # videos first
    assert searches[0].url.params["orientation"] == "landscape" and searches[0].url.params["size"] == "medium"
    photo_search = next(r for r in searches if r.url.path == "/v1/search")
    assert photo_search.url.params["size"] == "large"  # high-quality photos

    first, second, third = (db.get_one(Scene, s.id) for s in scenes)
    assert first.treatment == second.treatment == third.treatment == "STOCK_MEDIA"
    assert {first.template_params["_stock_id"], third.template_params["_stock_id"]} == {
        "9001",
        "9002",
    }  # each used once
    assert second.template_params["_stock_id"] == "501"
    clip = db.get_one(MediaAsset, uuid.UUID(first.template_params["media_asset_id"]))
    rights = db.get_one(AssetRights, clip.id)
    assert clip.kind == "VIDEO_CLIP" and clip.origin == "STOCK_FREE_API" and clip.width == 1920
    assert (
        rights.rights_basis == "STOCK_FREE_LICENCE"
        and rights.attribution_text == "Video by Filmer 9001 on Pexels"
    )
    assert rights.lineage["chosen_by"].startswith("TubeForge (stock first")
    key = db.get_one(AssetRights, first.visual_asset_id)  # keyframe (the provider's thumbnail here)
    assert key.licence_name == "Pexels License" and key.lineage["derived_from"] == str(clip.id)

    # Run again: scenes that already show stock are left alone.
    asked = len(pexels.requests)
    assert fill_scenes(db, box, data_dir, project, all_scenes).videos == 0 and len(pexels.requests) == asked


def test_long_scenes_get_extra_stock_pictures_for_their_sentences(
    owner_client: tuple[TestClient, dict[str, str]], pexels: FakePexels, db: Session
) -> None:
    """Gap G7: about one extra picture per 5 s of a scene, searched with the words it plays under."""
    client, _h = owner_client
    box = client.app.state.secret_box  # type: ignore[attr-defined]
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    project, scenes = project_with_storyboard(db)
    long = scenes[0]
    long.duration_s = Decimal("24.0")
    long.narration = (
        "Late dinners keep your stomach busy at night. Digestion raises your core temperature. "
        "A warm body falls asleep more slowly. Deep sleep gets shorter and lighter. "
        "Muscles repair less during the night. Morning energy drops as a result."
    )
    db.commit()
    _connect(db, box)
    result = fill_scenes(db, box, data_dir, project, [long])  # the fake site has 3 clips and 3 photos
    db.commit()
    first = db.get_one(Scene, long.id)
    shots = first.template_params["shots"]
    assert extra_needed(first, "LONG") == 4 and result.shots >= 4 and len(shots) == 4
    assert [s["kind"] for s in shots[:2]] == ["video", "photo"]  # clips and photos take turns
    picked = [(s["provider"], s["id"]) for s in shots]
    assert len(set(picked)) == 4 and ("pexels", first.template_params["_stock_id"]) not in picked  # once each
    for s in shots:
        asset = db.get_one(MediaAsset, uuid.UUID(s["asset_id"]))
        rights = db.get_one(AssetRights, asset.id)
        assert asset.origin == "STOCK_FREE_API" and rights.attribution_text and rights.commercial_use_allowed
        assert rights.lineage["scene_id"] == str(first.id)
    queries = [r.url.params.get("query") for r in pexels.requests if r.url.path.endswith("/search")]
    assert any(q.startswith("Digestion raises") or q.startswith("warm body") for q in queries)
    # run again: nothing more is fetched for a scene that already has its pictures
    asked = len(pexels.requests)
    assert fill_scenes(db, box, data_dir, project, [long]).shots == 0 and len(pexels.requests) == asked


class FakeSites(FakePexels):
    """Pexels as above, plus pixabay.com, which has snow leopard photos and nothing else."""

    LEOPARD: ClassVar[dict[str, Any]] = {
        "id": 777, "pageURL": "https://pixabay.com/photos/snow-leopard-777/", "user": "Wild", "user_id": 5,
        "tags": "snow leopard, big cat, mountain", "imageWidth": 5000, "imageHeight": 3000,
        "webformatURL": "https://cdn.pixabay.com/photo/777_640.jpg", "largeImageURL": "https://cdn.pixabay.com/photo/777_1280.jpg",
    }  # fmt: skip

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.host != "pixabay.com":
            return super().__call__(req)
        self.requests.append(req)
        video = req.url.path.endswith("/videos/")
        hit = not video and ("leopard" in req.url.params.get("q", "") or req.url.params.get("id") == "777")
        hits = [self.LEOPARD] if hit else []
        return httpx.Response(
            200,
            content=json.dumps({"totalHits": len(hits), "hits": hits}),
            headers={"content-type": "application/json"},
        )


def test_the_most_related_picture_is_taken_from_whichever_free_site_has_it(
    owner_client: tuple[TestClient, dict[str, str]], monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    """Owner request 2026-12-14: pick what fits the script; if one free site has nothing related, ask
    the next. Nothing unrelated is ever used: the scene keeps its drawn picture instead."""
    client, _h = owner_client
    box = client.app.state.secret_box  # type: ignore[attr-defined]
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    sites = FakeSites(unrelated=("leopard", "zzz"))
    monkeypatch.setattr(stock, "StockHttp", sites.http)
    project, scenes = project_with_storyboard(db)
    leopard, odd = scenes[0], scenes[1]
    leopard.template_params = {**leopard.template_params, "_stock_search_terms": ["snow leopard"]}
    odd.template_params = {**odd.template_params, "_stock_search_terms": ["quantum widget zzz"]}
    odd.narration = "Zzz quantum widget."
    _connect(db, box)
    registry.set_family_key(db, box, "pixabay", "x" * 34)
    db.get_one(ProviderRegistry, "pixabay:stock").enabled = True
    db.commit()

    result = fill_scenes(db, box, data_dir, project, [leopard, odd])
    db.commit()
    assert (result.videos, result.photos, result.kept) == (0, 1, 1)
    got = db.get_one(Scene, leopard.id).template_params
    assert (got["_stock_provider"], got["_stock_id"], got["_stock_match"]) == ("pixabay", "777", 1.0)
    hosts = [r.url.host for r in sites.requests if r.url.path.endswith(("/search", "/api/", "/videos/"))]
    assert hosts[:2] == ["api.pexels.com", "pixabay.com"]  # Pexels had only office pictures: next site
    assert "no related" in result.notes[odd.position] and db.get_one(Scene, odd.id).treatment != "STOCK_MEDIA"


def test_search_words_come_from_the_plan_or_the_visual_idea() -> None:
    scene = Scene(template_params={"_stock_search_terms": ["misty forest"]}, visual_instruction="x")
    assert search_terms(scene) == ["misty forest"]
    scene = Scene(
        template_params={}, visual_instruction="Show a close up of the chef plating dessert at night"
    )
    assert search_terms(scene) == ["chef plating dessert night"]
    assert keywords("Because the body has to digest a heavy dinner late at night.") == "body digest heavy"
    short = Scene(narration="One. Two.", duration_s=Decimal("3.0"))
    assert extra_needed(short, "LONG") == 0 and beat_terms(short, "LONG") == []
    assert extra_needed(short, "SHORT") == 1  # a Short changes picture about every 2 s


def test_connect_saves_the_key_switches_on_and_tests_it(
    owner_client: tuple[TestClient, dict[str, str]], monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    client, h = owner_client
    bad = FakePexels(status=401)
    monkeypatch.setattr(stock, "StockHttp", bad.http)
    r = client.post("/api/v1/stock/pexels/connect", json={"secret": "wrong" + "-" * 8}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["working"] is False and "refused the API key" in r.json()["message"]
    good = FakePexels()
    monkeypatch.setattr(stock, "StockHttp", good.http)
    r = client.post("/api/v1/stock/pexels/connect", json={"secret": "p" * 40}, headers=h)
    body = r.json()
    assert body["working"] is True and body["provider"]["enabled"] and body["provider"]["has_key"]
    assert "works" in body["message"] and good.requests[0].headers["authorization"] == "p" * 40
    assert "p" * 40 not in r.text  # the key never comes back


def test_fill_with_stock_needs_a_connected_provider(
    owner_client: tuple[TestClient, dict[str, str]], pexels: FakePexels, db: Session, env: Env
) -> None:
    client, h = owner_client
    project, _ = project_with_storyboard(db)
    url = f"/api/v1/projects/{project.id}/stock-fill"
    off = client.post(url, headers=h)
    assert off.status_code == 409 and off.json()["code"] == "STOCK_OFF"
    client.put(f"/api/v1/providers/{path('pexels:stock')}/credentials", json={"secret": "p" * 40}, headers=h)
    client.patch(f"/api/v1/providers/{path('pexels:stock')}", json={"enabled": True}, headers=h)
    ok = client.post(url, headers=h)
    assert ok.status_code == 202, ok.text
    (args,) = [
        r[0] for r in env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.stock_fill'")
    ]  # type: ignore[misc]
    assert args == {"project_id": str(project.id)}


def test_a_source_without_a_key_is_switched_on_and_tested_in_one_step(
    owner_client: tuple[TestClient, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, h = owner_client
    seen: list[httpx.Request] = []

    def commons(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(
            200, content=json.dumps({"query": {"pages": []}}), headers={"content-type": "application/json"}
        )

    monkeypatch.setattr(
        stock,
        "StockHttp",
        lambda hosts, **_: _Real(hosts, transport=httpx.MockTransport(commons), resolver=lambda h, p: PUBLIC),
    )
    r = client.post("/api/v1/stock/wikimedia/connect", json={}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["working"] and body["provider"]["enabled"] and not body["provider"]["needs_key"]
    assert seen[0].url.host == "commons.wikimedia.org"
    needs = client.post("/api/v1/stock/unsplash/connect", json={}, headers=h)
    assert needs.status_code == 422 and needs.json()["code"] == "STOCK_KEY"
