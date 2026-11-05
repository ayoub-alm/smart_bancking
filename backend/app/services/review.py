"""Advisor / supervisor side: complement requests, decisions, recommendations, activation retry."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metrics
from app.core.errors import DomainError
from app.db.models import Decision, LimitRequest, OutboxJob
from app.domain.enums import Action, JobKind, JobStatus, RequestStatus, Role
from app.domain.transitions import TRANSITIONS, GuardContext, TransitionError, resolve
from app.services import audit
from app.services.access import RECOMMEND_KINDS, Actor
from app.services.requests import check_version, transition
from app.services.tx import flush

REASON_MIN = 3


async def recommender_ids(session: AsyncSession, req: LimitRequest) -> frozenset[str]:
    rows = await session.execute(
        select(Decision.actor_id).where(Decision.request_id == req.id, Decision.kind.in_(RECOMMEND_KINDS))
    )
    return frozenset(str(r) for r in rows.scalars())


def enqueue(session: AsyncSession, req: LimitRequest, kind: JobKind, run_at: datetime | None = None) -> None:
    session.add(OutboxJob(kind=kind.value, request_id=req.id, status=JobStatus.PENDING.value, run_at=run_at or datetime.now(UTC)))


async def decide(
    session: AsyncSession,
    actor: Actor,
    req: LimitRequest,
    roles: set[Role],
    expected_version: int | None,
    kind: Action,
    reason: str,
) -> LimitRequest:
    """Every human decision: role + scope + threshold + separation of duties + version, with a reason."""
    if kind not in (Action.REQUEST_INFO, Action.APPROVE, Action.REJECT, Action.RECOMMEND_APPROVE, Action.RECOMMEND_REJECT):
        raise DomainError(422, "VALIDATION_ERROR", "Type de décision inconnu.")
    if len((reason or "").strip()) < REASON_MIN:
        raise DomainError(
            422, "VALIDATION_ERROR", "Chaque décision doit être motivée.",
            [{"field": "reason", "code": "REQUIRED", "message": "Le motif de la décision est obligatoire."}],
        )
    check_version(req, expected_version)

    rule = TRANSITIONS.get((RequestStatus(req.status), kind))
    role = rule.role if rule else None
    if role is not None and role not in roles:
        # e.g. an advisor trying to act as supervisor, or a supervisor outside their team
        await audit.record_denied(actor, kind.value, "ROLE_OR_SCOPE", request_id=req.id, reference=req.reference)
        raise DomainError(403, "ROLE_NOT_ALLOWED", "Vous n'êtes pas habilité à prendre cette décision sur ce dossier.")
    ctx = GuardContext(amount=req.amount, actor_id=str(actor.id), recommender_ids=await recommender_ids(session, req))
    try:
        target = resolve(RequestStatus(req.status), kind, role or Role.ADVISOR, ctx)
    except TransitionError as exc:
        if exc.status_code == 403:
            await audit.record_denied(actor, kind.value, exc.code, request_id=req.id, reference=req.reference)
        raise

    session.add(
        Decision(request_id=req.id, revision=req.revision, kind=kind.value, actor_id=actor.id, actor_role=role.value, reason=reason.strip())
    )
    metrics.DECISIONS.labels(kind=kind.value, role=role.value).inc()
    transition(req, target)
    if target == RequestStatus.APPROVED:
        enqueue(session, req, JobKind.ACTIVATE)  # same transaction: no approval without its activation job
    audit.record(
        session, actor, kind.value, role=role.value, request_id=req.id, reference=req.reference, revision=req.revision, reason=reason.strip()
    )
    await flush(session)
    return req


async def retry_activation(
    session: AsyncSession, actor: Actor, req: LimitRequest, roles: set[Role], expected_version: int | None
) -> LimitRequest:
    """Manual retry after the automatic retries are exhausted. Safe: the bank call is idempotent."""
    if not roles.intersection({Role.ADVISOR, Role.SUPERVISOR}):
        raise DomainError(403, "ROLE_NOT_ALLOWED", "Réservé au conseiller ou au superviseur du dossier.")
    check_version(req, expected_version)
    if req.status != RequestStatus.APPROVED:
        raise DomainError(409, "INVALID_TRANSITION", "Seule une demande approuvée en attente d'activation peut être relancée.")
    pending = (
        await session.execute(
            select(OutboxJob).where(
                OutboxJob.request_id == req.id, OutboxJob.kind == JobKind.ACTIVATE, OutboxJob.status == JobStatus.PENDING
            )
        )
    ).scalar_one_or_none()
    if pending is not None:
        pending.run_at = datetime.now(UTC)  # just run it now
    else:
        enqueue(session, req, JobKind.ACTIVATE)
    req.lock_version += 1
    audit.record(session, actor, "RETRY_ACTIVATION", role="staff", request_id=req.id, reference=req.reference, revision=req.revision)
    await flush(session)
    return req
