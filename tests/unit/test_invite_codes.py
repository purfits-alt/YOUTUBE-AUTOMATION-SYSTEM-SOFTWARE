"""Phase 15T T3: invitation codes and reply codes (ADR-0055)."""

from __future__ import annotations

import pytest

from tubeforge.team import invite, machine

PC = machine.code_from_parts(["member-pc"])


def test_a_new_code_is_16_letters_in_groups_of_4_and_read_forgivingly() -> None:
    code = invite.new_code()
    assert code.startswith("TFI-") and len(code) == 23 and invite.is_code(code)
    assert invite.new_code() != code
    raw = invite.normalise(code)
    sloppy = " " + raw.lower().replace("0", "o").replace("1", "l") + " "
    assert invite.normalise(sloppy) == raw and invite.code_hash(sloppy) == invite.code_hash(code)
    assert not invite.is_code("TFI-ABCD") and not invite.is_code("TFI-UUUU-UUUU-UUUU-UUUU")


def test_a_reply_code_carries_the_code_and_this_pc() -> None:
    code = invite.new_code()
    reply = invite.make_reply(code.lower(), machine.pretty(PC), "Bilal's PC <script>")
    assert reply.startswith("TFR1.")
    got = invite.read_reply(" " + reply[:20] + "\n" + reply[20:] + " ")  # pasted with line breaks
    assert got.code == invite.normalise(code) and got.pc_code == machine.normalise(PC)
    assert got.pc_name == "Bilals PC script"  # only plain letters, digits, spaces, dots and dashes


@pytest.mark.parametrize("text", ["", "hello", "TFR1.", "TFR1.!!!!", "TFL1.abc.def", "TFR1.e30"])
def test_anything_else_is_not_a_reply_code(text: str) -> None:
    with pytest.raises(invite.InviteError) as err:
        invite.read_reply(text)
    assert err.value.code == "REPLY_INVALID"


def test_a_mistyped_invitation_code_gets_no_reply_code() -> None:
    with pytest.raises(invite.InviteError) as err:
        invite.make_reply("TFI-1234", PC, "pc")
    assert err.value.code == "INVITE_CODE_INVALID"
