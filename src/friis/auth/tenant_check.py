"""Is the Auth0 tenant set up the way FRIIS logs in? (`python -m friis.auth check-auth0`)

FRIIS logs a user in from the browser: Authorization Code with PKCE (ADR-011). The web
client is static files, so nothing can keep a secret, and none exists: no client secret,
no session secret. The API then checks the access token's signature, issuer, audience
and role claim (auth0.py).

For that to work the tenant must have five things, and each can be read from outside
with the requests a browser would make, without logging in:

1. the tenant answers at `FRIIS_AUTH0_DOMAIN` and signs with RS256;
2. the application exchanges a code without a secret (its type is Single Page
   Application). One made-up code is sent, which must fail: how it fails says the type;
3. the web client's address is an allowed callback, for every address it is served at;
4. the same address is an allowed logout address;
5. an API with FRIIS's identifier (the audience) exists.

Two things cannot be read from outside, and the report says so: that the address is
among the application's Allowed Web Origins (it keeps a login across a reload), and
that a logged-in user has a FRIIS role in the access token. Only a real login shows them.

Nothing here is a secret, and nothing is kept: every check asks the tenant again.
"""

from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import httpx

TIMEOUT_S = 10
# Any PKCE challenge will do: no login is completed, so its verifier is never used.
CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool | None  # None: could not be checked yet
    seen: str  # what the tenant answered
    fix: str = ""  # what to do in the Auth0 dashboard, when it is not ok


def callback_of(web: str) -> str:
    """The one address Auth0 returns a login to: the site's root, with its slash
    (frontend/src/auth.ts). Auth0 compares callback addresses letter for letter."""
    return web.rstrip("/") + "/"


def _authorize(
    client: httpx.Client,
    domain: str,
    client_id: str,
    callback: str,
    audience: str | None,
    screen: str | None = None,
) -> httpx.Response:
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": callback,
        "scope": "openid profile email",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
        "state": "friis-check",
    }
    if audience:
        params["audience"] = audience
    if screen:
        params["screen_hint"] = screen  # "signup": Auth0's sign-up page, not its login page
    return client.get(f"https://{domain}/authorize", params=params)


def _to_login_page(reply: httpx.Response) -> bool:
    """Auth0 accepted the request: it sends the browser on to its own login page."""
    return reply.status_code == 302 and urlsplit(reply.headers.get("location", "")).path.startswith(
        ("/u/login", "/login")
    )


def check_keys(client: httpx.Client, domain: str) -> Check:
    name = "The tenant answers and signs with RS256"
    fix = "FRIIS_AUTH0_DOMAIN is the tenant's host only, e.g. dev-abc123.us.auth0.com"
    try:
        said = client.get(f"https://{domain}/.well-known/openid-configuration").json()
        keys = client.get(f"https://{domain}/.well-known/jwks.json").json()["keys"]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return Check(name, False, f"no usable answer from {domain} ({type(exc).__name__})", fix)
    issuer = said.get("issuer")
    if issuer != f"https://{domain}/":
        return Check(name, False, f"it names itself {issuer!r}, not https://{domain}/", fix)
    signing = sum(1 for key in keys if key.get("alg") == "RS256")
    return Check(name, signing > 0, f"issuer {issuer}, {signing} RS256 signing keys")


def check_application(client: httpx.Client, domain: str, client_id: str, web: str) -> Check:
    """A browser cannot hold a secret, so the application must exchange a code without
    one. A made-up code is refused either way; the refusal says which kind it is."""
    name = "The application logs in from a browser, with no secret"
    reply = client.post(
        f"https://{domain}/oauth/token",
        json={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": "friis-check-not-a-code",
            "code_verifier": VERIFIER,
            "redirect_uri": callback_of(web),
        },
    )
    try:
        error = reply.json().get("error")
    except ValueError:
        error = None
    if reply.status_code == 403 and error == "invalid_grant":
        return Check(name, True, "it refused the made-up code and asked for no secret")
    if reply.status_code == 401:
        return Check(
            name,
            False,
            "it asks for a client secret before it looks at the code",
            "Applications > Applications > (the application) > Settings > Application Type: "
            "Single Page Application, then Save. FRIIS never needs the client secret",
        )
    return Check(
        name,
        False,
        f"unexpected answer: HTTP {reply.status_code} {error or ''}".rstrip(),
        "Application Type: Single Page Application; under Advanced Settings > Grant Types, "
        "Authorization Code must be ticked",
    )


def check_callback(client: httpx.Client, domain: str, client_id: str, web: str) -> Check:
    callback = callback_of(web)
    name = f"Login may return to {callback}"
    reply = _authorize(client, domain, client_id, callback, None)
    if _to_login_page(reply):
        return Check(name, True, "Auth0 accepts it and shows its login page")
    if "Unknown client" in reply.text:
        return Check(
            name,
            False,
            "the tenant has no application with this client ID",
            "FRIIS_AUTH0_CLIENT_ID is the application's Client ID (its Settings page)",
        )
    if "Callback URL mismatch" in reply.text:
        return Check(
            name,
            False,
            "Callback URL mismatch",
            f"Application > Settings > Allowed Callback URLs: add {callback} (with its "
            "final slash; a comma separates addresses)",
        )
    return Check(name, False, f"unexpected answer: HTTP {reply.status_code}")


