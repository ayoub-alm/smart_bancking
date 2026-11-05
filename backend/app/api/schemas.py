import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import Action, Role


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AccountOut(ORM):
    id: uuid.UUID
    number: str
    label: str
    base_limit: int
    current_limit: int


class MeOut(BaseModel):
    id: uuid.UUID
    username: str
    full_name: str
    roles: list[Role]
    client_id: uuid.UUID | None = None
    dossier_complete: bool | None = None
    dossier_note: str | None = None
    accounts: list[AccountOut] = []


class DraftIn(BaseModel):
    account_id: uuid.UUID | None = None
    amount: int | None = Field(default=None, ge=0, le=10_000_000)
    duration_days: int | None = Field(default=None, ge=0, le=365)
    reason: str | None = Field(default=None, max_length=2000)


class UpdateIn(BaseModel):
    amount: int | None = Field(default=None, ge=0, le=10_000_000)
    duration_days: int | None = Field(default=None, ge=0, le=365)
    reason: str | None = Field(default=None, max_length=2000)


class SubmitIn(BaseModel):
    confirmation_id: uuid.UUID
    client_note: str | None = Field(default=None, max_length=2000)


class CancelIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class DecisionIn(BaseModel):
    kind: Action
    reason: str = Field(min_length=1, max_length=2000)


class ConfirmationOut(BaseModel):
    confirmation_id: uuid.UUID
    expires_at: datetime
    params: dict[str, Any]


class RequestSummary(BaseModel):
    id: uuid.UUID
    reference: str | None
    status: str
    amount: int | None
    duration_days: int | None
    reason: str | None
    revision: int
    lock_version: int
    account_number: str
    client_name: str
    requires_supervisor: bool
    document_required: bool
    activation_state: str | None = None
    submitted_at: datetime | None
    activated_at: datetime | None
    expires_at: datetime | None
    updated_at: datetime


class DocumentOut(ORM):
    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime


class RevisionOut(ORM):
    revision: int
    amount: int
    duration_days: int
    reason: str
    document_ids: list[str]
    client_note: str | None
    submitted_at: datetime


class DecisionOut(BaseModel):
    revision: int
    kind: str
    actor_name: str
    actor_role: str
    reason: str
    created_at: datetime


class AttemptOut(ORM):
    kind: str
    attempt_no: int
    outcome: str
    error: str | None
    bank_operation_id: str | None
    started_at: datetime
    finished_at: datetime | None


class TimelineEvent(BaseModel):
    at: datetime
    actor: str
    role: str | None
    channel: str
    action: str
    outcome: str
    revision: int | None
    reason: str | None


class RequestDetail(RequestSummary):
    base_limit: int
    current_limit: int
    documents: list[DocumentOut]
    revisions: list[RevisionOut]
    decisions: list[DecisionOut]
    attempts: list[AttemptOut]
    timeline: list[TimelineEvent]
    allowed_actions: list[str]
    my_roles_on_request: list[str]
    submission_blockers: list[dict[str, str]] = []


class Page(BaseModel):
    items: list[RequestSummary]
    total: int
