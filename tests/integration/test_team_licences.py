"""Phase 15T step T2 (ADR-0055): the Admin key, PC licences and the Team edition.

- The Admin signs a licence for one person on one PC; a new licence replaces the earlier ones.
- A worker PC (Team edition) stays locked until a licence for *this* PC is pasted in.
- A licence copied to another PC, an ended one, a changed one or one from another Admin does not open it.
- On a worker PC nobody is Admin: the licence decides the rights, and admin pages answer 403/409.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from tests.integration.conftest import BASE_URL, OWNER_PASSWORD, Env, login
from tubeforge.auth.permissions import ADMIN_PC_ONLY, team_pc_permissions
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Channel
from tubeforge.main import create_app
from tubeforge.secrets import SecretBox, default_store
from tubeforge.team import licence as lic
from tubeforge.team import machine

pytestmark = pytest.mark.integration

WORKER = "worker@example.com"
PASSWORD = "a long worker pass phrase 9"


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """This test PC's code (the worker PC)."""
    monkeypatch.setenv(machine.ENV_OVERRIDE, "worker-pc")
    machine.this_pc.cache_clear()
    yield machine.this_pc("test")
    machine.this_pc.cache_clear()


def _team(env: Env) -> TestClient:
    app = create_app(env.app_settings.model_copy(update={"edition": "team"}))
    return TestClient(app, base_url=BASE_URL)


def _admin(client: TestClient) -> dict[str, str]:
    h = login(client)
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204
    return h


def _box(env: Env) -> SecretBox:
    return SecretBox(default_store(env.app_settings.env))


def _signed(db: Session, env: Env, code: str, **kw: object) -> str:
    """A licence as the Admin PC signs it, for a person who has no account on the worker PC yet."""
    args: dict[str, object] = {
        "licence_id": uuid7(), "email": WORKER, "display_name": "Bilal", "role": "AUTHOR",
        "channels": [], "machine_id": code, "issued_at": datetime.now(UTC), "expires_at": None,
    }  # fmt: skip
    args.update(kw)
    token = lic.sign(db, _box(env), **args)  # type: ignore[arg-type]
    db.commit()
    return token


def test_the_admin_signs_a_licence_for_one_person_on_one_pc(env: Env, add_user, pc: str) -> None:  # type: ignore[no-untyped-def]
    author = add_user("author@example.com", "AUTHOR")
    with env.client() as client:
        h = login(client)
        r = client.post(f"/api/v1/users/{author.id}/licences", json={"pc_code": pc}, headers=h)
        assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
        h = _admin(client)
        bad = client.post(
            f"/api/v1/users/{author.id}/licences", json={"pc_code": "not-a-pc-code-at-all"}, headers=h
        )
        assert bad.status_code == 422 and bad.json()["code"] == "PC_CODE_INVALID"
        owner = client.post(f"/api/v1/users/{env.owner.id}/licences", json={"pc_code": pc}, headers=h)
        assert owner.status_code == 409  # no licence makes another Admin

        first = client.post(
            f"/api/v1/users/{author.id}/licences", json={"pc_code": pc.lower(), "days": 30}, headers=h
        )
        assert first.status_code == 201, first.text
        body = first.json()
        assert body["licence"]["pc_code"] == pc and body["licence"]["status"] == "ACTIVE"
        assert body["file_name"] == "author.tflicence" and body["token"].startswith("TFL1.")
        data = lic.read(body["token"])
        assert (data.email, data.role, data.machine_id) == (
            "author@example.com",
            "AUTHOR",
            machine.normalise(pc),
        )
        assert data.expires_at is not None and data.expires_at - data.issued_at == timedelta(days=30)

        moved = machine.code_from_parts(["new-pc"])
        second = client.post(f"/api/v1/users/{author.id}/licences", json={"pc_code": moved}, headers=h)
        assert second.status_code == 201
        team = client.get("/api/v1/users", headers=h).json()
        assert team["admin_key"] == data.admin_fingerprint
        member = next(u for u in team["items"] if u["email"] == "author@example.com")
        assert [x["status"] for x in member["licences"]] == ["ACTIVE", "REVOKED"]  # one person, one PC
        assert all(x["saved"] for x in member["licences"])
        # The owner can show any saved key again (owner, 2026-12-27), even a replaced one.
        again = client.post(f"/api/v1/licences/{body['licence']['id']}/key", headers=h)
        assert again.status_code == 200 and again.json()["token"] == body["token"]
        assert again.json()["file_name"] == "author.tflicence"
        revoked = client.post(f"/api/v1/licences/{second.json()['licence']['id']}/revoke", headers=h)
        assert revoked.status_code == 200 and revoked.json()["status"] == "REVOKED"
    stored = env.sql("SELECT token_enc, key_id FROM licences WHERE id = :i", i=body["licence"]["id"])
    assert stored[0][1] == "master-key-v1"
    assert b"TFL1." not in bytes(stored[0][0])  # type: ignore[arg-type]  # sealed, never in the clear
    actions = {r[0] for r in env.sql("SELECT action FROM audit_log WHERE entity_type = 'licence'")}
    assert {"licence.issued", "licence.revoked", "licence.key_shown"} <= actions
    with env.client() as client:  # showing a key needs the password again
        h = login(client)
        r = client.post(f"/api/v1/licences/{body['licence']['id']}/key", headers=h)
        assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"


