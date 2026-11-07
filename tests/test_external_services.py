"""The LLM (gpt-5-mini) and Langfuse: what holds now, and what the live tests will prove.

Neither is built yet: the gpt-5-mini client comes in step 11 and tracing with it, so
no key is needed today. The first part runs on every push and proves it: with the
keys missing, or set to dummy values, FRIIS starts, is ready, fails a question closed
to a person (E9), and makes no call off this machine.

The second part holds the live tests as placeholders, skipped and "to be completed",
each saying what it must prove once the code exists. They are marked `external`, so
even then they run only with FRIIS_RUN_EXTERNAL=1 and real keys, never in CI by
default. When step 11 lands, the offline test below changes too: the question path
will call the LLM, and the tests will use recorded responses (record-replay), still
with no network.
"""

import ipaddress
import socket
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from friis.api import examples
from friis.api.app import create_app
from friis.settings import Settings

KEYS = (
    "OPENAI_API_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_BASE_URL",
    "NEON_AI_GATEWAY_TOKEN",
    "NEON_AI_GATEWAY_BASE_URL",
)
DUMMY = {
    "OPENAI_API_KEY": "sk-dummy-not-a-real-key",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-dummy",
    "LANGFUSE_SECRET_KEY": "sk-lf-dummy",
    "LANGFUSE_BASE_URL": "https://cloud.langfuse.com",
    "NEON_AI_GATEWAY_TOKEN": "dummy",
    "NEON_AI_GATEWAY_BASE_URL": "https://gateway.invalid/v1",
}


def _is_local(address: Any) -> bool:
    if not isinstance(address, tuple):
        return True  # a Unix socket path (str or bytes): never off the machine
    host = address[0]  # network addresses are always tuples: (host, port, …)
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False  # a host name: resolving and calling it would leave the machine


@pytest.fixture
def outbound(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Any]]:
    """Every attempt to connect off this machine, refused and recorded."""
    attempts: list[Any] = []
    real_connect = socket.socket.connect

    def guarded(sock: socket.socket, address: Any) -> None:
        if not _is_local(address):
            attempts.append(address)
            raise OSError(f"test blocked an outbound connection to {address!r}")
        real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    yield attempts


def test_the_guard_refuses_a_call_off_the_machine(outbound):
    with pytest.raises(OSError, match="blocked an outbound connection"):
        socket.create_connection(("192.0.2.1", 443), timeout=1)  # TEST-NET-1, never routed
    assert outbound == [("192.0.2.1", 443)]
    assert _is_local(("127.0.0.1", 5432)) and _is_local(("::1", 5432, 0, 0))
    assert _is_local("/tmp/.s.PGSQL.5432") and not _is_local(("api.openai.com", 443))


@pytest.mark.parametrize("keys", ["missing", "dummy values"])
def test_friis_needs_no_llm_or_langfuse_key_and_calls_nothing_outside(
    keys: str, outbound: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    if keys == "dummy values":
        for key, value in DUMMY.items():
            monkeypatch.setenv(key, value)
    with TestClient(create_app(Settings(_env_file=None))) as client:
        ready = client.get("/ready")
        asked = client.post(
            "/api/v1/queries",
            headers={"X-FRIIS-Role": "portfolio_manager"},
            json=next(iter(examples.QUERY_REQUEST.values()))["value"],
        )
    assert ready.status_code == 200 and ready.json()["status"] == "ready"
    assert asked.status_code == 200
    assert asked.json()["escalation"]["triggers"] == ["E9"]  # fails closed to a person
    assert outbound == []  # no LLM call, no trace upload, nothing off this machine


def test_the_llm_settings_name_gpt_5_mini_without_needing_a_key() -> None:
    settings = Settings(_env_file=None)
    assert settings.llm_provider == "openai"
    assert settings.classifier_model == settings.writer_model == "gpt-5-mini-2025-08-07"
    assert not hasattr(settings, "openai_api_key")  # the OpenAI SDK reads it, not FRIIS


# ---- Live tests: to be completed after the implementation ---------------------------------


@pytest.mark.external
@pytest.mark.skip(reason="to be completed in step 11: the gpt-5-mini client")
def test_gpt_5_mini_returns_schema_valid_json_within_its_caps() -> None:
    """Needs OPENAI_API_KEY (or the Neon AI Gateway, once its billing is enabled).

    One real classification call through the FRIIS LLM client:
    - the reply parses into the prompt's JSON schema;
    - it stays within the prompt's max_output_tokens (reasoning tokens included);
    - the pinned snapshot gpt-5-mini-2025-08-07 is the model that answered;
    - token counts and cost are reported for the per-query budget.
    """


@pytest.mark.external
@pytest.mark.skip(reason="to be completed in step 12: the agent graph")
def test_a_real_question_is_answered_with_citations_or_escalated() -> None:
    """Needs OPENAI_API_KEY and a migrated database.

    One golden-set question end to end through POST /api/v1/queries: either a cited
    answer whose numbers all come from tools, or an escalation with a trigger. It must
    never be an uncited answer, and it must stay within the 8-call, $0.05 per-query budget.
    """


@pytest.mark.external
@pytest.mark.skip(reason="to be completed with tracing (steps 11-12): Langfuse")
def test_a_question_leaves_one_trace_in_langfuse() -> None:
    """Needs LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL.

    One question produces one trace, tagged with the request ID, holding a span for
    each agent node that ran, with model, tokens, cost and latency. The question's
    text is stored only if redaction allows it.
    """
