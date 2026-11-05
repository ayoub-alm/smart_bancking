"""Fictional demo data. User ids are the fixed Keycloak ids from keycloak/realm-export.json."""

import uuid

TEAM_CASA = uuid.UUID("7e000000-0000-4000-8000-00000000000a")
TEAM_RABAT = uuid.UUID("7e000000-0000-4000-8000-00000000000b")

TEAMS = [(TEAM_CASA, "Agence Casablanca"), (TEAM_RABAT, "Agence Rabat")]


def uid(n: int) -> uuid.UUID:
    return uuid.UUID(f"a1000000-0000-4000-8000-{n:012d}")


# username, id, full name, team
STAFF = [
    ("advisor.karim", uid(101), "Karim Alaoui (conseiller)", TEAM_CASA),
    ("advisor.leila", uid(102), "Leila Bennani (conseillère)", TEAM_RABAT),
    ("supervisor.nadia", uid(201), "Nadia Tazi (superviseure)", TEAM_CASA),
    ("supervisor.yassine", uid(202), "Yassine Idrissi (superviseur)", TEAM_RABAT),
    ("multi.omar", uid(301), "Omar Fassi (conseiller + superviseur)", TEAM_CASA),
]

# username, id, full name, advisor id, dossier complete, note, account number
CLIENTS = [
    ("client.amine", uid(1), "Amine El Amrani", uid(101), True, None, "MA-0001"),
    ("client.sara", uid(2), "Sara Chraibi", uid(101), False, "Pièce d'identité expirée (fictif)", "MA-0002"),
    ("client.hind", uid(3), "Hind Berrada", uid(101), True, None, "MA-0003"),
    ("client.youssef", uid(4), "Youssef Kettani", uid(301), True, None, "MA-0004"),
    ("client.nabil", uid(5), "Nabil Ouazzani", uid(102), True, None, "MA-0005"),
    ("client.rania", uid(6), "Rania Lahlou", uid(102), True, None, "MA-0006"),
]
