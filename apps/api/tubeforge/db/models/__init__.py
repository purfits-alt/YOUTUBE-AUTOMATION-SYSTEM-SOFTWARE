"""SQLAlchemy 2.0 models for the tables used so far (DATABASE_SCHEMA §1, §2 channels, §12).

The tables themselves are created by migration 0002 from the schema document; these models map
onto them (no create_all). tests/integration/test_models.py checks every mapped column exists in
the database with a compatible type and nullability.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, INET, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from tubeforge.db.ids import uuid7


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {uuid.UUID: UUID(as_uuid=True), dict[str, Any]: JSONB}


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)


def _ts(nullable: bool = False) -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=nullable)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    display_name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    totp_secret_enc: Mapped[bytes | None]
    totp_key_id: Mapped[str | None] = mapped_column(Text)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(Text, default="Asia/Karachi")
    locale: Mapped[str] = mapped_column(Text, default="en")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(Text, unique=True)
    description: Mapped[str | None] = mapped_column(Text)


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[uuid.UUID] = _id()
    code: Mapped[str] = mapped_column(Text, unique=True)
    description: Mapped[str | None] = mapped_column(Text)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id"), primary_key=True)
    permission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("permissions.id"), primary_key=True)


class UserRole(Base):
    __tablename__ = "user_roles"
    # The table has a unique expression index instead of a PK; map (user_id, role_id) for the ORM.
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id"), primary_key=True)
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("channels.id"))


class UserChannel(Base):
    """Phase 15T T1: a channel a user other than the Admin works on (ADR-0055)."""

    __tablename__ = "user_channels"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"), primary_key=True)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class TeamAdminKey(Base):
    """Phase 15T T2: the Admin PC's Ed25519 signing key; the private half sealed with the master key."""

    __tablename__ = "team_admin_key"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    public_key: Mapped[bytes]
    private_key_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class Licence(Base):
    """Phase 15T T2: a licence the Admin signed for one person on one PC."""

    __tablename__ = "licences"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    machine_id: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    channels: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    issued_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    token_enc: Mapped[bytes | None]
    key_id: Mapped[str | None] = mapped_column(Text)
    pc_public_key: Mapped[bytes | None]
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_version: Mapped[str | None] = mapped_column(Text)
    last_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class AdminLicence(Base):
    """Phase 15T T2c (D-18): on the owner's PC, an Admin licence for a new, separate Admin PC (C3)."""

    __tablename__ = "admin_licences"
    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    brand_name: Mapped[str | None] = mapped_column(Text)
    machine_id: Mapped[str] = mapped_column(Text)
    issued_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    token_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)


class Invitation(Base):
    """Phase 15T T3: a one-time invitation code for one team member (valid 7 days)."""

    __tablename__ = "invitations"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    code_hash: Mapped[str] = mapped_column(Text)
    code_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    licence_days: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pc_name: Mapped[str | None] = mapped_column(Text)
    licence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("licences.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_pc_code: Mapped[str | None] = mapped_column(Text)
    reply_pc_key: Mapped[bytes | None]


class InstalledAdminLicence(Base):
    """Phase 15T T2c: on a new Admin PC (C3), the Admin licence from the owner that opens it."""

    __tablename__ = "installed_admin_licence"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    token: Mapped[str] = mapped_column(Text)
    licence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    email: Mapped[str] = mapped_column(Text)
    installed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class InstalledLicence(Base):
    """Phase 15T T2: on a worker PC (Team edition), the licence that opens it."""

    __tablename__ = "installed_licence"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    token: Mapped[str] = mapped_column(Text)
    licence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    admin_public_key: Mapped[bytes]
    installed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    hub: Mapped[str | None] = mapped_column(Text)
    last_checkin_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checkin_problem: Mapped[str | None] = mapped_column(Text)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TeamPcKey(Base):
    """Phase 15T T4: on a team member PC, its own Ed25519 key for signed check-ins."""

    __tablename__ = "team_pc_key"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    public_key: Mapped[bytes]
    private_key_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ChannelRequest(Base):
    """Phase 15T T5 (Admin PC): a team member's channel sent for approval through the hub."""

    __tablename__ = "channel_requests"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    licence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("licences.id"))
    youtube_channel_id: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    handle: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="PENDING")
    owner_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("channels.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(Text)


class HubJoin(Base):
    """Phase 15T T4: on a team member PC, an invitation sent to the Admin's hub, waiting for the licence."""

    __tablename__ = "hub_join"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    hub: Mapped[str] = mapped_column(Text)
    code_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    last_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, default="WAITING")
    problem: Mapped[str | None] = mapped_column(Text)
    licence: Mapped[str | None] = mapped_column(Text)


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    csrf_token_hash: Mapped[str] = mapped_column(String(64))
    mfa_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    reauth_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    last_seen_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = _ts()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(INET)


