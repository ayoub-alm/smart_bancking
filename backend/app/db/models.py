"""Persistent model. Key invariants live in the database so they hold across API replicas:

* `uq_request_open_per_account`  - one in-progress request OR active limit per account
* `uq_request_draft_per_account` - one draft per account (agent retries cannot pile up drafts)
* `uq_job_pending`               - one pending activation/expiry job per request
* `lock_version`                 - optimistic concurrency for every mutation (If-Match)
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.domain.enums import OPEN_STATUSES


class Base(DeclarativeBase):
    # Fetch server-generated values (timestamps) with RETURNING: no lazy refresh under asyncio.
    __mapper_args__ = {"eager_defaults": True}


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _status_list(statuses) -> str:
    return ", ".join(f"'{s.value}'" for s in statuses)


TZ = DateTime(timezone=True)
reference_seq = Sequence("limit_request_reference_seq", metadata=Base.metadata)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class User(Base):
    """Local projection of a Keycloak user. `id` is the Keycloak `sub`; roles always come from the token."""

    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    team_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("teams.id"))


class Client(Base):
    __tablename__ = "clients"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    advisor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)  # portfolio
    full_name: Mapped[str] = mapped_column(String(200))
    dossier_complete: Mapped[bool] = mapped_column(Boolean, default=True)
    dossier_note: Mapped[str | None] = mapped_column(String(300))

    accounts: Mapped[list["Account"]] = relationship(back_populates="client", lazy="selectin")


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    number: Mapped[str] = mapped_column(String(34), unique=True)
    label: Mapped[str] = mapped_column(String(100))
    base_limit: Mapped[int] = mapped_column(Integer, default=10_000)
    current_limit: Mapped[int] = mapped_column(Integer, default=10_000)

    client: Mapped[Client] = relationship(back_populates="accounts")


class LimitRequest(Base):
    __tablename__ = "limit_requests"
    __table_args__ = (
        Index(
            "uq_request_open_per_account",
            "account_id",
            unique=True,
            postgresql_where=text(f"status IN ({_status_list(OPEN_STATUSES)})"),
        ),
        Index("uq_request_draft_per_account", "account_id", unique=True, postgresql_where=text("status = 'DRAFT'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    reference: Mapped[str | None] = mapped_column(String(32), unique=True)  # assigned at first submission
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    amount: Mapped[int | None] = mapped_column(Integer)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, default=0)  # business version: +1 per (re)submission
    lock_version: Mapped[int] = mapped_column(Integer, default=1)  # technical version: +1 per mutation
    submitted_at: Mapped[datetime | None] = mapped_column(TZ)
    activated_at: Mapped[datetime | None] = mapped_column(TZ)
    expires_at: Mapped[datetime | None] = mapped_column(TZ)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now(), onupdate=func.now())

    account: Mapped[Account] = relationship(lazy="joined", innerjoin=True)


class Document(Base):
    """Fictional supporting document: only its presence is checked (no content analysis)."""

    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("limit_requests.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class RequestRevision(Base):
    """Immutable snapshot of what was submitted at each revision (earlier versions stay readable)."""

    __tablename__ = "request_revisions"
    __table_args__ = (UniqueConstraint("request_id", "revision"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("limit_requests.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(Integer)
    duration_days: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    document_ids: Mapped[list] = mapped_column(JSON, default=list)
    client_note: Mapped[str | None] = mapped_column(Text)  # answer to a complement request
    submitted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class Decision(Base):
    """A human decision, always with a reason, tied to the revision it was based on."""

    __tablename__ = "decisions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("limit_requests.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    actor_role: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class ActivationAttempt(Base):
    """Execution result of one call to the simulated bank (separate from status and decisions)."""

    __tablename__ = "activation_attempts"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("limit_requests.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # ACTIVATE | EXPIRE
    attempt_no: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    outcome: Mapped[str] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(Text)
    bank_operation_id: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(TZ)


class OutboxJob(Base):
    """Work for the worker, written in the same transaction as the decision (transactional outbox)."""

    __tablename__ = "outbox_jobs"
    __table_args__ = (
        Index("uq_job_pending", "request_id", "kind", unique=True, postgresql_where=text("status = 'PENDING'")),
        Index("ix_job_due", "status", "run_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(16))
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("limit_requests.id"))
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    run_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now(), onupdate=func.now())


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(200))
    request_hash: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int] = mapped_column(Integer)
    response_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class Confirmation(Base):
    """Explicit client confirmation, bound to one action + the exact displayed parameters + one version."""

    __tablename__ = "confirmations"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("limit_requests.id"), index=True)
    action: Mapped[str] = mapped_column(String(32))
    params_hash: Mapped[str] = mapped_column(String(64))
    params_json: Mapped[dict] = mapped_column(JSON)
    lock_version: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(TZ)
    used_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class AuditEvent(Base):
    """Who did what, when, on which reference/revision, why - including refused sensitive attempts."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(TZ, server_default=func.now(), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_username: Mapped[str] = mapped_column(String(100))
    actor_role: Mapped[str | None] = mapped_column(String(20))
    channel: Mapped[str] = mapped_column(String(16), default="ui")  # ui | agent | worker
    action: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))  # ALLOWED | DENIED | FAILED
    request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    reference: Mapped[str | None] = mapped_column(String(32))
    revision: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    correlation_id: Mapped[str | None] = mapped_column(String(64))


class AgentUsage(Base):
    """Per-user daily LLM budget (cost guard)."""

    __tablename__ = "agent_usage"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
