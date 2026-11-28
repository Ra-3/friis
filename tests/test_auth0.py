"""Login with Auth0 (Task 43, FRIIS_AUTH_MODE=auth0): the caller is who a token signed
by the Auth0 tenant says, for this API, with exactly one FRIIS role.

No test reaches Auth0. A key pair made here stands in for the tenant's: tokens are
signed with the private key, and the verifier is handed the public one, as Auth0's
key document (JWKS) would give it.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.auth import InvalidToken
from friis.auth.auth0 import Auth0Verifier, AuthUnavailable, NoRole
from friis.schemas import Role
from friis.settings import Settings

DOMAIN = "friis-test.eu.auth0.com"
ISSUER = f"https://{DOMAIN}/"
AUDIENCE = "https://friis-api"
CLIENT_ID = "spa-client-id-123"
ROLE_CLAIM = "https://friis.example/role"
MANAGER_CLAIM = "https://friis.example/portfolio_manager"
V1 = "/api/v1"

TENANT_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ANOTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class TenantKeys:
    """Stands in for the tenant's key document: the public key for a token it signed."""

    def __init__(self, down: bool = False) -> None:
        self.down, self.asked = down, 0

    def get_signing_key_from_jwt(self, token: str) -> Any:
        self.asked += 1
        if self.down:
            raise jwt.PyJWKClientConnectionError("the tenant did not answer")
        jwt.get_unverified_header(token)  # not a JWT at all: DecodeError, as the real one
        return type("SigningKey", (), {"key": TENANT_KEY.public_key()})()


def token(key: Any = TENANT_KEY, algorithm: str = "RS256", **changes: Any) -> str:
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "sub": "auth0|6650a1b2c3",
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=10),
        ROLE_CLAIM: "risk_manager",
    } | changes
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm=algorithm)


def verifier(keys: Any = None) -> Auth0Verifier:
    return Auth0Verifier(DOMAIN, AUDIENCE, ROLE_CLAIM, keys or TenantKeys())


# ---- The token ------------------------------------------------------------------------


def test_a_tenant_token_for_this_api_names_the_user_and_their_one_role():
    caller = verifier().read(token())
    assert (caller.user_id, caller.role, caller.email) == (
        "auth0|6650a1b2c3",
        Role.RISK_MANAGER,
        None,
    )
    # An Action may write the roles as a list: one FRIIS role among other roles is fine.
    assert verifier().read(token(**{ROLE_CLAIM: ["cio", "billing-admin"]})).role == Role.CIO


@pytest.mark.parametrize(
    ("forged", "why"),
    [
        (lambda: token(key=ANOTHER_KEY), "signed by someone else"),
        (lambda: token(aud="https://another-api"), "issued for another API"),
        (lambda: token(iss="https://evil.example/"), "issued by another tenant"),
        (lambda: token(exp=datetime.now(UTC) - timedelta(minutes=1)), "expired"),
        (lambda: token(sub=None), "names no user"),
        (lambda: token(key="guessed-secret-" + "x" * 32, algorithm="HS256"), "wrong algorithm"),
        (lambda: "not.a.token", "not a JWT"),
        (lambda: "", "empty"),
    ],
)
def test_a_token_that_is_forged_stale_or_for_someone_else_is_refused(forged, why):
    with pytest.raises(InvalidToken):
        verifier().read(forged())


@pytest.mark.parametrize(
    ("roles", "why"),
    [
        # The Action is not deployed, not in the post-login flow, or writes another name.
        (None, f"carries no {ROLE_CLAIM} claim, so Auth0's post-login Action did not add it"),
        # The Action ran, and the user has no role at Auth0.
        ("", "is empty, so no role is assigned to this user at Auth0"),
        ([], "is empty, so no role is assigned to this user at Auth0"),
        # A role with another name: the display name, another case, another product's.
        ("admin", 'names "admin", and FRIIS knows portfolio_manager, risk_manager,'),
        (["billing-admin"], 'names "billing-admin", and FRIIS knows'),
        (["Risk Manager", "CIO"], 'names "Risk Manager" and "CIO", and FRIIS knows'),
        # Not names at all: an Action that writes something else under the claim.
        (7, 'names "7", and FRIIS knows'),
        ([{"name": "cio"}], "names \"{'name': 'cio'}\", and FRIIS knows"),
        (["risk_manager", "cio"], "has 2 FRIIS roles (cio and risk_manager), and FRIIS never"),
    ],
    ids=[
        "no claim",
        "empty",
        "empty list",
        "unknown role",
        "no FRIIS role",
        "display names",
        "a number",
        "objects",
        "two FRIIS roles",
    ],
)
def test_a_login_without_exactly_one_friis_role_is_not_let_in_and_is_told_why(roles, why):
    """Fail closed: FRIIS never guesses a role, and never picks one of two. The refusal
    names which of the four it is, because each is put right in another place at Auth0."""
    with pytest.raises(NoRole) as refused:
        verifier().read(token(**{ROLE_CLAIM: roles}))
    assert why in str(refused.value)
    # Only a login with no role at all is waiting for approval: the others are mistakes.
    assert refused.value.awaiting_approval == (roles in ("", []))