class UserRecoveryCode(Base):
    __tablename__ = "user_recovery_codes"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    code_hash: Mapped[str] = mapped_column(Text)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class SystemSettings(Base):
    __tablename__ = "system_settings"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    emergency_stop: Mapped[bool] = mapped_column(Boolean, default=False)
    emergency_stop_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emergency_stop_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    emergency_stop_reason: Mapped[str | None] = mapped_column(Text)
    publishing_kill_switch: Mapped[bool] = mapped_column(Boolean, default=False)
    night_render_start: Mapped[time] = mapped_column(Time)
    night_render_end: Mapped[time] = mapped_column(Time)
    quiet_hours_start: Mapped[time] = mapped_column(Time)
    quiet_hours_end: Mapped[time] = mapped_column(Time)
    owner_timezone: Mapped[str] = mapped_column(Text)
    disk_budget_gb: Mapped[int] = mapped_column(Integer)
    brand_name: Mapped[str | None] = mapped_column(Text)
    brand_logo: Mapped[bytes | None]
    brand_logo_type: Mapped[str | None] = mapped_column(Text)
    hub_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    hub_address: Mapped[str | None] = mapped_column(Text)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class KillSwitch(Base):
    __tablename__ = "kill_switches"
    id: Mapped[uuid.UUID] = _id()
    scope: Mapped[str] = mapped_column(Text)
    target_id: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str] = mapped_column(Text)
    set_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    cleared_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = _ts()
    actor_type: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[str] = mapped_column(Text)
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    before_sha256: Mapped[str | None] = mapped_column(String(64))
    after_sha256: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ip: Mapped[str | None] = mapped_column(INET)
    prev_hash: Mapped[str] = mapped_column(String(64))
    row_hash: Mapped[str] = mapped_column(String(64))


class SecurityEvent(Base):
    __tablename__ = "security_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    kind: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class Channel(Base):
    __tablename__ = "channels"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    youtube_channel_id: Mapped[str | None] = mapped_column(Text, unique=True)
    youtube_handle: Mapped[str | None] = mapped_column(Text)
    content_language: Mapped[str] = mapped_column(Text)
    audience_timezone: Mapped[str] = mapped_column(Text, default="UTC")
    operating_mode: Mapped[str] = mapped_column(Text, default="MANUAL")
    private_only_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    is_test_channel: Mapped[bool] = mapped_column(Boolean, default=False)
    is_monetised: Mapped[bool] = mapped_column(Boolean, default=True)
    local_only: Mapped[bool] = mapped_column(Boolean, default=False)
    comment_assistant_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    successful_private_test_uploads: Mapped[int] = mapped_column(Integer, default=0)
    successful_private_test_runs: Mapped[int] = mapped_column(Integer, default=0)
    public_release_test_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    privacy_policy_url: Mapped[str | None] = mapped_column(Text)
    resume_to_state: Mapped[str | None] = mapped_column(Text)
    # {mood, ambience: [sound ids], scene_sounds} (Phase 15S, 0043); None = chosen from the blueprint
    sound_style: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # T5 (member PC): where the channel stands in the client portal; only APPROVED uploads there.
    portal_status: Mapped[str | None] = mapped_column(Text)
    portal_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    portal_problem: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    method: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    request_sha256: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[Any | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    expires_at: Mapped[datetime] = _ts()


# --------------------------------------------------------------- Phase 4: channels, OAuth, YouTube
class ChannelPublishingRules(Base):
    __tablename__ = "channel_publishing_rules"
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"), primary_key=True)
    max_long_per_day: Mapped[int] = mapped_column(Integer, default=1)
    max_long_per_week: Mapped[int] = mapped_column(Integer, default=7)
    max_shorts_per_day: Mapped[int] = mapped_column(Integer, default=2)
    min_originality_score: Mapped[Decimal] = mapped_column(Numeric(4, 1), default=Decimal(70))
    min_audit_scores: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    allowed_topics: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    blocked_topics: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    block_high_inauthentic_risk_in_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    max_stock_runtime_share: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=Decimal("0.60"))
    auto_publish_rules: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    auto_publish_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_publish_accepted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    required_private_test_runs: Mapped[int] = mapped_column(Integer, default=10)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class OnboardingStep(Base):
    __tablename__ = "onboarding_steps"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    step_code: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="TODO")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)


