"""SEMRS brand kit pictures in the asset library (ADR-0044): rights recorded, safe to re-run."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from tests.integration.conftest import Env, login
from tubeforge.assets.brand_kit import KITS, import_kit, pictures
from tubeforge.db.models import AssetRights, MediaAsset

pytestmark = pytest.mark.integration


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


def test_the_kit_goes_into_the_library_once_with_rights(env: Env, db: Session) -> None:
    data_dir: Path = env.app_settings.resolved_data_dir
    total = len(pictures(KITS / "semrs"))
    first = import_kit(db, data_dir)
    db.commit()
    assert first.added + first.skipped == total and first.added > 40
    again = import_kit(db, data_dir)
    assert (again.added, again.skipped) == (0, total)

    rows = db.execute(
        select(MediaAsset, AssetRights).join(AssetRights, AssetRights.asset_id == MediaAsset.id)
    ).all()
    kit = [(a, r) for a, r in rows if r.lineage.get("brand_kit") == "semrs"]
    assert len(kit) == first.added
    for asset, rights in kit:
        assert asset.kind == "IMAGE" and asset.width and asset.height and rights.commercial_use_allowed
        if rights.lineage["file"].startswith("emoji/"):
            assert rights.rights_basis == "STOCK_FREE_LICENCE" and "Open Font" in rights.licence_name
        else:
            assert rights.rights_basis == "OWNER_CREATED"

    with env.client() as client:
        login(client)
        mark = next(a for a, r in kit if r.lineage["file"] == "logo/semrs-mark.png")
        got = client.get(f"/api/v1/assets/{mark.id}/download")
        assert got.status_code == 200 and got.headers["content-type"] == "image/png"
        assert 'filename="semrs-logo-semrs-mark.png"' in got.headers["content-disposition"]


def test_a_missing_kit_is_reported(env: Env, db: Session, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        import_kit(db, env.app_settings.resolved_data_dir, folder=tmp_path / "nope")
