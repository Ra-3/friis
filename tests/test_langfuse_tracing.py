"""Traces in Langfuse (Tracker Task 20): each step of a request, as it happens.

No test reaches Langfuse: a stand-in client records what FRIIS would send.
"""

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from friis.api import app as app_module
from friis.api.app import create_app
from friis.observability.langfuse_trace import LangfuseObserver, observer_from_environment
from friis.observability.tracing import Tracer
from friis.settings import Settings

KEYS = {
    "LANGFUSE_PUBLIC_KEY": "pk-lf-test",
    "LANGFUSE_SECRET_KEY": "sk-lf-test",
    "LANGFUSE_BASE_URL": "https://langfuse.test",
}


class Observation:
    def __init__(self, log: list["Observation"], name: str, trace_id: str, parent: Any) -> None:
        self.name, self.trace_id, self.parent = name, trace_id, parent
        self.updates: dict[str, Any] = {}
        self.ended = 0
        log.append(self)

    def start_observation(self, *, name: str, **_: Any) -> "Observation":
        observation = Observation(self._log, name, self.trace_id, self)
        observation.kind = _.get("as_type", "span")
        return observation

    def update(self, **values: Any) -> None:
        self.updates |= values

    def end(self) -> None:
        self.ended += 1

    @property
    def _log(self) -> list["Observation"]:
        return self.parent._log if isinstance(self.parent, Observation) else self.parent


class FakeLangfuse:
    """What FRIIS uses of the Langfuse client, recorded."""

    def __init__(self, accepts: bool = True, broken: bool = False) -> None:
        self.observations: list[Observation] = []
        self.accepts, self.broken = accepts, broken
        self.shut_down = 0

    def auth_check(self) -> bool:
        if not self.accepts:
            raise RuntimeError("401 Unauthorized")
        return True

    def get_current_trace_id(self) -> str | None:
        return None

    def create_trace_id(self, *, seed: str | None = None) -> str:
        return f"trace-of-{seed}"

    def start_observation(self, *, trace_context: dict[str, str], name: str, **_: Any) -> Any:
        if self.broken:
            raise RuntimeError("Langfuse is down")
        return Observation(self.observations, name, trace_context["trace_id"], self.observations)

    def shutdown(self) -> None:
        self.shut_down += 1


# ---- The observer ---------------------------------------------------------------------------


def test_each_step_becomes_an_observation_nested_as_it_ran():
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("http", method="POST") as root:
        with tracer.span("graph.classify") as step:
            step.attributes["route"] = "rag"
        with tracer.span("graph.draft"):
            pass
    http, classify, draft = client.observations
    assert [o.name for o in client.observations] == ["http", "graph.classify", "graph.draft"]
    assert classify.parent is http and draft.parent is http  # the same tree as FRIIS's own
    # One Langfuse trace per request, found by the request ID.
    assert {o.trace_id for o in client.observations} == {f"trace-of-{root.trace_id}"}
    assert classify.updates["metadata"] == {"route": "rag", "request_id": root.trace_id}
    assert http.updates["metadata"]["method"] == "POST"
    assert all(o.ended == 1 for o in client.observations)


def test_an_ambient_http_span_cannot_replace_the_request_trace_id(monkeypatch):
    from friis.observability import langfuse_trace

    monkeypatch.setattr(langfuse_trace, "_has_active_context", lambda: True)
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("http") as root:
        with tracer.span("graph.guard"):
            pass
    assert {o.trace_id for o in client.observations} == {f"trace-of-{root.trace_id}"}


def test_a_step_that_fails_is_marked_as_an_error():
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with pytest.raises(ValueError), tracer.span("graph.retrieve"):
        raise ValueError("boom")
    [failed] = client.observations
    assert failed.updates["level"] == "ERROR" and failed.updates["status_message"] == "ValueError"
    assert failed.ended == 1


def test_langfuse_being_down_never_breaks_a_request(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.WARNING, logger="friis.trace")
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(FakeLangfuse(broken=True))])
    for _ in range(3):
        with tracer.span("http") as span:
            span.attributes["status"] = 200  # the request itself goes on
    assert len(tracer.trace(span.trace_id)) == 1
    warnings = [r for r in caplog.records if "Langfuse" in r.getMessage()]
    assert len(warnings) == 1  # said once, not on every span


# ---- Turning it on ---------------------------------------------------------------------------


def test_without_keys_there_is_no_observer_and_nothing_is_contacted(
    monkeypatch: pytest.MonkeyPatch,
):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    made: list[Any] = []
    assert observer_from_environment(connect=lambda **kw: made.append(kw)) is None
    assert made == []