def test_a_worker_pc_stays_locked_until_its_own_licence_is_pasted(env: Env, db: Session, pc: str) -> None:
    with _team(env) as worker:
        status = worker.get("/api/v1/team/status").json()
        assert status["edition"] == "team" and not status["licensed"]
        assert status["code"] == "LICENCE_REQUIRED" and status["pc_code"] == pc
        locked = worker.post(
            "/api/v1/auth/login", json={"email": "owner@example.com", "password": OWNER_PASSWORD}
        )
        assert locked.status_code == 423 and locked.json()["code"] == "LICENCE_REQUIRED"  # not even the owner

        other_pc = worker.post(
            "/api/v1/team/activate",
            json={"licence": _signed(db, env, machine.code_from_parts(["another-pc"])), "password": PASSWORD},
        )
        assert other_pc.status_code == 409 and other_pc.json()["code"] == "LICENCE_OTHER_PC"
        assert pc in other_pc.json()["detail"]  # the message tells them this PC's code
        token = _signed(db, env, pc)
        no_password = worker.post("/api/v1/team/activate", json={"licence": token})
        assert no_password.status_code == 422 and no_password.json()["code"] == "PASSWORD_NEEDED"
        weak = worker.post("/api/v1/team/activate", json={"licence": token, "password": "aaaaaaaaaaaa"})
        assert weak.status_code == 422 and weak.json()["code"] == "PASSWORD_WEAK"
        opened = worker.post(
            "/api/v1/team/activate", json={"licence": token[:50] + "\n" + token[50:], "password": PASSWORD}
        )
        assert opened.status_code == 200, opened.text
        assert opened.json()["licensed"] and opened.json()["licence"]["role"] == "AUTHOR"

        owner = worker.post(
            "/api/v1/auth/login", json={"email": "owner@example.com", "password": OWNER_PASSWORD}
        )
        assert owner.status_code == 401  # only the licence holder signs in on a worker PC
        h = login(worker, WORKER, PASSWORD)
        me = worker.get("/api/v1/auth/me", headers=h).json()
        assert me["roles"] == ["AUTHOR"] and set(me["permissions"]) == set(team_pc_permissions("AUTHOR"))
        assert not set(me["permissions"]) & ADMIN_PC_ONLY and "emergency.clear" in me["permissions"]
        assert worker.get("/api/v1/users", headers=h).status_code == 403
        assert worker.get("/api/v1/audit-log", headers=h).status_code == 403
        db.add(Channel(id=uuid7(), name="Bilal's Channel", state="ACTIVE", content_language="en"))
        db.commit()
        names = [c["name"] for c in worker.get("/api/v1/channels", headers=h).json()["items"]]
        assert names == ["Bilal's Channel"]  # every channel on a worker PC is the holder's

        renewal = worker.post(
            "/api/v1/team/activate",
            json={"licence": _signed(db, env, pc, role="EDITOR"), "password": "takeover attempt 12345!"},
        )
        assert renewal.status_code == 200 and renewal.json()["has_account"]
        h = login(worker, WORKER, PASSWORD)  # a renewal keeps their own password
        assert worker.get("/api/v1/auth/me", headers=h).json()["roles"] == ["EDITOR"]
        users = worker.get("/api/v1/users", headers=h)  # an Editor looks after their own PC, not users
        assert users.status_code == 409 and users.json()["code"] == "TEAM_EDITION"


