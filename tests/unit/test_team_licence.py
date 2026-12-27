"""Phase 15T step T2 (ADR-0055): PC codes and signed licences, without a database."""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tubeforge.secrets import SecretBox
from tubeforge.team import licence, machine

NOW = datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
PC = machine.code_from_parts(["worker-pc"])
OTHER_PC = machine.code_from_parts(["another-pc"])


class _Store:
    def __init__(self) -> None:
        self.keys: dict[str, bytes] = {}

    def get(self, key_id: str) -> bytes | None:
        return self.keys.get(key_id)

    def put(self, key_id: str, key: bytes) -> None:
        self.keys[key_id] = key


class _FakeDb:
    """Just enough of a Session for ensure_admin_key (get/add/flush)."""

    def __init__(self) -> None:
        self.rows: dict[int, Any] = {}

    def get(self, _model: object, key: int) -> Any:
        return self.rows.get(key)

    def add(self, row: Any) -> None:
        self.rows[row.id] = row

    def flush(self) -> None:
        pass


def _box() -> SecretBox:
    box = SecretBox(_Store())
    box.ensure_master_key()
    return box


def _sign(db: Any, box: SecretBox, **kw: Any) -> str:
    args: dict[str, Any] = {
        "licence_id": uuid.uuid4(), "email": "aisha@example.com", "display_name": "Aisha", "role": "AUTHOR",
        "channels": [{"id": str(uuid.uuid4()), "name": "Calm Science"}], "machine_id": PC,
        "issued_at": NOW, "expires_at": None,
    }  # fmt: skip
    args.update(kw)
    return licence.sign(db, box, **args)


def test_the_pc_code_is_stable_readable_and_hides_the_serials() -> None:
    assert machine.code_from_parts(["worker-pc"]) == PC
    assert PC != OTHER_PC
    assert machine.is_code(PC) and len(PC) == 23 and PC.count("-") == 3
    assert machine.normalise(PC.lower().replace("-", " ")) == PC.replace("-", "")
    assert "worker-pc" not in PC


def test_tests_may_set_the_pc_code_but_not_a_real_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(machine.ENV_OVERRIDE, "ci-pc")
    machine.this_pc.cache_clear()
    assert machine.this_pc("test") == machine.code_from_parts(["ci-pc"])
    machine.this_pc.cache_clear()
    with pytest.raises(machine.MachineIdError):
        machine.this_pc("prod")
    machine.this_pc.cache_clear()


def test_a_licence_opens_only_its_own_pc_until_it_ends() -> None:
    db, box = _FakeDb(), _box()
    token = _sign(db, box, expires_at=NOW + timedelta(days=30))
    key = licence.admin_public_key(db)  # type: ignore[arg-type]
    assert key is not None
    data = licence.check(token, this_pc=PC, pinned_key=key, now=NOW)
    assert (data.email, data.role, data.channels[0]["name"]) == (
        "aisha@example.com",
        "AUTHOR",
        "Calm Science",
    )
    assert data.admin_fingerprint == licence.fingerprint(key) and len(data.admin_fingerprint) == 19
    assert licence.check("\n".join([token[:40], token[40:]]), this_pc=PC, pinned_key=None, now=NOW)  # pasted

    with pytest.raises(licence.LicenceError) as other:
        licence.check(token, this_pc=OTHER_PC, pinned_key=key, now=NOW)  # copied to another PC
    assert other.value.code == "LICENCE_OTHER_PC" and machine.pretty(OTHER_PC) in other.value.message
    with pytest.raises(licence.LicenceError) as ended:
        licence.check(token, this_pc=PC, pinned_key=key, now=NOW + timedelta(days=30))
    assert ended.value.code == "LICENCE_EXPIRED"


def test_the_admin_key_is_made_once_and_sealed() -> None:
    db, box = _FakeDb(), _box()
    first = licence.ensure_admin_key(db, box)  # type: ignore[arg-type]
    assert licence.ensure_admin_key(db, box) is first  # type: ignore[arg-type]
    assert first.public_key not in first.private_key_enc and len(first.private_key_enc) > 32
    other_box = _box()  # another master key cannot open it
    with pytest.raises(Exception, match=r"modified|belongs"):
        _sign(db, other_box)


def test_a_changed_or_foreign_licence_is_refused() -> None:
    db, box = _FakeDb(), _box()
    token = _sign(db, box)
    head, body, sig = token.split(".")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    payload["role"] = "EDITOR"  # a worker tries to promote themselves
    forged = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    with pytest.raises(licence.LicenceError) as changed:
        licence.check(f"{head}.{forged}.{sig}", this_pc=PC, pinned_key=None, now=NOW)
    assert changed.value.code == "LICENCE_INVALID"

    other_admin = _sign(_FakeDb(), _box())  # a licence they signed with their own key
    pinned = licence.admin_public_key(db)  # type: ignore[arg-type]
    with pytest.raises(licence.LicenceError) as foreign:
        licence.check(other_admin, this_pc=PC, pinned_key=pinned, now=NOW)
    assert foreign.value.code == "LICENCE_OTHER_ADMIN"
    for junk in ("", "hello", "TFL1.x.y", "TFL1.a.b.c"):
        with pytest.raises(licence.LicenceError):
            licence.read(junk)
    with pytest.raises(ValueError):
        _sign(db, box, role="OWNER")  # no licence makes another Admin


def test_a_licence_carries_no_ai_keys_and_every_member_uses_their_own() -> None:
    """D-17 (owner, 2026-12-27): the Admin gives only the licence; AI keys are each member's own."""
    from tubeforge.auth.permissions import TEAM_ROLES, team_pc_permissions

    token = _sign(_FakeDb(), _box())
    payload = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    assert set(payload) == {
        "v", "id", "email", "name", "role", "channels", "pc", "issued", "expires", "admin",
    }  # fmt: skip
    for role in TEAM_ROLES:
        rights = team_pc_permissions(role)
        assert "providers.manage" in rights and "providers.paid" not in rights