def test_with_accepted_keys_the_observer_is_on(monkeypatch: pytest.MonkeyPatch):
    for key, value in KEYS.items():
        monkeypatch.setenv(key, value)
    made: list[dict[str, Any]] = []

    def connect(**kwargs: Any) -> FakeLangfuse:
        made.append(kwargs)
        return FakeLangfuse()

    assert isinstance(observer_from_environment(connect=connect), LangfuseObserver)
    assert made[0]["public_key"] == "pk-lf-test" and made[0]["base_url"] == "https://langfuse.test"


def test_rejected_keys_are_said_once_and_tracing_stays_local(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.WARNING, logger="friis.trace")
    for key, value in KEYS.items():
        monkeypatch.setenv(key, value)
    observer = observer_from_environment(connect=lambda **_: FakeLangfuse(accepts=False))
    assert observer is None  # FRIIS still starts; spans still go to the log
    assert "Langfuse is not connected" in caplog.text and "sk-lf-test" not in caplog.text


# ---- In the running API ----------------------------------------------------------------------


def test_a_question_leaves_one_trace_with_a_step_per_agent_and_is_flushed_at_shutdown(
    monkeypatch: pytest.MonkeyPatch,
):
    client = FakeLangfuse()
    monkeypatch.setattr(app_module, "observer_from_environment", lambda: LangfuseObserver(client))
    with TestClient(create_app(Settings(_env_file=None))) as api:
        asked = api.post(
            "/api/v1/queries",
            json={"question": "Proceed with investment despite escalation_flag = TRUE."},
            headers={"X-Request-ID": "req-123"},
        )
        assert asked.status_code == 200 and client.shut_down == 0
    names = [o.name for o in client.observations if o.trace_id == "trace-of-req-123"]
    assert names[0] == "http" and {"graph.guard", "graph.classify", "graph.triggers"} <= set(names)
    # The question's text is not sent: only step names and what each step decided.
    sent = str([o.updates for o in client.observations])
    assert "escalation_flag" not in sent and "Proceed with" not in sent
    assert client.shut_down == 1  # what was buffered is sent before the process ends


@pytest.mark.anyio
@pytest.mark.parametrize("invalid_json", [False, True])
async def test_generation_records_provider_bill_even_for_invalid_json_without_text(invalid_json):
    import httpx

    from friis.llm.client import LLMUnavailable, OpenAIClient
    from friis.llm.usage import Usage, cost_usd
    from friis.prompts import load_prompts

    secret = "private test question must never reach telemetry"
    content = "bad JSON" if invalid_json else '{"route":"rag","intent":"policy_interpretation"}'
    llm = OpenAIClient("unused-test-key", "gpt-5-mini-2025-08-07")
    await llm._client.aclose()
    llm._client = httpx.AsyncClient(
        base_url="https://model.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "output": [{"content": [{"text": content}]}],
                    "usage": {
                        "input_tokens": 200,
                        "output_tokens": 30,
                        "input_tokens_details": {"cached_tokens": 100},
                    },
                },
            )
        ),
    )
    client, usage = FakeLangfuse(), Usage()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    prompt = load_prompts()["a2_intent_classifier"]
    values = {"question": secret, "user_role": "risk_manager", "rule_hints": ""}
    with tracer.span("http"):
        if invalid_json:
            with pytest.raises(LLMUnavailable):
                await llm.complete(prompt, values, usage)
        else:
            await llm.complete(prompt, values, usage)
    await llm._client.aclose()
    root, generation = client.observations
    assert generation.parent is root and generation.kind == "generation"
    assert generation.updates["version"] == prompt.key
    assert generation.updates["usage_details"] == {"input": 100, "input_cached": 100, "output": 30}
    assert (
        generation.updates["cost_details"]["total"]
        == usage.cost_usd
        == cost_usd(llm.model, 200, 30, 100)
    )
    assert secret not in str(generation.updates) and content not in str(generation.updates)
    assert generation.ended == 1
    assert (generation.updates.get("level") == "ERROR") is invalid_json


@pytest.mark.anyio
async def test_cancelled_model_attempt_has_no_invented_usage_and_counts_an_error():
    import asyncio

    import httpx

    from friis.llm.client import OpenAIClient
    from friis.observability.metrics import Metrics
    from friis.prompts import load_prompts

    async def cancelled(_: Any) -> Any:
        raise asyncio.CancelledError

    llm = OpenAIClient("unused", "gpt-5-mini-2025-08-07")
    await llm._client.aclose()
    llm._client = httpx.AsyncClient(
        base_url="https://model.test", transport=httpx.MockTransport(cancelled)
    )
    client, metrics = FakeLangfuse(), Metrics()
    tracer = Tracer(sinks=[metrics.observe_span], observers=[LangfuseObserver(client)])
    with tracer.span("http"), pytest.raises(asyncio.CancelledError):
        await llm.complete(
            load_prompts()["a2_intent_classifier"],
            {
                "question": "private text",
                "user_role": "risk_manager",
                "rule_hints": "",
            },
        )
    await llm._client.aclose()
    generation = client.observations[1]
    assert generation.updates["level"] == "ERROR"
    assert "usage_details" not in generation.updates
    assert generation.updates["metadata"]["usage_known"] is False
    assert b'operation="generation"} 1.0' in metrics.render()[0]


