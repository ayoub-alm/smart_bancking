"""Integration test harness: real PostgreSQL (database `bank_test`), real JWT verification with a
locally generated RSA key, the FastAPI app in-process, and an in-memory fake bank."""

import asyncio
import json
import os
import time
import uuid

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://bank:bank@postgres:5432/bank_test")
os.environ["LLM_MODE"] = "mock"
os.environ["ENVIRONMENT"] = "test"

import httpx  # noqa: E402
import jwt  # noqa: E402
import pytest  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from app import seed_data  # noqa: E402
from app.cli import BUSINESS_TABLES, seed  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.security import jwks_cache  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.db.session import dispose_engine, sessionmaker  # noqa: E402
from app.main import app  # noqa: E402
from app.services.activation import BankClient, run_due_jobs  # noqa: E402

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_KID = "test-key"
_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(_KEY.public_key()))
jwks_cache.set_static_keys({"keys": [{**_jwk, "kid": _KID, "use": "sig", "alg": "RS256"}]})

ROLES = {u: r for u, r in [
    ("advisor.karim", ["advisor"]), ("advisor.leila", ["advisor"]), ("supervisor.nadia", ["supervisor"]),
    ("supervisor.yassine", ["supervisor"]), ("multi.omar", ["advisor", "supervisor"]),
]}
IDS = {u: i for u, i, *_ in seed_data.STAFF + seed_data.CLIENTS}


def token(username: str, roles: list[str] | None = None, **overrides) -> str:
    s = get_settings()
    claims = {
        "sub": str(IDS[username]),
        "preferred_username": username,
        "realm_access": {"roles": roles if roles is not None else ROLES.get(username, ["client"])},
        "aud": [s.keycloak_audience, "account"],
        "iss": s.keycloak_issuer,
        "exp": int(time.time()) + 600,
        "iat": int(time.time()),
    } | overrides
    return jwt.encode(claims, _KEY, algorithm="RS256", headers={"kid": _KID})


@pytest.fixture(scope="session", autouse=True)
def schema():
    async def _create():
        engine = create_async_engine(get_settings().database_url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(_create())


@pytest.fixture(autouse=True)
async def clean_db():
    async with sessionmaker()() as s:
        await s.execute(text(f"TRUNCATE {BUSINESS_TABLES}, accounts, clients, users, teams RESTART IDENTITY CASCADE"))
        await s.commit()
    await seed()
    yield
    await dispose_engine()


class FakeBank:
    """In-memory bank with the same contract as bank_sim: idempotent keys + fault injection."""

    def __init__(self):
        self.ops: dict[str, dict] = {}
        self.limits: dict[str, int] = {}
        self.fail_next = 0
        self.drop_response_next = 0
        self.applied = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        key = request.headers["Idempotency-Key"]
        number = request.url.path.split("/")[2]
        new_limit = json.loads(request.content)["new_limit"]
        if key in self.ops:
            return httpx.Response(200, json={**self.ops[key], "replayed": True})
        if self.fail_next:
            self.fail_next -= 1
            return httpx.Response(503, json={"detail": "simulated failure"})
        op = {"operation_id": uuid.uuid4().hex, "account_number": number, "new_limit": new_limit,
              "applied_at": "2026-11-05T10:00:00+00:00", "replayed": False}
        self.ops[key] = op
        self.limits[number] = new_limit
        self.applied += 1
        if self.drop_response_next:
            self.drop_response_next -= 1
            raise httpx.ReadTimeout("response lost", request=request)
        return httpx.Response(200, json=op)

    def client(self) -> BankClient:
        return BankClient(base_url="http://bank", timeout=1, transport=httpx.MockTransport(self.handler))


@pytest.fixture
def bank() -> FakeBank:
    return FakeBank()


@pytest.fixture
async def worker(bank):
    async def _run(rounds: int = 1, force_due: bool = True) -> None:
        for _ in range(rounds):
            if force_due:  # ignore backoff delays in tests (only for ACTIVATE jobs; EXPIRE keeps its date)
                async with sessionmaker()() as s:
                    await s.execute(text("UPDATE outbox_jobs SET run_at = now() WHERE status='PENDING' AND kind='ACTIVATE'"))
                    await s.commit()
            await run_due_jobs(sessionmaker(), bank.client())
    return _run


class Api:
    def __init__(self, http: httpx.AsyncClient):
        self.http = http

    async def call(self, user: str, method: str, url: str, *, version: int | None = None, key: str | None = None, **kw):
        headers = {"Authorization": f"Bearer {token(user)}"}
        if version is not None:
            headers["If-Match"] = str(version)
        if key:
            headers["Idempotency-Key"] = key
        return await self.http.request(method, f"/api/v1{url}", headers=headers, **kw)

    # -- workflow helpers --------------------------------------------------
    async def draft(self, user: str, amount=25_000, days=3, reason="Achat d'un véhicule d'occasion"):
        r = await self.call(user, "POST", "/requests", json={"amount": amount, "duration_days": days, "reason": reason})
        assert r.status_code == 201, r.text
        return r.json()

    async def detail(self, user: str, rid: str):
        r = await self.call(user, "GET", f"/requests/{rid}")
        assert r.status_code == 200, r.text
        return r.json()

    async def submit(self, user: str, rid: str, note: str | None = None, expect: int = 200):
        conf = await self.call(user, "POST", f"/requests/{rid}/confirmations")
        assert conf.status_code == 201, conf.text
        d = await self.detail(user, rid)
        r = await self.call(user, "POST", f"/requests/{rid}/submit", version=d["lock_version"],
                            json={"confirmation_id": conf.json()["confirmation_id"], "client_note": note})
        assert r.status_code == expect, r.text
        return r.json()

    async def decide(self, user: str, rid: str, kind: str, reason="Motif de test", expect: int = 200):
        d = await self.detail(user, rid)
        r = await self.call(user, "POST", f"/requests/{rid}/decisions", version=d["lock_version"], json={"kind": kind, "reason": reason})
        assert r.status_code == expect, r.text
        return r.json()

    async def upload(self, user: str, rid: str):
        d = await self.detail(user, rid)
        r = await self.call(user, "POST", f"/requests/{rid}/documents", version=d["lock_version"],
                            files={"file": ("justificatif.pdf", b"%PDF-1.4 fictif", "application/pdf")})
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
async def api():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield Api(http)
