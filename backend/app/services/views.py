"""Read models returned to the UI and to the agent tools."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import schemas
from app.db.models import ActivationAttempt, AuditEvent, Client, Decision, Document, LimitRequest, OutboxJob, RequestRevision, User
from app.domain import rules
from app.domain.enums import AttemptOutcome, JobKind, JobStatus, RequestStatus, Role
from app.domain.transitions import GuardContext, allowed_actions
from app.services.access import Actor
from app.services.review import recommender_ids

STATUS_LABELS = {
    "DRAFT": "Brouillon",
    "SUBMITTED": "Soumise – en attente du conseiller",
    "INFO_REQUESTED": "Complément demandé",
    "RECOMMENDED": "Transmise au superviseur",
    "APPROVED": "Approuvée – activation en attente",
    "ACTIVE": "Plafond actif",
    "EXPIRED": "Expirée – plafond initial rétabli",
    "REJECTED": "Rejetée",
    "CANCELLED": "Annulée",
}


async def activation_state(session: AsyncSession, req: LimitRequest) -> str | None:
    """Execution status, shown separately from the business status."""
    if req.status != RequestStatus.APPROVED:
        return None
    job = (
        await session.execute(
            select(OutboxJob)
            .where(OutboxJob.request_id == req.id, OutboxJob.kind == JobKind.ACTIVATE)
            .order_by(OutboxJob.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    last = (
        await session.execute(
            select(ActivationAttempt)
            .where(ActivationAttempt.request_id == req.id, ActivationAttempt.kind == JobKind.ACTIVATE)
            .order_by(ActivationAttempt.started_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if job is not None and job.status == JobStatus.DEAD:
        return "FAILED_NEEDS_RETRY"
    if last is None:
        return "QUEUED"
    if last.outcome == AttemptOutcome.PENDING:
        return "IN_PROGRESS"
    if last.outcome in (AttemptOutcome.FAILED, AttemptOutcome.UNKNOWN):
        return "RETRY_SCHEDULED"
    return "QUEUED"


async def summary(session: AsyncSession, req: LimitRequest, client_name: str | None = None) -> schemas.RequestSummary:
    if client_name is None:
        client_name = (await session.execute(select(Client.full_name).where(Client.id == req.client_id))).scalar_one()
    return schemas.RequestSummary(
        id=req.id,
        reference=req.reference,
        status=req.status,
        amount=req.amount,
        duration_days=req.duration_days,
        reason=req.reason,
        revision=req.revision,
        lock_version=req.lock_version,
        account_number=req.account.number,
        client_name=client_name,
        requires_supervisor=bool(req.amount and rules.requires_supervisor(req.amount)),
        document_required=rules.document_required(req.amount),
        activation_state=await activation_state(session, req),
        submitted_at=req.submitted_at,
        activated_at=req.activated_at,
        expires_at=req.expires_at,
        updated_at=req.updated_at,
    )


async def detail(session: AsyncSession, actor: Actor, req: LimitRequest, roles: set[Role]) -> schemas.RequestDetail:
    from app.services.requests import submission_errors  # local import avoids a cycle

    base = await summary(session, req)
    docs = (await session.execute(select(Document).where(Document.request_id == req.id).order_by(Document.created_at))).scalars().all()
    revisions = (
        await session.execute(select(RequestRevision).where(RequestRevision.request_id == req.id).order_by(RequestRevision.revision))
    ).scalars().all()
    decision_rows = (
        await session.execute(
            select(Decision, User.full_name).join(User, User.id == Decision.actor_id).where(Decision.request_id == req.id).order_by(Decision.created_at)
        )
    ).all()
    attempts = (
        await session.execute(select(ActivationAttempt).where(ActivationAttempt.request_id == req.id).order_by(ActivationAttempt.started_at))
    ).scalars().all()
    events_q = select(AuditEvent).where(AuditEvent.request_id == req.id).order_by(AuditEvent.at)
    if roles == {Role.CLIENT}:
        events_q = events_q.where(AuditEvent.outcome != "DENIED")  # staff-only security information
    events = (await session.execute(events_q)).scalars().all()

    ctx = GuardContext(amount=req.amount, actor_id=str(actor.id), recommender_ids=await recommender_ids(session, req))
    actions = [a.value for a in allowed_actions(RequestStatus(req.status), roles, ctx)]
    if req.status == RequestStatus.APPROVED and roles & {Role.ADVISOR, Role.SUPERVISOR} and base.activation_state == "FAILED_NEEDS_RETRY":
        actions.append("RETRY_ACTIVATION")

    blockers: list[dict[str, str]] = []
    if Role.CLIENT in roles and req.status in (RequestStatus.DRAFT, RequestStatus.INFO_REQUESTED):
        blockers = [e.as_dict() for e in await submission_errors(session, actor, req)]

    return schemas.RequestDetail(
        **base.model_dump(),
        base_limit=req.account.base_limit,
        current_limit=req.account.current_limit,
        documents=[schemas.DocumentOut.model_validate(d) for d in docs],
        revisions=[schemas.RevisionOut.model_validate(r) for r in revisions],
        decisions=[
            schemas.DecisionOut(revision=d.revision, kind=d.kind, actor_name=name, actor_role=d.actor_role, reason=d.reason, created_at=d.created_at)
            for d, name in decision_rows
        ],
        attempts=[schemas.AttemptOut.model_validate(a) for a in attempts],
        timeline=[
            schemas.TimelineEvent(
                at=e.at, actor=e.actor_username, role=e.actor_role, channel=e.channel, action=e.action, outcome=e.outcome, revision=e.revision, reason=e.reason
            )
            for e in events
        ],
        allowed_actions=actions,
        my_roles_on_request=sorted(r.value for r in roles),
        submission_blockers=blockers,
    )
