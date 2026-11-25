"""Login with Auth0 (Tracker Task 43, FRIIS_AUTH_MODE=auth0).

The user logs in at Auth0 (its Universal Login page), never at FRIIS. The web client
gets an access token for FRIIS's API and sends it as `Authorization: Bearer <token>`.
On every request FRIIS checks, with no call to Auth0:

- the signature, RS256, against the tenant's public keys;
- the issuer: this tenant, `https://<domain>/`;
- the audience: this API's identifier, so a token issued for another API is refused;
- that it has not expired;
- the user's FRIIS role, in a custom claim that an Auth0 Action writes from the role
  the administrator gave the user in the Auth0 dashboard (deploy/README.md).

FRIIS stores no account and no password in this mode: Auth0 holds them. A thread's owner
is the token's subject (`sub`), an opaque ID.

One thing is kept in memory, and only this: Auth0's public signing keys, for ten
minutes. They are public, they change only when the tenant rotates them, and reading
them on every request would add a network round trip to each and run into Auth0's rate
limit. The token itself is verified on every request; no verdict is kept.
"""

from typing import Any

import jwt

from friis.auth import Caller, InvalidToken
from friis.schemas import Role

ALGORITHM = "RS256"  # Auth0's default: signed with its private key, checked with the public one
KEYS_KEPT_S = 600
KEYS_TIMEOUT_S = 5


class AuthUnavailable(Exception):
    """Auth0's keys could not be read, so no token can be checked right now."""


class NoRole(Exception):
    """A valid login whose user has no FRIIS role, or more than one."""


class Auth0Verifier:
    def __init__(self, domain: str, audience: str, role_claim: str, keys: Any = None) -> None:
        self.issuer = f"https://{domain}/"
        self.audience = audience
        self.role_claim = role_claim
        # The tenant's public keys (JWKS). Nothing is fetched here: the first token is.
        self._keys = keys or jwt.PyJWKClient(
            f"{self.issuer}.well-known/jwks.json",
            cache_jwk_set=True,
            lifespan=KEYS_KEPT_S,
            timeout=KEYS_TIMEOUT_S,
        )

    def read(self, token: str) -> Caller:
        """Who a token names; raises InvalidToken, NoRole or AuthUnavailable."""
        try:
            # The token's header names the key that signed it (`kid`).
            key = self._keys.get_signing_key_from_jwt(token).key
        except jwt.PyJWKClientConnectionError as exc:
            raise AuthUnavailable(type(exc).__name__) from exc
        except jwt.PyJWTError as exc:  # not a JWT, or signed with a key the tenant lacks
            raise InvalidToken(type(exc).__name__) from exc
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],  # never "none", never an algorithm the token names
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidToken(type(exc).__name__) from exc
        return Caller(self._role(claims), str(claims["sub"]))

    def _role(self, claims: dict[str, Any]) -> Role:
        """Exactly one FRIIS role, or none at all: two would leave FRIIS to choose."""
        found = claims.get(self.role_claim)
        names = [found] if isinstance(found, str) else list(found or [])
        roles = {Role(name) for name in names if name in {role.value for role in Role}}
        if len(roles) != 1:
            raise NoRole(f"{len(roles)} FRIIS roles in the token")
        return roles.pop()
