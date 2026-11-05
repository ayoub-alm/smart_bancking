"""Simulated core-banking service: applies transfer limits, nothing else (no real bank, no transfers).

* Idempotent: an operation is identified by its Idempotency-Key. Replaying a key returns the original
  operation (`replayed: true`) without applying anything again.
* Fault injection (for the demo and tests), consumed atomically from the database:
    fail_next           -> answer 503 *before* applying anything
    drop_response_next  -> apply and commit, then answer too late (the caller times out: response lost)
"""

import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import asyncpg
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field

DSN = os.environ.get("BANKSIM_DATABASE_URL", "postgresql://bank:bank@localhost:5432/banksim")
DROP_DELAY_SECONDS = float(os.environ.get("BANKSIM_DROP_DELAY_SECONDS", "8"))

OPS = Counter("banksim_operations_total", "Operations", ["result"])

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (number TEXT PRIMARY KEY, transfer_limit INTEGER NOT NULL, updated_at TIMESTAMPTZ NOT NULL);
CREATE TABLE IF NOT EXISTS operations (
  id UUID PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL, account_number TEXT NOT NULL,
  new_limit INTEGER NOT NULL, applied_at TIMESTAMPTZ NOT NULL);
CREATE TABLE IF NOT EXISTS faults (name TEXT PRIMARY KEY, remaining INTEGER NOT NULL);
INSERT INTO faults(name, remaining) VALUES ('fail_next', 0), ('drop_response_next', 0) ON CONFLICT DO NOTHING;
"""

pool: asyncpg.Pool | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    global pool
    for attempt in range(30):
        try:
            pool = await asyncpg.create_pool(DSN, min_size=1, max_size=10)
            break
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(1 + attempt * 0.2)
    async with pool.acquire() as conn:
        await conn.execute("SELECT pg_advisory_lock(42)")
        await conn.execute(SCHEMA)
        await conn.execute("SELECT pg_advisory_unlock(42)")
    yield
    await pool.close()


app = FastAPI(title="Banque simulée", lifespan=lifespan)
Instrumentator().instrument(app).expose(app, include_in_schema=False)


class LimitIn(BaseModel):
    new_limit: int = Field(gt=0, le=1_000_000)


class FaultsIn(BaseModel):
    fail_next: int | None = Field(default=None, ge=0, le=100)
    drop_response_next: int | None = Field(default=None, ge=0, le=100)


def _op(row, replayed: bool) -> dict:
    return {
        "operation_id": str(row["id"]),
        "account_number": row["account_number"],
        "new_limit": row["new_limit"],
        "applied_at": row["applied_at"].isoformat(),
        "replayed": replayed,
    }


async def _take_fault(conn, name: str) -> bool:
    row = await conn.fetchrow("UPDATE faults SET remaining = remaining - 1 WHERE name = $1 AND remaining > 0 RETURNING remaining", name)
    return row is not None


@app.post("/accounts/{number}/limit")
async def set_limit(number: str, body: LimitIn, idempotency_key: str = Header(alias="Idempotency-Key", min_length=8)):
    async with pool.acquire() as conn:
        async with conn.transaction():
            # Serialise concurrent calls with the same key, then look for an earlier result.
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", idempotency_key)
            existing = await conn.fetchrow("SELECT * FROM operations WHERE idempotency_key = $1", idempotency_key)
            if existing is not None:
                if existing["account_number"] != number or existing["new_limit"] != body.new_limit:
                    OPS.labels(result="key_conflict").inc()
                    raise HTTPException(422, "Idempotency-Key already used with different parameters")
                OPS.labels(result="replayed").inc()
                return _op(existing, replayed=True)
            if await _take_fault(conn, "fail_next"):
                OPS.labels(result="failed").inc()
                return JSONResponse({"detail": "simulated core banking failure"}, status_code=503)
            now = datetime.now(UTC)
            row = await conn.fetchrow(
                "INSERT INTO operations(id, idempotency_key, account_number, new_limit, applied_at) VALUES ($1,$2,$3,$4,$5) RETURNING *",
                uuid.uuid4(), idempotency_key, number, body.new_limit, now,
            )
            await conn.execute(
                "INSERT INTO accounts(number, transfer_limit, updated_at) VALUES ($1,$2,$3) "
                "ON CONFLICT (number) DO UPDATE SET transfer_limit = EXCLUDED.transfer_limit, updated_at = EXCLUDED.updated_at",
                number, body.new_limit, now,
            )
            drop = await _take_fault(conn, "drop_response_next")
    OPS.labels(result="applied").inc()
    if drop:
        await asyncio.sleep(DROP_DELAY_SECONDS)  # applied and committed, but the caller has given up
    return _op(row, replayed=False)


@app.get("/accounts/{number}")
async def get_account(number: str):
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM accounts WHERE number = $1", number)
        ops = await conn.fetchval("SELECT count(*) FROM operations WHERE account_number = $1", number)
    if row is None:
        return {"number": number, "transfer_limit": None, "operations": 0}
    return {"number": number, "transfer_limit": row["transfer_limit"], "operations": ops}


@app.get("/admin/faults")
async def get_faults():
    async with pool.acquire() as conn:
        return {r["name"]: r["remaining"] for r in await conn.fetch("SELECT * FROM faults")}


@app.post("/admin/faults")
async def set_faults(body: FaultsIn):
    async with pool.acquire() as conn:
        for name, value in body.model_dump(exclude_none=True).items():
            await conn.execute("UPDATE faults SET remaining = $2 WHERE name = $1", name, value)
    return await get_faults()


@app.post("/admin/reset")
async def reset():
    async with pool.acquire() as conn:
        await conn.execute("TRUNCATE operations, accounts; UPDATE faults SET remaining = 0")
    return {"status": "reset"}


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
