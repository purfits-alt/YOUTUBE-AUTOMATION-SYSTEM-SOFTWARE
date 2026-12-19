"""Channel art and the video watermark end to end (Phase 8 step A; owner request 2026-11-15).

Roadmap acceptance: logo 800×800 and banner 2560×1440 generated from the blueprint, each with a
rights record; the chosen files are what the Branding Studio and the setup kit show; they download
as PNG; TubeForge makes no YouTube call that changes the channel.
"""

from __future__ import annotations

import io
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tubeforge_media import channel_art as ca

from tests.integration.conftest import Env, login
from tubeforge.db.ids import uuid7
from tubeforge.db.models import AssetRights, Channel, ChannelArt, ChannelStrategy, JobProgress, MediaAsset

pytestmark = pytest.mark.integration
BLUEPRINT = {
    "positioning": "Practical guides to running open AI models on your own computer.",
    "brand": {
        "palette": [
            {"hex": "#0F172A", "role": "Primary dark"},
            {"hex": "#F8FAFC", "role": "Light"},
            {"hex": "#22C55E", "role": "Accent"},
            {"hex": "#38BDF8", "role": "Secondary"},
        ],
        "contrast_pair": {"text": "#F8FAFC", "background": "#0F172A", "ratio": 17.85},
        "fonts": [{"family": "Inter", "use": "HEADLINE", "licence": "OFL-1.1"}],
    },
}


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def api(env: Env) -> Iterator[tuple[TestClient, dict[str, str]]]:
    with env.client() as client:
        yield client, login(client)


def idem(h: dict[str, str]) -> dict[str, str]:
    return {**h, "Idempotency-Key": str(uuid.uuid4())}


def channel(db: Session, blueprint: bool = True) -> Channel:
    ch = Channel(id=uuid7(), name="Open Node AI", state="ACTIVE", content_language="en")
    db.add(ch)
    db.flush()
    if blueprint:
        db.add(
            ChannelStrategy(id=uuid7(), channel_id=ch.id, version=1, status="APPROVED", blueprint=BLUEPRINT)
        )
    db.commit()
    return ch