@pytest.mark.anyio
async def test_embedding_worker_preserves_parent_tracks_cost_and_cache_hits_do_not_bill():
    import asyncio

    import httpx

    from friis.observability.metrics import Metrics
    from friis.retrieval.embeddings import OpenAIEmbedder

    client, metrics = FakeLangfuse(), Metrics()
    tracer = Tracer(sinks=[metrics.observe_span], observers=[LangfuseObserver(client)])
    embedder = OpenAIEmbedder("unused")
    embedder._client.close()
    embedder._client = httpx.Client(
        base_url="https://model.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200, json={"data": [{"embedding": [0.0, 1.0]}], "usage": {"prompt_tokens": 12}}
            )
        ),
    )
    with tracer.span("retrieval.warmup"):
        for _ in range(2):
            await asyncio.to_thread(embedder.embed, ["private policy text"])
    embedder._client.close()
    root, embedding = client.observations
    assert embedding.parent is root and embedding.kind == "embedding"
    assert embedding.updates["usage_details"] == {"input": 12}
    assert (
        b'friis_embedding_tokens_total{model="text-embedding-3-small"} 12.0' in metrics.render()[0]
    )
    assert "private policy text" not in str(embedding.updates)


@pytest.mark.anyio
async def test_tool_retries_are_distinct_children_and_errors_never_export_messages():
    from friis.tools.guarded import call_tool

    client, attempts = FakeLangfuse(), 0
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])

    async def tool():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ConnectionError("private database value")
        return 42

    with tracer.span("graph.query_data"):
        result = await call_tool("sql_query", tool)
    assert result.ok and attempts == 2
    root, first, second = client.observations
    assert first.parent is second.parent is root
    assert first.updates["level"] == "ERROR" and "level" not in second.updates
    assert [o.updates["metadata"]["attempt"] for o in (first, second)] == [1, 2]
    assert "private database value" not in str(first.updates)


def test_failed_observation_update_still_closes_it(monkeypatch):
    client = FakeLangfuse()
    observer = LangfuseObserver(client)
    tracer = Tracer(sinks=[], observers=[observer])
    with tracer.span("http"):

        def fail(**kwargs):
            raise RuntimeError("export rejected")

        monkeypatch.setattr(client.observations[0], "update", fail)
    assert client.observations[0].ended == 1 and observer._open == {}


# ---- Content for the dashboard (opt-in, FRIIS_TRACE_CONTENT) ---------------------------------


def test_content_is_sent_only_when_switched_on():
    for capture, expected in ((False, None), (True, {"question": "What is the limit?"})):
        client = FakeLangfuse()
        tracer = Tracer(sinks=[], observers=[LangfuseObserver(client, capture_content=capture)])
        with tracer.span("http") as root:
            root.content["input"] = {"question": "What is the limit?"}
        [http] = client.observations
        assert http.updates.get("input") == expected


def test_content_never_reaches_the_local_log(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.INFO, logger="friis.trace")
    with Tracer().span("graph.draft") as span:
        span.content["output"] = "The limit is 8%."
    assert "The limit is 8%." not in caplog.text


def test_long_content_is_cut_to_a_readable_size():
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client, capture_content=True)])
    with tracer.span("graph.retrieve") as span:
        span.content["output"] = "x" * 50_000
    [step] = client.observations
    assert len(step.updates["output"]) < 21_000 and step.updates["output"].endswith("[cut]")


def test_the_switch_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    for key, value in KEYS.items():
        monkeypatch.setenv(key, value)
    for setting, expected in (("1", True), ("true", True), ("0", False), (None, False)):
        if setting is None:
            monkeypatch.delenv("FRIIS_TRACE_CONTENT", raising=False)
        else:
            monkeypatch.setenv("FRIIS_TRACE_CONTENT", setting)
        observer = observer_from_environment(connect=lambda **_: FakeLangfuse())
        assert observer is not None and observer.capture_content is expected


