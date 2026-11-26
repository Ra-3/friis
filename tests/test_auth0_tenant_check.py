"""`python -m friis.auth check-auth0`: is the Auth0 tenant set up the way FRIIS logs in?

No test reaches Auth0. A stand-in tenant answers as the real one was seen to answer on
Nov 26, 2026 (the statuses, the redirects and the words of each reply are recorded
from it): an application that asks for its secret, a callback that is not listed, an
API that does not exist. The check must name each, and what to change in the dashboard.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx
import pytest

from friis.auth.__main__ import main
from friis.auth.tenant_check import Check, callback_of, check_tenant, report
from friis.settings import get_settings

DOMAIN = "dev-friis-test.us.auth0.com"
CLIENT_ID = "spa-client-id-123"
AUDIENCE = "https://friis-api"
LOCAL = "http://localhost:5173"
CONTAINER = "http://localhost:8080"


@dataclass
class Tenant:
    """A stand-in for Auth0's public endpoints. By default it is ready for FRIIS."""

    single_page: bool = True
    callbacks: set[str] = field(default_factory=lambda: {f"{LOCAL}/"})
    logouts: set[str] = field(default_factory=lambda: {f"{LOCAL}/"})
    apis: set[str] = field(default_factory=lambda: {AUDIENCE})
    issuer: str = f"https://{DOMAIN}/"
    broken: set[str] = field(default_factory=set)  # paths that answer 500
    sign_ups: bool = True  # the application's connections let a visitor create an account
    asked: list[str] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, query = request.url.path, dict(request.url.params)
        self.asked.append(path)
        if path in self.broken:
            return httpx.Response(500, text="Internal Server Error")
        if path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": self.issuer})
        if path == "/.well-known/jwks.json":
            return httpx.Response(200, json={"keys": [{"alg": "RS256", "kid": "k1"}]})
        if path == "/oauth/token":
            if self.single_page:  # a public client: the made-up code is what it refuses
                return httpx.Response(
                    403,
                    json={
                        "error": "invalid_grant",
                        "error_description": "Invalid authorization code",
                    },
                )
            return httpx.Response(
                401, json={"error": "access_denied", "error_description": "Unauthorized"}
            )
        if path == "/authorize":
            if query["client_id"] != CLIENT_ID:
                return httpx.Response(
                    400, text="<h1>Oops!</h1> invalid_request: Unknown client: nope"
                )
            if query["redirect_uri"] not in self.callbacks:
                return httpx.Response(
                    403,
                    text="unauthorized_client: Callback URL mismatch. The provided redirect_uri "
                    "is not in the list of allowed callback URLs.",
                )
            if "audience" in query and query["audience"] not in self.apis:
                said = {
                    "error": "access_denied",
                    "error_description": f"Service not found: {query['audience']}",
                    "state": query["state"],
                }
                return httpx.Response(
                    302, headers={"location": f"{query['redirect_uri']}?{urlencode(said)}"}
                )
            # Asked for its sign-up page, Auth0 shows it where accounts may be created,
            # and its login page where they may not (seen on the owner's tenant, Nov 26).
            page = "signup" if query.get("screen_hint") == "signup" and self.sign_ups else "login"
            return httpx.Response(302, headers={"location": f"/u/{page}?state=hKFo2SBnYWxw"})
        if path == "/v2/logout":
            if query["returnTo"] in self.logouts:
                return httpx.Response(302, headers={"location": query["returnTo"]})
            return httpx.Response(
                400, text="<html>the returnTo is not an allowed logout URL</html>"
            )
        raise AssertionError(f"the check asked for {path}, which Auth0 was not seen to be asked")


def run(
    tenant: Tenant, web: list[str] | None = None, client_id: str = CLIENT_ID
) -> dict[str, Check]:
    checks = check_tenant(DOMAIN, client_id, AUDIENCE, web or [LOCAL], httpx.MockTransport(tenant))
    return {check.name: check for check in checks}


APPLICATION = "The application logs in from a browser, with no secret"
KEYS = "The tenant answers and signs with RS256"
CALLBACK = f"Login may return to {LOCAL}/"
LOGOUT = f"Logout may return to {LOCAL}/"
API = f"An API with the identifier {AUDIENCE} exists"
ORIGINS = "Each address is among the Allowed Web Origins"
ROLE = "A logged-in user has one FRIIS role in the access token"
MANAGER = "A portfolio manager's access token names the manager they are"
SIGN_UP = "A new user can create an account at Auth0"


