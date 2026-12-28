"""PC licences signed with the Admin key (ADR-0055, Phase 15T step T2).

A licence is text the worker pastes into their PC (or a ``.tflicence`` file holding it)::

    TFL1.<base64url(JSON payload)>.<base64url(Ed25519 signature of "TFL1." + payload part)>

The payload names the person, their role and channels, the PC code it is for, when it ends, and
the Admin's public key. A worker PC pins that key at its first activation, so a licence signed
by any other key is refused afterwards.

Honest limit (ADR-0055): the repository is public, so this stops ordinary users, not a programmer
who rebuilds from source. The real control is the owner's channel ownership and revocation (T4).
"""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
from sqlalchemy.orm import Session

from tubeforge.db.models import TeamAdminKey
from tubeforge.secrets import SecretBox, aad
from tubeforge.team import machine

PREFIX = "TFL1."
PURPOSE = "team.admin_key"
TEAM_ROLES = ("EDITOR", "AUTHOR", "SUBSCRIBER")


class LicenceError(Exception):
    """A licence that does not open this PC. ``code`` is shown to the API, ``message`` to the person."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Brand:
    """The name (and logo) a dashboard shows instead of "TubeForge" (D-18 a)."""

    name: str
    logo: bytes | None = None
    logo_type: str | None = None


@dataclass(frozen=True)
class LicenceData:
    licence_id: uuid.UUID
    email: str
    display_name: str
    role: str
    channels: list[dict[str, str]]
    machine_id: str
    issued_at: datetime
    expires_at: datetime | None
    admin_public_key: bytes
    brand: Brand | None = None  # the Admin's own name and logo (a new Admin PC, D-18 a)
    hub: str | None = None  # T4: the Admin's hub on Tailscale ("100.x.y.z:8766"); daily check-ins go there

    @property
    def admin_fingerprint(self) -> str:
        return fingerprint(self.admin_public_key)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def fingerprint(public_key: bytes) -> str:
    """Short, readable: the owner compares it with what the worker PC shows (e.g. 4F2A-91C0-7D3B-E6A8)."""
    digest = hashlib.sha256(public_key).hexdigest()[:16].upper()
    return "-".join(digest[i : i + 4] for i in range(0, 16, 4))


# ------------------------------------------------------------------------------- Admin key
def _public_bytes(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def ensure_admin_key(db: Session, box: SecretBox) -> TeamAdminKey:
    """The Admin PC's signing key, made once. The private half is sealed with the master key."""
    row = db.get(TeamAdminKey, 1)
    if row is not None:
        return row
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    sealed = box.seal(private, purpose=PURPOSE, associated=aad("team_admin_key", "private_key_enc", 1))
    row = TeamAdminKey(
        id=1, public_key=_public_bytes(key), private_key_enc=sealed.ciphertext, key_id=sealed.key_id
    )
    db.add(row)
    db.flush()
    return row


def admin_public_key(db: Session) -> bytes | None:
    row = db.get(TeamAdminKey, 1)
    return row.public_key if row is not None else None


def signing_key(db: Session, box: SecretBox) -> Ed25519PrivateKey:
    row = ensure_admin_key(db, box)
    private = box.open(
        row.private_key_enc,
        key_id=row.key_id,
        purpose=PURPOSE,
        associated=aad("team_admin_key", "private_key_enc", 1),
    )
    key = Ed25519PrivateKey.from_private_bytes(private)
    if _public_bytes(key) != row.public_key:  # pragma: no cover - a damaged row
        raise LicenceError("ADMIN_KEY_DAMAGED", "The Admin key on this PC does not match its public half.")
    return key


