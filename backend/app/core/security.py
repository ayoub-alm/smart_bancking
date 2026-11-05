"""Keycloak bearer-token verification.

Identity and roles come *only* from a signed access token (never from the request body or the LLM).
JWKS keys are cached in memory so each API replica validates tokens locally (stateless scaling).
"""

import asyncio
import time
import uuid
from dataclasses import dataclass

import httpx
import jwt
from fastapi import Depends, Header

from app.core.config import get_settings
from app.core.errors import DomainError
from app.domain.enums import Role


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    username: str
    roles: frozenset[Role]

    def has(self, role: Role) -> bool:
        return role in self.roles


class JWKSCache:
    def __init__(self) -> None:
        self._keys: dict[str, object] = {}
        self._fetched_at = 0.0
        self._static = False
        self._lock = asyncio.Lock()

    def set_static_keys(self, jwks: dict) -> None:
        """Tests: trust a locally generated key set instead of Keycloak."""
        self._keys = {k["kid"]: jwt.PyJWK(k).key for k in jwks["keys"]}
        self._static = True

    async def get(self, kid: str):
        s = get_settings()
        fresh = time.monotonic() - self._fetched_at < s.jwks_cache_seconds
        if kid in self._keys and (fresh or self._static):
            return self._keys[kid]
        if self._static:
            return None
        async with self._lock:  # refresh once, also handles key rotation (unknown kid)
            async with httpx.AsyncClient(timeout=5) as http:
                resp = await http.get(s.keycloak_jwks_url)
                resp.raise_for_status()
            self._keys = {
                k["kid"]: jwt.PyJWK(k).key for k in resp.json()["keys"] if k.get("use", "sig") == "sig" and k["kty"] == "RSA"
            }
            self._fetched_at = time.monotonic()
        return self._keys.get(kid)


jwks_cache = JWKSCache()

_UNAUTHORIZED = DomainError(401, "UNAUTHENTICATED", "Authentification requise.")


async def decode_token(token: str) -> dict:
    s = get_settings()
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        key = await jwks_cache.get(kid)
        if key is None:
            raise _UNAUTHORIZED
        return jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=s.keycloak_audience,
            issuer=s.keycloak_issuer,
            options={"require": ["exp", "sub", "iss"]},
        )
    except (jwt.PyJWTError, httpx.HTTPError):
        raise _UNAUTHORIZED from None


async def get_principal(authorization: str | None = Header(default=None)) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _UNAUTHORIZED
    claims = await decode_token(authorization.split(" ", 1)[1])
    known = {r.value for r in Role if r != Role.SYSTEM}
    roles = frozenset(Role(r) for r in claims.get("realm_access", {}).get("roles", []) if r in known)
    return Principal(user_id=uuid.UUID(claims["sub"]), username=claims.get("preferred_username", claims["sub"]), roles=roles)


def require_any_role(*roles: Role):
    async def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.roles.intersection(roles):
            raise DomainError(403, "ROLE_NOT_ALLOWED", "Votre rôle ne permet pas cette opération.")
        return principal

    return _dep