def check_sign_up(client: httpx.Client, domain: str, client_id: str, callback: str) -> Check:
    """Whether a visitor can create an account. Asked for its sign-up page, Auth0 shows
    it where one of the application's connections lets accounts be created, and its
    login page where none does. Either is a working tenant: with sign-up off, the owner
    creates every account in the dashboard."""
    name = "A new user can create an account at Auth0"
    reply = _authorize(client, domain, client_id, callback, None, screen="signup")
    where = urlsplit(reply.headers.get("location", "")).path
    if reply.status_code == 302 and where.startswith("/u/signup"):
        return Check(
            name,
            True,
            "Auth0 shows its sign-up page. A new account has no FRIIS role, so FRIIS keeps it "
            "waiting until a role is given: User Management > Users > (the user) > Roles",
        )
    return Check(
        name,
        None,
        "sign-up is off: only accounts created in the Auth0 dashboard can log in",
        "to let people register: Authentication > Database > Username-Password-Authentication "
        "> Disable Sign Ups: off. Each new account then waits for a role",
    )


def check_logout(client: httpx.Client, domain: str, client_id: str, web: str) -> Check:
    back = callback_of(web)
    name = f"Logout may return to {back}"
    reply = client.get(
        f"https://{domain}/v2/logout", params={"client_id": client_id, "returnTo": back}
    )
    if reply.status_code == 302:
        return Check(name, True, "Auth0 sends the browser back there")
    return Check(
        name,
        False,
        f"refused (HTTP {reply.status_code})",
        f"Application > Settings > Allowed Logout URLs: add {back}",
    )


def check_audience(
    client: httpx.Client, domain: str, client_id: str, audience: str, callback: str | None
) -> Check:
    name = f"An API with the identifier {audience} exists"
    if callback is None:
        return Check(name, None, "not checked: Auth0 answers this only for an allowed callback")
    reply = _authorize(client, domain, client_id, callback, audience)
    if _to_login_page(reply):
        return Check(name, True, "Auth0 accepts the audience")
    why = parse_qs(urlsplit(reply.headers.get("location", "")).query).get("error_description", [""])
    if why[0].startswith("Service not found"):
        return Check(
            name,
            False,
            why[0],
            f"Applications > APIs > Create API. Identifier: {audience} (it cannot be changed "
            "later). Signing Algorithm: RS256",
        )
    return Check(name, False, f"unexpected answer: HTTP {reply.status_code} {why[0]}".rstrip())


def check_tenant(
    domain: str,
    client_id: str,
    audience: str,
    web: list[str],
    transport: httpx.BaseTransport | None = None,
) -> list[Check]:
    """Every check, in the order the dashboard is set up. `web` is each address the web
    client is served at (http://localhost:5173, the container's, the live one)."""
    with httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, transport=transport) as client:
        keys = check_keys(client, domain)
        if not keys.ok:
            return [keys]  # nothing else can be asked of a tenant that does not answer
        try:
            checks = [keys, check_application(client, domain, client_id, web[0])]
            allowed: str | None = None
            for address in web:
                came_back = check_callback(client, domain, client_id, address)
                checks += [came_back, check_logout(client, domain, client_id, address)]
                if came_back.ok and allowed is None:
                    allowed = callback_of(address)
            checks.append(check_audience(client, domain, client_id, audience, allowed))
            if allowed is not None:
                checks.append(check_sign_up(client, domain, client_id, allowed))
        except httpx.HTTPError as exc:
            checks = [keys, Check("The tenant kept answering", False, type(exc).__name__)]
    return [
        *checks,
        Check(
            "Each address is among the Allowed Web Origins",
            None,
            "not readable from outside: without it a login is lost on reload",
            "Application > Settings > Allowed Web Origins: "
            + ", ".join(address.rstrip("/") for address in web),
        ),
        Check(
            "A logged-in user has one FRIIS role in the access token",
            None,
            "not readable from outside: log in through the web client, which shows what "
            "GET /api/v1/auth/me answers: the role, or what the token lacks",
            "deploy/README.md, 'Login with Auth0', steps 3 and 4: the four roles, and the "
            "Action that writes the role claim",
        ),
        Check(
            "A portfolio manager's access token names the manager they are",
            None,
            "not readable from outside: GET /api/v1/auth/me answers `manages`, and without "
            "it a portfolio manager reads no portfolio's rows",
            "deploy/README.md, 'Login with Auth0', step 4: the user's app_metadata holds "
            '"portfolio_manager", their name as the data has it, and the Action writes it',
        ),
    ]


def report(checks: list[Check]) -> str:
    lines = []
    for check in checks:
        mark = {True: "PASS", False: "FAIL", None: "TODO"}[check.ok]
        lines.append(f"{mark}  {check.name}: {check.seen}")
        if check.fix and not check.ok:
            lines.append(f"      {check.fix}")
    return "\n".join(lines)
