"""Comment moderation assistant: YouTube side (Phase 13 step D, ADR-0049; US-10.3).

Off by default: a channel needs ``comment_assistant_enabled`` and the ``youtube.force-ssl`` scope
(incremental consent, feature "comments"). Reading: ``commentThreads.list`` for the channel's own
videos, newest first, one page of 50 (1 unit). Writing happens only when the owner approves one
suggestion, one comment at a time:

- REPLY → ``comments.insert`` with ``snippet.parentId`` (50 units);
- HOLD_FOR_REVIEW → ``comments.setModerationStatus`` ``heldForReview`` (50 units);
- MARK_SPAM → ``comments.setModerationStatus`` ``rejected`` without banning the author (50 units).
  ``comments.markAsSpam`` no longer exists in the Data API (checked 2026-12-20). A rejected comment
  cannot be published again, so the page asks for confirmation first.

Only what the owner needs to decide is kept (comment ID, video ID, author name, text, date, likes),
and only for 30 days after the fetch (DP-3: deleted with the channel's other API data).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tubeforge.db.models import Channel, CommentSuggestion
from tubeforge.research import forbidden
from tubeforge.youtube import oauth, quota
from tubeforge.youtube.client import API_BASE, CallContext, SafeYouTubeClient

LIST_METHOD = "commentThreads.list"
REPLY_METHOD = "comments.insert"
MODERATE_METHOD = "comments.setModerationStatus"
PAGE_SIZE = 50
KEEP_FOR = timedelta(days=30)
TEXT_MAX = 1500
AGENT_REPLY_MAX = 300
OWNER_REPLY_MAX = 1000
ACTIONS = ("REPLY", "HOLD_FOR_REVIEW", "MARK_SPAM")
SUGGESTIONS = (*ACTIONS, "NONE")
COMMENT_KINDS = ("QUESTION", "PRAISE", "CRITICISM", "SPAM", "ABUSE", "OTHER")
MODERATION_STATUS = {"HOLD_FOR_REVIEW": "heldForReview", "MARK_SPAM": "rejected"}

_LINK = re.compile(
    r"https?://|www\.|\b[a-z0-9-]+\.(?:com|net|org|io|ly|gg|me|co|xyz|info|biz|link|app|site|shop|ru|tk)\b",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_PRIZE = re.compile(
    r"\b(?:giveaways?|free (?:iphones?|gifts?|money|prizes?|crypto)"
    r"|you(?:'ve| have)? won|claim (?:your|the) \w+)\b",
    re.IGNORECASE,
)


@dataclass
class FetchedComment:
    comment_id: str
    video_id: str | None
    author: str
    text: str
    published_at: str | None
    like_count: int

    def snapshot(self) -> dict[str, Any]:
        return {
            "author": self.author,
            "text": self.text,
            "published_at": self.published_at,
            "like_count": self.like_count,
        }


class ActionRefused(Exception):  # noqa: N818 - domain wording, like QuotaExhausted
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def has_permission(db: Session, channel_id: uuid.UUID) -> bool:
    conn = oauth.current_connection(db, channel_id)
    return conn is not None and oauth.FORCE_SSL in (conn.scopes or [])


def reply_problem(text: str, *, from_agent: bool) -> str | None:
    """Why a reply must not be posted, or None. A28's drafts follow the stricter rules of its prompt
    (no links, contact details or promises, ≤ 300 characters); the owner's own words only the length."""
    text = text.strip()
    if not text:
        return "the reply is empty"
    limit = AGENT_REPLY_MAX if from_agent else OWNER_REPLY_MAX
    if len(text) > limit:
        return f"the reply is longer than {limit} characters"
    if not from_agent:
        return None
    if _EMAIL.search(text):
        return "the draft contains an e-mail address"
    if _LINK.search(text):
        return "the draft contains a link"
    if _PHONE.search(text):
        return "the draft contains a phone number"
    if _PRIZE.search(text):
        return "the draft promises a giveaway or prize"
    hits = forbidden.scan(text)
    if hits:
        return f"the draft contains a forbidden phrase ({hits[0].phrase})"
    return None


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def fetch_new(
    db: Session, youtube: SafeYouTubeClient, ctx: CallContext, channel: Channel
) -> list[FetchedComment]:
    """The newest top-level comments on the channel's videos that TubeForge has not seen yet.
    Skipped: the channel's own comments and threads the channel already answered."""
    if not channel.youtube_channel_id:
        return []
    held = quota.reserve(db, project=ctx.gcp_project, method=LIST_METHOD, purpose="comments")
    resp = youtube.request(
        replace(ctx, reservation=held),
        LIST_METHOD,
        "GET",
        f"{API_BASE}/commentThreads",
        params={
            "part": "snippet,replies",
            "allThreadsRelatedToChannelId": channel.youtube_channel_id,
            "moderationStatus": "published",
            "order": "time",
            "maxResults": PAGE_SIZE,
            "textFormat": "plainText",
        },
    )
    known = set(
        db.scalars(
            select(CommentSuggestion.youtube_comment_id).where(CommentSuggestion.channel_id == channel.id)
        )
    )
    own = channel.youtube_channel_id
    out: list[FetchedComment] = []
    for item in resp.json().get("items") or []:
        top = ((item.get("snippet") or {}).get("topLevelComment")) or {}
        snip = top.get("snippet") or {}
        cid = _str(top.get("id"))
        if not cid or cid in known:
            continue
        author_channel = _str((snip.get("authorChannelId") or {}).get("value"))
        if author_channel == own:
            continue
        replies = ((item.get("replies") or {}).get("comments")) or []
        if any(
            _str(((r.get("snippet") or {}).get("authorChannelId") or {}).get("value")) == own for r in replies
        ):
            continue
        text = _str(snip.get("textDisplay")) or _str(snip.get("textOriginal"))
        if not text.strip():
            continue
        out.append(
            FetchedComment(
                comment_id=cid,
                video_id=_str(snip.get("videoId")) or None,
                author=_str(snip.get("authorDisplayName"))[:100],
                text=text[:TEXT_MAX],
                published_at=_str(snip.get("publishedAt")) or None,
                like_count=int(snip.get("likeCount") or 0),
            )
        )
    return out


