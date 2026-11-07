"""Back-office client files: the same scoping rules as requests."""


async def names(api, user, view):
    r = await api.call(user, "GET", f"/clients?view={view}")
    assert r.status_code == 200, r.text
    return {c["full_name"] for c in r.json()["items"]}


async def test_advisor_sees_only_own_portfolio(api):
    assert await names(api, "advisor.karim", "advisor") == {"Amine El Amrani", "Sara Chraibi", "Hind Berrada"}
    assert await names(api, "advisor.leila", "advisor") == {"Nabil Ouazzani", "Rania Lahlou"}


async def test_supervisor_sees_clients_of_team_advisors(api):
    # Casablanca team = Karim + Omar
    assert await names(api, "supervisor.nadia", "supervisor") == {"Amine El Amrani", "Sara Chraibi", "Hind Berrada", "Youssef Kettani"}
    assert await names(api, "supervisor.yassine", "supervisor") == {"Nabil Ouazzani", "Rania Lahlou"}


async def test_client_detail_shows_dossier_accounts_and_scoped_requests(api):
    req = await api.draft("client.sara", amount=20_000)
    sara = next(c for c in (await api.call("advisor.karim", "GET", "/clients?view=advisor")).json()["items"] if c["username"] == "client.sara")
    assert sara["dossier_complete"] is False and sara["dossier_note"]
    d = (await api.call("advisor.karim", "GET", f"/clients/{sara['id']}?view=advisor")).json()
    assert d["accounts"][0]["number"] == "MA-0002"
    assert all(r["id"] != req["id"] for r in d["requests"])  # drafts stay private to the client


async def test_supervisor_detail_lists_only_forwarded_requests(api):
    small = await api.draft("client.amine", amount=20_000)
    await api.submit("client.amine", small["id"])
    amine = next(c for c in (await api.call("supervisor.nadia", "GET", "/clients?view=supervisor")).json()["items"] if c["username"] == "client.amine")
    d = (await api.call("supervisor.nadia", "GET", f"/clients/{amine['id']}?view=supervisor")).json()
    assert d["requests"] == [] and d["requests_count"] == 0  # not forwarded to the supervisor


async def test_out_of_scope_or_wrong_role_is_refused(api):
    nabil = next(c for c in (await api.call("advisor.leila", "GET", "/clients?view=advisor")).json()["items"] if c["username"] == "client.nabil")
    assert (await api.call("advisor.karim", "GET", f"/clients/{nabil['id']}?view=advisor")).status_code == 404
    assert (await api.call("client.amine", "GET", "/clients?view=advisor")).status_code == 403
    assert (await api.call("advisor.karim", "GET", "/clients?view=supervisor")).status_code == 403


async def test_filters(api):
    r = (await api.call("advisor.karim", "GET", "/clients?view=advisor&dossier=incomplete")).json()
    assert [c["username"] for c in r["items"]] == ["client.sara"]
    r = (await api.call("advisor.karim", "GET", "/clients?view=advisor&q=hind")).json()
    assert [c["username"] for c in r["items"]] == ["client.hind"]