def test_a_tenant_that_is_ready_passes_what_can_be_read_from_outside():
    found = run(Tenant())
    assert [found[name].ok for name in (KEYS, APPLICATION, CALLBACK, LOGOUT, API)] == [True] * 5
    # Two things only a real login shows: they are named, never passed unseen.
    assert found[ORIGINS].ok is None and LOCAL in found[ORIGINS].fix
    assert found[ROLE].ok is None and "/api/v1/auth/me" in found[ROLE].seen
    # Task 44: which portfolios a portfolio manager reads is a claim too, and no more
    # readable from outside than the role.
    assert found[MANAGER].ok is None and "app_metadata" in found[MANAGER].fix
    assert "FAIL" not in report(list(found.values()))


def test_an_application_made_from_the_nextjs_quickstart_says_what_to_change():
    """The owner's tenant as it stood on Nov 26: a Regular Web Application (it asks for
    its client secret), the quickstart's /auth/callback, a logout address, and no API."""
    tenant = Tenant(single_page=False, callbacks={f"{LOCAL}/auth/callback"}, apis=set())
    found = run(tenant)
    assert found[KEYS].ok is True
    assert found[APPLICATION].ok is False
    assert "asks for a client secret" in found[APPLICATION].seen
    assert "Application Type: Single Page Application" in found[APPLICATION].fix
    assert "never needs the client secret" in found[APPLICATION].fix
    assert found[CALLBACK].ok is False and found[CALLBACK].seen == "Callback URL mismatch"
    assert f"Allowed Callback URLs: add {LOCAL}/" in found[CALLBACK].fix
    assert found[LOGOUT].ok is True
    # Auth0 says whether an API exists only once it accepts the callback.
    assert found[API].ok is None and "not checked" in found[API].seen

    said = report(list(found.values()))
    assert f"FAIL  {APPLICATION}: it asks for a client secret" in said
    assert f"PASS  {LOGOUT}" in said and f"TODO  {API}" in said
    assert said.count("FAIL") == 2


def test_a_missing_api_is_named_with_its_identifier():
    found = run(Tenant(apis=set()))
    assert found[API].ok is False
    assert found[API].seen == f"Service not found: {AUDIENCE}"
    assert f"Create API. Identifier: {AUDIENCE}" in found[API].fix and "RS256" in found[API].fix


def test_every_address_the_web_client_is_served_at_is_checked():
    """Going live adds addresses: the container's, then the public one. Each must be
    listed at Auth0, letter for letter, with its final slash."""
    assert (
        callback_of("http://localhost:8080")
        == callback_of("http://localhost:8080/")
        == f"{CONTAINER}/"
    )
    tenant = Tenant(callbacks={f"{CONTAINER}/"}, logouts={f"{LOCAL}/"})
    found = run(tenant, [LOCAL, CONTAINER])
    assert found[CALLBACK].ok is False
    assert found[f"Login may return to {CONTAINER}/"].ok is True
    assert found[LOGOUT].ok is True
    refused = found[f"Logout may return to {CONTAINER}/"]
    assert refused.ok is False and f"Allowed Logout URLs: add {CONTAINER}/" in refused.fix
    # The API is asked about through the first address Auth0 accepts.
    assert found[API].ok is True
    assert found[ORIGINS].fix.endswith(f"{LOCAL}, {CONTAINER}")


def test_a_wrong_client_id_is_told_apart_from_a_missing_callback():
    found = run(Tenant(), client_id="not-this-tenants-application")
    assert found[CALLBACK].ok is False
    assert found[CALLBACK].seen == "the tenant has no application with this client ID"
    assert "FRIIS_AUTH0_CLIENT_ID" in found[CALLBACK].fix


