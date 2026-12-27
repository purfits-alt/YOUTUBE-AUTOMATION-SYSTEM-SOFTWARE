"""Phase 15T step T1 (ADR-0055, TEAM_ROLES_PLAN §2): team roles on one PC.

- The Admin adds, changes and removes team members (Editor, Author, Subscriber) with their channels.
- A team member sees and changes only the channels given to them (and the ones they make).
- Every role × every route: a route needing a permission the role lacks answers 403; one it holds
  never answers 403.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from tests.integration.conftest import OWNER_PASSWORD, Env, login
from tests.integration.test_storyboard_api import project_with_storyboard
from tests.unit.test_route_permissions import _access_rules, api_routes
from tubeforge.auth.permissions import ROLE_PERMISSIONS, TEAM_ROLES
from tubeforge.db.models import Channel
from tubeforge.main import create_app

pytestmark = pytest.mark.integration

PASSWORD = "a long team member pass phrase 7"


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    engine_ = create_engine(env.db_url)
    with Session(engine_, expire_on_commit=False) as s:
        yield s
    engine_.dispose()


def _admin(client: TestClient) -> dict[str, str]:
    h = login(client)
    assert client.post("/api/v1/auth/reauth", json={"password": OWNER_PASSWORD}, headers=h).status_code == 204
    return h


def _add(
    client: TestClient, h: dict[str, str], email: str, role: str, channels: list[uuid.UUID]
) -> dict[str, object]:
    r = client.post(
        "/api/v1/users",
        json={
            "email": email,
            "display_name": email.split("@")[0].title(),
            "role": role,
            "channel_ids": [str(c) for c in channels],
            "password": PASSWORD,
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    body: dict[str, object] = r.json()
    return body


def _two_channels(db: Session) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    mine, _ = project_with_storyboard(db)
    theirs, _ = project_with_storyboard(db)
    db.get_one(Channel, theirs.channel_id).name = "Someone Else's Channel"
    db.commit()
    return mine.channel_id, mine.id, theirs.channel_id, theirs.id


def test_the_admin_adds_changes_and_removes_team_members(env: Env, db: Session) -> None:
    a, _pa, b, _pb = _two_channels(db)
    with env.client() as client:
        h = _admin(client)
        listed = client.get("/api/v1/users", headers=h).json()
        assert [u["role"] for u in listed["items"]] == ["OWNER"] and listed["items"][0]["admin"]
        assert [r["name"] for r in listed["roles"] if r["team"]] == list(TEAM_ROLES)
        assert {c["id"] for c in listed["channels"]} == {str(a), str(b)}

        weak = client.post(
            "/api/v1/users",
            json={
                "email": "w@example.com",
                "display_name": "W",
                "role": "AUTHOR",
                "password": "aaaaaaaaaaaa",
            },
            headers=h,
        )
        assert weak.status_code == 422 and weak.json()["code"] == "PASSWORD_WEAK"
        owner_role = client.post(
            "/api/v1/users",
            json={"email": "x@example.com", "display_name": "X", "role": "OWNER", "password": PASSWORD},
            headers=h,
        )
        assert owner_role.status_code == 400  # there is only one Admin
        unknown = client.post(
            "/api/v1/users",
            json={
                "email": "y@example.com", "display_name": "Y", "role": "AUTHOR",
                "channel_ids": [str(uuid.uuid4())], "password": PASSWORD,
            },
            headers=h,
        )  # fmt: skip
        assert unknown.status_code == 422 and unknown.json()["code"] == "CHANNEL_NOT_FOUND"

        author = _add(client, h, "author@example.com", "AUTHOR", [a])
        assert author["role"] == "AUTHOR" and [c["id"] for c in author["channels"]] == [str(a)]  # type: ignore[attr-defined]
        again = client.post(
            "/api/v1/users",
            json={"email": "author@example.com", "display_name": "A", "role": "AUTHOR", "password": PASSWORD},
            headers=h,
        )
        assert again.status_code == 409
        changed = client.patch(
            f"/api/v1/users/{author['id']}",
            json={"role": "EDITOR", "channel_ids": [str(a), str(b)]},
            headers=h,
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["role"] == "EDITOR" and len(changed.json()["channels"]) == 2
        admin = client.patch(f"/api/v1/users/{env.owner.id}", json={"role": "AUTHOR"}, headers=h)
        assert admin.status_code == 409 and admin.json()["code"] == "ADMIN_USER"

    with env.client() as member:
        hm = login(member, "author@example.com", PASSWORD)
        assert member.get("/api/v1/users", headers=hm).status_code == 403  # no admin pages
        me = member.get("/api/v1/auth/me", headers=hm).json()
        assert me["roles"] == ["EDITOR"] and "settings.manage" not in me["permissions"]

    with env.client() as client:
        h = _admin(client)
        gone = client.post(f"/api/v1/users/{author['id']}/remove", headers=h)
        assert gone.status_code == 200
        assert [u["email"] for u in client.get("/api/v1/users", headers=h).json()["items"]] == [
            env.owner.email
        ]
    with env.client() as member:
        r = member.post("/api/v1/auth/login", json={"email": "author@example.com", "password": PASSWORD})
        assert r.status_code == 401  # removed: cannot sign in again
    actions = [r[0] for r in env.sql("SELECT action FROM audit_log WHERE entity_type = 'user' ORDER BY id")]
    assert {"user.added", "user.changed", "user.removed"} <= set(actions)


def test_a_team_member_sees_and_changes_only_their_channels(env: Env, db: Session) -> None:
    a, pa, b, pb = _two_channels(db)
    with env.client() as client:
        _add(client, _admin(client), "maker@example.com", "AUTHOR", [a])
    with env.client() as member:
        h = login(member, "maker@example.com", PASSWORD)
        names = [c["name"] for c in member.get("/api/v1/channels", headers=h).json()["items"]]
        assert names == ["Calm Science"]
        assert member.get(f"/api/v1/channels/{b}", headers=h).status_code == 404
        assert member.get(f"/api/v1/channels/{a}", headers=h).status_code == 200
        assert member.get(f"/api/v1/projects/{pb}", headers=h).status_code == 404
        assert member.get(f"/api/v1/projects/{pa}", headers=h).status_code == 200
        assert member.get(f"/api/v1/projects/{pb}/storyboard", headers=h).status_code == 404
        listed = member.get("/api/v1/projects", headers=h).json()["items"]
        assert [p["id"] for p in listed] == [str(pa)]
        board = member.get("/api/v1/pipeline", headers=h).json()
        assert {p["id"] for p in board["projects"]} == {str(pa)}
        cancel = member.post(
            f"/api/v1/projects/{pb}/commands/cancel",
            json={"note": "not mine"},
            headers={**h, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert cancel.status_code == 404  # another channel's video cannot be touched

        made = member.post(
            "/api/v1/channels",
            json={"name": "My New Channel", "content_language": "en"},
            headers={**h, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert made.status_code == 201, made.text
        names = sorted(c["name"] for c in member.get("/api/v1/channels", headers=h).json()["items"])
        assert names == ["Calm Science", "My New Channel"]  # a channel they make is theirs
    with env.client() as client:
        h = login(client)
        everything = {c["name"] for c in client.get("/api/v1/channels", headers=h).json()["items"]}
        assert everything == {"Calm Science", "Someone Else's Channel", "My New Channel"}  # the Admin: all
        users = client.get("/api/v1/users", headers=h).json()["items"]
        maker = next(u for u in users if u["email"] == "maker@example.com")
        assert sorted(c["name"] for c in maker["channels"]) == ["Calm Science", "My New Channel"]


def _fill(path: str) -> str:
    return re.sub(
        r"\{[^}]+\}", lambda m: "x" if m.group(0) in ("{cmd}", "{code}") else str(uuid.uuid4()), path
    )


@pytest.mark.parametrize("role", TEAM_ROLES)
def test_every_role_on_every_route(env: Env, role: str) -> None:
    """403 for each route the role has no permission for; never 403 for a page it may read."""
    app = create_app(env.app_settings)
    routes = []
    for path, route, inherited in api_routes(app):
        if not path.startswith("/api/v1"):
            continue
        needs = [
            r.removeprefix("require:")
            for r in _access_rules(route.dependant) + inherited
            if r.startswith("require:")
        ]
        if needs:
            routes.append((path, sorted(route.methods), needs[0]))
    assert len(routes) > 200
    grants = ROLE_PERMISSIONS[role]
    with env.client() as client:
        _add(client, _admin(client), f"{role.lower()}@example.com", role, [])
    denied, readable, wrong = 0, 0, []
    with env.client() as member:
        h = {**login(member, f"{role.lower()}@example.com", PASSWORD), "Idempotency-Key": str(uuid.uuid4())}
        for path, methods, perm in routes:
            url = _fill(path)
            for method in methods:
                if perm not in grants:
                    r = member.request(method, url, headers=h, json={})
                    denied += 1
                    if r.status_code != 403:
                        wrong.append(f"{method} {path} needs {perm}: {r.status_code}")
                elif method == "GET":  # reading never changes anything; writes are not sent here
                    r = member.request(method, url, headers=h)
                    readable += 1
                    if r.status_code == 403:
                        wrong.append(f"{method} {path} ({perm} granted): 403 {r.text[:120]}")
    assert wrong == []
    assert denied > 0 and readable > 0
