"""Phase 8 step D4: free stock (Pexels, Pixabay) — off by default, cached search, one-item import."""
# ruff: noqa: E501  (recorded provider answers, table-style requests)

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from tubeforge_agents.stock_media import import_for_scene

from tests.integration.conftest import Env
from tests.integration.test_agents_providers_api import path, reauth
from tests.integration.test_storyboard_api import project_with_storyboard
from tests.unit.test_scene_media import photo
from tests.unit.test_stock import PEXELS_PHOTO, PUBLIC
from tubeforge import stock
from tubeforge.db.models import AssetRights, MediaAsset, Scene, UsageRecord

pytestmark = pytest.mark.integration
PEXELS = "pexels:stock"


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


class FakePexels:
    """Answers like api.pexels.com and images.pexels.com; counts what was asked."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.url.host == "api.pexels.com":
            if req.url.path == "/v1/search":
                return httpx.Response(
                    200, content=json.dumps({"total_results": 1, "photos": [PEXELS_PHOTO]}),
                    headers={"content-type": "application/json"},
                )  # fmt: skip
            if req.url.path == "/v1/photos/2014422":
                return httpx.Response(
                    200, content=json.dumps(PEXELS_PHOTO), headers={"content-type": "application/json"}
                )
            return httpx.Response(404)
        return httpx.Response(200, content=photo(800, 450), headers={"content-type": "image/jpeg"})

    def http(self, hosts: Any, **_: Any) -> stock.StockHttp:
        return _Real(hosts, transport=httpx.MockTransport(self), resolver=lambda h, p: PUBLIC)


_Real = stock.StockHttp


@pytest.fixture
def pexels(monkeypatch: pytest.MonkeyPatch) -> FakePexels:
    fake = FakePexels()
    monkeypatch.setattr(stock, "StockHttp", fake.http)
    return fake


def test_stock_is_off_until_the_owner_adds_a_key_and_switches_it_on(
    owner_client: tuple[TestClient, dict[str, str]], pexels: FakePexels
) -> None:
    client, h = owner_client
    listed = client.get("/api/v1/stock/providers").json()
    got = [(p["name"], p["enabled"], p["has_key"], p["needs_key"]) for p in listed["free"]]
    assert got[:3] == [
        ("pexels", False, False, True),
        ("pixabay", False, False, True),
        ("unsplash", False, False, True),
    ]
    assert [x[0] for x in got[3:]] == ["wikimedia", "nasa", "openverse"] and not any(x[1] for x in got)
    assert listed["paid"] and not any(s["configured"] for s in listed["paid"])
    search = {"provider": "pexels", "q": "desert rocks"}
    off = client.get("/api/v1/stock/search", params=search)
    assert off.status_code == 409 and off.json()["code"] == "STOCK_OFF"
    assert (
        client.patch(f"/api/v1/providers/{path(PEXELS)}", json={"enabled": True}, headers=h).status_code
        == 200
    )
    no_key = client.get("/api/v1/stock/search", params=search)
    assert no_key.status_code == 409 and no_key.json()["code"] == "STOCK_KEY"
    assert pexels.requests == []  # nothing was sent anywhere yet
    r = client.put(f"/api/v1/providers/{path(PEXELS)}/credentials", json={"secret": "p" * 40}, headers=h)
    assert r.status_code == 204
    assert client.get("/api/v1/stock/providers").json()["free"][0]["has_key"] is True


def test_search_is_cached_previews_come_through_the_api_and_one_item_becomes_a_scene(
    owner_client: tuple[TestClient, dict[str, str]], pexels: FakePexels, db: Session, env: Env
) -> None:
    client, h = owner_client
    client.patch(f"/api/v1/providers/{path(PEXELS)}", json={"enabled": True}, headers=h)
    client.put(f"/api/v1/providers/{path(PEXELS)}/credentials", json={"secret": "p" * 40}, headers=h)

    first = client.get("/api/v1/stock/search", params={"provider": "pexels", "q": "Desert  rocks"})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False and body["credit_line"] == "Photos and videos provided by Pexels"
    (item,) = body["items"]
    assert item["credit"] == "Photo by Joey Farina on Pexels" and "download_url" not in item
    assert item["preview_url"].startswith("/api/v1/stock/preview?provider=pexels&u=https")
    again = client.get("/api/v1/stock/search", params={"provider": "pexels", "q": "desert rocks"}).json()
    assert again["cached"] is True and len(pexels.requests) == 1  # the 24-hour cache answered
    assert pexels.requests[0].headers["authorization"] == "p" * 40
    used = db.scalar(
        select(func.count()).where(
            UsageRecord.provider_code == PEXELS, UsageRecord.kind == "SETTLE", UsageRecord.period_key.like("____-__")
        )
    )  # fmt: skip
    assert used == 1  # counted once against the monthly free limit

    pic = client.get(item["preview_url"])
    assert pic.status_code == 200 and pic.headers["content-type"] == "image/jpeg"
    assert pexels.requests[-1].url.host == "images.pexels.com"
    evil = client.get(
        "/api/v1/stock/preview", params={"provider": "pexels", "u": "https://evil.example/x.jpg"}
    )
    assert evil.status_code == 502 and evil.json()["code"] == "STOCK_BLOCKED"

    # The owner picks the one photo for a scene; the job reads it again from the API by id.
    project, scenes = project_with_storyboard(db)
    url = f"/api/v1/projects/{project.id}/scenes/{scenes[1].id}/stock"
    pick = {"provider": "pexels", "kind": "photo", "item_id": "2014422", "template_id": "ken_burns_photo"}
    assert client.post(url, json={**pick, "confirm": False}, headers=h).status_code == 422
    assert client.post(url, json={**pick, "item_id": "../x", "confirm": True}, headers=h).status_code == 400
    queued = client.post(url, json={**pick, "caption": "Dawn", "confirm": True}, headers=h)
    assert queued.status_code == 202, queued.text
    (args,) = [
        r[0]
        for r in env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.stock_import'")
    ]  # type: ignore[misc]
    assert args["item_id"] == "2014422" and args["user_id"] == str(env.owner.id)

    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    scene = import_for_scene(
        db, client.app.state.secret_box, data_dir, uuid.UUID(args["scene_id"]), "pexels", "photo",  # type: ignore[attr-defined]
        args["item_id"], args["template_id"], args["caption"], user_id=args["user_id"],
        http=pexels.http(stock.PROVIDERS["pexels"].hosts),
    )  # fmt: skip
    db.commit()
    asked = [str(r.url) for r in pexels.requests[-2:]]
    assert asked[0] == "https://api.pexels.com/v1/photos/2014422" and asked[1].endswith("w=1880")
    assert scene.treatment == "STOCK_MEDIA" and scene.template_params["caption"] == "Dawn"
    media = db.get_one(MediaAsset, uuid.UUID(scene.template_params["media_asset_id"]))
    rights = db.get_one(AssetRights, media.id)
    assert media.origin == "STOCK_FREE_API" and media.kind == "IMAGE"
    assert rights.rights_basis == "STOCK_FREE_LICENCE" and rights.licence_name == "Pexels License"
    assert rights.commercial_use_allowed and rights.source_asset_id == "2014422"
    assert rights.attribution_text == "Photo by Joey Farina on Pexels"
    assert rights.source_url == "https://www.pexels.com/photo/2014422/"
    assert rights.lineage["chosen_by"] == str(env.owner.id) and rights.lineage["terms_checked"]
    key = db.get_one(AssetRights, scene.visual_asset_id)
    assert key.licence_name == "Pexels License" and key.lineage["derived_from"] == str(media.id)
    assert db.get(Scene, scenes[1].id) is not None


def test_rows_without_an_adapter_can_never_be_switched_on(
    owner_client: tuple[TestClient, dict[str, str]],
) -> None:
    client, h = owner_client
    spike = client.patch(
        f"/api/v1/providers/{path('cloudflare:flux-1-schnell')}", json={"enabled": True}, headers=h
    )
    assert spike.status_code == 409 and spike.json()["code"] == "NOT_CONFIGURED"
    reauth(client, h)
    step1 = client.post(
        f"/api/v1/providers/{path('shutterstock:stock')}/paid-activation/step1",
        json={"acknowledge_cost": True}, headers=h,
    )  # fmt: skip
    assert step1.status_code == 409 and step1.json()["code"] == "NOT_CONFIGURED"
    rows = {p["code"]: p for p in client.get("/api/v1/providers").json()}
    assert rows[PEXELS]["enabled"] is False and rows["pixabay:stock"]["tier"] == "F"
    assert rows["shutterstock:stock"]["tier"] == "P" and rows["shutterstock:stock"]["enabled"] is False