def test_a_refusal_quotes_a_few_short_names_however_many_the_token_carries():
    many = [f"team-{n}-" + "x" * 60 for n in range(9)]
    with pytest.raises(NoRole) as refused:
        verifier().read(token(**{ROLE_CLAIM: many}))
    said = str(refused.value)
    assert '"team-0-' + "x" * 33 + '…"' in said and "and 5 more" in said
    assert "team-4" not in said and len(said) < 500


def test_an_auth0_token_names_the_manager_in_a_claim_of_its_own():
    """Task 44 (D12): the Auth0 Action writes the manager's name from the user's
    app_metadata into a second claim. A reviewer's token carries none."""
    as_manager = token(**{ROLE_CLAIM: "portfolio_manager", MANAGER_CLAIM: " Rahul Kapoor "})
    caller = verifier().read(as_manager)
    assert (caller.role, caller.manages) == (Role.PORTFOLIO_MANAGER, "Rahul Kapoor")
    assert verifier().read(token()).manages is None
    # Not a plain name: no manager, so this portfolio manager reads no portfolio's rows.
    unclear = token(**{ROLE_CLAIM: "portfolio_manager", MANAGER_CLAIM: ["A", "B"]})
    assert verifier().read(unclear).manages is None
    # The claim's name is a setting, like the role's.
    renamed = Auth0Verifier(
        DOMAIN, AUDIENCE, ROLE_CLAIM, TenantKeys(), manager_claim="https://x.example/pm"
    )
    assert renamed.read(as_manager).manages is None
    moved = token(**{ROLE_CLAIM: "portfolio_manager", "https://x.example/pm": "Neha Iyer"})
    assert renamed.read(moved).manages == "Neha Iyer"


def test_when_the_tenants_keys_cannot_be_read_no_token_is_trusted():
    with pytest.raises(AuthUnavailable):
        verifier(TenantKeys(down=True)).read(token())


def test_the_issuer_and_the_keys_address_come_from_the_domain_and_nothing_is_fetched_yet():
    real = Auth0Verifier(DOMAIN, AUDIENCE, ROLE_CLAIM)  # builds the real key client
    assert real.issuer == ISSUER
    assert real._keys.uri == f"{ISSUER}.well-known/jwks.json"


# ---- Settings -------------------------------------------------------------------------


def test_auth0_mode_refuses_to_start_half_configured():
    with pytest.raises(ValueError, match="FRIIS_AUTH0_DOMAIN, FRIIS_AUTH0_AUDIENCE"):
        Settings(_env_file=None, auth_mode="auth0", auth0_client_id=CLIENT_ID)
    with pytest.raises(ValueError, match="host only"):
        Settings(
            _env_file=None,
            auth_mode="auth0",
            auth0_domain=f"https://{DOMAIN}/",  # a URL, not the host
            auth0_audience=AUDIENCE,
            auth0_client_id=CLIENT_ID,
        )


# ---- In the API -----------------------------------------------------------------------


@pytest.fixture
def client() -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,
        auth_mode="auth0",
        auth0_domain=DOMAIN,
        auth0_audience=AUDIENCE,
        auth0_client_id=CLIENT_ID,
    )
    app = create_app(settings)
    app.state.auth0 = verifier()  # the same verifier, with the stand-in tenant's keys
    with TestClient(app) as c:
        yield c


def bearer(**changes: Any) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(**changes)}"}


def test_the_web_client_learns_where_to_log_in_before_anyone_has(client):
    found = client.get(f"{V1}/auth/config")
    assert found.status_code == 200
    assert found.json() == {
        "mode": "auth0",
        "auth0": {"domain": DOMAIN, "client_id": CLIENT_ID, "audience": AUDIENCE},
        "approval": "dashboard",  # the owner gives a role at Auth0, unless ADR-016 is on
    }
    off = client.post(f"{V1}/auth/token", json={"email": "a@example.com", "password": "x" * 12})
    assert off.status_code == 501 and "Auth0" in off.json()["detail"]


