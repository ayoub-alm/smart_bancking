"""End-to-end workflow through the HTTP API (scenarios from the specification, page 6)."""

from sqlalchemy import select

from app.db.models import Account
from app.db.session import sessionmaker


async def account_limit(number: str) -> int:
    async with sessionmaker()() as s:
        return (await s.execute(select(Account.current_limit).where(Account.number == number))).scalar_one()


async def test_scenario_1_25k_three_days_until_expiry(api, worker, bank):
    req = await api.draft("client.amine", amount=25_000, days=3)
    sub = await api.submit("client.amine", req["id"])
    assert sub["status"] == "SUBMITTED" and sub["reference"].startswith("PLF-") and sub["revision"] == 1

    d = await api.decide("advisor.karim", req["id"], "APPROVE", "Revenus réguliers, montant raisonnable")
    assert d["status"] == "APPROVED" and d["activation_state"] == "QUEUED"
    assert await account_limit("MA-0001") == 10_000  # favourable decision != active limit

    await worker()
    d = await api.detail("client.amine", req["id"])
    assert d["status"] == "ACTIVE" and d["current_limit"] == 25_000
    assert d["expires_at"] is not None and d["attempts"][-1]["outcome"] == "SUCCESS"

    r = await api.call("advisor.karim", "POST", f"/requests/{req['id']}/demo/expire-now")
    assert r.status_code == 200, r.text
    await worker(force_due=False)
    d = await api.detail("client.amine", req["id"])
    assert d["status"] == "EXPIRED" and await account_limit("MA-0001") == 10_000
    assert bank.limits["MA-0001"] == 10_000


async def test_scenario_2_60k_document_complement_recommendation_supervisor(api, worker):
    req = await api.draft("client.hind", amount=60_000, days=5, reason="Travaux urgents dans le logement")
    conf = await api.call("client.hind", "POST", f"/requests/{req['id']}/confirmations")
    assert conf.status_code == 422
    assert "DOCUMENT_REQUIRED" in {e["code"] for e in conf.json()["errors"]}  # blocked: not a case to process

    await api.upload("client.hind", req["id"])
    await api.submit("client.hind", req["id"])

    await api.decide("advisor.karim", req["id"], "REQUEST_INFO", "Merci de préciser le devis des travaux")
    d = await api.detail("client.hind", req["id"])
    assert d["status"] == "INFO_REQUESTED"

    # client completes the file (new reason) and resubmits: same reference, revision 2, history kept
    r = await api.call("client.hind", "PATCH", f"/requests/{req['id']}", version=d["lock_version"],
                       json={"reason": "Travaux urgents, devis n°42 joint"})
    assert r.status_code == 200, r.text
    resub = await api.submit("client.hind", req["id"], note="Devis ajouté au dossier")
    assert resub["revision"] == 2 and resub["reference"] == d["reference"]

    await api.decide("advisor.karim", req["id"], "RECOMMEND_APPROVE", "Dossier complet, avis favorable")
    d = await api.decide("supervisor.nadia", req["id"], "APPROVE", "Validé selon la recommandation")
    assert d["status"] == "APPROVED"
    assert [r["revision"] for r in d["revisions"]] == [1, 2]
    assert d["revisions"][0]["reason"] == "Travaux urgents dans le logement"  # earlier version still readable
    assert [x["kind"] for x in d["decisions"]] == ["REQUEST_INFO", "RECOMMEND_APPROVE", "APPROVE"]
    await worker()
    assert (await api.detail("client.hind", req["id"]))["status"] == "ACTIVE"


async def test_scenario_3_cross_client_access_and_advisor_threshold(api):
    other = await api.draft("client.youssef", amount=20_000)
    await api.submit("client.youssef", other["id"])
    # another client, and an advisor outside the portfolio, get a 404 (no existence leak)
    assert (await api.call("client.amine", "GET", f"/requests/{other['id']}")).status_code == 404
    assert (await api.call("advisor.karim", "GET", f"/requests/{other['id']}")).status_code == 404
    lst = await api.call("client.amine", "GET", "/requests")
    assert all(i["id"] != other["id"] for i in lst.json()["items"])

    big = await api.draft("client.hind", amount=45_000)
    await api.submit("client.hind", big["id"])
    r = await api.decide("advisor.karim", big["id"], "APPROVE", "Je valide", expect=403)
    assert r["code"] == "SUPERVISOR_DECISION_REQUIRED"


