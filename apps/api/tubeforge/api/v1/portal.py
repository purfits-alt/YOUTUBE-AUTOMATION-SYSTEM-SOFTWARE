"""Client portals and earnings (Phase 15T step T5, ADR-0055, TEAM_ROLES_PLAN §5).

Team member PC (Settings › Client portal):

- ``GET /team/portal``: this PC's channels and where each stands (not sent, waiting, approved,
  rejected, removed). Only an APPROVED channel can upload from this PC (preflight I-13).
- ``POST /team/portal/{channel_id}/send``: send a connected channel to the Admin through the hub.

Admin PC (Settings › Users and roles › *person* › Client portal), the Admin only:

- ``GET /team/channel-requests``: every member's channels (filter by status).
- ``GET /users/{id}/portal``: one person's profile: channels with views, watch time, subscribers and
  estimated earnings, their PC and its last check-in, and the work their PC reports.
- ``POST /team/channel-requests/{id}/approve|reject|remove``. Approve needs the channel connected
  on this PC with the owner's own YouTube sign-in (that proves the owner's account manages it) and the
  owner's tick "I am an Owner of this channel" (YouTube's API cannot tell an Owner from a Manager).

Earnings are read only here, with the owner's own sign-in and the optional read-only *monetary*
permission ("earnings" feature); they exist only for channels in the YouTube Partner Program.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.api.deps import Db, Principal, require
from tubeforge.api.errors import ProblemError, not_found, problem_doc
from tubeforge.audit import record
from tubeforge.db.models import (
    AnalyticsSnapshot,
    Channel,
    ChannelRequest,
    InstalledLicence,
    Licence,
    User,
    UserChannel,
)
from tubeforge.team import hub_member, machine
from tubeforge.team.hub import HubError
from tubeforge.youtube import analytics, oauth

router = APIRouter(tags=["team"])
Manage = Annotated[Principal, Depends(require("settings.manage"))]
MemberChannels = Annotated[Principal, Depends(require("channel.manage"))]
PortalStatus = Literal["NOT_SENT", "PENDING", "APPROVED", "REJECTED", "REMOVED"]
RequestStatus = Literal["PENDING", "APPROVED", "REJECTED", "REMOVED"]
WINDOW_DAYS = 28
DECIDE_DOCS: dict[int | str, dict[str, Any]] = {
    404: problem_doc("NOT_FOUND"),
    409: problem_doc("TEAM_EDITION / CONNECT_FIRST / NOT_PENDING / NOT_APPROVED"),
    422: problem_doc("OWNER_TICK: tick 'I am an Owner of this channel' first"),
}


# ------------------------------------------------------------------------------ team member PC
class MyChannelOut(BaseModel):
    id: uuid.UUID
    name: str
    youtube_channel_id: str | None
    youtube_handle: str | None
    status: PortalStatus
    sent_at: datetime | None
    problem: str | None
    can_upload: bool = Field(description="Only an APPROVED channel uploads from a team member PC.")


class MyPortalOut(BaseModel):
    linked: bool = Field(description="This PC has a licence from the Admin's hub, so it can send.")
    channels: list[MyChannelOut]


def _team_pc_only(request: Request) -> None:
    if request.app.state.settings.edition != "team":
        raise ProblemError(
            409, "ADMIN_EDITION", "Team member PCs only",
            "On the Admin PC, members' channels are in Users and roles › person › Client portal.",
        )  # fmt: skip


def _my_portal(db: Session) -> MyPortalOut:
    installed = db.get(InstalledLicence, 1)
    rows = db.scalars(select(Channel).where(Channel.deleted_at.is_(None)).order_by(Channel.name))
    return MyPortalOut(
        linked=installed is not None and bool(installed.hub) and installed.revoked_at is None,
        channels=[
            MyChannelOut(
                id=c.id,
                name=c.name,
                youtube_channel_id=c.youtube_channel_id,
                youtube_handle=c.youtube_handle,
                status=c.portal_status or "NOT_SENT",
                sent_at=c.portal_sent_at,
                problem=c.portal_problem,
                can_upload=c.portal_status == "APPROVED",
            )
            for c in rows
        ],
    )


@router.get("/team/portal", response_model=MyPortalOut)
def my_portal(request: Request, db: Db, _: MemberChannels) -> MyPortalOut:
    _team_pc_only(request)
    return _my_portal(db)


@router.post(
    "/team/portal/{channel_id}/send",
    response_model=MyPortalOut,
    responses={502: problem_doc("NO_HUB / NOT_CONNECTED / HUB_UNREACHABLE / …: the hub did not take it")},
)
def send_channel(channel_id: uuid.UUID, request: Request, db: Db, _: MemberChannels) -> MyPortalOut:
    _team_pc_only(request)
    channel = db.get(Channel, channel_id)
    if channel is None or channel.deleted_at is not None:
        raise not_found("No such channel.")
    try:
        hub_member.send_channel(db, request.app.state.secret_box, request.app.state.settings, channel)
    except HubError as exc:
        db.commit()  # keep the problem on the channel
        status = 409 if exc.code in ("NO_HUB", "NOT_CONNECTED", "LICENCE_REVOKED") else 502
        raise ProblemError(status, exc.code, "The channel was not sent", exc.message) from exc
    db.commit()
    return _my_portal(db)


# ------------------------------------------------------------------------------------ Admin PC
class WorkOut(BaseModel):
    made: int = 0
    approved: int = 0
    published: int = 0


class PortalChannelOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    youtube_channel_id: str
    title: str
    handle: str | None
    status: RequestStatus
    owner_confirmed: bool
    requested_at: datetime
    decided_at: datetime | None
    connected_here: bool = Field(
        description="Connected on this Admin PC with the owner's own YouTube sign-in (needed to approve)."
    )
    channel_id: uuid.UUID | None = Field(description="The Admin PC's channel row, once connected.")
    earnings_allowed: bool = Field(description="The owner allowed the read-only earnings permission.")
    views_28d: int | None
    watch_minutes_28d: int | None
    subscribers_28d: int | None = Field(description="Gained minus lost in the last 28 days.")
    earnings_last_day: float | None = Field(
        description="Estimated earnings (USD) on the last day YouTube has."
    )
    earnings_last_day_date: date | None
    earnings_month: float | None = Field(description="Estimated earnings (USD) this calendar month.")
    earnings_lifetime: float | None = Field(
        description="Estimated earnings (USD) since TubeForge began reading."
    )
    work: WorkOut = Field(description="From the member PC's report: videos made, approved and published.")


class PcOut(BaseModel):
    pc_code: str
    status: str
    last_seen_at: datetime | None
    last_version: str | None


class PersonPortalOut(BaseModel):
    user_id: uuid.UUID
    display_name: str
    channels: list[PortalChannelOut]
    earnings_month: float
    earnings_lifetime: float
    views_28d: int
    pc: PcOut | None


class RequestsOut(BaseModel):
    items: list[PortalChannelOut]
    pending: int


class ApproveIn(BaseModel):
    owner_confirmed: bool = Field(
        description="The owner checked YouTube › Settings › Permissions: they are an Owner."
    )


def admin_pc_only(request: Request) -> None:
    if request.app.state.settings.edition != "admin":
        raise ProblemError(
            409, "TEAM_EDITION", "Admin PC only", "Members' channels are approved on the Admin's PC."
        )


def _admin_channel(db: Session, ytid: str) -> Channel | None:
    return db.scalar(
        select(Channel).where(Channel.youtube_channel_id == ytid, Channel.deleted_at.is_(None)).limit(1)
    )


def _connected(db: Session, channel: Channel | None) -> bool:
    if channel is None:
        return False
    conn = oauth.current_connection(db, channel.id)
    return conn is not None and conn.status == "ACTIVE"


def _numbers(db: Session, channel: Channel | None, today: date) -> dict[str, Any]:
    empty: dict[str, Any] = dict.fromkeys(
        ("views_28d", "watch_minutes_28d", "subscribers_28d", "earnings_last_day", "earnings_last_day_date",
         "earnings_month", "earnings_lifetime"),
    )  # fmt: skip
    if channel is None:
        return empty
    rows = db.scalars(
        select(AnalyticsSnapshot)
        .where(AnalyticsSnapshot.channel_id == channel.id, AnalyticsSnapshot.youtube_video_id.is_(None))
        .order_by(AnalyticsSnapshot.snapshot_date)
    ).all()
    if not rows:
        return empty
    since = today - timedelta(days=WINDOW_DAYS)
    recent = [r.metrics for r in rows if r.snapshot_date > since]

    def total(key: str, among: list[dict[str, Any]]) -> int:
        return int(sum(float(m.get(key) or 0) for m in among))

    out = empty | {
        "views_28d": total("views", recent),
        "watch_minutes_28d": total("estimatedMinutesWatched", recent),
        "subscribers_28d": total("subscribersGained", recent) - total("subscribersLost", recent),
    }
    paid = [r for r in rows if "estimatedRevenue" in r.metrics]
    if paid:
        month = today.replace(day=1)
        out |= {
            "earnings_last_day": round(float(paid[-1].metrics["estimatedRevenue"] or 0), 2),
            "earnings_last_day_date": paid[-1].snapshot_date,
            "earnings_month": _money([r for r in paid if r.snapshot_date >= month]),
            "earnings_lifetime": _money(paid),
        }
    return out


def _money(rows: list[AnalyticsSnapshot]) -> float:
    return round(sum(float(r.metrics["estimatedRevenue"] or 0) for r in rows), 2)


def _work(db: Session, row: ChannelRequest) -> WorkOut:
    licence = db.get(Licence, row.licence_id)
    per = (licence.last_report or {}).get("per_channel") if licence else None
    got = per.get(row.youtube_channel_id) if isinstance(per, dict) else None
    return WorkOut(**got) if isinstance(got, dict) else WorkOut()


def _out(db: Session, row: ChannelRequest, today: date) -> PortalChannelOut:
    channel = (
        db.get(Channel, row.channel_id) if row.channel_id else _admin_channel(db, row.youtube_channel_id)
    )
    user = db.get(User, row.user_id)
    return PortalChannelOut(
        id=row.id, user_id=row.user_id, user_name=user.display_name if user else "?",
        youtube_channel_id=row.youtube_channel_id, title=row.title, handle=row.handle,
        status=row.status,
        owner_confirmed=row.owner_confirmed, requested_at=row.requested_at, decided_at=row.decided_at,
        connected_here=_connected(db, channel), channel_id=channel.id if channel else None,
        earnings_allowed=channel is not None and analytics.has_earnings(db, channel.id),
        work=_work(db, row), **_numbers(db, channel, today),
    )  # fmt: skip


@router.get("/team/channel-requests", response_model=RequestsOut)
def list_requests(
    request: Request, db: Db, _: Manage, status: Annotated[RequestStatus | None, Query()] = None
) -> RequestsOut:
    admin_pc_only(request)
    query = select(ChannelRequest).order_by(ChannelRequest.requested_at.desc())
    if status is not None:
        query = query.where(ChannelRequest.status == status)
    today = datetime.now(UTC).date()
    items = [_out(db, r, today) for r in db.scalars(query)]
    pending = len(db.scalars(select(ChannelRequest.id).where(ChannelRequest.status == "PENDING")).all())
    return RequestsOut(items=items, pending=pending)


@router.get(
    "/users/{user_id}/portal", response_model=PersonPortalOut, responses={404: problem_doc("NOT_FOUND")}
)
def person_portal(user_id: uuid.UUID, request: Request, db: Db, _: Manage) -> PersonPortalOut:
    admin_pc_only(request)
    user = db.get(User, user_id)
    if user is None:
        raise not_found("No such person.")
    now = datetime.now(UTC)
    rows = db.scalars(
        select(ChannelRequest).where(ChannelRequest.user_id == user_id).order_by(ChannelRequest.requested_at)
    )
    channels = [_out(db, r, now.date()) for r in rows]
    licence = db.scalar(
        select(Licence).where(Licence.user_id == user_id).order_by(Licence.issued_at.desc()).limit(1)
    )
    pc = None
    if licence is not None:
        status = (
            "REVOKED" if licence.revoked_at
            else "EXPIRED" if licence.expires_at and licence.expires_at <= now
            else "ACTIVE"
        )  # fmt: skip
        pc = PcOut(
            pc_code=machine.pretty(licence.machine_id), status=status,
            last_seen_at=licence.last_seen_at, last_version=licence.last_version,
        )  # fmt: skip
    live = [c for c in channels if c.status == "APPROVED"]
    return PersonPortalOut(
        user_id=user.id, display_name=user.display_name, channels=channels,
        earnings_month=round(sum(c.earnings_month or 0 for c in live), 2),
        earnings_lifetime=round(sum(c.earnings_lifetime or 0 for c in live), 2),
        views_28d=sum(c.views_28d or 0 for c in live), pc=pc,
    )  # fmt: skip


def _request(db: Session, request_id: uuid.UUID) -> ChannelRequest:
    row = db.get(ChannelRequest, request_id)
    if row is None:
        raise not_found("No such channel request.")
    return row


def _decided(db: Session, p: Principal, row: ChannelRequest, status: str, action: str) -> PortalChannelOut:
    now = datetime.now(UTC)
    row.status, row.decided_at, row.decided_by = status, now, p.user.id
    record(
        db, actor=p.actor, action=action, entity_type="channel_request", entity_id=str(row.id),
        channel_id=row.channel_id,
        details={"youtube_channel_id": row.youtube_channel_id, "user": str(row.user_id)},
    )  # fmt: skip
    db.commit()
    return _out(db, row, now.date())


@router.post(
    "/team/channel-requests/{request_id}/approve", response_model=PortalChannelOut, responses=DECIDE_DOCS
)
def approve(request_id: uuid.UUID, body: ApproveIn, request: Request, db: Db, p: Manage) -> PortalChannelOut:
    admin_pc_only(request)
    row = _request(db, request_id)
    if row.status not in ("PENDING", "REMOVED", "REJECTED"):
        raise ProblemError(409, "NOT_PENDING", "Already approved", "This channel is already approved.")
    channel = _admin_channel(db, row.youtube_channel_id)
    if not _connected(db, channel):
        raise ProblemError(
            409, "CONNECT_FIRST", "Connect the channel on this PC first",
            f"Open Channels › Add channel, sign in with your own Google account and pick “{row.title}” in "
            "Google's list. That proves your account manages it. Then approve it here.",
        )  # fmt: skip
    if not body.owner_confirmed:
        raise ProblemError(
            422, "OWNER_TICK", "Confirm you are an Owner",
            "In YouTube › Settings › Permissions, check that your Google account is an Owner of this "
            "channel, then tick “I am an Owner of this channel”.",
        )  # fmt: skip
    assert channel is not None
    row.channel_id, row.owner_confirmed = channel.id, True
    if db.get(UserChannel, (row.user_id, channel.id)) is None:
        db.add(UserChannel(user_id=row.user_id, channel_id=channel.id, granted_by=p.user.id))
    return _decided(db, p, row, "APPROVED", "channel_request.approved")


@router.post(
    "/team/channel-requests/{request_id}/reject", response_model=PortalChannelOut, responses=DECIDE_DOCS
)
def reject(request_id: uuid.UUID, request: Request, db: Db, p: Manage) -> PortalChannelOut:
    admin_pc_only(request)
    row = _request(db, request_id)
    if row.status != "PENDING":
        raise ProblemError(409, "NOT_PENDING", "Not waiting", "Only a waiting channel can be rejected.")
    return _decided(db, p, row, "REJECTED", "channel_request.rejected")


@router.post(
    "/team/channel-requests/{request_id}/remove", response_model=PortalChannelOut, responses=DECIDE_DOCS
)
def remove(request_id: uuid.UUID, request: Request, db: Db, p: Manage) -> PortalChannelOut:
    """The channel stops uploading from the member's PC at its next check-in. In YouTube itself, the
    owner can also remove the member's access (YouTube › Settings › Permissions)."""
    admin_pc_only(request)
    row = _request(db, request_id)
    if row.status != "APPROVED":
        raise ProblemError(409, "NOT_APPROVED", "Not approved", "Only an approved channel can be removed.")
    if row.channel_id is not None and (link := db.get(UserChannel, (row.user_id, row.channel_id))):
        db.delete(link)
    return _decided(db, p, row, "REMOVED", "channel_request.removed")
