"""Admin licences: a new, separate Admin PC (C3) opens only with one (owner decision D-18, ADR-0055).

A C3 is a white-label customer's Admin PC or the owner's second business with new channels. Only
the owner's Admin PC (C1, the pinned Admin key) makes Admin licences; a C3 cannot (D-18 c). The
licence is text the new Admin pastes into the locked dashboard (or a ``.tfadmin`` file holding it)::

    TFA1.<base64url(JSON payload)>.<base64url(Ed25519 signature of "TFA1." + payload part)>

The payload names the new Admin (e-mail, name), the brand name the owner set for them (optional),
the PC code it is for, when it ends (always: D-18 b) and the owner's public key. The new PC then
makes its own Admin key and is a full, separate Admin: its team licences are signed by its own key,
and it never sees anything of the owner's PC (or the other way round).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy.orm import Session

from tubeforge.secrets import SecretBox
from tubeforge.team import admin_pin, machine
from tubeforge.team.licence import LicenceError, _b64, _public_bytes, _unb64, fingerprint, signing_key

PREFIX = "TFA1."
MAX_DAYS = 3650


@dataclass(frozen=True)
class AdminLicenceData:
    licence_id: uuid.UUID
    email: str
    display_name: str
    brand_name: str | None
    machine_id: str
    issued_at: datetime
    expires_at: datetime
    owner_public_key: bytes

    @property
    def owner_fingerprint(self) -> str:
        return fingerprint(self.owner_public_key)


def sign(
    db: Session,
    box: SecretBox,
    *,
    licence_id: uuid.UUID,
    email: str,
    display_name: str,
    brand_name: str | None,
    machine_id: str,
    issued_at: datetime,
    expires_at: datetime,
) -> str:
    """Sign with this PC's Admin key. The caller checks first that this is the owner's PC."""
    key = signing_key(db, box)
    payload: dict[str, Any] = {
        "v": 1,
        "kind": "admin",
        "id": str(licence_id),
        "email": email,
        "name": display_name,
        "brand": brand_name,
        "pc": machine.normalise(machine_id),
        "issued": issued_at.astimezone(UTC).isoformat(),
        "expires": expires_at.astimezone(UTC).isoformat(),
        "owner": _b64(_public_bytes(key)),
    }
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = key.sign((PREFIX + body).encode("ascii"))
    return f"{PREFIX}{body}.{_b64(signature)}"


def is_admin_licence(token: str) -> bool:
    return "".join(token.split()).startswith(PREFIX)


def read(token: str) -> AdminLicenceData:
    """Parse and check the signature against the key the licence names (not yet who that is)."""
    text = "".join(token.split())
    if not text.startswith(PREFIX) or text.count(".") != 2:
        raise LicenceError(
            "ADMIN_LICENCE_INVALID",
            "This is not a TubeForge Admin licence. Paste the whole text the owner sent you.",
        )
    body, sig = text[len(PREFIX) :].split(".")
    try:
        raw: dict[str, Any] = json.loads(_unb64(body))
        public = _unb64(str(raw["owner"]))
        Ed25519PublicKey.from_public_bytes(public).verify(_unb64(sig), (PREFIX + body).encode("ascii"))
        brand = raw.get("brand")
        data = AdminLicenceData(
            licence_id=uuid.UUID(str(raw["id"])),
            email=str(raw["email"]),
            display_name=str(raw["name"]),
            brand_name=str(brand) if brand else None,
            machine_id=machine.normalise(str(raw["pc"])),
            issued_at=datetime.fromisoformat(str(raw["issued"])),
            expires_at=datetime.fromisoformat(str(raw["expires"])),
            owner_public_key=public,
        )
    except (InvalidSignature, ValueError, KeyError, TypeError) as exc:
        raise LicenceError(
            "ADMIN_LICENCE_INVALID",
            "This Admin licence was changed or is not complete. Ask the owner to send it again.",
        ) from exc
    if raw.get("v") != 1 or raw.get("kind") != "admin":
        raise LicenceError(
            "ADMIN_LICENCE_INVALID", "This Admin licence is for a newer TubeForge. Update this PC first."
        )
    return data


def check(token: str, *, this_pc: str, now: datetime | None = None) -> AdminLicenceData:
    """An Admin licence opens this PC only if the owner signed it, for this PC, and it has not ended."""
    data = read(token)
    if data.owner_fingerprint not in admin_pin.issuers():
        raise LicenceError(
            "ADMIN_LICENCE_NOT_FROM_OWNER",
            "This Admin licence was not made on the owner's Admin PC. Only the owner makes Admin licences.",
        )
    if data.machine_id != machine.normalise(this_pc):
        raise LicenceError(
            "ADMIN_LICENCE_OTHER_PC",
            f"This Admin licence is for another PC. This PC's code is {machine.pretty(this_pc)}: "
            "send it to the owner for an Admin licence for this PC.",
        )
    if (now or datetime.now(UTC)) >= data.expires_at:
        raise LicenceError(
            "ADMIN_LICENCE_EXPIRED",
            "This Admin licence has ended. Ask the owner for a new one and paste it here "
            "(this PC's code and everything on it stay the same).",
        )
    return data
