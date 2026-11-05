"""Explicit confirmations.

A confirmation is bound to: one user, one request, one action, the exact parameters shown to the
client (hashed) and the request's lock_version. It is single-use and short-lived. If the amount,
duration, reason, documents or version change, the hash/version no longer match and a new
confirmation is required - an old "yes" can never validate a different operation. The AI agent
can *create* a confirmation card but only the client's click on the UI can *use* it.
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import DomainError
from app.db.models import Confirmation, Document, LimitRequest
from app.services.access import Actor


async def document_ids(session: AsyncSession, request_id: uuid.UUID) -> list[str]:
    rows = await session.execute(select(Document.id).where(Document.request_id == request_id).order_by(Document.created_at))
    return [str(r) for r in rows.scalars()]


async def submission_params(session: AsyncSession, req: LimitRequest) -> dict:
    return {
        "action": "SUBMIT",
        "request_id": str(req.id),
        "account_number": req.account.number,
        "amount": req.amount,
        "duration_days": req.duration_days,
        "reason": (req.reason or "").strip(),
        "document_ids": await document_ids(session, req.id),
        "next_revision": req.revision + 1,
        "lock_version": req.lock_version,
    }


def params_hash(params: dict) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()


async def create(session: AsyncSession, actor: Actor, req: LimitRequest) -> Confirmation:
    params = await submission_params(session, req)
    conf = Confirmation(
        user_id=actor.id,
        request_id=req.id,
        action="SUBMIT",
        params_hash=params_hash(params),
        params_json=params,
        lock_version=req.lock_version,
        expires_at=datetime.now(UTC) + timedelta(seconds=get_settings().confirmation_ttl_seconds),
    )
    session.add(conf)
    await session.flush()
    return conf


async def consume(session: AsyncSession, actor: Actor, req: LimitRequest, confirmation_id: uuid.UUID) -> None:
    conf = (
        await session.execute(select(Confirmation).where(Confirmation.id == confirmation_id).with_for_update())
    ).scalar_one_or_none()
    invalid = DomainError(
        409,
        "CONFIRMATION_INVALID",
        "Confirmation invalide ou périmée : vérifiez les informations affichées et confirmez à nouveau.",
    )
    if conf is None or conf.user_id != actor.id or conf.request_id != req.id or conf.action != "SUBMIT":
        raise invalid
    if conf.used_at is not None:
        raise DomainError(409, "CONFIRMATION_ALREADY_USED", "Cette confirmation a déjà été utilisée.")
    if conf.expires_at < datetime.now(UTC):
        raise DomainError(409, "CONFIRMATION_EXPIRED", "La confirmation a expiré, confirmez à nouveau.")
    current = await submission_params(session, req)
    if conf.lock_version != req.lock_version or conf.params_hash != params_hash(current):
        raise invalid
    conf.used_at = datetime.now(UTC)
