"""The Team hub link over Tailscale: addresses, signed messages and the member PC's own key (T4).

The Admin PC runs a small hub (``tubeforge-hub``) that answers **only on its Tailscale address**
(100.64.0.0/10 or fd7a:115c:a1e0::/48, port 8766). Team member PCs reach it inside the owner's
private Tailscale network. Nothing is opened to the internet.

Every message is signed:

- a member PC signs with **its own Ed25519 key** (``team_pc_key``, made once per PC, private half
  sealed with the master key). The Admin learns that key from the PC's reply to an invitation, or
  at the first check-in of a licence made by PC code.
- the hub's check-in answer is signed with **the Admin key** that signed the licence, and repeats
  the time the member sent, so an old "still active" answer cannot be played back.

Messages carry no videos, scripts, passwords or AI keys (D-17): only the licence id, this PC's code,
the TubeForge version and a few counts.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import shutil
import socket
import subprocess  # nosec B404 - argv list, fixed program (tailscale ip -4)
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from sqlalchemy.orm import Session

from tubeforge.db.models import TeamPcKey
from tubeforge.secrets import SecretBox, aad

PORT = 8766
PC_KEY_PURPOSE = "team.pc_key"
CLOCK_SKEW = timedelta(minutes=15)
CHECKIN_EVERY = timedelta(hours=6)
OFFLINE_LOCK = timedelta(days=7)
TAILSCALE_V4 = ipaddress.ip_network("100.64.0.0/10")
TAILSCALE_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
MAX_BODY = 64 * 1024


class HubError(Exception):
    def __init__(self, message: str, code: str = "HUB_UNREACHABLE") -> None:
        super().__init__(message)
        self.message, self.code = message, code


# ------------------------------------------------------------------------------------ addresses
def is_tailscale_ip(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text.strip("[]"))
    except ValueError:
        return False
    return ip in TAILSCALE_V4 if ip.version == 4 else ip in TAILSCALE_V6


def normalise(address: str) -> str:
    """'100.101.102.103' or 'my-pc.tail1234.ts.net[:8766]' → 'host:port'. Raises HubError otherwise."""
    text = address.strip().removeprefix("http://").removeprefix("https://").rstrip("/")
    host, port = text, PORT
    if text.count(":") == 1:  # host:port (an IPv6 address has more colons)
        host, _, raw = text.partition(":")
        if not raw.isdigit() or not 1 <= int(raw) <= 65535:
            raise HubError("The hub address has a wrong port.", "HUB_ADDRESS_INVALID")
        port = int(raw)
    host = host.lower()
    ok = is_tailscale_ip(host) or (
        host.endswith(".ts.net") and all(part.isalnum() or "-" in part for part in host.split(".") if part)
    )
    if not ok:
        raise HubError(
            "A hub address is this Admin PC's Tailscale address: 100.x.y.z, or a name ending in .ts.net.",
            "HUB_ADDRESS_INVALID",
        )
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def host_of(address: str) -> str:
    return normalise(address).rsplit(":", 1)[0].strip("[]")


def detect_tailscale_ip(run: Callable[..., Any] = subprocess.run) -> str | None:
    """This PC's Tailscale IPv4 address (``tailscale ip -4``), or None if Tailscale is not running."""
    exe = shutil.which("tailscale") or next(
        (p for p in (r"C:\Program Files\Tailscale\tailscale.exe",) if Path(p).exists()), None
    )
    if exe is None:
        return None
    try:
        out = run([exe, "ip", "-4"], capture_output=True, text=True, timeout=5, check=False)  # nosec B603
    except (OSError, subprocess.SubprocessError):
        return None
    for line in str(out.stdout or "").splitlines():
        if is_tailscale_ip(line.strip()):
            return line.strip()
    return None


# --------------------------------------------------------------------------------- signatures
def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def canonical(body: dict[str, Any]) -> bytes:
    return json.dumps(
        {k: v for k, v in body.items() if k != "sig"}, sort_keys=True, separators=(",", ":")
    ).encode()


def signed(key: Ed25519PrivateKey, body: dict[str, Any]) -> dict[str, Any]:
    return {**body, "sig": b64(key.sign(canonical(body)))}


def verify(public_key: bytes, body: dict[str, Any]) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            unb64(str(body.get("sig", ""))), canonical(body)
        )
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def fresh(ts: str, now: datetime) -> bool:
    try:
        when = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return False
    if when.tzinfo is None:
        return False
    return abs(now - when) <= CLOCK_SKEW


def now_iso(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(UTC).isoformat()


# ------------------------------------------------------------------------- the member PC's key
def _public(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def ensure_pc_key(db: Session, box: SecretBox) -> TeamPcKey:
    row = db.get(TeamPcKey, 1)
    if row is not None:
        return row
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
    )
    sealed = box.seal(private, purpose=PC_KEY_PURPOSE, associated=aad("team_pc_key", "private_key_enc", 1))
    row = TeamPcKey(id=1, public_key=_public(key), private_key_enc=sealed.ciphertext, key_id=sealed.key_id)
    db.add(row)
    db.flush()
    return row


def pc_signer(db: Session, box: SecretBox) -> tuple[Ed25519PrivateKey, bytes]:
    row = ensure_pc_key(db, box)
    private = box.open(
        row.private_key_enc, key_id=row.key_id, purpose=PC_KEY_PURPOSE,
        associated=aad("team_pc_key", "private_key_enc", 1),
    )  # fmt: skip
    return Ed25519PrivateKey.from_private_bytes(private), row.public_key


# ------------------------------------------------------------------------------------ client
@dataclass
class HubClient:
    """A member PC talking to its Admin's hub. Only Tailscale addresses; no proxy; small bodies."""

    address: str
    http: httpx.Client | None = None
    resolve: Callable[[str], list[str]] | None = None

    def _check_host(self) -> None:
        host = host_of(self.address)
        if is_tailscale_ip(host):
            return
        found = (self.resolve or _resolve)(host)
        if not found or not all(is_tailscale_ip(ip) for ip in found):
            raise HubError(
                f"{host} is not an address inside your Tailscale network. Is Tailscale on and signed in?",
                "HUB_NOT_TAILSCALE",
            )

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        self._check_host()
        client = self.http or httpx.Client(timeout=10.0, trust_env=False, follow_redirects=False)
        try:
            r = client.post(f"http://{normalise(self.address)}/hub/v1/{path}", json=body)
        except httpx.HTTPError as exc:
            raise HubError(
                "Your Admin's PC did not answer. Check that Tailscale is on here and on their PC, and that "
                f"TubeForge is running there. ({type(exc).__name__})"
            ) from exc
        finally:
            if self.http is None:
                client.close()
        if len(r.content) > MAX_BODY:
            raise HubError("The hub's answer was too large.", "HUB_BAD_ANSWER")
        try:
            data = r.json()
        except ValueError as exc:
            raise HubError("The hub's answer was not readable.", "HUB_BAD_ANSWER") from exc
        if r.status_code >= 400:
            detail = data.get("detail") if isinstance(data, dict) else None
            raise HubError(
                str(detail or f"The hub refused it (HTTP {r.status_code})."),
                str(data.get("code", "HUB_REFUSED")) if isinstance(data, dict) else "HUB_REFUSED",
            )
        if not isinstance(data, dict):
            raise HubError("The hub's answer was not readable.", "HUB_BAD_ANSWER")
        return data


def _resolve(host: str) -> list[str]:
    try:
        return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, PORT, proto=socket.IPPROTO_TCP)})
    except OSError:
        return []


# Tests replace this to talk to an in-process hub.
CLIENT_FACTORY: Callable[[str], HubClient] = HubClient
