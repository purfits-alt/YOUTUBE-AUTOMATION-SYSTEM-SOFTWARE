"""The three outside delivery channels (Phase 14 step A): Telegram, e-mail (SMTP) and SEMRS push.

Network rules, as for every TubeForge adapter:

- HTTPS only, to a fixed host per channel (``api.telegram.org``; ``cs.semrs.com``, ADR-0051),
  public addresses only, no redirects followed, system proxies ignored, 1 MB answer cap, 20 s.
- SMTP only to the owner's own mail server, always encrypted (SSL on 465 or STARTTLS on 587).
- Error messages never contain the bot token, keys, passwords or the message text.
"""

from __future__ import annotations

import json
import re
import smtplib
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Literal, Protocol

import httpx

from tubeforge.research.fetcher import user_agent
from tubeforge.research.net import (
    FetchBlockedError,
    Resolver,
    check_peer,
    check_resolution,
    check_url,
    system_resolver,
)

TIMEOUT_S = 20.0
MAX_BYTES = 1024 * 1024
TELEGRAM_HOST = "api.telegram.org"
SEMRS_HOSTS = ("cs.semrs.com",)  # ADR-0051: the owner-approved SEMRS address, nothing else
TOKEN = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")
SMTP_PORTS = {465: "SSL", 587: "STARTTLS"}


class SendError(Exception):
    """Delivery failed. ``permanent`` errors are not retried (wrong token, address refused)."""

    def __init__(
        self,
        message: str,
        *,
        permanent: bool = False,
        retry_after: float | None = None,
        reauth: bool = False,
    ) -> None:
        super().__init__(message)
        self.message, self.permanent, self.retry_after = message, permanent, retry_after
        self.reauth = reauth  # the owner must sign in again (Gmail, ADR-0052)


@dataclass(frozen=True)
class Sent:
    provider_message_id: str | None