class OAuthClient(Base):
    __tablename__ = "oauth_clients"
    id: Mapped[uuid.UUID] = _id()
    label: Mapped[str] = mapped_column(Text)
    client_id: Mapped[str] = mapped_column(Text)
    client_secret_enc: Mapped[bytes | None]
    key_id: Mapped[str | None] = mapped_column(Text)
    gcp_project_id: Mapped[str | None] = mapped_column(Text)
    publishing_status: Mapped[str] = mapped_column(Text, default="TESTING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class OAuthConnection(Base):
    __tablename__ = "oauth_connections"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    oauth_client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("oauth_clients.id"))
    google_account_hint: Mapped[str | None] = mapped_column(Text)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    refresh_token_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    access_token_enc: Mapped[bytes | None]
    access_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text)
    last_refresh_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    refresh_expected_expiry: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    authorized_at: Mapped[datetime] = _ts()
    last_authorization_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class OAuthPendingFlow(Base):
    __tablename__ = "oauth_pending_flows"
    state: Mapped[str] = mapped_column(String(43), primary_key=True)
    code_verifier_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("channels.id"))
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    expires_at: Mapped[datetime] = _ts()
    purpose: Mapped[str] = mapped_column(Text, default="YOUTUBE", server_default="YOUTUBE")
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class VideoProject(Base):
    __tablename__ = "video_projects"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    idea_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    parent_project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    format: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    resume_to_state: Mapped[str | None] = mapped_column(Text)
    first_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 0051: Do this video first
    working_title: Mapped[str] = mapped_column(Text)
    packaging_promise: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    target_duration_s: Mapped[int] = mapped_column(Integer)
    render_profile: Mapped[dict[str, Any]] = mapped_column(JSONB)
    locked_script_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    music: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # {asset_id, volume_db}, Phase 8 D
    # [{asset_id, volume_db, scene_ids | None}] nature/ambience layers (Phase 15S, 0043)
    ambience: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    voice: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB
    )  # {source: OWNER_CLONE, voice_profile_id} (0041)
    # The project's final video: the render that passed last or that the owner chose (Phase 9 E).
    final_render_job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    selected_thumbnail_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # Phase 10 A
    originality_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    inauthentic_risk: Mapped[str | None] = mapped_column(Text)
    youtube_video_id: Mapped[str | None] = mapped_column(Text, unique=True)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    duration_s: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    origin: Mapped[str] = mapped_column(Text)
    retention_class: Mapped[str] = mapped_column(Text)
    encrypted: Mapped[bool] = mapped_column(Boolean, default=False)
    quarantined: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by_type: Mapped[str] = mapped_column(Text)
    created_by_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssetRights(Base):
    __tablename__ = "asset_rights"
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_assets.id"), primary_key=True)
    rights_basis: Mapped[str] = mapped_column(Text)
    licence_name: Mapped[str] = mapped_column(Text)
    licence_url: Mapped[str | None] = mapped_column(Text)
    commercial_use_allowed: Mapped[bool] = mapped_column(Boolean)
    editorial_only: Mapped[bool] = mapped_column(Boolean, default=False)
    attribution_required: Mapped[bool] = mapped_column(Boolean, default=False)
    attribution_text: Mapped[str | None] = mapped_column(Text)
    source_provider: Mapped[str | None] = mapped_column(Text)
    source_asset_id: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    proof_asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_assets.id"))
    lineage: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    subject_type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    subject_sha256: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(Text)
    requested_by_type: Mapped[str] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_rule_id: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    expires_at: Mapped[datetime] = _ts()


class UploadJob(Base):
    __tablename__ = "upload_jobs"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    approval_request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("approval_requests.id"))
    file_asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_assets.id"))
    file_sha256: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(Text)
    privacy_status: Mapped[str] = mapped_column(Text)
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    made_for_kids: Mapped[bool] = mapped_column(Boolean)
    contains_synthetic_media: Mapped[bool] = mapped_column(Boolean)
    session_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    session_uri_enc: Mapped[bytes | None]
    key_id: Mapped[str | None] = mapped_column(Text)
    bytes_total: Mapped[int] = mapped_column(BigInteger)
    bytes_confirmed: Mapped[int] = mapped_column(BigInteger, default=0)
    youtube_video_id: Mapped[str | None] = mapped_column(Text)
    processing_status: Mapped[str | None] = mapped_column(Text)
    steps: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    error_class: Mapped[str | None] = mapped_column(Text)
    error_detail: Mapped[str | None] = mapped_column(Text)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class QuotaLedger(Base):
    __tablename__ = "quota_ledger"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    pt_day: Mapped[date] = mapped_column(Date)
    gcp_project: Mapped[str] = mapped_column(Text)
    bucket: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text)
    units: Mapped[int] = mapped_column(Integer)
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    job_id: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    error_reason: Mapped[str | None] = mapped_column(Text)


class QuotaReservation(Base):
    __tablename__ = "quota_reservations"
    id: Mapped[uuid.UUID] = _id()
    gcp_project: Mapped[str] = mapped_column(Text)
    pt_day: Mapped[date] = mapped_column(Date)
    bucket: Mapped[str] = mapped_column(Text)
    units: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(Text)
    job_id: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    expires_at: Mapped[datetime] = _ts()