def test_a_copied_ended_or_foreign_licence_locks_the_pc(
    env: Env, db: Session, pc: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _team(env) as worker:
        assert (
            worker.post(
                "/api/v1/team/activate", json={"licence": _signed(db, env, pc), "password": PASSWORD}
            ).status_code
            == 200
        )
        h = login(worker, WORKER, PASSWORD)
        assert worker.get("/api/v1/auth/me", headers=h).status_code == 200

        monkeypatch.setenv(machine.ENV_OVERRIDE, "a-pc-the-folder-was-copied-to")
        machine.this_pc.cache_clear()
        copied = worker.get("/api/v1/auth/me", headers=h)
        assert copied.status_code == 423 and copied.json()["code"] == "LICENCE_OTHER_PC"
        monkeypatch.setenv(machine.ENV_OVERRIDE, "worker-pc")
        machine.this_pc.cache_clear()

        ended = _signed(db, env, pc, expires_at=datetime.now(UTC) - timedelta(minutes=1))
        env.sql("UPDATE installed_licence SET token = :t", t=ended)
        expired = worker.get("/api/v1/auth/me", headers=h)
        assert expired.status_code == 423 and expired.json()["code"] == "LICENCE_EXPIRED"
        assert worker.get("/api/v1/team/status").json()["code"] == "LICENCE_EXPIRED"

        env.sql("DELETE FROM team_admin_key")  # someone signs a licence with a key of their own
        foreign = worker.post(
            "/api/v1/team/activate", json={"licence": _signed(db, env, pc), "password": PASSWORD}
        )
        assert foreign.status_code == 409 and foreign.json()["code"] == "LICENCE_OTHER_ADMIN"
    assert {r[0] for r in env.sql("SELECT action FROM audit_log WHERE action = 'team.activated'")} == {
        "team.activated"
    }


def test_the_admin_pc_has_no_licence_to_paste(env: Env) -> None:
    with env.client() as client:
        status = client.get("/api/v1/team/status").json()
        assert status["edition"] == "admin" and status["licensed"] and status["pc_code"] is None
        r = client.post("/api/v1/team/activate", json={"licence": "TFL1.something.else"})
        assert r.status_code in (409, 422)
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": "owner@example.com", "password": OWNER_PASSWORD}
            ).status_code
            == 200
        )


def test_the_admin_key_rides_in_the_database_sealed(env: Env, db: Session) -> None:
    row = lic.ensure_admin_key(db, _box(env))
    db.commit()
    stored = env.sql("SELECT public_key, private_key_enc, key_id FROM team_admin_key")
    assert len(stored) == 1 and bytes(stored[0][0]) == row.public_key  # type: ignore[arg-type]
    assert stored[0][2] == "master-key-v1"
    # nonce (12) + the 32-byte private key encrypted + tag (16): never the key in the clear
    assert len(bytes(stored[0][1])) == 60  # type: ignore[arg-type]


def test_only_the_owners_admin_key_opens_an_admin_pc(
    env: Env, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner, 2026-12-27: a fresh or foreign Admin install stays locked; the owner's key opens it."""
    from tubeforge.team import admin_pin

    monkeypatch.delenv(admin_pin.TEST_SWITCH)
    with env.client() as client:
        status = client.get("/api/v1/team/status").json()
        assert (status["edition"], status["licensed"], status["code"]) == ("admin", False, "NO_ADMIN_KEY")
        r = client.post("/api/v1/auth/login", json={"email": env.owner.email, "password": OWNER_PASSWORD})
        assert r.status_code == 423 and r.json()["code"] == "NO_ADMIN_KEY"

        row = lic.ensure_admin_key(db, _box(env))  # a key of its own: not the owner's
        db.commit()
        r = client.post("/api/v1/auth/login", json={"email": env.owner.email, "password": OWNER_PASSWORD})
        assert r.status_code == 423 and r.json()["code"] == "NOT_THE_ADMIN_PC"
        assert lic.fingerprint(row.public_key) in r.json()["detail"]

        monkeypatch.setattr(admin_pin, "OWNER_ADMIN_KEYS", frozenset({lic.fingerprint(row.public_key)}))
        assert client.get("/api/v1/team/status").json()["licensed"] is True
        h = login(client)
        assert client.get("/api/v1/users", headers=h).status_code == 200
