"""Phase 14 step A: notification rules and the three senders (NOTIFICATION_SPEC §5)."""

from __future__ import annotations

import json
import smtplib
from datetime import UTC, datetime, time, timedelta
from typing import Any, ClassVar

import httpx
import pytest

from tubeforge.notify import rules
from tubeforge.notify.senders import (
    SEMRS_HOSTS,
    TELEGRAM_HOST,
    Email,
    EmailConfig,
    GuardedHttp,
    Semrs,
    SendError,
    Telegram,
    email_problem,
)

PKT = "Asia/Karachi"
TOKEN = "123456789:not-a-real-bot-token-just-for-tests"
PUBLIC = "149.154.167.220"


def _utc(y: int, m: int, d: int, h: int, mi: int = 0) -> datetime:
    return datetime(y, m, d, h, mi, tzinfo=UTC)


# ------------------------------------------------------------------------------------- routing
def test_critical_always_goes_out_at_once_even_when_switched_off() -> None:
    prefs = {("oauth.revoked", "TELEGRAM"): rules.Route(False, "DAILY")}
    assert rules.route("oauth.revoked", "CRITICAL", "TELEGRAM", prefs) == rules.Route(True, "NONE")


def test_defaults_info_digest_warning_immediate_owner_choice_wins() -> None:
    assert rules.route("growth.ready", "INFO", "TELEGRAM", {}) == rules.Route(True, "DAILY")
    assert rules.route("provider.reverify", "INFO", "TELEGRAM", {}) == rules.Route(True, "WEEKLY")
    assert rules.route("approval.requested", "INFO", "TELEGRAM", {}) == rules.Route(True, "NONE")
    assert rules.route("render.failed", "WARNING", "TELEGRAM", {}) == rules.Route(True, "NONE")
    assert rules.route("growth.ready", "INFO", "SEMRS", {}).enabled is False
    assert rules.route("growth.ready", "INFO", "EMAIL", {}).enabled is False
    mine = {("growth.ready", "TELEGRAM"): rules.Route(True, "NONE")}
    assert rules.route("growth.ready", "INFO", "TELEGRAM", mine) == rules.Route(True, "NONE")


def test_every_catalogue_event_is_unique() -> None:
    assert len(rules.EVENTS) == len(rules.CATALOGUE)


# ---------------------------------------------------------------------------------------- time
def test_quiet_hours_overnight_in_karachi() -> None:
    start, end = time(23, 0), time(8, 0)
    at_2330 = _utc(2026, 12, 21, 18, 30)  # 23:30 PKT
    assert rules.in_quiet_hours(at_2330, start, end, PKT)
    assert not rules.in_quiet_hours(_utc(2026, 12, 21, 10), start, end, PKT)  # 15:00 PKT
    assert rules.quiet_end(at_2330, start, end, PKT) == _utc(2026, 12, 22, 3)  # 08:00 PKT next day
    assert not rules.in_quiet_hours(at_2330, time(8, 0), time(8, 0), PKT)  # start == end: off


def test_next_digest_daily_and_weekly() -> None:
    mon_1000 = _utc(2026, 12, 21, 5)  # Monday 10:00 PKT
    assert rules.next_digest(mon_1000, "DAILY", PKT) == _utc(2026, 12, 22, 4)  # Tue 09:00 PKT
    assert rules.next_digest(mon_1000, "WEEKLY", PKT) == _utc(2026, 12, 28, 4)  # next Mon 09:00
    sun_2000 = _utc(2026, 12, 20, 15)
    assert rules.next_digest(sun_2000, "WEEKLY", PKT) == _utc(2026, 12, 21, 4)


def test_backoff_doubles_and_respects_retry_after() -> None:
    assert rules.backoff(1) == timedelta(seconds=10)
    assert rules.backoff(3) == timedelta(seconds=40)
    assert rules.backoff(0, retry_after=3) == timedelta(seconds=5)
    assert rules.backoff(1, retry_after=60) == timedelta(seconds=60)


# ------------------------------------------------------------------------------------- content
def test_secrets_emails_and_user_paths_are_redacted() -> None:
    text = rules.message(
        "WARNING",
        "Upload failed",
        f"token={TOKEN} key AIza{'b' * 35} mail owner.name@example.com at C:\\Users\\ali\\Videos\\a.mp4",
        "/projects/1",
    )
    assert TOKEN not in text and "AIza" not in text
    assert "owner.name@example.com" not in text and "o…@example.com" in text
    assert "ali" not in text and "C:\\Users\\…" in text
    assert text.startswith("[TubeForge] ⚠️ Upload failed")
    assert "Open: http://127.0.0.1:8765/projects/1" in text