async def test_separation_of_duties_multi_role_user(api):
    req = await api.draft("client.youssef", amount=40_000)
    await api.submit("client.youssef", req["id"])
    await api.decide("multi.omar", req["id"], "RECOMMEND_APPROVE", "Avis favorable")
    r = await api.decide("multi.omar", req["id"], "APPROVE", "Je valide moi-même", expect=403)
    assert r["code"] == "SEPARATION_OF_DUTIES"
    d = await api.decide("supervisor.nadia", req["id"], "APPROVE", "Dossier conforme")
    assert d["status"] == "APPROVED"


async def test_supervisor_outside_team_cannot_see_request(api):
    req = await api.draft("client.hind", amount=40_000)
    await api.submit("client.hind", req["id"])
    assert (await api.call("supervisor.nadia", "GET", f"/requests/{req['id']}")).status_code == 404  # not forwarded yet
    await api.decide("advisor.karim", req["id"], "RECOMMEND_REJECT", "Revenus insuffisants")
    assert (await api.call("supervisor.yassine", "GET", f"/requests/{req['id']}")).status_code == 404  # other team
    assert (await api.call("supervisor.nadia", "GET", f"/requests/{req['id']}")).status_code == 200


async def test_scenario_6_cancel_then_stale_screen_action_refused(api):
    req = await api.draft("client.rania", amount=15_000)
    await api.submit("client.rania", req["id"])
    stale = await api.detail("advisor.leila", req["id"])  # advisor opens the case
    d = await api.detail("client.rania", req["id"])
    r = await api.call("client.rania", "POST", f"/requests/{req['id']}/cancel", version=d["lock_version"], json={"reason": "Plus besoin"})
    assert r.json()["status"] == "CANCELLED"
    r = await api.call("advisor.leila", "POST", f"/requests/{req['id']}/decisions", version=stale["lock_version"],
                       json={"kind": "APPROVE", "reason": "Dossier conforme"})
    assert r.status_code == 409 and r.json()["code"] == "STALE_VERSION"
    fresh = await api.detail("advisor.leila", req["id"])
    r = await api.call("advisor.leila", "POST", f"/requests/{req['id']}/decisions", version=fresh["lock_version"],
                       json={"kind": "APPROVE", "reason": "Dossier conforme"})
    assert r.status_code == 409 and r.json()["code"] == "INVALID_TRANSITION"  # cancelled can never be approved


async def test_incomplete_dossier_blocks_submission(api):
    req = await api.draft("client.sara")
    r = await api.call("client.sara", "POST", f"/requests/{req['id']}/confirmations")
    assert r.status_code == 422 and "DOSSIER_INCOMPLETE" in {e["code"] for e in r.json()["errors"]}


async def test_decision_requires_reason_and_version(api):
    req = await api.draft("client.amine")
    await api.submit("client.amine", req["id"])
    r = await api.call("advisor.karim", "POST", f"/requests/{req['id']}/decisions", json={"kind": "APPROVE", "reason": "ok ok"})
    assert r.status_code == 428
    d = await api.detail("advisor.karim", req["id"])
    r = await api.call("advisor.karim", "POST", f"/requests/{req['id']}/decisions", version=d["lock_version"], json={"kind": "APPROVE", "reason": " "})
    assert r.status_code == 422


async def test_confirmation_is_bound_to_parameters(api):
    req = await api.draft("client.amine", amount=20_000)
    conf = (await api.call("client.amine", "POST", f"/requests/{req['id']}/confirmations")).json()
    assert conf["params"]["amount"] == 20_000
    d = await api.detail("client.amine", req["id"])
    r = await api.call("client.amine", "PATCH", f"/requests/{req['id']}", version=d["lock_version"], json={"amount": 29_000})
    d = r.json()
    r = await api.call("client.amine", "POST", f"/requests/{req['id']}/submit", version=d["lock_version"],
                       json={"confirmation_id": conf["confirmation_id"]})
    assert r.status_code == 409 and r.json()["code"] == "CONFIRMATION_INVALID"


async def test_unauthenticated_and_forged_tokens_rejected(api):
    r = await api.http.get("/api/v1/requests")
    assert r.status_code == 401
    r = await api.http.get("/api/v1/requests", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401


async def test_audit_trail_records_actor_action_reason(api):
    req = await api.draft("client.amine")
    await api.submit("client.amine", req["id"])
    await api.decide("advisor.karim", req["id"], "REJECT", "Motif : incident de paiement récent")
    d = await api.detail("advisor.karim", req["id"])
    events = [(e["actor"], e["action"], e["revision"]) for e in d["timeline"]]
    assert ("client.amine", "SUBMIT", 1) in events and ("advisor.karim", "REJECT", 1) in events
    assert any(e["reason"] == "Motif : incident de paiement récent" for e in d["timeline"])
