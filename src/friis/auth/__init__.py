"""Users and JWT login (ADR-005 step 6, Tracker Task 43; closes CR-06 and F42).

- A password is stored only as a scrypt hash (the standard library's, RFC 7914) with
  its own random salt and cost; checking it compares in constant time.
- A login returns a short-lived JWT (HS256) naming the user and their role. Every
  request in `FRIIS_AUTH_MODE=jwt` must carry it; the role comes from the token, never
  from a header the caller writes.
- The signing key is `FRIIS_JWT_SECRET`, from the environment only (ADR-005): at least
  32 characters, or the service refuses to start in JWT mode.
"""

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from friis.schemas import Role

# scrypt cost: 2**14 rounds, block size 8, one lane (OWASP's minimum is N=2**17 with
# 8 MiB per hash; 2**14 keeps a login under 0.1 s on a small host). Stored per hash,
# so raising it later still verifies the old hashes.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
ISSUER = "friis"
ALGORITHM = "HS256"
MIN_PASSWORD_CHARS = 12


def hash_password(password: str) -> str:
    """`scrypt$N$r$p$salt$hash`, both in URL-safe base64."""
    if len(password) < MIN_PASSWORD_CHARS:
        raise ValueError(f"a password needs at least {MIN_PASSWORD_CHARS} characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32
    )
    return "$".join(
        ["scrypt", str(SCRYPT_N), str(SCRYPT_R), str(SCRYPT_P), _b64(salt), _b64(digest)]
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.urlsafe_b64decode(digest)
        actual = hashlib.scrypt(
            password.encode(),
            salt=base64.urlsafe_b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)


# Checked when an email is unknown, so a wrong email costs as long as a wrong password
# and the answer time does not tell a caller which emails exist.
DUMMY_HASH = "scrypt$16384$8$1$" + "A" * 22 + "==$" + "A" * 43 + "="


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode()


MANAGER_NAME_CHARS = 120


@dataclass(frozen=True)
class Caller:
    """Who is asking: the role always, the user only once they have logged in."""

    role: Role
    user_id: str | None = None
    email: str | None = None
    # The portfolio manager this login is, by the name the data gives their portfolios
    # (portfolios.portfolio_manager). None: the login names none.
    manages: str | None = None
    # A protected view (ADR-016): a visitor let in through an open seat or the owner's
    # email. They read and ask as their role does, and change nothing.
    protected: bool = False


def manager_name(value: object) -> str | None:
    """A manager's name as a token or a command line gives it, or None when it is not
    one: text, trimmed, not empty, of a length a name has. A list, a number or a blank
    names no manager, and a portfolio manager with no name reads no portfolio's rows."""
    if not isinstance(value, str):
        return None
    name = value.strip()
    return name if 0 < len(name) <= MANAGER_NAME_CHARS else None


@dataclass(frozen=True)
class OwnPortfolios:
    """The limit on a portfolio manager who has logged in (Task 44, the owner's decision
    D12): the rows of the portfolios `manager` manages, and no others. `manager` is None
    when the login names none, and the limit then leaves nothing."""

    manager: str | None


def limit_of(caller: Caller) -> OwnPortfolios | None:
    """The limit a caller's questions run under, or None for no limit.

    Reviewers (risk manager, compliance officer, CIO) read every portfolio: their work
    is across them. With login off (header mode: tests and demos) nobody is known, so
    there is nobody to limit; a thread has no owner there either.
    """
    if caller.role != Role.PORTFOLIO_MANAGER or caller.user_id is None:
        return None
    return OwnPortfolios(caller.manages)


class InvalidToken(Exception):
    """The token is missing, malformed, expired, or not signed with our key."""


def issue_token(
    user_id: str, email: str, role: Role, secret: str, minutes: int, manages: str | None = None
) -> tuple[str, int]:
    """A signed token and how many seconds it lives. `manages` is the portfolio manager
    the user is (users.portfolio_manager), when they are one."""
    now = datetime.now(UTC)
    claims = {
        "iss": ISSUER,
        "sub": user_id,
        "email": email,
        "role": role.value,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "jti": secrets.token_hex(8),
    }
    if manages is not None:
        claims["manages"] = manages
    return jwt.encode(claims, secret, algorithm=ALGORITHM), minutes * 60


def read_token(token: str, secret: str) -> Caller:
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],  # never "none", never an algorithm the token names
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "role", "iss"]},
        )
        return Caller(
            Role(claims["role"]),
            str(claims["sub"]),
            claims.get("email"),
            manager_name(claims.get("manages")),
        )
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise InvalidToken(type(exc).__name__) from exc
