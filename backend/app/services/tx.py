"""Commit helpers translating database invariant violations into business errors."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metrics
from app.core.errors import DomainError

CONSTRAINT_ERRORS = {
    "uq_request_open_per_account": (
        "OPEN_REQUEST_EXISTS",
        "Ce compte a déjà une demande en cours ou un plafond temporaire actif.",
    ),
    "uq_request_draft_per_account": ("DRAFT_EXISTS", "Un brouillon existe déjà pour ce compte."),
    "uq_job_pending": ("JOB_ALREADY_PENDING", "Une activation est déjà programmée pour cette demande."),
}


def translate_integrity_error(exc: IntegrityError) -> DomainError | None:
    text = str(exc.orig)
    for constraint, (code, message) in CONSTRAINT_ERRORS.items():
        if constraint in text:
            if code == "OPEN_REQUEST_EXISTS":
                metrics.CONCURRENCY_CONFLICTS.inc()
            return DomainError(409, code, message)
    return None


async def flush(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        mapped = translate_integrity_error(exc)
        if mapped:
            raise mapped from None
        raise


async def commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        mapped = translate_integrity_error(exc)
        if mapped:
            await session.rollback()
            raise mapped from None
        raise