# ------------------------------------------------------------------------------- sign / read
def sign(
    db: Session,
    box: SecretBox,
    *,
    licence_id: uuid.UUID,
    email: str,
    display_name: str,
    role: str,
    channels: list[dict[str, str]],
    machine_id: str,
    issued_at: datetime,
    expires_at: datetime | None,
    brand: Brand | None = None,
    hub: str | None = None,
) -> str:
    if role not in TEAM_ROLES:
        raise ValueError(f"not a team role: {role}")
    key = signing_key(db, box)
    payload: dict[str, Any] = {
        "v": 1,
        "id": str(licence_id),
        "email": email,
        "name": display_name,
        "role": role,
        "channels": channels,
        "pc": machine.normalise(machine_id),
        "issued": issued_at.astimezone(UTC).isoformat(),
        "expires": expires_at.astimezone(UTC).isoformat() if expires_at else None,
        "admin": _b64(_public_bytes(key)),
    }
    if brand is not None:  # only when the Admin set their own name (an Admin PC made by Admin licence)
        payload["brand"] = {
            "name": brand.name,
            "logo": _b64(brand.logo) if brand.logo else None,
            "type": brand.logo_type if brand.logo else None,
        }
    if hub:
        payload["hub"] = hub
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = key.sign((PREFIX + body).encode("ascii"))
    return f"{PREFIX}{body}.{_b64(signature)}"


def _brand(raw: Any) -> Brand | None:
    if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
        return None
    logo = _unb64(str(raw["logo"])) if raw.get("logo") else None
    kind = str(raw.get("type")) if logo and raw.get("type") in LOGO_TYPES else None
    return Brand(name=str(raw["name"]).strip()[:60], logo=logo if kind else None, logo_type=kind)


#: Logo pictures a brand may use (no SVG: it can carry scripts), and their largest size.
LOGO_TYPES = ("image/png", "image/jpeg", "image/webp")
LOGO_MAX_BYTES = 48 * 1024


def read(token: str) -> LicenceData:
    """Parse and check the signature against the key the licence names. Nothing about this PC yet."""
    text = "".join(token.split())  # pasted text may carry line breaks
    if not text.startswith(PREFIX) or text.count(".") != 2:
        raise LicenceError(
            "LICENCE_INVALID", "This is not a TubeForge licence. Paste the whole text you were sent."
        )
    body, sig = text[len(PREFIX) :].split(".")
    try:
        raw: dict[str, Any] = json.loads(_unb64(body))
        public = _unb64(str(raw["admin"]))
        Ed25519PublicKey.from_public_bytes(public).verify(_unb64(sig), (PREFIX + body).encode("ascii"))
        data = LicenceData(
            licence_id=uuid.UUID(str(raw["id"])),
            email=str(raw["email"]),
            display_name=str(raw["name"]),
            role=str(raw["role"]),
            channels=[{"id": str(c["id"]), "name": str(c["name"])} for c in raw.get("channels", [])],
            machine_id=machine.normalise(str(raw["pc"])),
            issued_at=datetime.fromisoformat(str(raw["issued"])),
            expires_at=datetime.fromisoformat(str(raw["expires"])) if raw.get("expires") else None,
            admin_public_key=public,
            brand=_brand(raw.get("brand")),
            hub=str(raw["hub"]) if raw.get("hub") else None,
        )
    except (InvalidSignature, ValueError, KeyError, TypeError) as exc:
        raise LicenceError(
            "LICENCE_INVALID", "This licence was changed or is not complete. Ask your Admin to send it again."
        ) from exc
    if raw.get("v") != 1 or data.role not in TEAM_ROLES:
        raise LicenceError("LICENCE_INVALID", "This licence is for a newer TubeForge. Update this PC first.")
    return data


def check(token: str, *, this_pc: str, pinned_key: bytes | None, now: datetime | None = None) -> LicenceData:
    """A licence opens this PC only if the signature, the PC code, the date and the Admin all match."""
    data = read(token)
    if pinned_key is not None and data.admin_public_key != pinned_key:
        raise LicenceError(
            "LICENCE_OTHER_ADMIN",
            "This licence was signed by a different Admin than the one this PC was set up with.",
        )
    if data.machine_id != machine.normalise(this_pc):
        raise LicenceError(
            "LICENCE_OTHER_PC",
            f"This licence is for another PC. This PC's code is {machine.pretty(this_pc)}: "
            "send it to your Admin for a licence for this PC.",
        )
    if data.expires_at is not None and (now or datetime.now(UTC)) >= data.expires_at:
        raise LicenceError(
            "LICENCE_EXPIRED",
            "This licence has ended. Ask your Admin for a new one (this PC's code stays the same).",
        )
    return data
