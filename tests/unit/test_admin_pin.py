"""Only the owner's PC is an Admin PC (owner decision 2026-12-27, ADR-0055 amendment)."""

from __future__ import annotations

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from tubeforge.team import admin_pin, licence


def _public() -> bytes:
    return Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def test_the_owners_key_is_pinned_and_only_tests_turn_the_pin_off(monkeypatch: pytest.MonkeyPatch) -> None:
    assert frozenset({"19F3-BF81-300C-2FE0"}) == admin_pin.OWNER_ADMIN_KEYS
    monkeypatch.delenv(admin_pin.TEST_SWITCH, raising=False)
    assert admin_pin.pinned() == admin_pin.OWNER_ADMIN_KEYS
    monkeypatch.setenv(admin_pin.TEST_SWITCH, "yes")  # only exactly "1"
    assert admin_pin.pinned() == admin_pin.OWNER_ADMIN_KEYS
    monkeypatch.setenv(admin_pin.TEST_SWITCH, "1")
    assert admin_pin.pinned() == frozenset() and admin_pin.problem(None) is None


def test_a_fresh_or_foreign_admin_copy_stays_locked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(admin_pin.TEST_SWITCH, raising=False)
    none = admin_pin.problem(None)
    assert none is not None and none[0] == "NO_ADMIN_KEY" and "USB key file" in none[1]
    stranger = _public()
    other = admin_pin.problem(stranger)
    assert other is not None and other[0] == "NOT_THE_ADMIN_PC"
    assert licence.fingerprint(stranger) in other[1]
    owner = _public()
    monkeypatch.setattr(admin_pin, "OWNER_ADMIN_KEYS", frozenset({licence.fingerprint(owner)}))
    assert admin_pin.problem(owner) is None