class QuotaConfig(Base):
    __tablename__ = "quota_config"
    gcp_project: Mapped[str] = mapped_column(Text, primary_key=True)
    bucket: Mapped[str] = mapped_column(Text, primary_key=True)
    daily_limit: Mapped[int] = mapped_column(Integer)
    reserve_pct: Mapped[int] = mapped_column(Integer, default=10)
    research_share_pct: Mapped[int] = mapped_column(Integer, default=30)
    method_costs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    verified_at: Mapped[date] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_type: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    entity_type: Mapped[str | None] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    dedup_key: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DataDeletionTask(Base):
    __tablename__ = "data_deletion_tasks"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str] = mapped_column(Text)
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB)
    due_at: Mapped[datetime] = _ts()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class YoutubeApiCache(Base):
    __tablename__ = "youtube_api_cache"
    id: Mapped[uuid.UUID] = _id()
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    lookup_kind: Mapped[str] = mapped_column(Text)
    query_key: Mapped[str] = mapped_column(Text)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = _ts()


class AnalyticsSnapshot(Base):
    """Own-channel YouTube Analytics, one row per channel day (video NULL) or video day (Phase 13 A)."""

    __tablename__ = "analytics_snapshots"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    youtube_video_id: Mapped[str | None] = mapped_column(Text)
    snapshot_date: Mapped[date] = mapped_column(Date)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = _ts()


class VideoRetention(Base):
    """Audience retention of one own TubeForge video (Phase 13 C, ADR-0048): ``curve`` holds
    ``[elapsedVideoTimeRatio, audienceWatchRatio, relativeRetentionPerformance]`` points."""

    __tablename__ = "video_retention"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    youtube_video_id: Mapped[str] = mapped_column(Text)
    through_date: Mapped[date] = mapped_column(Date)
    curve: Mapped[list[Any]] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = _ts()


class GrowthSuggestion(Base):
    """A27's evidence-backed suggestion; the owner accepts or rejects it (Phase 13 C)."""

    __tablename__ = "growth_suggestions"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(Text)
    suggestion: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[Any]] = mapped_column(JSONB)
    experiment: Mapped[str | None] = mapped_column(Text)
    idea: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    idea_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    state: Mapped[str] = mapped_column(Text, default="NEW")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class CommentSuggestion(Base):
    """A28's suggestion for one comment on the owner's own videos; the owner approves each action
    (Phase 13 D, ADR-0049). The comment snapshot expires 30 days after the fetch."""

    __tablename__ = "comment_suggestions"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    youtube_comment_id: Mapped[str] = mapped_column(Text)
    youtube_video_id: Mapped[str | None] = mapped_column(Text)
    comment_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    comment_kind: Mapped[str | None] = mapped_column(Text)
    suggestion_kind: Mapped[str] = mapped_column(Text)
    suggested_reply: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, default="NEW")
    executed_action: Mapped[str | None] = mapped_column(Text)
    executed_reply: Mapped[str | None] = mapped_column(Text)
    youtube_reply_id: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class WorkflowTransition(Base):
    __tablename__ = "workflow_transitions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    from_state: Mapped[str] = mapped_column(Text)
    to_state: Mapped[str] = mapped_column(Text)
    event: Mapped[str] = mapped_column(Text)
    actor_type: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


# --------------------------------------------------------------- Phase 5: orchestrated entities
class VideoIdea(Base):
    __tablename__ = "video_ideas"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    state: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    angle: Mapped[str] = mapped_column(Text)
    target_viewer: Mapped[str | None] = mapped_column(Text)
    format: Mapped[str] = mapped_column(Text)
    pillar: Mapped[str | None] = mapped_column(Text)
    trend_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    originality_notes: Mapped[str | None] = mapped_column(Text)
    similarity_max: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    similar_to_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    calendar_date: Mapped[date | None] = mapped_column(Date)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(Text)
    based_on_youtube_video_id: Mapped[str | None] = mapped_column(Text)
    variation_kind: Mapped[str | None] = mapped_column(Text)
    similarity_to_source: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    packaging_promise: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    owner_value_add_prompt: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------- Phase 7: research, scripts, claims
