"""Audit trail: enough to rebuild a case (actor, action, date, reference, revision, reason).

Allowed actions are written in the business transaction (all-or-nothing). Refused sensitive
attempts are written in their own transaction so they survive the rollback of the refused call.
Secrets and full AI conversations are never stored here.
"""

import logging
import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metrics
from app.core.logging import correlation_id
from app.db.models import AuditEvent
from app.db.session import sessionmaker

if TYPE_CHECKING:
    from app.services.access import Actor

log = logging.getLogger("audit")


def _actor_fields(actor: "Actor | None", role: str | None) -> dict[str, Any]:
    if actor is None:
        return {"actor_id": None, "actor_username": "system", "actor_role": "system", "channel": "worker"}
    return {
        "actor_id": actor.id,
        "actor_username": actor.user.username,
        "actor_role": role,
        "channel": actor.channel,
    }


def record(
    session: AsyncSession,
    actor: "Actor | None",
    action: str,
    *,
    outcome: str = "ALLOWED",
    role: str | None = None,
    request_id: uuid.UUID | None = None,
    reference: str | None = None,
    revision: int | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            **_actor_fields(actor, role),
            action=action,
            outcome=outcome,
            request_id=request_id,
            reference=reference,
            revision=revision,
            reason=reason,
            details=details or {},
            correlation_id=correlation_id.get(),
        )
    )


async def record_denied(
    actor: "Actor | None",
    action: str,
    code: str,
    *,
    request_id: uuid.UUID | None = None,
    reference: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    metrics.ACCESS_DENIED.labels(reason=code).inc()
    log.warning("denied", extra={"action": action, "code": code, "request_id": str(request_id) if request_id else None})
    try:
        async with sessionmaker()() as s:
            record(
                s,
                actor,
                action,
                outcome="DENIED",
                request_id=request_id,
                reference=reference,
                reason=code,
                details=details,
            )
            await s.commit()
    except Exception:  # audit must never turn a 403/404 into a 500
        log.exception("failed to persist denied audit event")
