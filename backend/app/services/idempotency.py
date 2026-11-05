"""Idempotency-Key support for POST create/submit: a double click or a network retry replays the
first answer instead of executing twice. The key row is written in the same transaction as the
business change, so concurrent duplicates are serialised by the primary key."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metrics
from app.core.errors import DomainError
from app.db.models import IdempotencyKey
from app.services.access import Actor
from app.services.tx import commit


def _hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(jsonable_encoder(payload), sort_keys=True).encode()).hexdigest()


async def _replay(session: AsyncSession, actor: Actor, key: str, endpoint: str, request_hash: str):
    row = (
        await session.execute(
            select(IdempotencyKey).where(IdempotencyKey.user_id == actor.id, IdempotencyKey.key == key)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    if row.endpoint != endpoint or row.request_hash != request_hash:
        raise DomainError(422, "IDEMPOTENCY_KEY_REUSED", "Cette clé d'idempotence a déjà servi pour une autre opération.")
    metrics.IDEMPOTENT_REPLAYS.labels(endpoint=endpoint).inc()
    return row.status_code, row.response_json


async def run_idempotent(
    session: AsyncSession,
    actor: Actor,
    key: str | None,
    endpoint: str,
    payload: Any,
    handler: Callable[[], Awaitable[Any]],
    status_code: int = 200,
) -> tuple[int, Any]:
    """Execute `handler` (which must not commit) at most once per (user, key)."""
    if not key:
        result = jsonable_encoder(await handler())
        await commit(session)
        return status_code, result

    request_hash = _hash(payload)
    replay = await _replay(session, actor, key, endpoint, request_hash)
    if replay:
        return replay

    try:
        result = jsonable_encoder(await handler())
    except DomainError:
        # A concurrent duplicate may have completed while we waited on a row lock: replay it.
        await session.rollback()
        replay = await _replay(session, actor, key, endpoint, request_hash)
        if replay:
            return replay
        raise
    session.add(
        IdempotencyKey(
            user_id=actor.id,
            key=key[:100],
            endpoint=endpoint,
            request_hash=request_hash,
            status_code=status_code,
            response_json=result,
        )
    )
    try:
        await commit(session)
    except IntegrityError:
        # A concurrent duplicate with the same key won the race: answer with its stored result.
        await session.rollback()
        replay = await _replay(session, actor, key, endpoint, request_hash)
        if replay:
            return replay
        raise
    return status_code, result
