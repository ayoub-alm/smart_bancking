"""Client side of the workflow: drafts, documents, confirmation, submission, cancellation.

Services mutate the session and flush; the caller commits (one transaction per API call).
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metrics
from app.core.errors import DomainError, stale_version
from app.db.models import Document, LimitRequest, RequestRevision, reference_seq
from app.domain import rules
from app.domain.enums import OPEN_STATUSES, Action, RequestStatus, Role
from app.domain.transitions import GuardContext, resolve
from app.services import audit, confirmation
from app.services.access import Actor, get_own_account
from app.services.tx import flush

EDITABLE = (RequestStatus.DRAFT, RequestStatus.INFO_REQUESTED)
_UNSET = object()


def check_version(req: LimitRequest, expected: int | None) -> None:
    if expected is None:
        raise DomainError(428, "VERSION_REQUIRED", "En-tête If-Match (version de la demande) obligatoire.")
    if req.lock_version != expected:
        metrics.STALE_CONFLICTS.inc()
        raise stale_version(req.lock_version)


def transition(req: LimitRequest, target: RequestStatus) -> None:
    metrics.TRANSITIONS.labels(from_status=req.status, to_status=target.value).inc()
    req.status = target.value
    req.lock_version += 1


def _require_client_owner(actor: Actor, req: LimitRequest, roles: set[Role]) -> None:
    if Role.CLIENT not in roles:
        raise DomainError(403, "ROLE_NOT_ALLOWED", "Seul le client titulaire peut modifier sa demande.")


async def create_draft(
    session: AsyncSession,
    actor: Actor,
    account_id: uuid.UUID | None,
    amount: int | None,
    duration_days: int | None,
    reason: str | None,
) -> LimitRequest:
    account = await get_own_account(session, actor, account_id)
    errors = rules.validate_draft_fields(amount, duration_days, reason)
    if errors:
        raise DomainError(422, "VALIDATION_ERROR", "Brouillon invalide.", [e.as_dict() for e in errors])
    existing = (
        await session.execute(
            select(LimitRequest).where(LimitRequest.account_id == account.id, LimitRequest.status == RequestStatus.DRAFT)
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise DomainError(409, "DRAFT_EXISTS", "Un brouillon existe déjà pour ce compte.", extra={"request_id": str(existing.id)})
    req = LimitRequest(
        account_id=account.id,
        client_id=actor.client.id,
        status=RequestStatus.DRAFT.value,
        amount=amount,
        duration_days=duration_days,
        reason=reason,
        created_by=actor.id,
        revision=0,
        lock_version=1,
    )
    req.account = account
    session.add(req)
    await flush(session)  # the partial unique index guards concurrent draft creation
    audit.record(session, actor, "CREATE_DRAFT", role="client", request_id=req.id)
    return req


async def find_draft(session: AsyncSession, actor: Actor) -> LimitRequest | None:
    if actor.client is None:
        return None
    return (
        await session.execute(
            select(LimitRequest).where(
                LimitRequest.client_id == actor.client.id, LimitRequest.status == RequestStatus.DRAFT
            )
        )
    ).scalar_one_or_none()


async def update_fields(
    session: AsyncSession,
    actor: Actor,
    req: LimitRequest,
    roles: set[Role],
    expected_version: int | None,
    *,
    amount=_UNSET,
    duration_days=_UNSET,
    reason=_UNSET,
) -> LimitRequest:
    """Edit the working copy. Allowed only in DRAFT or during a complement request: once submitted,
    a revision snapshot is immutable and changes go through a new revision (no silent rewrite)."""
    _require_client_owner(actor, req, roles)
    check_version(req, expected_version)
    if req.status not in EDITABLE:
        raise DomainError(409, "NOT_EDITABLE", "La demande ne peut plus être modifiée dans son état actuel.")
    new_amount = req.amount if amount is _UNSET else amount
    new_duration = req.duration_days if duration_days is _UNSET else duration_days
    new_reason = req.reason if reason is _UNSET else reason
    errors = rules.validate_draft_fields(new_amount, new_duration, new_reason)
    if errors:
        raise DomainError(422, "VALIDATION_ERROR", "Valeurs invalides.", [e.as_dict() for e in errors])
    changed = (new_amount, new_duration, new_reason) != (req.amount, req.duration_days, req.reason)
    if changed:
        req.amount, req.duration_days, req.reason = new_amount, new_duration, new_reason
        req.lock_version += 1  # invalidates any confirmation given for the previous values
        audit.record(session, actor, "UPDATE_REQUEST", role="client", request_id=req.id, reference=req.reference)
    await flush(session)
    return req


async def add_document(
    session: AsyncSession,
    actor: Actor,
    req: LimitRequest,
    roles: set[Role],
    expected_version: int | None,
    filename: str,
    content_type: str,
    size: int,
) -> Document:
    _require_client_owner(actor, req, roles)
    check_version(req, expected_version)
    if req.status not in EDITABLE:
        raise DomainError(409, "NOT_EDITABLE", "Impossible d'ajouter un justificatif dans cet état.")
    doc = Document(request_id=req.id, filename=filename[:255], content_type=content_type[:100], size_bytes=size, uploaded_by=actor.id)
    session.add(doc)
    req.lock_version += 1
    audit.record(session, actor, "ADD_DOCUMENT", role="client", request_id=req.id, reference=req.reference, details={"filename": doc.filename})
    await flush(session)
    return doc


async def submission_errors(session: AsyncSession, actor: Actor, req: LimitRequest) -> list[rules.FieldError]:
    has_doc = bool(await confirmation.document_ids(session, req.id))
    dossier_complete = actor.client.dossier_complete if actor.client else False
    errors = rules.validate_submission(
        rules.SubmissionInput(
            amount=req.amount,
            duration_days=req.duration_days,
            reason=req.reason,
            has_document=has_doc,
            dossier_complete=dossier_complete,
            base_limit=req.account.base_limit,
        )
    )
    other_open = (
        await session.execute(
            select(LimitRequest.reference).where(
                LimitRequest.account_id == req.account_id,
                LimitRequest.id != req.id,
                LimitRequest.status.in_([s.value for s in OPEN_STATUSES]),
            )
        )
    ).scalar_one_or_none()
    if other_open is not None:
        errors.append(
            rules.FieldError(
                "account",
                "OPEN_REQUEST_EXISTS",
                f"Le compte a déjà une demande en cours ou un plafond temporaire actif ({other_open}).",
            )
        )
    return errors


async def prepare_confirmation(session: AsyncSession, actor: Actor, req: LimitRequest, roles: set[Role]):
    """Step 1 of a submission: validate, then show the exact data to confirm."""
    _require_client_owner(actor, req, roles)
    if req.status not in EDITABLE:
        raise DomainError(409, "INVALID_TRANSITION", "Cette demande ne peut pas être soumise dans son état actuel.")
    errors = await submission_errors(session, actor, req)
    if errors:
        await _blocked(actor, req, errors)
    return await confirmation.create(session, actor, req)


async def _blocked(actor: Actor, req: LimitRequest, errors: list[rules.FieldError]):
    codes = [e.code for e in errors]
    if "DOSSIER_INCOMPLETE" in codes or "OPEN_REQUEST_EXISTS" in codes:
        await audit.record_denied(actor, "SUBMIT", codes[0], request_id=req.id, reference=req.reference, details={"codes": codes})
    raise DomainError(422, "SUBMISSION_INVALID", "La demande ne peut pas être soumise.", [e.as_dict() for e in errors])


async def submit(
    session: AsyncSession,
    actor: Actor,
    req: LimitRequest,
    roles: set[Role],
    expected_version: int | None,
    confirmation_id: uuid.UUID,
    client_note: str | None = None,
) -> LimitRequest:
    """Step 2: the client confirmed the exact parameters -> the request becomes a case to process."""
    _require_client_owner(actor, req, roles)
    check_version(req, expected_version)
    target = resolve(RequestStatus(req.status), Action.SUBMIT, Role.CLIENT, GuardContext(req.amount, str(actor.id), frozenset()))
    errors = await submission_errors(session, actor, req)  # server re-checks everything, always
    if errors:
        await _blocked(actor, req, errors)
    if req.status == RequestStatus.INFO_REQUESTED and not (client_note or "").strip():
        raise DomainError(
            422, "VALIDATION_ERROR", "Répondez à la demande de complément.",
            [{"field": "client_note", "code": "REQUIRED", "message": "Une réponse au conseiller est obligatoire."}],
        )
    await confirmation.consume(session, actor, req, confirmation_id)

    if req.reference is None:
        seq = await session.execute(select(func.nextval(reference_seq.name)))
        req.reference = f"PLF-{datetime.now(UTC).year}-{seq.scalar_one():06d}"
    req.revision += 1
    req.submitted_at = datetime.now(UTC)
    session.add(
        RequestRevision(
            request_id=req.id,
            revision=req.revision,
            amount=req.amount,
            duration_days=req.duration_days,
            reason=req.reason.strip(),
            document_ids=await confirmation.document_ids(session, req.id),
            client_note=(client_note or "").strip() or None,
            submitted_by=actor.id,
        )
    )
    action = "RESUBMIT" if req.revision > 1 else "SUBMIT"
    transition(req, target)
    audit.record(session, actor, action, role="client", request_id=req.id, reference=req.reference, revision=req.revision)
    await flush(session)  # uq_request_open_per_account makes simultaneous submissions safe
    return req


async def cancel(
    session: AsyncSession, actor: Actor, req: LimitRequest, roles: set[Role], expected_version: int | None, reason: str | None
) -> LimitRequest:
    _require_client_owner(actor, req, roles)
    check_version(req, expected_version)
    target = resolve(RequestStatus(req.status), Action.CANCEL, Role.CLIENT, GuardContext(req.amount, str(actor.id), frozenset()))
    transition(req, target)
    audit.record(
        session, actor, "CANCEL", role="client", request_id=req.id, reference=req.reference, revision=req.revision,
        reason=(reason or "").strip() or "Annulée par le client",
    )
    await flush(session)
    return req
