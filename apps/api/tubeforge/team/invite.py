"""Invitation codes and reply codes (Phase 15T T3, ADR-0055).

- **Invitation code** ``TFI-XXXX-XXXX-XXXX-XXXX``: 16 random letters and digits (80 bits), made on the
  Admin PC for one team member, valid 7 days, single use. The Admin PC keeps it sealed and its SHA-256.
  Letters that look alike are read the same (O = 0, I and L = 1), and spaces and dashes are ignored.
- **Reply code** ``TFR1.<base64url JSON>``: made on the member's PC from the invitation code, that PC's
  code and its name. The member sends it back; the Admin pastes it and TubeForge signs the PC licence
  without anyone typing a PC code. It is not secret by itself: it opens nothing without the Admin's
  invitation, which it uses up.

Until step T4 (the link between PCs) the codes travel by e-mail or any message app.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import secrets
from dataclasses import dataclass

from tubeforge.team import machine

PREFIX = "TFI"
REPLY_PREFIX = "TFR1."
VALID_DAYS = 7
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O, U
_LOOKALIKE = str.maketrans({"O": "0", "I": "1", "L": "1"})
_CODE = re.compile(rf"^[{_ALPHABET}]{{16}}$")
PC_NAME_MAX = 60


class InviteError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def new_code() -> str:
    """A fresh invitation code, as people see it: TFI-XXXX-XXXX-XXXX-XXXX."""
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(16))
    return pretty(raw)


def normalise(code: str) -> str:
    """The 16 code letters, upper case, without the TFI prefix, spaces or dashes."""
    text = re.sub(r"[\s\-_.]", "", code.upper())
    if text.startswith(PREFIX) and len(text) > 16:
        text = text[len(PREFIX) :]
    return text.translate(_LOOKALIKE)


def is_code(code: str) -> bool:
    return bool(_CODE.match(normalise(code)))


def pretty(code: str) -> str:
    raw = normalise(code)
    return PREFIX + "-" + "-".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def code_hash(code: str) -> str:
    return hashlib.sha256(normalise(code).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Reply:
    code: str  # normalised invitation code
    pc_code: str  # normalised PC code
    pc_name: str


def _clean_name(name: str) -> str:
    text = re.sub(r"[^\w .\-]", "", name, flags=re.ASCII).strip()
    return text[:PC_NAME_MAX]


def make_reply(code: str, pc_code: str, pc_name: str) -> str:
    """The reply code the member's PC shows. Raises InviteError for a mistyped invitation code."""
    if not is_code(code):
        raise InviteError(
            "INVITE_CODE_INVALID",
            "An invitation code looks like TFI-ABCD-EFGH-JKMN-PQRS (16 letters and digits). Check it.",
        )
    body = {"v": 1, "code": normalise(code), "pc": machine.normalise(pc_code), "name": _clean_name(pc_name)}
    raw = json.dumps(body, separators=(",", ":")).encode()
    return REPLY_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def read_reply(text: str) -> Reply:
    """Read a pasted reply code. Raises InviteError when it is not one (or was cut short)."""
    bad = InviteError(
        "REPLY_INVALID",
        "That is not a whole reply code. It starts with TFR1. — copy all of it from the member's PC.",
    )
    token = re.sub(r"\s", "", text)
    if not token.startswith(REPLY_PREFIX):
        raise bad
    data = token[len(REPLY_PREFIX) :]
    try:
        body = json.loads(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
    except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
        raise bad from exc
    if not isinstance(body, dict) or body.get("v") != 1:
        raise bad
    code, pc, name = body.get("code"), body.get("pc"), body.get("name", "")
    if not isinstance(code, str) or not isinstance(pc, str) or not isinstance(name, str):
        raise bad
    if not is_code(code) or not machine.is_code(pc):
        raise bad
    return Reply(code=normalise(code), pc_code=machine.normalise(pc), pc_name=_clean_name(name))
