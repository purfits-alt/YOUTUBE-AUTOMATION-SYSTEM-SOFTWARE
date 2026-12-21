"""Phase 14 step A: the A29 dispatcher and the Notification Center settings API (NOTIFICATION_SPEC §5)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.conftest import Env
from tubeforge.api.v1 import notify_settings
from tubeforge.db.models import Notification, NotificationDelivery
from tubeforge.db.session import get_engine
from tubeforge.notifications import notify_owners
from tubeforge.notify import dispatch, targets
from tubeforge.notify.senders import SendError, Sent
from tubeforge.secrets import EnvStore, SecretBox

pytestmark = pytest.mark.integration
TOKEN = "123456789:not-a-real-bot-token-just-for-tests"
DAY = datetime(2026, 12, 21, 7, 0, tzinfo=UTC)  # 12:00 PKT, outside quiet hours
NIGHT = datetime(2026, 12, 21, 18, 30, tzinfo=UTC)  # 23:30 PKT


@dataclass
class FakeTelegram:
    sent: list[tuple[int, str]] = field(default_factory=list)
    fail: list[SendError] = field(default_factory=list)
    chat: int | None = 4242

    def bot_username(self, token: str) -> str:
        if token != TOKEN:
            raise SendError("Telegram refused the key or address (HTTP 401).", permanent=True)
        return "tf_test_bot"

    def find_chat(self, token: str, code: str) -> int | None:
        return self.chat

    def send(self, token: str, chat_id: int, text: str) -> Sent:
        if self.fail:
            raise self.fail.pop(0)
        self.sent.append((chat_id, text))
        return Sent(str(len(self.sent)))


@dataclass
class FakeSemrs:
    posts: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)

    def post(self, url: str, key: str, payload: dict[str, Any]) -> Sent:
        self.posts.append((url, key, payload))
        return Sent("s-1")


@dataclass
class FakeEmail:
    sent: list[tuple[str, str]] = field(default_factory=list)

    def send(self, cfg: Any, subject: str, text: str) -> Sent:
        if cfg.password != "right":
            raise SendError("The mail server refused the user name or password.", permanent=True)
        self.sent.append((subject, text))
        return Sent(None)


@dataclass
class Fakes:
    telegram: FakeTelegram
    semrs: FakeSemrs
    email: FakeEmail

    def senders(self) -> dispatch.Senders:
        return dispatch.Senders(self.telegram, self.email, self.semrs, sleep=lambda s: None)  # type: ignore[arg-type]


class _Closable:
    def close(self) -> None:
        return None


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> Fakes:
    f = Fakes(FakeTelegram(), FakeSemrs(), FakeEmail())
    monkeypatch.setattr(notify_settings, "SENDERS", lambda: (_Closable(), _Closable(), f.senders()))
    return f


@pytest.fixture
def db(env: Env) -> Iterator[Session]:
    with Session(get_engine(env.db_url), expire_on_commit=False) as s:
        yield s


def _box() -> SecretBox:
    return SecretBox(EnvStore())


def _link_telegram(db: Session, env: Env) -> None:
    targets.save(
        db, _box(), env.owner.id, "TELEGRAM", {"token": TOKEN, "bot": "b", "chat_id": 4242}, verified_at=DAY
    )
    db.commit()


def _deliveries(db: Session, channel: str = "TELEGRAM") -> list[NotificationDelivery]:
    db.expire_all()
    return list(
        db.scalars(
            select(NotificationDelivery)
            .where(NotificationDelivery.channel == channel)
            .order_by(NotificationDelivery.id)
        )
    )


def _notify(
    db: Session,
    event: str = "render.failed",
    severity: str = "WARNING",
    *,
    now: datetime = DAY,
    key: str = "k1",
    window: timedelta = timedelta(0),
) -> int:
    added = notify_owners(
        db,
        event_type=event,
        severity=severity,
        title="Video failed",
        body="Render stopped.",
        dedup_key=key,
        dedup_window=window,
        link="/renders",
        now=now,
    )
    db.commit()
    return added


# ------------------------------------------------------------------------------------ dispatcher
def test_in_app_only_until_a_channel_is_linked(db: Session, env: Env) -> None:
    _notify(db)
    assert [d.state for d in _deliveries(db, "IN_APP")] == ["SENT"]
    assert _deliveries(db) == []


def test_same_event_within_window_gives_one_delivery(db: Session, env: Env, fakes: Fakes) -> None:
    _link_telegram(db, env)
    assert _notify(db, window=timedelta(hours=1)) == 1
    assert _notify(db, window=timedelta(hours=1), now=DAY + timedelta(minutes=5)) == 0
    assert dispatch.dispatch_due(db, _box(), fakes.senders(), DAY + timedelta(minutes=6))["sent"] == 1
    assert len(fakes.telegram.sent) == 1
    chat, text = fakes.telegram.sent[0]
    assert chat == 4242 and "Video failed" in text and "http://127.0.0.1:8765/renders" in text


def test_quiet_hours_defer_but_critical_goes_at_once(db: Session, env: Env, fakes: Fakes) -> None:
    _link_telegram(db, env)
    _notify(db, now=NIGHT, key="warn")
    _notify(db, "oauth.revoked", "CRITICAL", now=NIGHT, key="crit")
    states = {d.state: d for d in _deliveries(db)}
    assert set(states) == {"DEFERRED", "QUEUED"}
    assert states["DEFERRED"].next_attempt_at == datetime(2026, 12, 22, 3, 0, tzinfo=UTC)  # 08:00 PKT
    assert dispatch.dispatch_due(db, _box(), fakes.senders(), NIGHT)["sent"] == 1
    assert "🔴" in fakes.telegram.sent[0][1]
    assert (
        dispatch.dispatch_due(db, _box(), fakes.senders(), datetime(2026, 12, 22, 3, 1, tzinfo=UTC))["sent"]
        == 1
    )


def test_429_is_retried_after_retry_after_then_fails_after_five(db: Session, env: Env, fakes: Fakes) -> None:
    _link_telegram(db, env)
    _notify(db)
    fakes.telegram.fail = [SendError("slow down", retry_after=30)]
    assert dispatch.dispatch_due(db, _box(), fakes.senders(), DAY)["retrying"] == 1
    (d,) = _deliveries(db)
    assert d.state == "RETRYING" and d.next_attempt_at == DAY + timedelta(seconds=30)
    assert dispatch.dispatch_due(db, _box(), fakes.senders(), DAY + timedelta(seconds=29))["sent"] == 0
    fakes.telegram.fail = [SendError("HTTP 502") for _ in range(4)]
    now = DAY + timedelta(seconds=30)
    for _ in range(4):
        dispatch.dispatch_due(db, _box(), fakes.senders(), now)
        now += timedelta(hours=1)
    (d,) = _deliveries(db)
    assert d.state == "FAILED" and d.attempts == 5 and d.last_error == "HTTP 502"
    assert db.scalar(select(Notification.id)) is not None  # the in-app copy stays


def test_daily_digest_groups_info_events(db: Session, env: Env, fakes: Fakes) -> None:
    _link_telegram(db, env)
    for i in range(3):
        _notify(db, "growth.ready", "INFO", key=f"g{i}")
    assert {d.state for d in _deliveries(db)} == {"DIGEST_PENDING"}
    assert dispatch.send_digests(db, _box(), fakes.senders(), DAY)["digests"] == 0
    tomorrow_9 = datetime(2026, 12, 22, 4, 0, tzinfo=UTC)
    assert dispatch.send_digests(db, _box(), fakes.senders(), tomorrow_9) == {
        "digests": 1,
        "items": 3,
        "failed": 0,
    }
    assert {d.state for d in _deliveries(db)} == {"SENT"}
    assert "Summary: 3 update(s)" in fakes.telegram.sent[0][1]


def test_semrs_push_and_daily_summary_numbers_only(db: Session, env: Env, fakes: Fakes) -> None:
    targets.save(
        db,
        _box(),
        env.owner.id,
        "SEMRS",
        {
            "push_url": "https://cs.semrs.com/push",
            "data_url": "https://cs.semrs.com/data",
            "key": "k",
            "daily_summary": True,
        },
        verified_at=DAY,
    )
    db.commit()
    _notify(db)
    dispatch.dispatch_due(db, _box(), fakes.senders(), DAY)
    url, key, payload = fakes.semrs.posts[0]
    assert (url, key, payload["kind"], payload["event_type"]) == (
        "https://cs.semrs.com/push",
        "k",
        "notification",
        "render.failed",
    )
    assert dispatch.semrs_daily_summary(db, _box(), fakes.senders(), DAY) == "sent"
    url, _, summary = fakes.semrs.posts[-1]
    assert url == "https://cs.semrs.com/data" and summary["kind"] == "daily_summary"
    assert set(summary) == {
        "source",
        "kind",
        "day",
        "channels",
        "uploads",
        "approvals_pending",
        "notifications",
    }
    assert summary["day"] == "2026-12-20" and summary["notifications"] == 0


# --------------------------------------------------------------------------------------------- API
def test_telegram_setup_flow_and_settings(
    owner_client: tuple[TestClient, dict[str, str]], fakes: Fakes, env: Env
) -> None:
    client, h = owner_client
    r = client.post(
        "/api/v1/notification-channels/telegram/connect", json={"token": "nope-nope-nope"}, headers=h
    )
    assert r.status_code == 422
    r = client.post("/api/v1/notification-channels/telegram/connect", json={"token": TOKEN}, headers=h)
    assert r.status_code == 200, r.text
    ch = r.json()["channel"]
    assert ch["connected"] and not ch["verified"] and ch["code"].startswith("TF")
    assert ch["start_link"] == f"https://t.me/tf_test_bot?start={ch['code']}"
    fakes.telegram.chat = None
    assert client.post("/api/v1/notification-channels/telegram/verify", headers=h).json()["ok"] is False
    fakes.telegram.chat = 4242
    r = client.post("/api/v1/notification-channels/telegram/verify", headers=h).json()
    assert r["ok"] and r["channel"]["verified"] and "Test message" in fakes.telegram.sent[0][1]
    body = client.get("/api/v1/notification-settings", headers=h).text
    assert TOKEN not in body and "just-for-tests" not in body
    s = client.get("/api/v1/notification-settings", headers=h).json()
    assert s["quiet_hours"] == {"start": "23:00", "end": "08:00", "timezone": "Asia/Karachi"}
    crit = next(e for e in s["events"] if e["event_type"] == "oauth.revoked")
    assert all(r["locked"] and r["enabled"] for r in crit["routes"])


def test_preferences_quiet_hours_deliveries_disconnect(
    owner_client: tuple[TestClient, dict[str, str]], fakes: Fakes, env: Env, db: Session
) -> None:
    client, h = owner_client
    _link_telegram(db, env)
    r = client.put(
        "/api/v1/notification-settings/preferences",
        headers=h,
        json={
            "items": [
                {"event_type": "growth.ready", "channel": "TELEGRAM", "enabled": True, "digest": "NONE"},
                {"event_type": "render.failed", "channel": "TELEGRAM", "enabled": False},
                {"event_type": "oauth.revoked", "channel": "TELEGRAM", "enabled": False},
            ]
        },
    )
    assert r.status_code == 200, r.text
    ev = {e["event_type"]: e for e in r.json()["events"]}
    assert ev["growth.ready"]["routes"][0] == {
        "channel": "TELEGRAM",
        "enabled": True,
        "digest": "NONE",
        "custom": True,
        "locked": False,
    }
    assert ev["oauth.revoked"]["routes"][0]["enabled"] is True
    r = client.put(
        "/api/v1/notification-settings/quiet-hours", json={"start": "22:30", "end": "07:00"}, headers=h
    )
    assert r.json()["quiet_hours"]["start"] == "22:30"
    _notify(db)  # render.failed: switched off for Telegram
    _notify(db, "growth.ready", "INFO", key="g")
    rows = client.get("/api/v1/notification-deliveries", headers=h).json()["items"]
    assert [(d["channel"], d["event_type"]) for d in rows] == [("TELEGRAM", "growth.ready")]
    assert client.post("/api/v1/notification-channels/TELEGRAM/disconnect", headers=h).status_code == 204
    assert [d.state for d in _deliveries(db)] == ["FAILED"]
    assert targets.get_row(db, env.owner.id, "TELEGRAM") is None


def test_email_and_semrs_setup(
    owner_client: tuple[TestClient, dict[str, str]], fakes: Fakes, env: Env
) -> None:
    client, h = owner_client
    mail = {
        "host": "smtp.example.com",
        "port": 587,
        "username": "me",
        "password": "wrong",
        "from_addr": "me@example.com",
        "to_addr": "me@example.com",
    }
    r = client.post("/api/v1/notification-channels/email", json={**mail, "port": 25}, headers=h)
    assert r.status_code == 422
    r = client.post("/api/v1/notification-channels/email", json=mail, headers=h).json()
    assert r["ok"] is False and not r["channel"]["verified"]
    r = client.post(
        "/api/v1/notification-channels/email", json={**mail, "password": "right"}, headers=h
    ).json()
    assert r["ok"] and r["channel"]["verified"] and r["channel"]["email_to"] == "me@example.com"
    r = client.post("/api/v1/notification-channels/email", json={**mail, "password": None}, headers=h).json()
    assert r["ok"]  # an empty password keeps the saved one
    bad = {"push_url": "https://semrs.example.com/push", "daily_summary": False}
    assert client.post("/api/v1/notification-channels/semrs", json=bad, headers=h).status_code == 422
    need = {"push_url": "https://cs.semrs.com/push", "daily_summary": True}
    assert client.post("/api/v1/notification-channels/semrs", json=need, headers=h).status_code == 422
    ok = {
        "push_url": "https://cs.semrs.com/push",
        "data_url": "https://cs.semrs.com/data",
        "key": "secret-k",
        "daily_summary": True,
    }
    r = client.post("/api/v1/notification-channels/semrs", json=ok, headers=h)
    assert r.status_code == 200 and r.json()["ok"] and "secret-k" not in r.text
    assert fakes.semrs.posts[-1][2]["kind"] == "test"
