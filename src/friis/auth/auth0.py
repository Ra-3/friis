"""Login with Auth0 (Tracker Task 43, FRIIS_AUTH_MODE=auth0).

The user logs in at Auth0 (its Universal Login page), never at FRIIS. The web client
gets an access token for FRIIS's API and sends it as `Authorization: Bearer <token>`.
On every request FRIIS checks, with no call to Auth0:

- the signature, RS256, against the tenant's public keys;
- the issuer: this tenant, `https://<domain>/`;
- the audience: this API's identifier, so a token issued for another API is refused;
- that it has not expired;
- the user's FRIIS role, in a custom claim that an Auth0 Action writes from the role
  the administrator gave the user in the Auth0 dashboard (deploy/README.md);
- for a portfolio manager, which manager they are: a second claim, written by the same
  Action from the user's `app_metadata`, holding the name the data gives their
  portfolios. Without it they read no portfolio's rows (Task 44).

FRIIS stores no account and no password in this mode: Auth0 holds them. A thread's owner
is the token's subject (`sub`), an opaque ID.

One thing is kept in memory, and only this: Auth0's public signing keys, for ten
minutes. They are public, they change only when the tenant rotates them, and reading
them on every request would add a network round trip to each and run into Auth0's rate
limit. The token itself is verified on every request; no verdict is kept.
"""

from typing import Any

import jwt

from friis.access import PROTECTED_ROLE
from friis.auth import Caller, InvalidToken, manager_name
from friis.schemas import Role

ALGORITHM = "RS256"  # Auth0's default: signed with its private key, checked with the public one
KEYS_KEPT_S = 600
KEYS_TIMEOUT_S = 5


class AuthUnavailable(Exception):
    """Auth0's keys could not be read, so no token can be checked right now."""


class NoRole(Exception):
    """A valid login whose user has no FRIIS role, or more than one.

    Its text is for the person on the login screen: which of four things is wrong, each
    put right in another place at Auth0. `awaiting_approval` marks the one that is no
    mistake: someone has an account (they signed up at Auth0, or were created there)
    and nobody has given it a role yet. Giving the role is how an administrator
    approves a new user, so a page tells that person to wait, not that something broke.
    """

    def __init__(self, said: str, awaiting_approval: bool = False) -> None:
        super().__init__(said)
        self.awaiting_approval = awaiting_approval


FRIIS_ROLES = [role.value for role in Role]
# A fifth name a token may carry (ADR-016): the role of a visitor, which Auth0's Action
# writes when FRIIS has let the account in. It is read as the role beside it, in a
# protected view. An image older than this line does not know the name and refuses the
# login, so a way back to an older image never turns a visitor into a full CIO.
PROTECTED_ROLES = {PROTECTED_ROLE: Role.CIO}
NAMES_QUOTED = 4  # of the role names a token carries, how many a refusal repeats
NAME_SHOWN = 40  # and how much of each


def _listed(names: list[str]) -> str:
    """`a`, `a and b`, `a, b and c`."""
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def _quoted(names: list[Any]) -> str:
    """The names a token carries, as a refusal repeats them: a few, and each cut short."""
    shown = [
        f'"{text}"' if len(text) <= NAME_SHOWN else f'"{text[:NAME_SHOWN]}…"'
        for text in map(str, names[:NAMES_QUOTED])
    ]
    more = len(names) - len(shown)
    return _listed(shown) + (f" and {more} more" if more else "")


# The claim an Auth0 Action writes the manager's name into (FRIIS_AUTH0_MANAGER_CLAIM).
MANAGER_CLAIM = "https://friis.example/portfolio_manager"


class Auth0Verifier:
    def __init__(
        self,
        domain: str,
        audience: str,
        role_claim: str,
        keys: Any = None,
        manager_claim: str = MANAGER_CLAIM,
    ) -> None:
        self.issuer = f"https://{domain}/"
        self.audience = audience
        self.role_claim = role_claim
        self.manager_claim = manager_claim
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
        # Which portfolios a portfolio manager reads: the name the Action wrote from
        # the user's app_metadata (Task 44). Anything but a plain name is no name.
        manages = manager_name(claims.get(self.manager_claim))
        role, protected = self._role(claims)
        return Caller(role, str(claims["sub"]), manages=manages, protected=protected)

    def _role(self, claims: dict[str, Any]) -> tuple[Role, bool]:
        """Exactly one FRIIS role, or none at all: two would leave FRIIS to choose.
        With it, whether the login is a protected view (a visitor's role, ADR-016).

        The claim is one name or a list of names; a list may hold other products' roles
        beside FRIIS's one. A refusal says what the token carried, because the four
        causes look the same from the login screen and each has its own remedy.
        """
        found = claims.get(self.role_claim)
        if found is None:
            raise NoRole(
                f"This login has no FRIIS role: its token carries no {self.role_claim} "
                "claim, so Auth0's post-login Action did not add it. Ask an administrator "
                "to deploy that Action and add it to the post-login trigger."
            )
        names = found if isinstance(found, list) else [found]
        names = [name for name in names if name != ""]
        if not names:
            raise NoRole(
                "This login has no FRIIS role: the role claim in its token is empty, so "
                "no role is assigned to this user at Auth0. Ask an administrator to "
                "assign exactly one.",
                awaiting_approval=True,
            )
        known = (*FRIIS_ROLES, *PROTECTED_ROLES)
        roles = sorted({name for name in names if isinstance(name, str) and name in known})
        if not roles:
            raise NoRole(
                f"This login has no FRIIS role: its token names {_quoted(names)}, and FRIIS "
                f"knows {_listed(FRIIS_ROLES)}. Ask an administrator to assign exactly one "
                "of those, spelled so."
            )
        if len(roles) > 1:
            raise NoRole(
                f"This login has {len(roles)} FRIIS roles ({_listed(roles)}), and FRIIS "
                "never picks one. Ask an administrator to leave exactly one."
            )
        if roles[0] in PROTECTED_ROLES:
            return PROTECTED_ROLES[roles[0]], True
        return Role(roles[0]), False