def execute(
    db: Session,
    youtube: SafeYouTubeClient,
    ctx: CallContext,
    row: CommentSuggestion,
    action: str,
    reply: str | None,
) -> None:
    """Carry out one action the owner approved. Quota is held first; the call is metered."""
    if action not in ACTIONS:
        raise ActionRefused("NOTHING_TO_DO", "Choose an action: reply, hold for review or remove as spam.")
    if action == "REPLY":
        text = (reply or "").strip()
        problem = reply_problem(text, from_agent=False)
        if problem:
            raise ActionRefused("INVALID_REPLY", problem[0].upper() + problem[1:] + ".")
        held = quota.reserve(db, project=ctx.gcp_project, method=REPLY_METHOD, purpose="comments")
        resp = youtube.request(
            replace(ctx, reservation=held),
            REPLY_METHOD,
            "POST",
            f"{API_BASE}/comments",
            params={"part": "snippet"},
            json={"snippet": {"parentId": row.youtube_comment_id, "textOriginal": text}},
        )
        row.youtube_reply_id = _str(resp.json().get("id")) or None
        row.executed_reply = text
    else:
        params: dict[str, Any] = {"id": row.youtube_comment_id, "moderationStatus": MODERATION_STATUS[action]}
        if action == "MARK_SPAM":
            params["banAuthor"] = "false"  # never ban: the owner can do that in YouTube Studio
        held = quota.reserve(db, project=ctx.gcp_project, method=MODERATE_METHOD, purpose="comments")
        youtube.request(
            replace(ctx, reservation=held),
            MODERATE_METHOD,
            "POST",
            f"{API_BASE}/comments/setModerationStatus",
            params=params,
        )
    row.executed_action = action
    row.last_error = None


def purge_expired(db: Session, now: datetime) -> int:
    """Comment snapshots are kept 30 days after the fetch, decided or not."""
    result = db.execute(delete(CommentSuggestion).where(CommentSuggestion.expires_at < now))
    db.flush()
    return int(getattr(result, "rowcount", 0) or 0)
