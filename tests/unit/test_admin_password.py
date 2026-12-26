"""Gap G5: setup checks the owner password before creating the account (`check-password`)."""

from __future__ import annotations

import pytest

from tubeforge import admin


def test_check_password_says_why_and_accepts_a_good_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("TUBEFORGE_OWNER_PASSWORD", "short")
    assert admin.check_password("owner@example.test", "Owner") == 1
    assert "at least 12 characters" in capsys.readouterr().out
    monkeypatch.setenv("TUBEFORGE_OWNER_PASSWORD", "owner@example.test")
    assert admin.check_password("owner@example.test", "Owner") == 1  # the e-mail itself is easy to guess
    assert "Too easy to guess" in capsys.readouterr().out
    monkeypatch.setenv("TUBEFORGE_OWNER_PASSWORD", "violet tractor 47 drizzle lantern")
    assert admin.check_password("owner@example.test", "Owner") == 0
    assert capsys.readouterr().out == ""