class OwnerValueAdd(Base):
    """What the owner adds to a video (their own opinion, experience, data, voice…): the F3 defence."""

    __tablename__ = "owner_value_add"
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    own_opinion: Mapped[str | None] = mapped_column(Text)
    own_experience: Mapped[str | None] = mapped_column(Text)
    own_data: Mapped[str | None] = mapped_column(Text)
    own_examples: Mapped[str | None] = mapped_column(Text)
    owner_voice: Mapped[str] = mapped_column(Text, default="NONE")
    owner_footage: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_photos: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal(0))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ResearchBrief(Base):
    __tablename__ = "research_briefs"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class Script(Base):
    __tablename__ = "scripts"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True)
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ScriptVersion(Base):
    __tablename__ = "script_versions"
    id: Mapped[uuid.UUID] = _id()
    script_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer)
    author_type: Mapped[str] = mapped_column(Text)
    author_id: Mapped[str] = mapped_column(Text)
    body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    plain_text: Mapped[str] = mapped_column(Text)
    word_count: Mapped[int] = mapped_column(Integer)
    est_duration_s: Mapped[int] = mapped_column(Integer)
    content_sha256: Mapped[str] = mapped_column(String(64))
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class FactCheckClaim(Base):
    __tablename__ = "fact_check_claims"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    subject_type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    claim_text: Mapped[str] = mapped_column(Text)
    verdict: Mapped[str] = mapped_column(Text)
    source_document_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    explanation: Mapped[str] = mapped_column(Text)
    owner_override_reason: Mapped[str | None] = mapped_column(Text)
    overridden_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    overridden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class TimelineVersion(Base):
    """One saved cut (timeline JSON v1, VIDEO_PRODUCTION_SPEC §3). Never changed: edits add a version."""

    __tablename__ = "timeline_versions"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer)
    schema_version: Mapped[str] = mapped_column(Text)
    timeline: Mapped[dict[str, Any]] = mapped_column(JSONB)
    content_sha256: Mapped[str] = mapped_column(String(64))
    created_by_type: Mapped[str] = mapped_column(Text)
    created_by_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class RenderJob(Base):
    __tablename__ = "render_jobs"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    timeline_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    preset: Mapped[dict[str, Any]] = mapped_column(JSONB)
    segments_total: Mapped[int] = mapped_column(Integer, default=1)
    segments_done: Mapped[int] = mapped_column(Integer, default=0)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    output_asset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    qc_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_class: Mapped[str | None] = mapped_column(Text)
    error_detail: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    idempotency_key: Mapped[str] = mapped_column(Text, unique=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 0042: owner deleted it


class Thumbnail(Base):
    """One thumbnail variant of a project, its checks, and whether the owner chose it (Phase 10 A)."""

    __tablename__ = "thumbnails"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_assets.id"))
    aspect: Mapped[str] = mapped_column(Text)
    concept: Mapped[str] = mapped_column(Text)
    overlay_text: Mapped[str | None] = mapped_column(Text)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    passed_checks: Mapped[bool] = mapped_column(Boolean)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    batch: Mapped[int] = mapped_column(Integer, default=1)
    design: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class SeoPackage(Base):
    """One version of a project's title, description, tags, hashtags and chapters (Phase 10 B).
    Never changed: an owner edit or a new A19 run adds a version."""

    __tablename__ = "seo_packages"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer)
    title_options: Mapped[list[str]] = mapped_column(JSONB)
    selected_title: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    hashtags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    chapters: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    playlist_suggestions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    category_id: Mapped[str | None] = mapped_column(Text)
    default_language: Mapped[str] = mapped_column(Text)
    default_audio_language: Mapped[str] = mapped_column(Text)
    made_for_kids: Mapped[bool | None] = mapped_column(Boolean)
    made_for_kids_decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    made_for_kids_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    misleading_check: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    content_sha256: Mapped[str] = mapped_column(String(64))
    created_by_type: Mapped[str] = mapped_column(Text, default="AGENT")
    created_by_id: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class DisclosureAssessment(Base):
    """Whether the video needs YouTube's altered or synthetic content label, and why (Phase 10 B)."""

    __tablename__ = "disclosure_assessments"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    recommended_value: Mapped[bool] = mapped_column(Boolean)
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    owner_confirmed_value: Mapped[bool | None] = mapped_column(Boolean)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_reason: Mapped[str | None] = mapped_column(Text)  # Phase 10 D: why the owner chose this value
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class CaptionTrack(Base):
    """One language's captions for a project (A20, Phase 10 step C): the newest file and its checks."""

    __tablename__ = "caption_tracks"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    language: Mapped[str] = mapped_column(Text)
    format: Mapped[str] = mapped_column(Text)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_assets.id"))
    method: Mapped[str] = mapped_column(Text)
    owner_reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    sync_check: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer, default=1)
    render_job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    notes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class AuditReport(Base):
    """An auditor's verdict on one exact file or text (``subject_sha256``). Append-only."""

    __tablename__ = "audit_reports"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    audit_type: Mapped[str] = mapped_column(Text)
    subject_sha256: Mapped[str] = mapped_column(String(64))
    result: Mapped[str] = mapped_column(Text)
    critical: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    auditor_agent: Mapped[str] = mapped_column(Text)
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class AuditOverride(Base):
    __tablename__ = "audit_overrides"
    id: Mapped[uuid.UUID] = _id()
    audit_report_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    overridden_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ExternalEditor(Base):
    """An app the owner may edit a video or thumbnail in (ADR-0021). Off until the owner enables it."""

    __tablename__ = "external_editors"
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    supports_video: Mapped[bool] = mapped_column(Boolean)
    supports_thumbnail: Mapped[bool] = mapped_column(Boolean)
    launch_type: Mapped[str] = mapped_column(Text)
    exe_path: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    licence_notes: Mapped[str | None] = mapped_column(Text)
    watermark_on_free_plan: Mapped[bool | None] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ExternalEditSession(Base):
    """One round trip to an external editor: hand-off folder out, edited file and declaration back."""

    __tablename__ = "external_edit_sessions"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    subject: Mapped[str] = mapped_column(Text)
    editor_code: Mapped[str] = mapped_column(ForeignKey("external_editors.code"))
    handoff_path: Mapped[str] = mapped_column(Text)
    source_asset_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    state: Mapped[str] = mapped_column(Text)
    returned_asset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    declaration: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VoiceProfile(Base):
    __tablename__ = "voice_profiles"
    id: Mapped[uuid.UUID] = _id()
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    label: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    engine: Mapped[str] = mapped_column(Text)
    sample_asset_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    embedding_enc: Mapped[bytes | None]
    key_id: Mapped[str | None] = mapped_column(Text)
    sample_seconds: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=Decimal(0))
    preview_asset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # "hear my clone" (0041)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VoiceConfiguration(Base):
    """A channel's narration choice for one language (Phase 8 step C)."""

    __tablename__ = "voice_configurations"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    language: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    tts_provider_code: Mapped[str | None] = mapped_column(Text)
    tts_voice_id: Mapped[str | None] = mapped_column(Text)
    voice_profile_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("voice_profiles.id"))
    clone_mode: Mapped[str | None] = mapped_column(Text)
    speaking_rate: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=Decimal("1.0"))
    style: Mapped[str | None] = mapped_column(Text)