def test_digest_groups_fifty_events_into_thirty_lines() -> None:
    items = [rules.DigestItem("Cooking" if i % 2 else "General", f"Event {i}") for i in range(50)]
    lines = rules.digest_lines(items)
    assert len(lines) == 30
    assert lines[0] == "Cooking:"
    shown = sum(1 for line in lines if line.startswith("• "))
    assert lines[-1] == f"+{50 - shown} more in the Notification Center"
    assert rules.digest_lines(items[:3]) == ["Cooking:", "• Event 1", "General:", "• Event 0", "• Event 2"]


# --------------------------------------------------------------------------------------- senders
def _http(hosts: tuple[str, ...], handler: Any) -> GuardedHttp:
    return GuardedHttp(hosts, transport=httpx.MockTransport(handler), resolver=lambda h, p: [PUBLIC])


def test_telegram_send_and_429_retry_after_without_leaking_the_token() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if len(seen) == 1:
            return httpx.Response(
                429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 3}}
            )
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    with _http((TELEGRAM_HOST,), handler) as http:
        tg = Telegram(http)
        with pytest.raises(SendError) as err:
            tg.send(TOKEN, 42, "hi")
        assert err.value.retry_after == 3 and not err.value.permanent
        assert TOKEN not in err.value.message
        assert tg.send(TOKEN, 42, "hi").provider_message_id == "77"
    assert json.loads(seen[1].content) == {"chat_id": 42, "text": "hi", "disable_web_page_preview": True}
    assert seen[1].url.host == "api.telegram.org"


def test_telegram_find_chat_by_code() -> None:
    updates = [
        {"update_id": 1, "message": {"chat": {"id": 5, "type": "group"}, "text": "/start TFABC"}},
        {"update_id": 2, "message": {"chat": {"id": 9, "type": "private"}, "text": "/start TFABC"}},
    ]

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True, "result": updates})

    with _http((TELEGRAM_HOST,), handler) as http:
        assert Telegram(http).find_chat(TOKEN, "TFABC") == 9
        assert Telegram(http).find_chat(TOKEN, "TFXYZ") is None
        with pytest.raises(SendError):
            Telegram(http).find_chat("not-a-token", "TFABC")


def test_semrs_only_cs_semrs_com_and_bearer_key() -> None:
    assert Semrs.url_problem("https://cs.semrs.com/api/push") is None
    assert Semrs.url_problem("https://evil.example.com/push") is not None
    assert Semrs.url_problem("http://cs.semrs.com/push") is not None
    got: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        got.append(req)
        return httpx.Response(201, json={"id": "n-1"})

    with _http(SEMRS_HOSTS, handler) as http:
        sent = Semrs(http).post("https://cs.semrs.com/api/push", "k-1", {"title": "x"})
    assert sent.provider_message_id == "n-1"
    assert got[0].headers["authorization"] == "Bearer k-1"

    def refuse(req: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    with _http(SEMRS_HOSTS, refuse) as http, pytest.raises(SendError) as err:
        Semrs(http).post("https://cs.semrs.com/api/push", "bad", {})
    assert err.value.permanent


class FakeSmtp:
    sent: ClassVar[list[Any]] = []

    def __init__(self, host: str, port: int, security: str) -> None:
        self.args = (host, port, security)

    def __enter__(self) -> FakeSmtp:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def login(self, user: str, password: str) -> None:
        if password != "right":
            raise smtplib.SMTPAuthenticationError(535, b"no")

    def send_message(self, msg: Any) -> None:
        FakeSmtp.sent.append((self.args, msg))


def test_email_sends_encrypted_and_reports_bad_password() -> None:
    cfg = EmailConfig("smtp.example.com", 465, "me", "right", "me@example.com", "you@example.com")
    assert email_problem(cfg) is None
    assert email_problem(EmailConfig("smtp.example.com", 25, "", "", "a@b.co", "c@d.co")) is not None
    Email(FakeSmtp).send(cfg, "[TubeForge] Test", "hello")  # type: ignore[arg-type]
    (host, port, security), msg = FakeSmtp.sent[-1]
    assert (host, port, security) == ("smtp.example.com", 465, "SSL") and msg["To"] == "you@example.com"
    bad = EmailConfig("smtp.example.com", 587, "me", "wrong", "me@example.com", "you@example.com")
    with pytest.raises(SendError) as err:
        Email(FakeSmtp).send(bad, "s", "t")  # type: ignore[arg-type]
    assert err.value.permanent and "wrong" not in err.value.message
