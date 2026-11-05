from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.security import Principal, get_principal
from app.db.session import get_session
from app.services.access import Actor, load_actor


async def current_actor(
    principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
) -> Actor:
    return await load_actor(session, principal)


def if_match(if_match: str | None = Header(default=None, alias="If-Match")) -> int | None:
    """Expected lock_version. Accepts `3`, `"3"` or `W/"3"`."""
    if if_match is None:
        return None
    raw = if_match.strip().removeprefix("W/").strip('"')
    try:
        return int(raw)
    except ValueError:
        raise DomainError(400, "BAD_IF_MATCH", "En-tête If-Match invalide.") from None


def idempotency_key(key: str | None = Header(default=None, alias="Idempotency-Key")) -> str | None:
    if key is not None and not (8 <= len(key) <= 100):
        raise DomainError(400, "BAD_IDEMPOTENCY_KEY", "Idempotency-Key doit faire entre 8 et 100 caractères.")
    return key