class VoiceConsent(Base):
    """The owner's live consent recording for a voice profile (append-only, ADR-0019)."""

    __tablename__ = "voice_consents"
    id: Mapped[uuid.UUID] = _id()
    voice_profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("voice_profiles.id"))
    consent_text: Mapped[str] = mapped_column(Text)
    one_time_code: Mapped[str] = mapped_column(String(8))
    recording_asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_assets.id"))
    stt_transcript: Mapped[str] = mapped_column(Text)
    code_matched: Mapped[bool] = mapped_column(Boolean)
    speaker_similarity: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    threshold: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    result: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class RecordingToken(Base):
    """A single-use token for one live voice-profile recording (only its sha256 is kept)."""

    __tablename__ = "recording_tokens"
    id: Mapped[uuid.UUID] = _id()
    voice_profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("voice_profiles.id"))
    purpose: Mapped[str] = mapped_column(Text)
    token_sha256: Mapped[str] = mapped_column(String(64))
    prompt_text: Mapped[str] = mapped_column(Text)
    one_time_code: Mapped[str | None] = mapped_column(String(8))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    asset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the recording (0041)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class NarrationSegment(Base):
    """One take of a scene's narration: TTS, the owner's recording or (step D) the owner's clone."""

    __tablename__ = "narration_segments"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    scene_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scenes.id"))
    source: Mapped[str] = mapped_column(Text)
    audio_asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_assets.id"))
    text_sha256: Mapped[str] = mapped_column(String(64))
    take: Mapped[int] = mapped_column(Integer, default=1)
    selected: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class StockPurchase(Base):
    __tablename__ = "stock_purchases"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    provider_code: Mapped[str] = mapped_column(Text)
    provider_asset_id: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    licence_type: Mapped[str] = mapped_column(Text)
    price_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    quoted_at: Mapped[datetime] = _ts()
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_order_ref: Mapped[str | None] = mapped_column(Text)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    id: Mapped[uuid.UUID] = _id()
    notification_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("notifications.id"))
    channel: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_message_id: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationPreference(Base):
    """The owner's choice per event type and channel (Phase 14): on/off and digest mode."""

    __tablename__ = "notification_preferences"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    event_type: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean)
    digest: Mapped[str] = mapped_column(Text, default="NONE")


class NotificationTarget(Base):
    """Where a channel delivers (Telegram bot + chat, SMTP account, SEMRS address), encrypted JSON."""

    __tablename__ = "notification_targets"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    channel: Mapped[str] = mapped_column(Text)
    target_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GmailClient(Base):
    """The Google OAuth client used only for Gmail alerts (ADR-0053), separate from YouTube's."""

    __tablename__ = "gmail_clients"
    id: Mapped[uuid.UUID] = _id()
    client_id: Mapped[str] = mapped_column(Text)
    client_secret_enc: Mapped[bytes | None]
    key_id: Mapped[str | None] = mapped_column(Text)
    gcp_project_id: Mapped[str | None] = mapped_column(Text)
    publishing_status: Mapped[str] = mapped_column(Text, default="TESTING")
    active: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class GmailAccount(Base):
    """A Gmail account connected for e-mail alerts (ADR-0053): its own encrypted refresh token."""

    __tablename__ = "gmail_accounts"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    email: Mapped[str] = mapped_column(Text)
    gmail_client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gmail_clients.id"))
    refresh_token_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="ACTIVE")
    is_sender: Mapped[bool] = mapped_column(default=False)
    last_problem: Mapped[str | None] = mapped_column(Text)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


