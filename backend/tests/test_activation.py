"""Scenario 5 - bank failure, lost response, retries without double activation."""

from sqlalchemy import update

from app.core.config import get_settings
from app.db.models import OutboxJob
from app.db.session import sessionmaker


async def approved_request(api, user="client.amine", amount=25_000):
    req = await api.draft(user, amount=amount)
    await api.submit(user, req["id"])
    await api.decide("advisor.karim", req["id"], "APPROVE", "Dossier conforme")
    return req


async def test_bank_failure_then_successful_retry(api, worker, bank):
    req = await approved_request(api)
    bank.fail_next = 1
    await worker()
    d = await api.detail("client.amine", req["id"])
    assert d["status"] == "APPROVED" and d["activation_state"] == "RETRY_SCHEDULED"
    assert d["attempts"][-1]["outcome"] == "FAILED" and d["current_limit"] == 10_000
    await worker()
    d = await api.detail("client.amine", req["id"])
    assert d["status"] == "ACTIVE" and bank.applied == 1


async def test_lost_response_is_recovered_without_reapplying(api, worker, bank):
    req = await approved_request(api)
    bank.drop_response_next = 1
    await worker()
    d = await api.detail("client.amine", req["id"])
    assert d["status"] == "APPROVED" and d["attempts"][-1]["outcome"] == "UNKNOWN"  # exact state: we do not know yet
    assert bank.applied == 1  # ...but the bank did apply it
    await worker()
    d = await api.detail("client.amine", req["id"])
    assert d["status"] == "ACTIVE" and bank.applied == 1  # same idempotency key: recovered, not re-applied
    assert len({a["bank_operation_id"] for a in d["attempts"] if a["bank_operation_id"]}) == 1


async def test_retries_exhausted_then_manual_retry(api, worker, bank):
    req = await approved_request(api)
    bank.fail_next = get_settings().activation_max_attempts
    await worker(rounds=get_settings().activation_max_attempts)
    d = await api.detail("advisor.karim", req["id"])
    assert d["activation_state"] == "FAILED_NEEDS_RETRY" and "RETRY_ACTIVATION" in d["allowed_actions"]
    r = await api.call("advisor.karim", "POST", f"/requests/{req['id']}/activation/retry", version=d["lock_version"])
    assert r.status_code == 200, r.text
    await worker()
    assert (await api.detail("client.amine", req["id"]))["status"] == "ACTIVE" and bank.applied == 1


async def test_job_executed_twice_does_not_double_activate(api, worker, bank):
    req = await approved_request(api)
    await worker()
    # simulate a crashed worker whose job is replayed after success
    async with sessionmaker()() as s:
        await s.execute(update(OutboxJob).where(OutboxJob.kind == "ACTIVATE").values(status="PENDING"))
        await s.commit()
    await worker()
    d = await api.detail("client.amine", req["id"])
    assert d["status"] == "ACTIVE" and bank.applied == 1 and len([a for a in d["attempts"] if a["kind"] == "ACTIVATE"]) == 1


async def test_cancelled_request_is_never_activated(api, worker, bank):
    req = await api.draft("client.amine")
    await api.submit("client.amine", req["id"])
    d = await api.detail("client.amine", req["id"])
    await api.call("client.amine", "POST", f"/requests/{req['id']}/cancel", version=d["lock_version"], json={})
    await worker()
    assert bank.applied == 0
