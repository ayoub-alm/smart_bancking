"""Scenario 4 - concurrency and idempotency (double click, network retry, two actors)."""

import asyncio

from sqlalchemy import func, select

from app.db.models import LimitRequest
from app.db.session import sessionmaker


async def count_open() -> int:
    async with sessionmaker()() as s:
        return (
            await s.execute(select(func.count()).select_from(LimitRequest).where(LimitRequest.status.in_(["SUBMITTED", "APPROVED", "ACTIVE"])))
        ).scalar_one()


async def test_two_concurrent_submissions_create_one_open_request(api):
    req = await api.draft("client.amine")
    conf1 = (await api.call("client.amine", "POST", f"/requests/{req['id']}/confirmations")).json()
    conf2 = (await api.call("client.amine", "POST", f"/requests/{req['id']}/confirmations")).json()
    d = await api.detail("client.amine", req["id"])
    results = await asyncio.gather(*[
        api.call("client.amine", "POST", f"/requests/{req['id']}/submit", version=d["lock_version"], key=f"submit-key-{i}",
                 json={"confirmation_id": c["confirmation_id"]})
        for i, c in enumerate([conf1, conf2])
    ])
    codes = sorted(r.status_code for r in results)
    assert codes == [200, 409], [r.text for r in results]
    assert await count_open() == 1


async def test_second_request_refused_while_one_is_open(api):
    """A new draft is allowed, but it cannot be submitted while another request is open on the account."""
    first = await api.draft("client.amine")
    await api.submit("client.amine", first["id"])
    second = await api.call("client.amine", "POST", "/requests", json={"amount": 15_000, "duration_days": 2, "reason": "Autre besoin"})
    assert second.status_code == 201
    r = await api.call("client.amine", "POST", f"/requests/{second.json()['id']}/confirmations")
    assert r.status_code == 422 and "OPEN_REQUEST_EXISTS" in {e["code"] for e in r.json()["errors"]}


async def test_double_click_with_same_idempotency_key_replays(api):
    req = await api.draft("client.amine")
    conf = (await api.call("client.amine", "POST", f"/requests/{req['id']}/confirmations")).json()
    d = await api.detail("client.amine", req["id"])
    call = lambda: api.call(  # noqa: E731
        "client.amine", "POST", f"/requests/{req['id']}/submit", version=d["lock_version"], key="same-click-123",
        json={"confirmation_id": conf["confirmation_id"]},
    )
    r1, r2 = await asyncio.gather(call(), call())
    assert r1.status_code == r2.status_code == 200, (r1.text, r2.text)
    assert r1.json() == r2.json()
    r3 = await call()  # later network retry
    assert r3.status_code == 200 and r3.json()["reference"] == r1.json()["reference"]
    assert await count_open() == 1


async def test_draft_creation_idempotent(api):
    body = {"amount": 20_000, "duration_days": 2, "reason": "Voyage professionnel"}
    r1 = await api.call("client.amine", "POST", "/requests", key="draft-key-1", json=body)
    r2 = await api.call("client.amine", "POST", "/requests", key="draft-key-1", json=body)
    assert r1.status_code == r2.status_code == 201 and r1.json()["id"] == r2.json()["id"]
    r3 = await api.call("client.amine", "POST", "/requests", key="draft-key-1", json=body | {"amount": 21_000})
    assert r3.status_code == 422 and r3.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


async def test_two_decisions_on_same_version_one_wins(api):
    req = await api.draft("client.amine")
    await api.submit("client.amine", req["id"])
    d = await api.detail("advisor.karim", req["id"])
    approve, reject = await asyncio.gather(
        api.call("advisor.karim", "POST", f"/requests/{req['id']}/decisions", version=d["lock_version"], json={"kind": "APPROVE", "reason": "Dossier conforme"}),
        api.call("advisor.karim", "POST", f"/requests/{req['id']}/decisions", version=d["lock_version"], json={"kind": "REJECT", "reason": "Refus motivé"}),
    )
    assert sorted([approve.status_code, reject.status_code]) == [200, 409]
    final = await api.detail("advisor.karim", req["id"])
    assert len(final["decisions"]) == 1 and final["status"] in ("APPROVED", "REJECTED")