# --------------------------------------------------------------- Phase 5: AI Provider Gateway
class ProviderRegistry(Base):
    __tablename__ = "provider_registry"
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    capability: Mapped[str] = mapped_column(Text)
    tier: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    paid_activation_step: Mapped[int] = mapped_column(Integer, default=0)
    licence: Mapped[str] = mapped_column(Text)
    licence_url: Mapped[str | None] = mapped_column(Text)
    lineage: Mapped[str | None] = mapped_column(Text)
    commercial_use: Mapped[str] = mapped_column(Text)
    data_use_training: Mapped[bool | None] = mapped_column(Boolean)
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    model_sha256: Mapped[str | None] = mapped_column(String(64))
    verified_at: Mapped[date] = mapped_column(Date)
    verified_url: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ProviderCredential(Base):
    __tablename__ = "provider_credentials"
    provider_code: Mapped[str] = mapped_column(ForeignKey("provider_registry.code"), primary_key=True)
    secret_enc: Mapped[bytes]
    key_id: Mapped[str] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class UsageLimit(Base):
    __tablename__ = "usage_limits"
    id: Mapped[uuid.UUID] = _id()
    provider_code: Mapped[str] = mapped_column(ForeignKey("provider_registry.code"))
    scope: Mapped[str] = mapped_column(Text)
    scope_ref: Mapped[str | None] = mapped_column(Text)
    metric: Mapped[str] = mapped_column(Text)
    period: Mapped[str] = mapped_column(Text)
    limit_value: Mapped[int] = mapped_column(BigInteger)
    reset_tz: Mapped[str] = mapped_column(Text, default="America/Los_Angeles")


class UsageRecord(Base):
    __tablename__ = "usage_records"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    provider_code: Mapped[str] = mapped_column(Text)
    period_key: Mapped[str] = mapped_column(Text)
    metric: Mapped[str] = mapped_column(Text)
    amount: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(Text)
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    task: Mapped[str | None] = mapped_column(Text)


class GatewayCache(Base):
    __tablename__ = "gateway_cache"
    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider_code: Mapped[str] = mapped_column(Text)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    expires_at: Mapped[datetime] = _ts()
    hits: Mapped[int] = mapped_column(Integer, default=0)


class CostBudget(Base):
    __tablename__ = "cost_budgets"
    id: Mapped[uuid.UUID] = _id()
    scope: Mapped[str] = mapped_column(Text)
    provider_code: Mapped[str | None] = mapped_column(Text)
    month: Mapped[str] = mapped_column(String(7))
    cap_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    spent_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="USD")


# --------------------------------------------------------------------- Phase 5: agents
class AgentConfiguration(Base):
    __tablename__ = "agent_configurations"
    agent_code: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    is_auditor: Mapped[bool] = mapped_column(Boolean)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    prompt_version: Mapped[str] = mapped_column(Text)
    provider_chain: Mapped[list[str]] = mapped_column(JSONB)
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB)
    permissions: Mapped[dict[str, Any]] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[uuid.UUID] = _id()
    agent_code: Mapped[str] = mapped_column(ForeignKey("agent_configurations.agent_code"))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    job_id: Mapped[str | None] = mapped_column(Text)
    input_sha256: Mapped[str] = mapped_column(String(64))
    input: Mapped[dict[str, Any]] = mapped_column(JSONB)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    provider_code: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    repair_attempted: Mapped[bool] = mapped_column(Boolean, default=False)
    error_class: Mapped[str | None] = mapped_column(Text)
    error_detail: Mapped[str | None] = mapped_column(Text)
    quality_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    started_at: Mapped[datetime] = _ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Storyboard(Base):
    """A cut of the locked script into scenes (Phase 8 B); a new version on every redo or owner edit."""

    __tablename__ = "storyboards"
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id"))
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer)
    script_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("script_versions.id"))
    author_type: Mapped[str] = mapped_column(Text, default="AGENT")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class Scene(Base):
    __tablename__ = "scenes"
    id: Mapped[uuid.UUID] = _id()
    storyboard_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("storyboards.id"))
    position: Mapped[int] = mapped_column(Integer)
    narration: Mapped[str] = mapped_column(Text)
    visual_instruction: Mapped[str] = mapped_column(Text)
    on_screen_text: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    style: Mapped[str | None] = mapped_column(Text)
    is_hook: Mapped[bool] = mapped_column(Boolean, default=False)
    pattern_interrupt: Mapped[bool] = mapped_column(Boolean, default=False)
    treatment: Mapped[str | None] = mapped_column(Text)
    template_id: Mapped[str | None] = mapped_column(Text)
    template_params: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    visual_asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_assets.id"))