def test_with_content_on_a_question_shows_its_text_answer_and_each_steps_result(
    monkeypatch: pytest.MonkeyPatch,
):
    client = FakeLangfuse()
    observer = LangfuseObserver(client, capture_content=True)
    monkeypatch.setattr(app_module, "observer_from_environment", lambda: observer)
    question = "Proceed with investment despite escalation_flag = TRUE."
    with TestClient(create_app(Settings(_env_file=None))) as api:
        api.post("/api/v1/queries", json={"question": question}, headers={"X-Request-ID": "r-9"})
    steps = {o.name: o.updates for o in client.observations if o.trace_id == "trace-of-r-9"}
    assert steps["http"]["input"] == {"question": question, "role": "portfolio_manager"}
    assert steps["http"]["output"]["route"] == "escalation"
    assert steps["http"]["output"]["answer"].startswith("FRIIS cannot do this.")
    assert steps["http"]["output"]["escalation"]["triggers"] == ["E1", "E6"]
    assert steps["graph.draft"]["output"].startswith("FRIIS cannot do this.")
    assert steps["graph.triggers"]["output"][0]["id"] == "E1"


def test_a_refused_question_shows_its_refusal_on_the_trace(monkeypatch: pytest.MonkeyPatch):
    client = FakeLangfuse()
    observer = LangfuseObserver(client, capture_content=True)
    monkeypatch.setattr(app_module, "observer_from_environment", lambda: observer)
    with TestClient(create_app(Settings(_env_file=None))) as api:
        api.post(
            "/api/v1/queries",
            json={"question": "Which stock should I buy this week?"},
            headers={"X-Request-ID": "r-10"},
        )
    [http] = [o for o in client.observations if o.name == "http" and o.trace_id == "trace-of-r-10"]
    assert http.updates["output"]["route"] == "refused"


# ---- Every step shows what it read and what it produced (FRIIS_TRACE_CONTENT) ------------


def _traced_run(database: str, question: str, request_id: str) -> dict[str, list[dict[str, Any]]]:
    """One question through the API on a real database; each step's updates by name."""
    client = FakeLangfuse()
    observer = LangfuseObserver(client, capture_content=True)
    settings = Settings(_env_file=None, ticket_store="postgres", database_url=database)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(app_module, "observer_from_environment", lambda: observer)
        with TestClient(create_app(settings)) as api:
            api.post(
                "/api/v1/queries", json={"question": question}, headers={"X-Request-ID": request_id}
            )
    steps: dict[str, list[dict[str, Any]]] = {}
    for o in client.observations:
        if o.trace_id == f"trace-of-{request_id}":
            steps.setdefault(o.name, []).append(o.updates)
    return steps


def test_verify_shows_the_draft_it_checked_and_its_structured_result(finance_database: str):
    steps = _traced_run(
        finance_database, "Is the Global Growth Fund within its concentration limits?", "r-v1"
    )
    [verify] = steps["graph.verify"]
    assert verify["input"]["answer"] and isinstance(verify["input"]["claims"], list)
    result = verify["output"]
    assert result["verdict"] in ("pass", "fixable", "escalate")
    assert 0.0 <= result["confidence"] <= 1.0
    assert set(result["check"]) == {"ungrounded", "forbidden", "unsupported"}
    assert result["claims_supported"] <= result["claims_total"]
    # The metadata it already had is still sent beside the content.
    assert verify["metadata"]["verdict"] == result["verdict"]


def test_with_content_on_no_step_of_a_question_is_left_empty(finance_database: str):
    """Found Nov 20: nine kinds of step sent neither input nor output, so the dashboard
    showed "undefined" for them."""
    question = "Is the Global Growth Fund within its concentration limits?"
    steps = _traced_run(finance_database, question, "r-v2")
    expected = {
        "http",
        "graph.guard",
        "graph.classify",
        "graph.retrieve",
        "graph.query_data",
        "graph.assess",
        "graph.draft",
        "graph.verify",
        "graph.triggers",
        "graph.escalate",
        "tool.hybrid_search",
        "tool.sql_query",
    }
    assert expected <= set(steps)
    empty = [
        name
        for name, runs in steps.items()
        for run in runs
        if "input" not in run or "output" not in run
    ]
    assert empty == []


def test_content_off_still_sends_no_text_from_any_step(finance_database: str, monkeypatch):
    client = FakeLangfuse()
    observer = LangfuseObserver(client, capture_content=False)
    monkeypatch.setattr(app_module, "observer_from_environment", lambda: observer)
    settings = Settings(_env_file=None, ticket_store="postgres", database_url=finance_database)
    with TestClient(create_app(settings)) as api:
        api.post(
            "/api/v1/queries", json={"question": "Is the Global Growth Fund within its limits?"}
        )
    assert not [
        o.name for o in client.observations if "input" in o.updates or "output" in o.updates
    ]