def test_a_host_that_is_not_the_tenant_stops_the_check_at_once():
    def nothing_there(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no such host", request=request)

    checks = check_tenant(DOMAIN, CLIENT_ID, AUDIENCE, [LOCAL], httpx.MockTransport(nothing_there))
    assert len(checks) == 1 and checks[0].ok is False
    assert "ConnectError" in checks[0].seen and "FRIIS_AUTH0_DOMAIN" in checks[0].fix

    # Another tenant's host answers, and names itself: FRIIS would refuse its tokens.
    other = Tenant(issuer="https://someone-else.eu.auth0.com/")
    found = run(other)
    assert list(found) == [KEYS] and "names itself" in found[KEYS].seen
    assert other.asked == ["/.well-known/openid-configuration", "/.well-known/jwks.json"]

    # A page that is not Auth0 at all (a captive portal, a typo that resolves).
    def a_web_page(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>Welcome</html>")

    checks = check_tenant(DOMAIN, CLIENT_ID, AUDIENCE, [LOCAL], httpx.MockTransport(a_web_page))
    assert len(checks) == 1 and checks[0].ok is False


def test_an_answer_it_does_not_know_fails_the_check_and_never_raises():
    for path, name in (
        ("/oauth/token", APPLICATION),
        ("/authorize", CALLBACK),
        ("/v2/logout", LOGOUT),
    ):
        found = run(Tenant(broken={path}))
        assert found[name].ok is False and "500" in found[name].seen, path

    # The callback is accepted, and the question about the API gets an answer FRIIS has
    # not seen: it is reported as it came.
    class Changed(Tenant):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if "audience" in request.url.params:
                return httpx.Response(
                    302,
                    headers={
                        "location": f"{LOCAL}/?error=server_error&error_description=Try+later"
                    },
                )
            return super().__call__(request)

    found = run(Changed())
    assert found[API].ok is False and found[API].seen == "unexpected answer: HTTP 302 Try later"


def test_a_tenant_that_stops_answering_part_way_is_reported():
    class Dropping(Tenant):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/oauth/token":
                raise httpx.ReadTimeout("too slow", request=request)
            return super().__call__(request)

    found = run(Dropping())
    assert found[KEYS].ok is True
    assert found["The tenant kept answering"].ok is False
    assert found["The tenant kept answering"].seen == "ReadTimeout"


# ---- The command -------------------------------------------------------------------------


@pytest.fixture
def named(monkeypatch) -> Iterator[None]:
    """FRIIS told which tenant, as .env would: none of the three values is a secret."""
    monkeypatch.setenv("FRIIS_AUTH0_DOMAIN", DOMAIN)
    monkeypatch.setenv("FRIIS_AUTH0_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("FRIIS_AUTH0_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("FRIIS_AUTH_MODE", "header")  # the check works before the switch
    monkeypatch.setenv("FRIIS_CORS_ORIGINS", f'["{LOCAL}"]')
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_the_command_reports_a_ready_tenant_and_says_what_to_switch(named, capsys):
    assert main(["check-auth0"], httpx.MockTransport(Tenant())) == 0
    out = capsys.readouterr().out
    assert f"tenant {DOMAIN}, application {CLIENT_ID}" in out
    assert f"web client at {LOCAL}" in out  # the origins the API allows, by default
    assert "PASS  " + APPLICATION in out
    assert "set FRIIS_AUTH_MODE=auth0 and restart" in out


def test_the_command_fails_while_the_dashboard_needs_a_change(named, capsys):
    tenant = Tenant(single_page=False, callbacks=set(), apis=set())
    code = main(["check-auth0", "--web", LOCAL, "--web", CONTAINER], httpx.MockTransport(tenant))
    out = capsys.readouterr().out
    assert code == 1
    assert f"web client at {LOCAL}, {CONTAINER}" in out
    assert "4 to change in the Auth0 dashboard." in out  # the type, two callbacks, one logout
    assert "Allowed Callback URLs: add http://localhost:8080/" in out


def test_the_command_asks_for_the_tenant_before_it_asks_the_tenant(named, monkeypatch, capsys):
    monkeypatch.setenv("FRIIS_AUTH0_AUDIENCE", "")
    monkeypatch.setenv("FRIIS_AUTH0_CLIENT_ID", "")
    get_settings.cache_clear()
    tenant = Tenant()
    assert main(["check-auth0"], httpx.MockTransport(tenant)) == 2
    assert "set FRIIS_AUTH0_CLIENT_ID, FRIIS_AUTH0_AUDIENCE first" in capsys.readouterr().err
    assert tenant.asked == []  # nothing was sent anywhere


def test_the_check_says_whether_a_new_user_can_create_an_account():
    """New users sign up on Auth0's own page and then wait: FRIIS admits nobody without a
    role, so giving the role is how the owner approves them. Whether Auth0 lets a
    visitor sign up is the tenant's setting, and a browser can see it without logging in."""
    found = run(Tenant())
    assert found[SIGN_UP].ok is True and "sign-up page" in found[SIGN_UP].seen
    closed = run(Tenant(sign_ups=False))
    # Not a failure: an owner may want to create every account themselves.
    assert closed[SIGN_UP].ok is None and "Disable Sign Ups" in closed[SIGN_UP].fix
    assert "FAIL" not in report(list(closed.values()))
    # With no address Auth0 accepts, there is no login page to ask.
    assert SIGN_UP not in run(Tenant(callbacks=set()))
