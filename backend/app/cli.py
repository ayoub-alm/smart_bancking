"""Operational commands.

    python -m app.cli seed                 # idempotent demo data
    python -m app.cli reset                # wipe requests/history, restore limits (re-runnable demo)
    python -m app.cli expire-now PLF-...   # make an active limit expire now (worker restores the limit)
"""

import asyncio
import sys

import httpx
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert

from app import seed_data
from app.core.config import get_settings
from app.db.models import Account, Client, LimitRequest, Team, User
from app.db.session import dispose_engine, sessionmaker
from app.services.activation import expire_now

BUSINESS_TABLES = (
    "audit_events, confirmations, idempotency_keys, outbox_jobs, activation_attempts, decisions, "
    "request_revisions, documents, limit_requests, agent_usage"
)


async def seed() -> None:
    async with sessionmaker()() as s, s.begin():
        for team_id, name in seed_data.TEAMS:
            await s.execute(insert(Team).values(id=team_id, name=name).on_conflict_do_nothing())
        for username, user_id, full_name, team in seed_data.STAFF:
            await s.execute(
                insert(User).values(id=user_id, username=username, full_name=full_name, team_id=team).on_conflict_do_nothing()
            )
        for username, user_id, full_name, advisor, complete, note, number in seed_data.CLIENTS:
            await s.execute(insert(User).values(id=user_id, username=username, full_name=full_name).on_conflict_do_nothing())
            client_id = (await s.execute(select(Client.id).where(Client.user_id == user_id))).scalar_one_or_none()
            if client_id is None:
                client = Client(user_id=user_id, advisor_id=advisor, full_name=full_name, dossier_complete=complete, dossier_note=note)
                s.add(client)
                await s.flush()
                client_id = client.id
            await s.execute(
                insert(Account)
                .values(client_id=client_id, number=number, label="Compte courant", base_limit=10_000, current_limit=10_000)
                .on_conflict_do_nothing(index_elements=[Account.number])
            )
    print("seed: ok")


async def reset() -> None:
    async with sessionmaker()() as s, s.begin():
        await s.execute(text(f"TRUNCATE {BUSINESS_TABLES} RESTART IDENTITY CASCADE"))
        await s.execute(update(Account).values(current_limit=Account.base_limit))
    try:
        async with httpx.AsyncClient(timeout=5) as http:
            await http.post(f"{get_settings().bank_sim_url}/admin/reset")
    except httpx.HTTPError as exc:
        print(f"reset: bank simulator not reachable ({exc.__class__.__name__})")
    print("reset: ok")


async def expire(reference: str) -> None:
    async with sessionmaker()() as s, s.begin():
        req = (await s.execute(select(LimitRequest).where(LimitRequest.reference == reference))).scalar_one_or_none()
        if req is None or req.status != "ACTIVE":
            raise SystemExit(f"{reference}: no ACTIVE request with this reference")
        await expire_now(s, req)
    print(f"{reference}: expiry scheduled now (the worker will restore the initial limit)")


async def main(argv: list[str]) -> None:
    try:
        match argv:
            case ["seed"]:
                await seed()
            case ["reset"]:
                await reset()
            case ["expire-now", reference]:
                await expire(reference)
            case _:
                print(__doc__)
                raise SystemExit(2)
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
