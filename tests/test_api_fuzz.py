"""API fuzzing: requests generated from the OpenAPI contract, every response checked.

Schemathesis reads /openapi.json and sends valid and invalid requests to every
operation. Each response must: not be a 500, use a documented status code and
content type, match its documented schema and carry its documented headers.
Depth: 25 requests per operation, 500 with FRIIS_TEST_DEPTH=deep (tests/conftest.py).
"""

import os

import pytest
import schemathesis
from hypothesis import HealthCheck, settings

from friis.api.app import create_app

pytestmark = pytest.mark.fuzz

FUZZ_EXAMPLES = 500 if os.environ.get("FRIIS_TEST_DEPTH") == "deep" else 25

# The operations feed runs until the client leaves, so a generated reviewer role would
# hang the run; tests/test_streams.py covers it instead.
# Endpoints still to be completed answer 501 by design; tests/test_api.py covers them.
schema = (
    schemathesis.openapi.from_asgi("/openapi.json", create_app())
    .exclude(path="/api/v1/ops/stream")
    .exclude(tag="to be completed")
    # Login answers 501 in header mode (the default here) by design: login is off, and a
    # fuzzer counts every 5xx as a server error. tests/test_auth.py covers JWT mode.
    .exclude(operation_id="issueToken")
    # Approval by email is off here too, and its three calls answer 501 by design.
    # tests/test_access.py fuzzes them with it switched on.
    .exclude(path_regex="/access-requests")
    # Uploads are off here as well (ADR-018): the three calls that change a document
    # answer 501 by design. tests/test_documents_api.py fuzzes them switched on.
    .exclude(operation_id_regex="^(upload|share|remove)Document$")
)


@schema.parametrize()
@settings(
    max_examples=FUZZ_EXAMPLES,
    deadline=None,
    suppress_health_check=list(HealthCheck),
)
def test_every_operation_honours_its_contract(case: schemathesis.Case) -> None:
    case.call_and_validate()
