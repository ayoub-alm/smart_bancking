"""Who may see / act on what. Applied identically to REST calls and to AI agent tools.

* client     -> only their own accounts and requests
* advisor    -> submitted requests of clients in their portfolio (drafts stay private)
* supervisor -> requests *forwarded* (recommended) by an advisor of their team
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import and_, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import DomainError, not_found
from app.core.security import Principal
from app.db.models import Account, Client, Decision, LimitRequest, User
from app.domain.enums import Action, RequestStatus, Role
from app.services import audit

RECOMMEND_KINDS = (Action.RECOMMEND_APPROVE.value, Action.RECOMMEND_REJECT.value)


@dataclass(frozen=True)
class UserInfo:
    id: uuid.UUID
    username: str
    full_name: str
    team_id: uuid.UUID | None


@dataclass(frozen=True)
class ClientInfo:
    id: uuid.UUID
    full_name: str
    dossier_complete: bool
    dossier_note: str | None


@dataclass
class Actor:
    """The authenticated caller. Holds plain snapshots (not ORM rows) so a rollback never expires it."""

    principal: Principal
    user: UserInfo
    client: ClientInfo | None = None
    channel: str = "ui"  # "agent" when acting through an AI tool

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def roles(self) -> frozenset[Role]:
        return self.principal.roles

    def has(self, role: Role) -> bool:
        return role in self.principal.roles


async def load_actor(session: AsyncSession, principal: Principal, channel: str = "ui") -> Actor:
    user = await session.get(User, principal.user_id)
    if user is None:
        raise DomainError(403, "USER_NOT_PROVISIONED", "Utilisateur inconnu de l'application (jeu de données non chargé ?).")
    client = None
    if principal.has(Role.CLIENT):
        row = (await session.execute(select(Client).where(Client.user_id == user.id))).scalar_one_or_none()
        if row is not None:
            client = ClientInfo(row.id, row.full_name, row.dossier_complete, row.dossier_note)
    return Actor(
        principal=principal,
        user=UserInfo(user.id, user.username, user.full_name, user.team_id),
        client=client,
        channel=channel,
    )


async def own_accounts(session: AsyncSession, actor: Actor) -> list[Account]:
    if actor.client is None:
        return []
    rows = await session.execute(select(Account).where(Account.client_id == actor.client.id).order_by(Account.number))
    return list(rows.scalars())


@dataclass(frozen=True)
class RequestScope:
    """Facts needed to decide visibility, loaded once per request."""

    client_user_id: uuid.UUID
    advisor_id: uuid.UUID
    advisor_team_id: uuid.UUID | None
    forwarded: bool  # has at least one recommendation


def roles_in_scope(actor: Actor, status: str, scope: RequestScope) -> set[Role]:
    """Pure function: which of the actor's roles give access to this request."""
    granted: set[Role] = set()
    if actor.has(Role.CLIENT) and scope.client_user_id == actor.id:
        granted.add(Role.CLIENT)
    if actor.has(Role.ADVISOR) and scope.advisor_id == actor.id and status != RequestStatus.DRAFT:
        granted.add(Role.ADVISOR)
    if (
        actor.has(Role.SUPERVISOR)
        and scope.forwarded
        and actor.user.team_id is not None
        and scope.advisor_team_id == actor.user.team_id
    ):
        granted.add(Role.SUPERVISOR)
    return granted


async def load_scope(session: AsyncSession, req: LimitRequest) -> RequestScope:
    advisor = aliased(User)
    row = (
        await session.execute(
            select(Client.user_id, Client.advisor_id, advisor.team_id)
            .join(advisor, advisor.id == Client.advisor_id)
            .where(Client.id == req.client_id)
        )
    ).one()
    forwarded = (
        await session.execute(
            select(exists().where(and_(Decision.request_id == req.id, Decision.kind.in_(RECOMMEND_KINDS))))
        )
    ).scalar()
    return RequestScope(client_user_id=row[0], advisor_id=row[1], advisor_team_id=row[2], forwarded=bool(forwarded))


async def get_request(
    session: AsyncSession, actor: Actor, request_id: uuid.UUID, *, for_update: bool = False
) -> tuple[LimitRequest, set[Role]]:
    """Load a request the actor may access, else 404 (and audit the refused attempt)."""
    stmt = select(LimitRequest).where(LimitRequest.id == request_id).execution_options(populate_existing=True)
    if for_update:
        stmt = stmt.with_for_update(of=LimitRequest)
    req = (await session.execute(stmt)).scalar_one_or_none()
    if req is None:
        raise not_found()
    granted = roles_in_scope(actor, req.status, await load_scope(session, req))
    if not granted:
        await audit.record_denied(actor, "ACCESS_REQUEST", "OUT_OF_SCOPE", request_id=req.id, reference=req.reference)
        raise not_found()
    return req, granted


async def get_own_account(session: AsyncSession, actor: Actor, account_id: uuid.UUID | None) -> Account:
    """Resolve an account for a client. An id coming from the UI or the LLM is only a hint, re-checked here."""
    if actor.client is None:
        raise DomainError(403, "ROLE_NOT_ALLOWED", "Seul un client peut gérer ses propres demandes.")
    accounts = await own_accounts(session, actor)
    if account_id is None:
        if not accounts:
            raise not_found("Compte")
        return accounts[0]
    for account in accounts:
        if account.id == account_id:
            return account
    await audit.record_denied(actor, "ACCESS_ACCOUNT", "OUT_OF_SCOPE", details={"account_id": str(account_id)})
    raise not_found("Compte")


def list_filter(actor: Actor, view: Role):
    """SQL filter matching roles_in_scope() for list endpoints."""
    if view == Role.CLIENT and actor.has(Role.CLIENT):
        return LimitRequest.client_id == (actor.client.id if actor.client else None)
    if view == Role.ADVISOR and actor.has(Role.ADVISOR):
        portfolio = select(Client.id).where(Client.advisor_id == actor.id)
        return and_(LimitRequest.client_id.in_(portfolio), LimitRequest.status != RequestStatus.DRAFT)
    if view == Role.SUPERVISOR and actor.has(Role.SUPERVISOR) and actor.user.team_id is not None:
        team_advisors = select(User.id).where(User.team_id == actor.user.team_id)
        team_clients = select(Client.id).where(Client.advisor_id.in_(team_advisors))
        forwarded = exists().where(and_(Decision.request_id == LimitRequest.id, Decision.kind.in_(RECOMMEND_KINDS)))
        return and_(LimitRequest.client_id.in_(team_clients), forwarded)
    raise DomainError(403, "ROLE_NOT_ALLOWED", "Vue non autorisée pour votre rôle.")




def client_filter(actor: Actor, view: Role):
    """Which clients a staff member may list: advisor -> own portfolio, supervisor -> clients of the
    advisors of their team. (Requests inside a client file stay filtered by list_filter.)"""
    if view == Role.ADVISOR and actor.has(Role.ADVISOR):
        return Client.advisor_id == actor.id
    if view == Role.SUPERVISOR and actor.has(Role.SUPERVISOR) and actor.user.team_id is not None:
        return Client.advisor_id.in_(select(User.id).where(User.team_id == actor.user.team_id))
    raise DomainError(403, "ROLE_NOT_ALLOWED", "Vue non autorisée pour votre rôle.")
