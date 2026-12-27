"""New Admin PCs (C3), Phase 15T T2c (owner decision D-18, ADR-0055).

- Only the owner's Admin PC (C1, the pinned key) makes Admin licences; a C3 never can (D-18 c).
- A locked Admin-edition PC shows its code and opens only with the owner's Admin licence for that
  PC, that has not ended (D-18 b); it then makes its own Admin key and its own Admin account.
- A C3 has its own name and logo; its team member PCs get them in their licence (D-18 a).
"""

from __future__ import annotations

import base64
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, text
from sqlalchemy.orm import Session

from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tubeforge.db.ids import uuid7
from tubeforge.db.models import TeamAdminKey, User
from tubeforge.secrets import SecretBox, default_store
from tubeforge.team import admin_licence as alic
from tubeforge.team import admin_pin, machine
from tubeforge.team import licence as lic

pytestmark = pytest.mark.integration

NEW_ADMIN = "new.admin@example.com"
NEW_PASSWORD = "a long new admin pass phrase 7"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def new_pc(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The new Admin PC's code (both "PCs" of a test share this machine)."""
    monkeypatch.setenv(machine.ENV_OVERRIDE, "new-admin-pc")
    machine.this_pc.cache_clear()
    yield machine.this_pc("test")
    machine.this_pc.cache_clear()


def _box(env: Env) -> SecretBox:
    return SecretBox(default_store(env.app_settings.env))


def _reauth(client: TestClient, h: dict[str, str], password: str = OWNER_PASSWORD) -> None:
    assert client.post("/api/v1/auth/reauth", json={"password": password}, headers=h).status_code == 204


def _owner_pinned(db: Session, env: Env, monkeypatch: pytest.MonkeyPatch) -> bytes:
    """Make this PC the owner's C1: its Admin key is the pinned one."""
    monkeypatch.delenv(admin_pin.TEST_SWITCH)
    row = lic.ensure_admin_key(db, _box(env))
    db.commit()
    monkeypatch.setattr(admin_pin, "OWNER_ADMIN_KEYS", frozenset({lic.fingerprint(row.public_key)}))
    return row.public_key


def _become_a_fresh_pc(db: Session) -> None:
    """The same database now plays an empty new PC: no Admin key, no Admin account."""
    db.execute(delete(TeamAdminKey))
    for user in db.query(User).all():
        user.deleted_at = datetime.now(UTC)
    db.commit()


def test_only_the_owners_pc_makes_admin_licences_and_they_open_a_new_admin_pc(
    env: Env, db: Session, new_pc: str, monkeypatch: pytest.MonkeyPatch, add_user
) -> None:  # type: ignore[no-untyped-def]
    owner_key = _owner_pinned(db, env, monkeypatch)
    with env.client() as client:
        h = login(client)
        listing = client.get("/api/v1/admin-licences", headers=h).json()
        assert listing["owner_pc"] is True and listing["items"] == []
        body = {"email": NEW_ADMIN, "display_name": "Sara", "brand_name": "Sara Studio",
                "pc_code": new_pc, "days": 365}  # fmt: skip
        assert client.post("/api/v1/admin-licences", json=body, headers=h).status_code == 403  # reauth
        _reauth(client, h)
        mine = client.post("/api/v1/admin-licences", json={**body, "email": env.owner.email}, headers=h)
        assert mine.status_code == 409 and mine.json()["code"] == "EMAIL_ON_THIS_PC"
        no_end = client.post("/api/v1/admin-licences", json={**body, "days": 0}, headers=h)
        assert no_end.status_code == 400  # every Admin licence ends (D-18 b)
        issued = client.post("/api/v1/admin-licences", json=body, headers=h)
        assert issued.status_code == 201, issued.text
        token = issued.json()["token"]
        assert token.startswith("TFA1.") and issued.json()["file_name"] == "new.admin.tfadmin"
        item = client.get("/api/v1/admin-licences", headers=h).json()["items"][0]
        assert (item["status"], item["brand_name"], item["pc_code"]) == ("ACTIVE", "Sara Studio", new_pc)
        again = client.post(f"/api/v1/admin-licences/{item['id']}/key", headers=h).json()
        assert again["token"] == token
        row = db.execute(text("select token_enc from admin_licences")).scalar_one()
        assert b"TFA1." not in bytes(row)  # sealed with the master key

    _become_a_fresh_pc(db)
    with env.client() as client:
        status = client.get("/api/v1/team/status").json()
        assert (status["licensed"], status["code"], status["pc_code"]) == (False, "NO_ADMIN_KEY", new_pc)
        assert status["has_account"] is False
        r = client.post("/api/v1/team/admin-activate", json={"licence": token})
        assert r.status_code == 422 and r.json()["code"] == "PASSWORD_NEEDED"
        r = client.post("/api/v1/team/admin-activate", json={"licence": token, "password": NEW_PASSWORD})
        assert r.status_code == 200, r.text
        assert r.json()["licensed"] is True and r.json()["admin_licence"]["email"] == NEW_ADMIN
        assert r.json()["admin_licence"]["owner_key"] == lic.fingerprint(owner_key)
        own_key = lic.admin_public_key(db)
        assert own_key is not None and own_key != owner_key  # its own Admin key
        assert client.get("/api/v1/brand").json()["name"] == "Sara Studio"

        h = login(client, NEW_ADMIN, NEW_PASSWORD)
        listing = client.get("/api/v1/admin-licences", headers=h).json()
        assert listing["owner_pc"] is False and listing["this_pc"]["email"] == NEW_ADMIN
        _reauth(client, h, NEW_PASSWORD)
        refused = client.post("/api/v1/admin-licences", json={**body, "email": "x@example.com"}, headers=h)
        assert refused.status_code == 403 and refused.json()["code"] == "ONLY_OWNER_PC"  # D-18 c

        # Its own team: licences signed by its own key, carrying its name (D-18 a).
        editor = add_user("editor@example.com", "EDITOR")
        made = client.post(f"/api/v1/users/{editor.id}/licences", json={"pc_code": new_pc}, headers=h)
        assert made.status_code == 201, made.text
        team_licence = lic.read(made.json()["token"])
        assert team_licence.admin_public_key == own_key
        assert team_licence.brand is not None and team_licence.brand.name == "Sara Studio"

        # A renewal keeps the account and its password; a licence for someone else is refused.
        r = client.post("/api/v1/team/admin-activate", json={"licence": token, "password": "ignored"})
        assert r.status_code == 200
        login(client, NEW_ADMIN, NEW_PASSWORD)


def test_an_admin_licence_opens_only_its_pc_while_it_lasts_and_only_from_the_owner(
    env: Env, db: Session, new_pc: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _owner_pinned(db, env, monkeypatch)
    now = datetime.now(UTC)
    common = {"email": NEW_ADMIN, "display_name": "Sara", "brand_name": None, "issued_at": now}

    def signed(**kw: object) -> str:
        args: dict[str, object] = {"licence_id": uuid7(), "machine_id": new_pc,
                                   "expires_at": now + timedelta(days=30), **common}  # fmt: skip
        args.update(kw)
        return alic.sign(db, _box(env), **args)  # type: ignore[arg-type]

    other_pc = signed(machine_id=machine.code_from_parts(["another-pc"]))
    ended = signed(expires_at=now - timedelta(seconds=1))
    good = signed()
    changed = good[:-6] + ("AAAAAA" if not good.endswith("AAAAAA") else "BBBBBB")
    db.commit()
    with pytest.raises(lic.LicenceError) as err:
        alic.check(other_pc, this_pc=new_pc)
    assert err.value.code == "ADMIN_LICENCE_OTHER_PC"
    with pytest.raises(lic.LicenceError) as err:
        alic.check(ended, this_pc=new_pc)
    assert err.value.code == "ADMIN_LICENCE_EXPIRED"
    with pytest.raises(lic.LicenceError) as err:
        alic.check(changed, this_pc=new_pc)
    assert err.value.code == "ADMIN_LICENCE_INVALID"
    assert alic.check(good, this_pc=new_pc).email == NEW_ADMIN

    # A licence signed by any other Admin (a C3's own key, a stranger's) never opens a PC.
    _become_a_fresh_pc(db)
    lic.ensure_admin_key(db, _box(env))
    db.commit()
    stranger = signed()
    with pytest.raises(lic.LicenceError) as err:
        alic.check(stranger, this_pc=new_pc)
    assert err.value.code == "ADMIN_LICENCE_NOT_FROM_OWNER"
    with env.client() as client:
        r = client.post("/api/v1/team/admin-activate", json={"licence": stranger, "password": NEW_PASSWORD})
        assert r.status_code == 409 and r.json()["code"] == "ADMIN_LICENCE_NOT_FROM_OWNER"
        r = client.post("/api/v1/team/admin-activate", json={"licence": other_pc, "password": NEW_PASSWORD})
        assert r.status_code == 409 and r.json()["code"] == "ADMIN_LICENCE_OTHER_PC"
        assert client.get("/api/v1/team/status").json()["licensed"] is False


def test_the_owners_pc_needs_no_admin_licence(env: Env, db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    _owner_pinned(db, env, monkeypatch)
    with env.client() as client:
        r = client.post(
            "/api/v1/team/admin-activate",
            json={"licence": "TFA1.not-a.real-licence", "password": NEW_PASSWORD},
        )
        assert r.status_code == 409 and r.json()["code"] == "OWNERS_PC"


def test_an_admin_pc_sets_its_own_name_and_logo(owner_client: tuple[TestClient, dict[str, str]]) -> None:
    client, h = owner_client
    assert client.get("/api/v1/brand").json() == {
        "name": None, "has_logo": False, "logo_type": None, "editable": True,
    }  # fmt: skip
    logo = {"data_base64": base64.b64encode(PNG).decode()}
    assert client.put("/api/v1/brand/logo", json=logo, headers=h).json()["code"] == "BRAND_NAME_FIRST"
    assert (
        client.put("/api/v1/brand", json={"name": "  Sara Studio "}, headers=h).json()["name"]
        == "Sara Studio"
    )
    svg = {"data_base64": base64.b64encode(b"<svg onload=alert(1)></svg>").decode()}
    assert client.put("/api/v1/brand/logo", json=svg, headers=h).json()["code"] == "LOGO_TYPE"
    big = {"data_base64": base64.b64encode(PNG + b"\x00" * lic.LOGO_MAX_BYTES).decode()}
    assert client.put("/api/v1/brand/logo", json=big, headers=h).status_code == 422
    out = client.put("/api/v1/brand/logo", json=logo, headers=h).json()
    assert out["has_logo"] is True and out["logo_type"] == "image/png"
    got = client.get("/api/v1/brand/logo")
    assert got.content == PNG and got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert client.delete("/api/v1/brand/logo", headers=h).json()["has_logo"] is False
    assert client.get("/api/v1/brand/logo").status_code == 404
    assert client.put("/api/v1/brand", json={"name": ""}, headers=h).json()["name"] is None
