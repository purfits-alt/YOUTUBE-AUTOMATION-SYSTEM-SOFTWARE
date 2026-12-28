"""T4: the hub protocol's rules that need no database (ADR-0055)."""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tubeforge import cli
from tubeforge.team import hub


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("100.64.0.1", True), ("100.127.255.254", True), ("fd7a:115c:a1e0::1", True),
        ("100.63.255.255", False), ("100.128.0.1", False), ("192.168.1.10", False),
        ("127.0.0.1", False), ("0.0.0.0", False),  # noqa: S104
        ("8.8.8.8", False), ("fd7a:115c:a1e1::1", False),
        ("not an ip", False),
    ],
)  # fmt: skip
def test_only_tailscale_addresses(text: str, ok: bool) -> None:
    assert hub.is_tailscale_ip(text) is ok


def test_normalise_adds_the_port_and_refuses_lan_and_internet() -> None:
    assert hub.normalise(" 100.101.102.103 ") == "100.101.102.103:8766"
    assert hub.normalise("http://100.101.102.103:9000/") == "100.101.102.103:9000"
    assert hub.normalise("Admin-PC.tail1234.ts.net") == "admin-pc.tail1234.ts.net:8766"
    assert hub.normalise("fd7a:115c:a1e0::5") == "[fd7a:115c:a1e0::5]:8766"
    for bad in ("192.168.1.10", "example.com", "evil.ts.net.example.com", "100.101.102.103:0", "localhost"):
        with pytest.raises(hub.HubError):
            hub.normalise(bad)


def test_the_hub_listens_only_on_this_pcs_tailscale_address() -> None:
    assert cli.hub_bind_address(False, None, "100.1.2.3")[0] is None
    ip, why = cli.hub_bind_address(True, None, None)
    assert ip is None and "Tailscale is not running" in why
    ip, why = cli.hub_bind_address(True, "100.70.0.9:8766", "100.70.0.10")
    assert ip is None and "not this PC's Tailscale address" in why
    assert cli.hub_bind_address(True, "100.70.0.10:8766", "100.70.0.10")[0] == "100.70.0.10"
    assert cli.hub_bind_address(True, "admin.tail1.ts.net:8766", "100.70.0.10")[0] == "100.70.0.10"


def test_detect_reads_tailscale_ip_minus_4(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hub.shutil, "which", lambda _name: "/usr/bin/tailscale")
    calls: list[list[str]] = []

    def run(argv: list[str], **_kw: Any) -> SimpleNamespace:
        calls.append(argv)
        return SimpleNamespace(stdout="100.88.1.2\n")

    assert hub.detect_tailscale_ip(run) == "100.88.1.2"
    assert calls == [["/usr/bin/tailscale", "ip", "-4"]]  # an argv list, no shell
    assert hub.detect_tailscale_ip(lambda *_a, **_k: SimpleNamespace(stdout="192.168.1.5\n")) is None

    def broken(*_a: Any, **_k: Any) -> None:
        raise subprocess.TimeoutExpired("tailscale", 5)

    assert hub.detect_tailscale_ip(broken) is None


def test_signatures_cover_every_field_and_times_must_be_fresh() -> None:
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    body = hub.signed(key, {"licence_id": "x", "status": "ACTIVE", "ts": hub.now_iso()})
    assert hub.verify(public, body)
    assert not hub.verify(public, {**body, "status": "REVOKED"})
    assert not hub.verify(public, {**body, "sig": "AAAA"})
    other = Ed25519PrivateKey.generate().public_key()
    assert not hub.verify(
        other.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw), body
    )
    now = datetime.now(UTC)
    assert hub.fresh(hub.now_iso(now - timedelta(minutes=10)), now)
    assert not hub.fresh(hub.now_iso(now - timedelta(minutes=20)), now)
    assert not hub.fresh("2026-12-28T10:00:00", now)  # no time zone
    assert not hub.fresh("yesterday", now)


def test_the_client_refuses_names_outside_tailscale() -> None:
    lan = hub.HubClient("admin.tail1.ts.net", resolve=lambda _h: ["192.168.1.5"])
    with pytest.raises(hub.HubError) as exc:
        lan.post("ping", {})
    assert exc.value.code == "HUB_NOT_TAILSCALE"
    with pytest.raises(hub.HubError) as exc:
        hub.HubClient("admin.tail1.ts.net", resolve=lambda _h: []).post("ping", {})
    assert exc.value.code == "HUB_NOT_TAILSCALE"
