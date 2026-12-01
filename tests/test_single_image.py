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


def test_an_upload_may_be_as_large_as_the_api_reads_and_only_uploads_are_counted():
    """ADR-018. A question's body is small, and nginx refuses a larger one before the API
    sees it. An uploaded PDF is the one call that may be larger: as large as the API
    itself reads, and no larger. Uploading is limited for each address, and listing the
    documents at the same path is not."""
    from friis.retrieval.upload_reader import MAX_BYTES  # noqa: PLC0415

    assert "client_max_body_size 64k;" in TEMPLATE  # every other call, as before
    upload = re.search(r"location = /api/v1/documents \{(.*?)\n        \}", TEMPLATE, re.DOTALL)
    assert upload is not None, "the upload has no location of its own"
    megabytes = re.search(r"client_max_body_size (\d+)m;", upload.group(1))
    assert megabytes is not None and int(megabytes.group(1)) * 1024 * 1024 == MAX_BYTES
    assert "limit_req zone=uploads" in upload.group(1)
    # The zone counts a POST by its caller, and nothing else: its key is empty for a GET,
    # and nginx does not count a request whose key is empty.
    counted = re.search(r"map \$request_method \$uploader \{(.*?)\}", TEMPLATE, re.DOTALL)
    assert counted is not None
    assert re.findall(r"(\S+)\s+(\S+);", counted.group(1)) == [
        ("default", '""'),
        ("POST", "$binary_remote_addr"),
    ]
    assert "limit_req_zone $uploader zone=uploads:" in TEMPLATE
    # It stands before the API's general location, and the path is the API's own.
    assert TEMPLATE.index("location = /api/v1/documents") < TEMPLATE.index(
        r"location ~ ^/(api/|health$"
    )
    assert "/api/v1/documents" in api_paths()
    assert not limited_location().search("/api/v1/documents")


def test_files_checked_and_ingested_in_one_go_are_never_told_to_slow_down():
    """The page checks each file and then ingests each (ADR-021): two calls a file, one
    after another, from one address. Small files come faster than the rate alone allows
    (worked out on Dec 1: at 6 a minute and a burst of 3 the fifth of five was refused)."""
    from friis.settings import Settings  # noqa: PLC0415

    [rate] = re.findall(r"limit_req_zone \$uploader zone=uploads:10m rate=(\d+)r/m;", TEMPLATE)
    [burst] = re.findall(r"limit_req zone=uploads burst=(\d+) nodelay;", TEMPLATE)
    settings = Settings(_env_file=None)
    calls = 2 * settings.uploads_each
    assert int(burst) + 1 >= calls  # one person's, all at once
    # Every visitor there may be, behind one address. FRIIS reads one file at a time, which
    # takes a second or more, so their calls are spread over as many seconds as there are.
    everybody = settings.visitors_max * calls
    assert int(burst) + int(rate) / 60 * everybody >= everybody


def test_a_file_over_the_limit_is_refused_in_the_apis_own_error_shape():
    """nginx refuses a body larger than it allows before the API sees it, with a page of
    its own. A caller of the API is told in the API's shape instead (RFC 9457), as for 429."""
    assert "error_page 413 = @too_large;" in TEMPLATE
    refusal = TEMPLATE[TEMPLATE.index("location @too_large") :].split("}")[0]
    assert "application/problem+json" in refusal
    assert '"status":413' in refusal and '"title":"Content Too Large"' in refusal
    assert "5 MB" in refusal  # what the limit is, for the one call that can be this large


def test_no_screen_of_the_web_client_is_passed_to_the_api():
    """A screen is a folder of static files. nginx passes a path to the API by how it
    begins, and `/documents/` begins nearly as `/docs` does (ADR-020)."""
    [pattern] = re.findall(r"location ~ (\^/\(api/\|\S+) \{", TEMPLATE)
    to_the_api = re.compile(pattern)
    assert to_the_api.search("/docs") and to_the_api.search("/api/v1/document-changes")
    source = SINGLE.parents[1] / "frontend" / "src" / "screens.ts"
    screens = re.findall(r'href: "(/[a-z]*/?)"', source.read_text())
    assert "/documents/" in screens and len(screens) == 6
    assert [screen for screen in screens if to_the_api.search(screen)] == []