class GuardedHttp:
    """POST/GET JSON to allowlisted HTTPS hosts only."""

    def __init__(
        self,
        hosts: tuple[str, ...],
        *,
        transport: httpx.BaseTransport | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        self._hosts, self._resolver = hosts, resolver
        self._http = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(TIMEOUT_S),
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": user_agent("")},
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> GuardedHttp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def request(
        self,
        method: Literal["GET", "POST"],
        url: str,
        *,
        body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        what: str,
    ) -> tuple[int, Any, httpx.Headers]:
        """(status, parsed JSON or None, headers). Network problems raise a retryable SendError."""
        try:
            checked = check_url(url, self._hosts)
            check_resolution(checked.host, self._resolver)
        except FetchBlockedError as exc:
            raise SendError(f"{what}: {exc}", permanent=True) from exc
        try:
            with self._http.stream(
                method,
                checked.url,
                json=dict(body) if body is not None else None,
                headers={"Accept": "application/json", **dict(headers or {})},
            ) as resp:
                check_peer(resp)
                chunks: list[bytes] = []
                size = 0
                for chunk in resp.iter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise SendError(f"{what}: the answer was larger than 1 MB.")
                    chunks.append(chunk)
                raw = b"".join(chunks)
                try:
                    data = json.loads(raw) if raw else None
                except ValueError:
                    data = None
                return resp.status_code, data, resp.headers
        except FetchBlockedError as exc:
            raise SendError(f"{what}: {exc}", permanent=True) from exc
        except httpx.TimeoutException as exc:
            raise SendError(f"{what} did not answer within 20 seconds.") from exc
        except httpx.HTTPError as exc:
            # Never str(exc): it can contain the URL, and Telegram URLs contain the bot token.
            raise SendError(f"Could not reach {what} ({type(exc).__name__}).") from exc


def _retry_after(headers: httpx.Headers, data: Any) -> float | None:
    if isinstance(data, dict):
        params = data.get("parameters")
        if isinstance(params, dict) and isinstance(params.get("retry_after"), int | float):
            return float(params["retry_after"])
    value = headers.get("retry-after", "")
    return float(value) if value.strip().isdigit() else None


def _status_error(what: str, status: int, headers: httpx.Headers, data: Any) -> SendError:
    if status == 429:
        return SendError(f"{what} asked us to slow down (HTTP 429).", retry_after=_retry_after(headers, data))
    if status >= 500:
        return SendError(f"{what} had a problem (HTTP {status}); it will be tried again.")
    if status in (401, 403, 404):
        return SendError(
            f"{what} refused the key or address (HTTP {status}). Check the setup.", permanent=True
        )
    return SendError(f"{what} refused the message (HTTP {status}).", permanent=True)


# ------------------------------------------------------------------------------------- Telegram
class Telegram:
    """Telegram Bot API (free; ≈ 1 message per second per chat, FREE_TIER_PROVIDER_MATRIX §3)."""

    def __init__(self, http: GuardedHttp) -> None:
        self._http = http

    @staticmethod
    def valid_token(token: str) -> bool:
        return bool(TOKEN.match(token.strip()))

    def _call(self, token: str, method: str, body: Mapping[str, Any] | None = None) -> Any:
        if not self.valid_token(token):
            raise SendError("That does not look like a bot token from @BotFather.", permanent=True)
        url = f"https://{TELEGRAM_HOST}/bot{token.strip()}/{method}"
        status, data, headers = self._http.request(
            "POST" if body is not None else "GET", url, body=body, what="Telegram"
        )
        if status != 200 or not isinstance(data, dict) or not data.get("ok"):
            raise _status_error("Telegram", status if status != 200 else 400, headers, data)
        return data.get("result")

    def bot_username(self, token: str) -> str:
        result = self._call(token, "getMe")
        name = result.get("username") if isinstance(result, dict) else None
        if not isinstance(name, str) or not name:
            raise SendError("Telegram did not return the bot's name.", permanent=True)
        return name

    def find_chat(self, token: str, code: str) -> int | None:
        """The private chat that sent ``/start <code>`` (or the code alone) to the bot, if any."""
        updates = self._call(token, "getUpdates")
        for upd in reversed(updates if isinstance(updates, list) else []):
            msg = upd.get("message") if isinstance(upd, dict) else None
            if not isinstance(msg, dict):
                continue
            chat = msg.get("chat") or {}
            text = str(msg.get("text") or "")
            if chat.get("type") == "private" and code in text.split():
                chat_id = chat.get("id")
                if isinstance(chat_id, int):
                    return chat_id
        return None

    def send(self, token: str, chat_id: int, text: str) -> Sent:
        result = self._call(
            token, "sendMessage", {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        )
        mid = result.get("message_id") if isinstance(result, dict) else None
        return Sent(str(mid) if mid is not None else None)


# ---------------------------------------------------------------------------------------- e-mail
class SmtpFactory(Protocol):
    def __call__(self, host: str, port: int, security: str) -> smtplib.SMTP: ...


def default_smtp(host: str, port: int, security: str) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if security == "SSL":
        return smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_S, context=context)
    conn = smtplib.SMTP(host, port, timeout=TIMEOUT_S)
    conn.starttls(context=context)
    return conn


@dataclass(frozen=True)
class EmailConfig:
    host: str
    port: int
    username: str
    password: str
    from_addr: str
    to_addr: str

    @property
    def security(self) -> str:
        return SMTP_PORTS.get(self.port, "STARTTLS")


HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
ADDRESS = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


def email_problem(cfg: EmailConfig) -> str | None:
    if not HOST.match(cfg.host):
        return "Use your mail provider's SMTP host name, for example smtp.gmail.com."
    if cfg.port not in SMTP_PORTS:
        return "Use port 465 (SSL) or 587 (STARTTLS); TubeForge only sends encrypted mail."
    if not ADDRESS.match(cfg.from_addr) or not ADDRESS.match(cfg.to_addr):
        return "Enter a valid From and To e-mail address."
    return None


class Email:
    def __init__(self, factory: SmtpFactory = default_smtp) -> None:
        self._factory = factory

    def send(self, cfg: EmailConfig, subject: str, text: str) -> Sent:
        msg = EmailMessage()
        msg["Subject"] = subject[:200]
        msg["From"], msg["To"] = cfg.from_addr, cfg.to_addr
        msg.set_content(text)
        try:
            with self._factory(cfg.host, cfg.port, cfg.security) as conn:
                if cfg.username:
                    conn.login(cfg.username, cfg.password)
                conn.send_message(msg)
        except smtplib.SMTPAuthenticationError as exc:
            raise SendError("The mail server refused the user name or password.", permanent=True) from exc
        except smtplib.SMTPRecipientsRefused as exc:
            raise SendError("The mail server refused the To address.", permanent=True) from exc
        except (smtplib.SMTPServerDisconnected, ConnectionError, TimeoutError, ssl.SSLError) as exc:
            raise SendError(
                f"Could not send the e-mail ({type(exc).__name__}): the connection to {cfg.host} port "
                f"{cfg.port} was cut before sign-in. An antivirus mail shield or your internet provider "
                "is probably blocking mail ports. For Gmail, use Allow Gmail instead (no mail ports)."
            ) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise SendError(f"Could not send the e-mail ({type(exc).__name__}).") from exc
        return Sent(None)


# ------------------------------------------------------------------------------------ SEMRS push
class Semrs:
    """Send-only JSON to the SEMRS push notification module and data center (ADR-0051).

    Nothing is read back except the HTTP status; the key goes in ``Authorization: Bearer``.
    """

    def __init__(self, http: GuardedHttp) -> None:
        self._http = http

    @staticmethod
    def url_problem(url: str) -> str | None:
        try:
            check_url(url, SEMRS_HOSTS)
        except FetchBlockedError as exc:
            return f"{exc} Only https://cs.semrs.com/… addresses are allowed (ADR-0051)."
        return None

    def post(self, url: str, key: str, payload: Mapping[str, Any]) -> Sent:
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        status, data, resp_headers = self._http.request(
            "POST", url, body=payload, headers=headers, what="cs.semrs.com"
        )
        if not 200 <= status < 300:
            raise _status_error("cs.semrs.com", status, resp_headers, data)
        mid = data.get("id") if isinstance(data, dict) else None
        return Sent(str(mid)[:200] if mid is not None else None)
