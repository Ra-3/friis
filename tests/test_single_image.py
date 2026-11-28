"""The one-container image's front door (deploy/single): which calls nginx limits.

A question asks the model, which costs money, so on a public address each caller gets so
many a minute (review log F94). These tests hold the nginx template to the API's own
routes: a new path that asks the model must be under the limit, and nothing else is.
The limit itself is tried in a real nginx by hand (deploy/README.md says how).
"""

import re
from pathlib import Path

from friis.api.app import create_app

SINGLE = Path(__file__).resolve().parents[1] / "deploy" / "single"
TEMPLATE = (SINGLE / "nginx.conf.template").read_text()
START = (SINGLE / "start.sh").read_text()


def limited_location() -> re.Pattern[str]:
    """The location whose calls are counted against `zone=asks`."""
    [(pattern, _)] = re.findall(r"location ~ (\S+) \{\s*limit_req zone=(asks)\b", TEMPLATE)
    return re.compile(pattern)


def api_paths() -> set[str]:
    """Every path of the contract under /api/, as the app itself lists them."""
    return {path for path in create_app().openapi()["paths"] if path.startswith("/api/")}


def test_every_call_that_asks_the_model_is_under_the_limit_and_no_other():
    limited = limited_location()
    asks = {path for path in api_paths() if path.startswith("/api/v1/queries")}
    assert asks == {"/api/v1/queries", "/api/v1/queries/stream", "/api/v1/queries/plan"}
    assert all(limited.search(path) for path in asks)
    others = api_paths() - asks
    assert others and not any(limited.search(path) for path in others)
    # It stands before the API's general location: nginx takes the first that matches.
    assert TEMPLATE.index("zone=asks burst") < TEMPLATE.index(r"location ~ ^/(api/|health$")


def test_a_login_is_limited_too_and_a_refusal_is_a_problem_with_a_wait():
    assert re.search(r"location = /api/v1/auth/token \{\s*limit_req zone=logins", TEMPLATE)
    assert "limit_req_status 429;" in TEMPLATE and "error_page 429 = @slow_down;" in TEMPLATE
    refusal = TEMPLATE[TEMPLATE.index("location @slow_down") :]
    assert "application/problem+json" in refusal and "Retry-After 60" in refusal
    assert '"status":429' in refusal and '"title":"Too Many Requests"' in refusal


def test_the_page_behind_an_email_is_limited_and_the_actions_question_is_not():
    """ADR-016. The two calls of the page a button opens get a login's limit. The
    question Auth0's Action asks at login must not: every login arrives from Auth0's few
    addresses, and a limit by address would let a flood of sign-ups shut a visitor out."""
    [(pattern, zone)] = re.findall(
        r"location ~ (\S+access-requests\S+) \{\s*limit_req zone=(\w+)", TEMPLATE
    )
    page = re.compile(pattern)
    assert zone == "logins"
    assert page.search("/api/v1/access-requests/read")
    assert page.search("/api/v1/access-requests/decision")
    assert not page.search("/api/v1/access-requests")
    assert not limited_location().search("/api/v1/access-requests")
    # It stands before the API's general location: nginx takes the first that matches.
    assert TEMPLATE.index(pattern) < TEMPLATE.index(r"location ~ ^/(api/|health$")
    # The three calls are the API's own: a path renamed there fails here.
    assert {f"/api/v1/access-requests{tail}" for tail in ("", "/read", "/decision")} <= api_paths()


def test_the_caller_is_the_last_address_a_private_peer_names():
    """Behind a load balancer every request comes from the balancer. Only a private
    peer's X-Forwarded-For is believed, and not recursively: a caller who writes their
    own header cannot pick the address they are counted under."""
    assert "real_ip_header X-Forwarded-For;" in TEMPLATE
    assert "real_ip_recursive on" not in TEMPLATE
    trusted = re.findall(r"set_real_ip_from (\S+);", TEMPLATE)
    assert "0.0.0.0/0" not in trusted and "10.0.0.0/8" in trusted and "100.64.0.0/10" in trusted


def test_start_fills_in_both_numbers_and_takes_only_a_whole_number():
    assert set(re.findall(r"__[A-Z_]+__", TEMPLATE)) == {"__PORT__", "__ASKS_PER_MINUTE__"}
    assert "s/__PORT__/${PORT}/g" in START and "s/__ASKS_PER_MINUTE__/${asks}/g" in START
    assert 'asks="${FRIIS_ASKS_PER_MINUTE:-120}"' in START
    assert "*[!0-9]*" in START  # anything that is not a number stops the start
