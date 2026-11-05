"""Activation / expiry through the simulated bank, driven by the transactional outbox.

Reliability strategy
* The approval and its ACTIVATE job are committed together (no approval without activation job).
* Workers claim due jobs with FOR UPDATE SKIP LOCKED and a lease, so N workers never run the same
  job at the same time; a crashed worker's lease simply expires.
* Every call to the bank uses a *stable* idempotency key per request and operation
  (`activate:<request id>`). If the bank applied the limit but the answer was lost (timeout), the
  retry with the same key returns the original operation instead of applying it again.
* Execution results are stored as ActivationAttempts, separate from the business status: a request
  stays APPROVED ("favourable decision") until the bank confirms, then becomes ACTIVE.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import metrics
from app.core.config import get_settings
from app.db.models import Account, ActivationAttempt, LimitRequest, OutboxJob
from app.domain.enums import Action, AttemptOutcome, JobKind, JobStatus, RequestStatus, Role
from app.domain.transitions import GuardContext, resolve
from app.services import audit
from app.services.requests import transition

log = logging.getLogger("activation")
LEASE = timedelta(seconds=30)


class BankError(Exception):
    def __init__(self, outcome: AttemptOutcome, message: str):
        super().__init__(message)
        self.outcome = outcome


@dataclass
class BankOperation:
    id: str
    applied_at: datetime
    replayed: bool


class BankClient:
    def __init__(self, base_url: str | None = None, timeout: float | None = None, transport: httpx.AsyncBaseTransport | None = None):
        s = get_settings()
        self.base_url = base_url or s.bank_sim_url
        self.timeout = timeout or s.bank_timeout_seconds
        self.transport = transport

    async def set_limit(self, kind: str, account_number: str, new_limit: int, idempotency_key: str) -> BankOperation:
        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout, transport=self.transport) as http:
                resp = await http.post(
                    f"/accounts/{account_number}/limit",
                    json={"new_limit": new_limit},
                    headers={"Idempotency-Key": idempotency_key},
                )
        except httpx.TimeoutException as exc:
            metrics.BANK_CALLS.labels(kind=kind, outcome="UNKNOWN").inc()
            raise BankError(AttemptOutcome.UNKNOWN, "Réponse de la banque perdue (timeout) : résultat inconnu.") from exc
        except httpx.TransportError as exc:
            metrics.BANK_CALLS.labels(kind=kind, outcome="FAILED").inc()
            raise BankError(AttemptOutcome.FAILED, f"Banque injoignable : {exc.__class__.__name__}") from exc
        finally:
            metrics.BANK_LATENCY.labels(kind=kind).observe(time.perf_counter() - start)
        if resp.status_code >= 400:
            metrics.BANK_CALLS.labels(kind=kind, outcome="FAILED").inc()
            raise BankError(AttemptOutcome.FAILED, f"Refus/erreur de la banque ({resp.status_code}) : {resp.text[:200]}")
        body = resp.json()
        metrics.BANK_CALLS.labels(kind=kind, outcome="SUCCESS").inc()
        return BankOperation(id=body["operation_id"], applied_at=datetime.fromisoformat(body["applied_at"]), replayed=body.get("replayed", False))


def backoff(attempts: int) -> timedelta:
    base = get_settings().activation_backoff_base_seconds
    return timedelta(seconds=min(base * (2 ** (attempts - 1)), 300))


async def claim_due_jobs(sm: async_sessionmaker[AsyncSession], limit: int = 10) -> list[uuid.UUID]:
    """Take a lease on due jobs. SKIP LOCKED lets several workers share the queue safely."""
    async with sm() as session, session.begin():
        now = datetime.now(UTC)
        jobs = (
            await session.execute(
                select(OutboxJob)
                .where(OutboxJob.status == JobStatus.PENDING, OutboxJob.run_at <= now)
                .order_by(OutboxJob.run_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        ).scalars().all()
        for job in jobs:
            job.run_at = now + LEASE
        return [j.id for j in jobs]


async def process_job(sm: async_sessionmaker[AsyncSession], job_id: uuid.UUID, bank: BankClient) -> None:
    # Phase 1 - prepare (short transaction): check the business state and record a PENDING attempt.
    async with sm() as session, session.begin():
        job = await session.get(OutboxJob, job_id, with_for_update=True)
        if job is None or job.status != JobStatus.PENDING:
            return
        req = await session.get(LimitRequest, job.request_id)
        expected = RequestStatus.APPROVED if job.kind == JobKind.ACTIVATE else RequestStatus.ACTIVE
        if req.status != expected:
            # e.g. activation already confirmed by a previous run: nothing to do (never activate a cancelled request)
            job.status = JobStatus.DONE.value
            job.last_error = f"skipped: request is {req.status}"
            return
        account = await session.get(Account, req.account_id)
        attempt_no = (
            await session.execute(
                select(func.count()).select_from(ActivationAttempt).where(
                    ActivationAttempt.request_id == req.id, ActivationAttempt.kind == job.kind
                )
            )
        ).scalar_one() + 1
        key = f"{job.kind.lower()}:{req.id}"
        new_limit = req.amount if job.kind == JobKind.ACTIVATE else account.base_limit
        attempt = ActivationAttempt(
            request_id=req.id, kind=job.kind, attempt_no=attempt_no, idempotency_key=key, outcome=AttemptOutcome.PENDING.value
        )
        session.add(attempt)
        await session.flush()
        attempt_id, account_number, kind = attempt.id, account.number, job.kind

    # Phase 2 - call the bank outside any transaction (no DB lock held during network I/O).
    operation, error = None, None
    try:
        operation = await bank.set_limit(kind, account_number, new_limit, key)
    except BankError as exc:
        error = exc

    # Phase 3 - record the outcome and move the workflow (short transaction).
    async with sm() as session, session.begin():
        job = await session.get(OutboxJob, job_id, with_for_update=True)
        req = await session.get(LimitRequest, job.request_id, with_for_update=True)
        attempt = await session.get(ActivationAttempt, attempt_id)
        attempt.finished_at = datetime.now(UTC)
        job.attempts += 1
        if operation is not None:
            attempt.outcome = AttemptOutcome.SUCCESS.value
            attempt.bank_operation_id = operation.id
            job.status = JobStatus.DONE.value
            if kind == JobKind.ACTIVATE:
                await _on_activated(session, req, operation)
            else:
                await _on_expired(session, req)
        else:
            attempt.outcome = error.outcome.value
            attempt.error = str(error)
            job.last_error = str(error)
            if job.attempts >= get_settings().activation_max_attempts:
                job.status = JobStatus.DEAD.value
                audit.record(session, None, f"{kind}_GAVE_UP", outcome="FAILED", request_id=req.id, reference=req.reference, reason=str(error))
            else:
                job.run_at = datetime.now(UTC) + backoff(job.attempts)
            audit.record(
                session, None, f"{kind}_ATTEMPT", outcome="FAILED", request_id=req.id, reference=req.reference,
                details={"attempt": attempt.attempt_no, "outcome": attempt.outcome},
            )
            log.warning("bank call failed", extra={"request_id": str(req.id), "outcome": attempt.outcome, "attempts": job.attempts})


async def _on_activated(session: AsyncSession, req: LimitRequest, op: BankOperation) -> None:
    target = resolve(RequestStatus(req.status), Action.ACTIVATION_SUCCEEDED, Role.SYSTEM, GuardContext(req.amount, "system", frozenset()))
    account = await session.get(Account, req.account_id, with_for_update=True)
    account.current_limit = req.amount
    req.activated_at = op.applied_at  # the duration starts at the bank's confirmation
    req.expires_at = op.applied_at + timedelta(days=req.duration_days)
    transition(req, target)
    session.add(OutboxJob(kind=JobKind.EXPIRE.value, request_id=req.id, status=JobStatus.PENDING.value, run_at=req.expires_at))
    audit.record(
        session, None, "ACTIVATED", request_id=req.id, reference=req.reference, revision=req.revision,
        details={"bank_operation_id": op.id, "replayed": op.replayed, "expires_at": req.expires_at.isoformat()},
    )


async def _on_expired(session: AsyncSession, req: LimitRequest) -> None:
    target = resolve(RequestStatus(req.status), Action.EXPIRE, Role.SYSTEM, GuardContext(req.amount, "system", frozenset()))
    account = await session.get(Account, req.account_id, with_for_update=True)
    account.current_limit = account.base_limit
    transition(req, target)
    audit.record(session, None, "EXPIRED", request_id=req.id, reference=req.reference, revision=req.revision)


async def run_due_jobs(sm: async_sessionmaker[AsyncSession], bank: BankClient, limit: int = 10) -> int:
    ids = await claim_due_jobs(sm, limit)
    for job_id in ids:
        try:
            await process_job(sm, job_id, bank)
        except Exception:  # one bad job must not stop the worker; its lease will expire and it will be retried
            log.exception("job processing crashed", extra={"job_id": str(job_id)})
    return len(ids)


async def refresh_queue_metrics(sm: async_sessionmaker[AsyncSession]) -> None:
    async with sm() as session:
        rows = await session.execute(
            select(OutboxJob.kind, OutboxJob.status, func.count()).group_by(OutboxJob.kind, OutboxJob.status)
        )
        dead = 0
        pending = {k.value: 0 for k in JobKind}
        for kind, status, count in rows:
            if status == JobStatus.PENDING:
                pending[kind] = count
            elif status == JobStatus.DEAD:
                dead += count
        for kind, count in pending.items():
            metrics.OUTBOX_DEPTH.labels(kind=kind).set(count)
        metrics.OUTBOX_DEAD.set(dead)


async def expire_now(session: AsyncSession, req: LimitRequest) -> None:
    """Demo helper: make an ACTIVE limit due for expiry immediately (reproducible scenario)."""
    now = datetime.now(UTC)
    req.expires_at = now
    job = (
        await session.execute(
            select(OutboxJob).where(
                OutboxJob.request_id == req.id, OutboxJob.kind == JobKind.EXPIRE, OutboxJob.status == JobStatus.PENDING
            )
        )
    ).scalar_one_or_none()
    if job is None:
        session.add(OutboxJob(kind=JobKind.EXPIRE.value, request_id=req.id, status=JobStatus.PENDING.value, run_at=now))
    else:
        job.run_at = now
