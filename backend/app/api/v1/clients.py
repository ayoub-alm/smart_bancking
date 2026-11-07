"""Client files for the back office (advisor portfolio, supervisor team). Read-only."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api import schemas
from app.api.deps import current_actor
from app.core.errors import not_found
from app.db.models import Account, Client, LimitRequest, Team, User
from app.db.session import get_session
from app.domain.enums import OPEN_STATUSES, Role
from app.services import access, audit, views
from app.services.access import Actor

router = APIRouter(prefix="/clients", tags=["clients"])

STAFF_VIEW = Query(Role.ADVISOR, description="advisor | supervisor")


class ClientSummary(BaseModel):
    id: uuid.UUID
    full_name: str
    username: str
    advisor_name: str
    team_name: str | None
    dossier_complete: bool
    dossier_note: str | None
    account_number: str | None
    base_limit: int | None
    current_limit: int | None
    open_request_reference: str | None
    open_request_status: str | None
    requests_count: int
    last_activity: datetime | None


class ClientDetail(ClientSummary):
    accounts: list[schemas.AccountOut]
    requests: list[schemas.RequestSummary]


class ClientPage(BaseModel):
    items: list[ClientSummary]
    total: int


def _base_query(actor: Actor, view: Role):
    advisor = aliased(User)
    client_user = aliased(User)
    return (
        select(Client, client_user.username, advisor.full_name, Team.name)
        .join(client_user, client_user.id == Client.user_id)
        .join(advisor, advisor.id == Client.advisor_id)
        .outerjoin(Team, Team.id == advisor.team_id)
        .where(access.client_filter(actor, view))
    )


async def _summary(session: AsyncSession, actor: Actor, view: Role, row) -> ClientSummary:
    client, username, advisor_name, team_name = row
    account = (await session.execute(select(Account).where(Account.client_id == client.id).order_by(Account.number))).scalars().first()
    scoped = and_(LimitRequest.client_id == client.id, access.list_filter(actor, view))
    open_req = (
        await session.execute(
            select(LimitRequest.reference, LimitRequest.status)
            .where(scoped, LimitRequest.status.in_([s.value for s in OPEN_STATUSES]))
            .limit(1)
        )
    ).first()
    count, last = (await session.execute(select(func.count(), func.max(LimitRequest.updated_at)).where(scoped))).one()
    return ClientSummary(
        id=client.id,
        full_name=client.full_name,
        username=username,
        advisor_name=advisor_name,
        team_name=team_name,
        dossier_complete=client.dossier_complete,
        dossier_note=client.dossier_note,
        account_number=account.number if account else None,
        base_limit=account.base_limit if account else None,
        current_limit=account.current_limit if account else None,
        open_request_reference=open_req[0] if open_req else None,
        open_request_status=open_req[1] if open_req else None,
        requests_count=count,
        last_activity=last,
    )


@router.get("", response_model=ClientPage)
async def list_clients(
    view: Role = STAFF_VIEW,
    q: str | None = Query(None, max_length=50),
    dossier: str | None = Query(None, pattern="^(complete|incomplete)$"),
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    stmt = _base_query(actor, view)
    if q:
        stmt = stmt.where(Client.full_name.ilike(f"%{q}%"))
    if dossier:
        stmt = stmt.where(Client.dossier_complete.is_(dossier == "complete"))
    rows = (await session.execute(stmt.order_by(Client.full_name))).all()
    return ClientPage(items=[await _summary(session, actor, view, r) for r in rows], total=len(rows))


@router.get("/{client_id}", response_model=ClientDetail)
async def get_client(
    client_id: uuid.UUID,
    view: Role = STAFF_VIEW,
    actor: Actor = Depends(current_actor),
    session: AsyncSession = Depends(get_session),
):
    row = (await session.execute(_base_query(actor, view).where(Client.id == client_id))).first()
    if row is None:
        await audit.record_denied(actor, "ACCESS_CLIENT", "OUT_OF_SCOPE", details={"client_id": str(client_id), "view": view.value})
        raise not_found("Client")
    summary = await _summary(session, actor, view, row)
    accounts = (await session.execute(select(Account).where(Account.client_id == client_id).order_by(Account.number))).scalars().all()
    reqs = (
        await session.execute(
            select(LimitRequest)
            .where(LimitRequest.client_id == client_id, access.list_filter(actor, view))
            .order_by(LimitRequest.updated_at.desc())
        )
    ).scalars().all()
    return ClientDetail(
        **summary.model_dump(),
        accounts=[schemas.AccountOut.model_validate(a) for a in accounts],
        requests=[await views.summary(session, r, summary.full_name) for r in reqs],
    )