def test_without_a_token_nothing_secured_answers_and_the_role_header_is_ignored(client):
    for headers in ({}, {"X-FRIIS-Role": "cio"}):
        refused = client.get(f"{V1}/escalations", headers=headers)
        assert refused.status_code == 401
        assert refused.headers["WWW-Authenticate"] == "Bearer"
    assert client.get(f"{V1}/auth/me").status_code == 401
    assert client.get("/health").status_code == 200  # probes stay open


def test_the_role_comes_from_the_token_and_the_service_says_who_it_sees(client):
    me = client.get(f"{V1}/auth/me", headers=bearer())
    assert me.json() == {
        "role": "risk_manager",
        "user_id": "auth0|6650a1b2c3",
        "email": None,
        "manages": None,
        "protected": False,  # a role given at Auth0 is no visitor's (ADR-016)
    }
    # A portfolio manager's token names the manager they are (Task 44).
    pm = bearer(**{ROLE_CLAIM: "portfolio_manager", MANAGER_CLAIM: "Rahul Kapoor"})
    assert client.get(f"{V1}/auth/me", headers=pm).json()["manages"] == "Rahul Kapoor"
    assert client.get(f"{V1}/escalations", headers=bearer()).status_code == 200
    as_pm = bearer(**{ROLE_CLAIM: "portfolio_manager"})
    # A portfolio manager's token, with a header claiming more: the token decides.
    assert (
        client.get(f"{V1}/escalations", headers=as_pm | {"X-FRIIS-Role": "cio"}).status_code == 403
    )


def test_a_bad_token_is_401_a_login_with_no_role_403_and_no_keys_503(client):
    stale = bearer(exp=datetime.now(UTC) - timedelta(minutes=1))
    assert client.get(f"{V1}/auth/me", headers=stale).status_code == 401
    no_role = client.get(f"{V1}/auth/me", headers=bearer(**{ROLE_CLAIM: None}))
    assert no_role.status_code == 403 and "no FRIIS role" in no_role.json()["detail"]
    # The answer says what is missing: here, the claim the Action writes.
    assert f"carries no {ROLE_CLAIM} claim" in no_role.json()["detail"]
    two = client.get(f"{V1}/auth/me", headers=bearer(**{ROLE_CLAIM: ["cio", "risk_manager"]}))
    assert two.status_code == 403 and "has 2 FRIIS roles" in two.json()["detail"]
    # Someone who has just signed up has no role yet: the same 403, named as waiting for
    # approval, so a page can say so in its own words. The other refusals are an
    # administrator's to put right, and carry no such name.
    new_user = client.get(f"{V1}/auth/me", headers=bearer(**{ROLE_CLAIM: []}))
    assert new_user.status_code == 403
    assert new_user.json()["type"] == "urn:friis:problem:awaiting-approval"
    assert "no role is assigned to this user at Auth0" in new_user.json()["detail"]
    assert no_role.json()["type"] == two.json()["type"] == "about:blank"
    client.app.state.auth0 = verifier(TenantKeys(down=True))
    down = client.get(f"{V1}/auth/me", headers=bearer())
    assert down.status_code == 503 and "identity provider" in down.json()["detail"]


def test_a_thread_belongs_to_the_auth0_user_who_started_it(client):
    """F42 with Auth0: the owner is the token's subject, an opaque ID FRIIS only stores."""
    mine = bearer(sub="auth0|owner", **{ROLE_CLAIM: "portfolio_manager"})
    other = bearer(sub="google-oauth2|someone-else", **{ROLE_CLAIM: "portfolio_manager"})
    ask = {"question": "What is a Tier 4 asset?", "thread_id": "auth0-thread-1"}
    assert client.post(f"{V1}/queries", json=ask, headers=mine).status_code == 200
    assert client.get(f"{V1}/threads/auth0-thread-1", headers=mine).status_code == 200
    assert client.get(f"{V1}/threads/auth0-thread-1", headers=other).status_code == 404
    assert client.post(f"{V1}/queries", json=ask, headers=other).status_code == 403  # not theirs
    assert (
        client.get(f"{V1}/threads/auth0-thread-1", headers=bearer()).status_code == 200
    )  # a reviewer


def test_a_browser_may_send_the_login_token_across_origins(client):
    """The web client is on another origin: its preflight must allow Authorization."""
    preflight = client.options(
        f"{V1}/queries",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert preflight.status_code == 200
    assert "authorization" in preflight.headers["access-control-allow-headers"].lower()