def logo_png() -> bytes:
    img = Image.new("RGBA", (600, 300), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((100, 50, 500, 250), fill=(10, 90, 200, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_generate_choose_and_download_channel_art(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    client, h = api
    data_dir: Path = env.app_settings.resolved_data_dir
    ch = channel(db)
    base = f"/api/v1/channels/{ch.id}/channel-art"
    empty = client.get(base).json()
    assert (empty["logos"], empty["banners"], empty["chosen_logo"], empty["watermark"]) == (
        [],
        [],
        None,
        None,
    )
    assert (
        empty["blueprint"]["default_tagline"]
        == "Practical guides to running open AI models on your own computer"
    )

    queued = client.post(f"{base}/generate", json={"tagline": "Open AI, on your own PC"}, headers=idem(h))
    assert queued.status_code == 202
    (args, queue) = env.sql(
        "SELECT args, queue_name FROM procrastinate_jobs WHERE task_name LIKE '%media.channel_art'"
    )[0]
    assert queue == "heavy" and args == {
        "channel_id": str(ch.id),
        "tagline": "Open AI, on your own PC",
        "colours": None,  # a blueprint's palette is used
    }
    assert client.get(base).json()["job"]["status"] == "QUEUED"  # shown live on the page and the Pipeline

    # The heavy worker draws them (called directly here).
    rows = ca.generate_channel_art(db, data_dir, ch.id, tagline="Open AI, on your own PC")
    db.commit()
    assert [(r.role, r.batch, r.variant) for r in rows] == [
        ("LOGO", 1, 1), ("LOGO", 1, 2), ("LOGO", 1, 3), ("BANNER", 1, 1), ("BANNER", 1, 2), ("BANNER", 1, 3),
    ]  # fmt: skip
    for row in rows:
        asset = db.get_one(MediaAsset, row.asset_id)
        rights = db.get_one(AssetRights, asset.id)
        assert (asset.kind, asset.origin, asset.mime_type, asset.channel_id) == (
            "IMAGE",
            "PROCEDURAL",
            "image/png",
            ch.id,
        )
        assert (rights.rights_basis, rights.commercial_use_allowed) == ("SYSTEM_GENERATED", True)
        assert rights.lineage["font"]["licence"] == "OFL-1.1" and rights.lineage["text_contrast"] >= 4.5
        size = (800, 800) if row.role == "LOGO" else (2560, 1440)
        with Image.open(io.BytesIO(ca.read_blob(data_dir, asset))) as img:
            assert img.size == size == (asset.width, asset.height)

    art = client.get(base).json()
    assert [a["variant"] for a in art["logos"]] == [1, 2, 3] and len(art["banners"]) == 3
    # Design 1 is picked straight away, so the setup kit is complete (owner request 2026-12-14).
    assert (art["chosen_logo"]["variant"], art["chosen_banner"]["variant"]) == (1, 1)
    # Banner 3 carries the topic pattern (AI models → circuit lines, ADR-0046).
    assert {a["style"] for a in art["banners"]} == {"Bold centre", "Gradient left", "Band · Circuit"}

    # Pick logo 2, then banner 3; picking another logo moves the pick.
    pick = client.post(f"{base}/{art['logos'][1]['id']}/choose", headers=h).json()
    assert pick["chosen_logo"]["variant"] == 2
    client.post(f"{base}/{art['banners'][2]['id']}/choose", headers=h)
    pick = client.post(f"{base}/{art['logos'][0]['id']}/choose", headers=h).json()
    assert (pick["chosen_logo"]["variant"], pick["chosen_banner"]["variant"]) == (1, 3)
    chosen = db.scalars(
        select(ChannelArt).where(ChannelArt.channel_id == ch.id, ChannelArt.chosen.is_(True))
    ).all()
    assert sorted((c.role, c.variant) for c in chosen) == [("BANNER", 3), ("LOGO", 1)]

    # A second generation is a new batch; the picks stay until the owner picks again.
    ca.generate_channel_art(db, data_dir, ch.id)
    db.commit()
    again = client.get(base).json()
    assert {a["batch"] for a in again["logos"]} == {2} and again["chosen_logo"]["batch"] == 1

    file = client.get(pick["chosen_banner"]["download_url"])
    assert file.status_code == 200 and file.headers["content-type"] == "image/png"
    assert 'filename="open-node-ai-banner-3.png"' in file.headers["content-disposition"]
    assert file.content.startswith(b"\x89PNG")

    # An asset without a rights record is never served.
    bare = MediaAsset(
        id=uuid7(), kind="IMAGE", mime_type="image/png", size_bytes=1, sha256="0" * 64,
        origin="OWNER_UPLOAD", retention_class="MASTER", created_by_type="USER", created_by_id="x",
    )  # fmt: skip
    db.add(bare)
    db.commit()
    assert client.get(f"/api/v1/assets/{bare.id}/download").status_code == 404
    library = client.get(f"/api/v1/assets?channel_id={ch.id}").json()["items"]
    assert len(library) == 12 and all(a["download_url"] and a["licence"] for a in library)


def test_a_channel_without_a_blueprint_is_drawn_from_the_owners_colours(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    """A new or hand-added channel gets its logo and banner too (owner request 2026-12-19)."""
    client, h = api
    data_dir: Path = env.app_settings.resolved_data_dir
    ch = channel(db, blueprint=False)
    base = f"/api/v1/channels/{ch.id}/channel-art"
    assert client.get(base).json()["blueprint"] is None
    bad = client.post(f"{base}/generate", json={"colours": ["red"]}, headers=idem(h))
    assert bad.status_code == 400  # not a #RRGGBB colour
    colours = ["#7C2D12", "#FFF7ED", "#F97316"]
    r = client.post(f"{base}/generate", json={"colours": colours, "tagline": "Hands-on AI"}, headers=idem(h))
    assert r.status_code == 202
    (args,) = env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.channel_art'")[0]
    assert args == {"channel_id": str(ch.id), "tagline": "Hands-on AI", "colours": colours}

    rows = ca.generate_channel_art(db, data_dir, ch.id, tagline="Hands-on AI", colours=colours)
    db.commit()
    assert len(rows) == 6 and all(r.strategy_id is None for r in rows)
    art = client.get(base).json()
    assert art["chosen_logo"]["variant"] == 1 and art["chosen_banner"]["variant"] == 1
    rights = db.get_one(AssetRights, rows[0].asset_id)
    assert rights.lineage["palette"] == colours and rights.lineage["blueprint_strategy_id"] is None
    # No colours at all still draws, from the calm default palette.
    assert len(ca.generate_channel_art(db, data_dir, ch.id)) == 6
    db.commit()
    assert client.post(f"{base}/{uuid7()}/choose", headers=h).status_code == 404


def test_watermark_from_the_owners_own_logo(
    api: tuple[TestClient, dict[str, str]], db: Session, env: Env
) -> None:
    client, h = api
    data_dir: Path = env.app_settings.resolved_data_dir
    ch = channel(db)
    url = f"/api/v1/channels/{ch.id}/watermark"
    png = {**idem(h), "Content-Type": "image/png"}
    r = client.post(url, content=logo_png(), headers=png)
    assert (r.status_code, r.json()["code"]) == (422, "CONFIRM_OWNERSHIP")
    r = client.post(f"{url}?confirm_owned=true", content=b"%PDF-1.7 not an image", headers=idem(png))
    assert (r.status_code, r.json()["code"]) == (415, "UNSUPPORTED_TYPE")
    r = client.post(
        f"{url}?confirm_owned=true",
        content=b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024),
        headers=idem(png),
    )
    assert (r.status_code, r.json()["code"]) == (413, "TOO_LARGE")

    r = client.post(f"{url}?confirm_owned=true", content=logo_png(), headers=idem(png))
    assert r.status_code == 202
    (args,) = env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.watermark'")[0]
    source = db.get_one(MediaAsset, uuid.UUID(args["source_asset_id"]))  # type: ignore[index]
    rights = db.get_one(AssetRights, source.id)
    assert (source.origin, rights.rights_basis, rights.verified_by) == (
        "OWNER_UPLOAD",
        "OWNER_CREATED",
        env.owner.id,
    )
    assert db.scalar(select(JobProgress.kind).where(JobProgress.entity_id == ch.id)) == "media.watermark"

    mark = ca.make_watermark(db, data_dir, ch.id, source.id)
    db.commit()
    out = client.get(f"/api/v1/channels/{ch.id}/channel-art").json()["watermark"]
    assert (out["id"], out["width"], out["height"], out["chosen"]) == (str(mark.id), 150, 150, True)
    with Image.open(io.BytesIO(client.get(out["download_url"]).content)) as img:
        assert img.size == (150, 150) and img.mode == "RGBA"

    # Art TubeForge drew itself cannot become the watermark (only the owner's own logo).
    art = ca.generate_channel_art(db, data_dir, ch.id)
    db.commit()
    with pytest.raises(ca.ArtError, match="your own logo"):
        ca.make_watermark(db, data_dir, ch.id, art[0].asset_id)


def test_new_blueprint_draws_and_picks_fresh_art_and_the_reconciler_fills_gaps(db: Session, env: Env) -> None:
    """Owner request 2026-12-14: logo and banner follow the channel's content without a button press."""
    from datetime import UTC, datetime, timedelta

    from tubeforge.orchestrator import reconciler

    data_dir: Path = env.app_settings.resolved_data_dir
    ch = channel(db)
    old = db.scalars(select(ChannelStrategy).where(ChannelStrategy.channel_id == ch.id)).one()
    old.approved_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()

    # An approved blueprint without art (e.g. approved before this was automatic) gets it queued once.
    res = reconciler.reconcile(db)
    assert res.channel_art == [str(ch.id)]
    assert reconciler.reconcile(db).channel_art == []  # the job is live: not queued twice
    db.commit()
    ca.generate_channel_art(db, data_dir, ch.id)
    db.commit()

    # A new blueprint version replaces the earlier pick with design 1 of the new art.
    old.status = "SUPERSEDED"
    new = ChannelStrategy(id=uuid7(), channel_id=ch.id, version=2, status="APPROVED", blueprint=BLUEPRINT,
                          approved_at=datetime.now(UTC))  # fmt: skip
    db.add(new)
    db.commit()
    ca.generate_channel_art(db, data_dir, ch.id)
    db.commit()
    chosen = db.scalars(select(ChannelArt).where(ChannelArt.channel_id == ch.id, ChannelArt.chosen.is_(True)))
    assert sorted((c.role, c.batch, c.variant, c.strategy_id) for c in chosen) == [
        ("BANNER", 2, 1, new.id), ("LOGO", 2, 1, new.id),
    ]  # fmt: skip
    env.sql("DELETE FROM procrastinate_jobs")
    assert reconciler.reconcile(db, now=datetime.now(UTC) + timedelta(hours=1)).channel_art == []  # has art


def test_related_free_photos_become_banner_and_logo_backgrounds(
    owner_client: tuple[TestClient, dict[str, str]], db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner request 2026-12-19 (ADR-0046): pictures related to the channel, from a free site."""
    from tubeforge_agents.brand_pictures import draw_channel_art

    from tests.integration.test_stock_first import FakePexels, _connect
    from tubeforge import stock

    client, _h = owner_client
    box = client.app.state.secret_box  # type: ignore[attr-defined]
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    ch = channel(db)
    # No free site connected yet: drawn only, with the reason.
    rows, note = draw_channel_art(db, box, data_dir, ch.id)
    assert "No free stock site is connected" in note and len(rows) == 6
    db.commit()

    fake = FakePexels()
    monkeypatch.setattr(stock, "StockHttp", fake.http)
    _connect(db, box)
    rows, note = draw_channel_art(db, box, data_dir, ch.id, tagline="Open AI, on your own PC")
    db.commit()
    assert note.startswith("Photo: Photo by Photographer")
    searched = [r.url.params.get("query") for r in fake.requests if r.url.path == "/v1/search"]
    assert searched[0] == "Practical guides running open"  # the blueprint's positioning words
    styles = {(r.role, r.variant): db.get_one(AssetRights, r.asset_id).lineage["style"] for r in rows}
    assert styles == {
        ("LOGO", 1): "Monogram ring", ("LOGO", 2): "Gradient", ("LOGO", 3): "Photo monogram",
        ("BANNER", 1): "Photo centre", ("BANNER", 2): "Photo band", ("BANNER", 3): "Band · Circuit",
    }  # fmt: skip
    photo_banner = next(r for r in rows if (r.role, r.variant) == ("BANNER", 1))
    rights = db.get_one(AssetRights, photo_banner.asset_id)
    assert "photo: Photo by Photographer" in (rights.licence_name or "")
    assert rights.lineage["text_contrast"] >= 4.5
    source = db.get_one(AssetRights, uuid.UUID(rights.lineage["photo"]["asset_id"]))
    assert (source.rights_basis, source.source_provider, source.lineage["use"]) == (
        "STOCK_FREE_LICENCE",
        "Pexels",
        "channel art",
    )
    assert source.attribution_required is False
    # The new batch's design 1 (the photo banner) is not picked over the earlier pick for this blueprint.
    art = client.get(f"/api/v1/channels/{ch.id}/channel-art").json()
    assert art["banners"][0]["style"] == "Photo centre" and art["chosen_banner"]["style"] == "Bold centre"


def test_owner_designs_a_banner_from_a_free_photo_and_uploads_a_canva_design(
    owner_client: tuple[TestClient, dict[str, str]], db: Session, env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner request 2026-12-19: pick a free photo + text boxes, or bring a design made in Canva."""
    from dataclasses import replace

    from tubeforge_agents import brand_pictures as bpics

    from tests.integration.test_stock_first import FakePexels, _connect
    from tubeforge import stock

    client, h = owner_client
    box = client.app.state.secret_box  # type: ignore[attr-defined]
    data_dir: Path = client.app.state.settings.resolved_data_dir  # type: ignore[attr-defined]
    ch = channel(db)
    base = f"/api/v1/channels/{ch.id}/channel-art"
    texts = [{"text": "Open Node AI"}, {"text": "New video every Friday", "size": "small"}]
    body = {"provider": "pexels", "item_id": "501", "layout": "band", "align": "centre", "confirm": True,
            "texts": texts}  # fmt: skip
    r = client.post(f"{base}/design", json={**body, "confirm": False}, headers=idem(h))
    assert (r.status_code, r.json()["code"]) == (422, "CONFIRM_OWNERSHIP")
    r = client.post(f"{base}/design", json=body, headers=idem(h))
    assert (r.status_code, r.json()["code"]) == (409, "STOCK_OFF")  # the site is not switched on yet

    fake = FakePexels()
    monkeypatch.setattr(stock, "StockHttp", fake.http)
    _connect(db, box)
    r = client.post(f"{base}/design", json=body, headers=idem(h))
    assert r.status_code == 202
    (args,) = env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.banner_design'")[0]
    assert args["texts"] == [  # type: ignore[index]
        {"text": "Open Node AI", "size": "title"},
        {"text": "New video every Friday", "size": "small"},
    ]

    boxes = [ca.TextBox("Open Node AI"), ca.TextBox("New video every Friday", "small")]
    row = bpics.design_banner(db, box, data_dir, ch.id, "pexels", "501", "band", boxes, user_id="owner-1")
    db.commit()
    art = client.get(base).json()
    assert art["chosen_banner"]["id"] == str(row.id) and art["chosen_banner"]["style"] == "Your design · band"
    assert "photo: Photo by Photographer 501 on Pexels" in art["chosen_banner"]["licence"]
    rights = db.get_one(AssetRights, row.asset_id)
    photo = db.get_one(AssetRights, uuid.UUID(rights.lineage["photo"]["asset_id"]))
    assert (photo.rights_basis, photo.source_asset_id, photo.lineage["chosen_by"]) == (
        "STOCK_FREE_LICENCE",
        "501",
        "owner-1",
    )
    assert rights.lineage["texts"] == ["Open Node AI", "New video every Friday"]

    # A photo whose licence asks for a credit line cannot become a banner.
    real_item = stock.item
    monkeypatch.setattr(
        stock, "item", lambda *a, **k: replace(real_item(*a, **k), credit_required=True, licence="CC BY 4.0")
    )
    with pytest.raises(ca.ArtError, match="credit"):
        bpics.design_banner(db, box, data_dir, ch.id, "pexels", "502", "centre", boxes, user_id="owner-1")
    db.rollback()

    # A design made in Canva: confirm the rights, then a worker fits it.
    up = f"{base}/upload?role=BANNER&made_with=Canva"
    png_h = {**idem(h), "Content-Type": "image/png"}
    big = io.BytesIO()
    Image.new("RGB", (3000, 1688), "#7C2D12").save(big, "PNG")
    r = client.post(up, content=big.getvalue(), headers=png_h)
    assert (r.status_code, r.json()["code"]) == (422, "CONFIRM_OWNERSHIP")
    r = client.post(f"{up}&confirm_rights=true", content=big.getvalue(), headers=idem(png_h))
    assert r.status_code == 202
    (args,) = env.sql("SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.art_upload'")[0]
    assert args["role"] == "BANNER"  # type: ignore[index]
    source_id = uuid.UUID(args["source_asset_id"])  # type: ignore[index]
    up_row = ca.add_uploaded_art(db, data_dir, ch.id, source_id, "BANNER")
    db.commit()
    art = client.get(base).json()
    assert art["chosen_banner"]["id"] == str(up_row.id) and art["chosen_banner"]["style"] == "Your upload"
    assert (art["chosen_banner"]["width"], art["chosen_banner"]["height"]) == (2560, 1440)
    assert "Canva" in art["chosen_banner"]["licence"]
    # Too small for a banner: refused with what to do.
    small = io.BytesIO()
    Image.new("RGB", (1546, 423), "#000000").save(small, "PNG")
    r = client.post(f"{up}&confirm_rights=true", content=small.getvalue(), headers=idem(png_h))
    (args,) = env.sql(
        "SELECT args FROM procrastinate_jobs WHERE task_name LIKE '%media.art_upload' "
        "ORDER BY id DESC LIMIT 1"
    )[0]
    with pytest.raises(ca.ArtError, match="at least 2048"):
        ca.add_uploaded_art(db, data_dir, ch.id, uuid.UUID(args["source_asset_id"]), "BANNER")  # type: ignore[index]