class ChannelArt(Base):
    """A logo, banner or watermark variant for a channel, and whether the owner picked it (Phase 8)."""

    __tablename__ = "channel_art"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    role: Mapped[str] = mapped_column(Text)
    batch: Mapped[int] = mapped_column(Integer)
    variant: Mapped[int] = mapped_column(Integer)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_assets.id"))
    strategy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("channel_strategies.id"))
    chosen: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class JobProgress(Base):
    """Live progress of one queued/running job, for the pipeline view (ADR-0031)."""

    __tablename__ = "job_progress"
    id: Mapped[uuid.UUID] = _id()
    kind: Mapped[str] = mapped_column(Text)
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(Text)
    pct: Mapped[int] = mapped_column(SmallInteger, default=0)
    stage: Mapped[str] = mapped_column(Text)
    message: Mapped[str | None] = mapped_column(Text)
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


__all__ = [
    "AgentConfiguration",
    "AgentRun",
    "ApprovalRequest",
    "AssetRights",
    "AuditLog",
    "Backup",
    "Base",
    "Channel",
    "ChannelArt",
    "ChannelPublishingRules",
    "ChannelRequest",
    "CostBudget",
    "DataDeletionTask",
    "GatewayCache",
    "GmailAccount",
    "GmailClient",
    "IdempotencyKey",
    "JobProgress",
    "KillSwitch",
    "MediaAsset",
    "NarrationSegment",
    "Notification",
    "NotificationDelivery",
    "NotificationPreference",
    "NotificationTarget",
    "OAuthClient",
    "OAuthConnection",
    "OAuthPendingFlow",
    "OnboardingStep",
    "Permission",
    "ProviderCredential",
    "ProviderRegistry",
    "QuotaConfig",
    "QuotaLedger",
    "QuotaReservation",
    "RecordingToken",
    "RenderJob",
    "Role",
    "RolePermission",
    "Scene",
    "SecurityEvent",
    "Session",
    "StockPurchase",
    "Storyboard",
    "SystemSettings",
    "TimelineVersion",
    "UploadJob",
    "UsageLimit",
    "UsageRecord",
    "User",
    "UserRecoveryCode",
    "UserRole",
    "VideoIdea",
    "VideoProject",
    "VoiceConfiguration",
    "VoiceConsent",
    "VoiceProfile",
    "WorkflowTransition",
    "YoutubeApiCache",
]


class ResearchSource(Base):
    __tablename__ = "research_sources"
    id: Mapped[uuid.UUID] = _id()
    code: Mapped[str] = mapped_column(Text, unique=True)
    kind: Mapped[str] = mapped_column(Text)
    base_url: Mapped[str | None] = mapped_column(Text)
    allowed_hosts: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    terms_url: Mapped[str | None] = mapped_column(Text)
    terms_verified_at: Mapped[date | None] = mapped_column(Date)
    approval_status: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class SourceDocument(Base):
    __tablename__ = "source_documents"
    id: Mapped[uuid.UUID] = _id()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_sources.id"))
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime] = _ts()
    content_sha256: Mapped[str] = mapped_column(String(64))
    content_text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = _ts()


class NicheReport(Base):
    __tablename__ = "niche_reports"
    id: Mapped[uuid.UUID] = _id()
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class NicheCandidate(Base):
    __tablename__ = "niche_candidates"
    id: Mapped[uuid.UUID] = _id()
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("niche_reports.id"))
    name: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    opportunity_score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    inauthentic_risk: Mapped[str] = mapped_column(Text)
    production_difficulty: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="NEW")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ScoreWeightProfile(Base):
    __tablename__ = "score_weight_profiles"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(Text, unique=True)
    weights: Mapped[dict[str, Any]] = mapped_column(JSONB)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class TrendItem(Base):
    __tablename__ = "trend_items"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("channels.id"))
    topic: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    source_document_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)))
    signal_strength: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    confidence: Mapped[str] = mapped_column(Text)
    detected_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = _ts()
    status: Mapped[str] = mapped_column(Text, default="ACTIVE")


class Keyword(Base):
    __tablename__ = "keywords"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    phrase: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class ChannelStrategy(Base):
    __tablename__ = "channel_strategies"
    id: Mapped[uuid.UUID] = _id()
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("channels.id"))
    niche_candidate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("niche_candidates.id"))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    blueprint: Mapped[dict[str, Any]] = mapped_column(JSONB)
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")


class Backup(Base):
    """A database dump or key-file export (DATABASE_SCHEMA §15, Phase 15 step A, ADR-0054)."""

    __tablename__ = "backups"
    id: Mapped[uuid.UUID] = _id()
    kind: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    restore_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    label: Mapped[str] = mapped_column(Text, default="MANUAL")
    key_fingerprint: Mapped[str | None] = mapped_column(Text)
    restore_test: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    copy_path: Mapped[str | None] = mapped_column(Text)
    copy_error: Mapped[str | None] = mapped_column(Text)
