"""Generate keycloak/realm-export.json from backend/app/seed_data.py (single source of truth for ids).

    python scripts/generate_realm.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import seed_data  # noqa: E402

DEMO_PASSWORD = "Demo123!"  # fictional test credential for local demo users only
SCOPES = ["web-origins", "acr", "profile", "roles", "email", "basic"]
AUDIENCE_MAPPER = {
    "name": "audience-bank-api",
    "protocol": "openid-connect",
    "protocolMapper": "oidc-audience-mapper",
    "config": {"included.client.audience": "bank-api", "access.token.claim": "true", "id.token.claim": "false"},
}


def user(username: str, user_id, full_name: str, roles: list[str]) -> dict:
    first, _, last = full_name.split(" (")[0].partition(" ")
    return {
        "id": str(user_id),
        "username": username,
        "enabled": True,
        "emailVerified": True,
        "firstName": first,
        "lastName": last or first,
        "email": f"{username}@demo.bank.test",
        "credentials": [{"type": "password", "value": DEMO_PASSWORD, "temporary": False}],
        "realmRoles": roles,
        "requiredActions": [],
    }


STAFF_ROLES = {
    "advisor.karim": ["advisor"],
    "advisor.leila": ["advisor"],
    "supervisor.nadia": ["supervisor"],
    "supervisor.yassine": ["supervisor"],
    "multi.omar": ["advisor", "supervisor"],
}

realm = {
    "realm": "bank",
    "enabled": True,
    "displayName": "Banque – Plafond temporaire",
    "sslRequired": "none",
    "registrationAllowed": False,
    "loginWithEmailAllowed": False,
    "bruteForceProtected": True,
    "accessTokenLifespan": 900,
    "ssoSessionIdleTimeout": 3600,
    "internationalizationEnabled": True,
    "supportedLocales": ["fr", "en"],
    "defaultLocale": "fr",
    "roles": {
        "realm": [
            {"name": "client", "description": "Client de la banque"},
            {"name": "advisor", "description": "Conseiller : traite les dossiers de son portefeuille"},
            {"name": "supervisor", "description": "Superviseur : décide des demandes transmises à son équipe"},
        ]
    },
    "clients": [
        {
            "clientId": "bank-web",
            "name": "Application web (Angular)",
            "publicClient": True,
            "standardFlowEnabled": True,
            "directAccessGrantsEnabled": False,
            "implicitFlowEnabled": False,
            "redirectUris": ["http://localhost/*", "http://localhost:4200/*"],
            "webOrigins": ["+"],
            "attributes": {"pkce.code.challenge.method": "S256", "post.logout.redirect.uris": "+"},
            "defaultClientScopes": SCOPES,
            "protocolMappers": [AUDIENCE_MAPPER],
        },
        {
            "clientId": "bank-cli",
            "name": "Scénarios de recette (DEV UNIQUEMENT, password grant)",
            "publicClient": True,
            "standardFlowEnabled": False,
            "directAccessGrantsEnabled": True,
            "defaultClientScopes": SCOPES,
            "protocolMappers": [AUDIENCE_MAPPER],
        },
        {"clientId": "bank-api", "name": "API (audience)", "bearerOnly": True, "publicClient": False},
    ],
    "users": [user(u, i, n, STAFF_ROLES[u]) for u, i, n, _ in seed_data.STAFF]
    + [user(u, i, n, ["client"]) for u, i, n, *_ in seed_data.CLIENTS],
}

out = ROOT / "keycloak" / "realm-export.json"
out.write_text(json.dumps(realm, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"written {out}")
