import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import schemas
from app.api.deps import current_actor, idempotency_key, if_match
from app.core.config import get_settings
from app.core.errors import DomainError
from app.db.models import Client, LimitRequest
from app.db.session import get_session
from app.domain.enums import Role
from app.services import access, activation, requests as svc, review, views
from app.services.access import Actor
from app.services.idempotency import run_idempotent
from app.services.tx import commit

router = APIRouter(prefix="/requests", tags=["requests"])

MAX_DOC_BYTES = 5 * 1024 * 1024
ALLOWED_DOC_TYPES = {"application/pdf", "image/png", "image/jpeg"}


@router.get("", response_model=schemas.Page)
async def list_requests(
    view: Role = Query(Role.CLIENT, description="client | advisor | supervisor"),
    status: list[str] | None = Query(None),
    q: str | None = Query(None, max_length=50),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    where = [access.list_filter(actor, view)]
    if status:
        where.append(LimitRequest.status.in_(status))
    stmt = select(LimitRequest, Client.full_name).join(Client, Client.id == LimitRequest.client_id).where(*where)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(LimitRequest.reference.ilike(like) | Client.full_name.ilike(like))
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await session.execute(stmt.order_by(LimitRequest.updated_at.desc()).limit(limit).offset(offset))).all()
    return schemas.Page(items=[await views.summary(session, r, name) for r, name in rows], total=total)


@router.post("", status_code=201)
async def create_draft(
    body: schemas.DraftIn,
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
    key: str | None = Depends(idempotency_key),
):
    async def handler():
        req = await svc.create_draft(session, actor, body.account_id, body.amount, body.duration_days, body.reason)
        return await views.summary(session, req)

    code, payload = await run_idempotent(session, actor, key, "POST /requests", body.model_dump(), handler, 201)
    return JSONResponse(payload, status_code=code)


@router.get("/{request_id}", response_model=schemas.RequestDetail)
async def get_request(request_id: uuid.UUID, actor: Actor = Depends(current_actor), session: AsyncSession = Depends(get_session)):
    req, roles = await access.get_request(session, actor, request_id)
    return await views.detail(session, actor, req, roles)


async def _locked(session: AsyncSession, actor: Actor, request_id: uuid.UUID):
    return await access.get_request(session, actor, request_id, for_update=True)


async def _detail_after_commit(session: AsyncSession, actor: Actor, request_id: uuid.UUID):
    req, roles = await access.get_request(session, actor, request_id)
    return await views.detail(session, actor, req, roles)


@router.patch("/{request_id}", response_model=schemas.RequestDetail)
async def update_request(
    request_id: uuid.UUID,
    body: schemas.UpdateIn,
    version: int | None = Depends(if_match),
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    req, roles = await _locked(session, actor, request_id)
    await svc.update_fields(session, actor, req, roles, version, **body.model_dump(exclude_unset=True))
    await commit(session)
    return await _detail_after_commit(session, actor, request_id)


@router.post("/{request_id}/documents", response_model=schemas.RequestDetail)
async def upload_document(
    request_id: uuid.UUID,
    file: UploadFile = File(...),
    version: int | None = Depends(if_match),
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    content = await file.read(MAX_DOC_BYTES + 1)
    if len(content) > MAX_DOC_BYTES:
        raise DomainError(413, "DOCUMENT_TOO_LARGE", "Justificatif trop volumineux (5 Mo max).")
    if (file.content_type or "") not in ALLOWED_DOC_TYPES:
        raise DomainError(415, "DOCUMENT_TYPE", "Formats acceptés : PDF, PNG, JPEG.")
    req, roles = await _locked(session, actor, request_id)
    # Fictional documents: only presence/metadata are kept, the content is not stored nor analysed.
    await svc.add_document(session, actor, req, roles, version, file.filename or "justificatif", file.content_type, len(content))
    await commit(session)
    return await _detail_after_commit(session, actor, request_id)


@router.post("/{request_id}/confirmations", response_model=schemas.ConfirmationOut, status_code=201)
async def prepare_confirmation(request_id: uuid.UUID, actor: Actor = Depends(current_actor), session: AsyncSession = Depends(get_session)):
    req, roles = await access.get_request(session, actor, request_id)
    conf = await svc.prepare_confirmation(session, actor, req, roles)
    await commit(session)
    return schemas.ConfirmationOut(confirmation_id=conf.id, expires_at=conf.expires_at, params=conf.params_json)


@router.post("/{request_id}/submit")
async def submit(
    request_id: uuid.UUID,
    body: schemas.SubmitIn,
    version: int | None = Depends(if_match),
    key: str | None = Depends(idempotency_key),
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    async def handler():
        req, roles = await _locked(session, actor, request_id)
        await svc.submit(session, actor, req, roles, version, body.confirmation_id, body.client_note)
        return await views.summary(session, req)

    payload = {"request_id": request_id, "version": version, **body.model_dump()}
    code, result = await run_idempotent(session, actor, key, f"POST /requests/{request_id}/submit", payload, handler)
    return JSONResponse(result, status_code=code)


@router.post("/{request_id}/cancel", response_model=schemas.RequestDetail)
async def cancel(
    request_id: uuid.UUID,
    body: schemas.CancelIn,
    version: int | None = Depends(if_match),
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    req, roles = await _locked(session, actor, request_id)
    await svc.cancel(session, actor, req, roles, version, body.reason)
    await commit(session)
    return await _detail_after_commit(session, actor, request_id)


@router.post("/{request_id}/decisions", response_model=schemas.RequestDetail)
async def decide(
    request_id: uuid.UUID,
    body: schemas.DecisionIn,
    version: int | None = Depends(if_match),
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    req, roles = await _locked(session, actor, request_id)
    await review.decide(session, actor, req, roles, version, body.kind, body.reason)
    await commit(session)
    return await _detail_after_commit(session, actor, request_id)


@router.post("/{request_id}/activation/retry", response_model=schemas.RequestDetail)
async def retry_activation(
    request_id: uuid.UUID,
    version: int | None = Depends(if_match),
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    req, roles = await _locked(session, actor, request_id)
    await review.retry_activation(session, actor, req, roles, version)
    await commit(session)
    return await _detail_after_commit(session, actor, request_id)


@router.post("/{request_id}/demo/expire-now", response_model=schemas.RequestDetail, tags=["demo"])
async def demo_expire_now(request_id: uuid.UUID, actor: Actor = Depends(current_actor), session: AsyncSession = Depends(get_session)):
    """Reproducible expiry for the demo: schedules the expiry job now (the worker restores the limit)."""
    if not get_settings().demo_mode:
        raise DomainError(404, "NOT_FOUND", "Introuvable.")
    req, roles = await _locked(session, actor, request_id)
    if not roles.intersection({Role.ADVISOR, Role.SUPERVISOR}):
        raise DomainError(403, "ROLE_NOT_ALLOWED", "Réservé au personnel de la banque.")
    if req.status != "ACTIVE":
        raise DomainError(409, "INVALID_TRANSITION", "Seul un plafond actif peut expirer.")
    await activation.expire_now(session, req)
    await commit(session)
    return await _detail_after_commit(session, actor, request_id)
