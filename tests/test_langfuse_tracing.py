"""Traces in Langfuse (Tracker Task 20): each step of a request, as it happens.

No test reaches Langfuse: a stand-in client records what FRIIS would send.
"""

import json
import logging
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from friis.api import app as app_module
from friis.api.app import create_app
from friis.observability.langfuse_trace import LangfuseObserver, observer_from_environment
from friis.observability.tracing import Tracer, trace_private
from friis.settings import Settings

KEYS = {
    "LANGFUSE_PUBLIC_KEY": "pk-lf-test",
    "LANGFUSE_SECRET_KEY": "sk-lf-test",
    "LANGFUSE_BASE_URL": "https://langfuse.test",
}


class _Otel:
    def __init__(self, attributes: dict[str, Any]) -> None:
        self._attributes = attributes

    def set_attribute(self, key: str, value: Any) -> None:
        self._attributes[key] = value


class Observation:
    def __init__(
        self, log: list["Observation"], name: str, trace_id: str, parent: Any, kind: str = "span"
    ) -> None:
        self.name, self.trace_id, self.parent, self.kind = name, trace_id, parent, kind
        self.updates: dict[str, Any] = {}
        self.scores: dict[str, float] = {}
        self.held: dict[str, dict[str, Any]] = {}  # score -> the definition it was held to
        self.ended = 0
        # What the SDK keeps as its OpenTelemetry span: attributes set on it directly.
        self.attributes: dict[str, Any] = {}
        self._otel_span = _Otel(self.attributes)
        log.append(self)

    def start_observation(self, *, name: str, as_type: str = "span", **_: Any) -> "Observation":
        return Observation(self._log, name, self.trace_id, self, as_type)

    @property
    def span(self) -> str | None:
        """The name FRIIS logs this step under ("graph.classify"); Langfuse shows another."""
        found: str | None = self.updates.get("metadata", {}).get("span")
        return found

    def update(self, **values: Any) -> None:
        self.updates |= values

    def score_trace(self, *, name: str, value: float, **definition: Any) -> None:
        self.scores[name] = value
        self.held[name] = definition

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

    def start_observation(
        self, *, trace_context: dict[str, str], name: str, as_type: str = "span", **_: Any
    ) -> Any:
        if self.broken:
            raise RuntimeError("Langfuse is down")
        return Observation(
            self.observations, name, trace_context["trace_id"], self.observations, as_type
        )

    def shutdown(self) -> None:
        self.shut_down += 1


# ---- The observer ---------------------------------------------------------------------------


def test_each_step_becomes_an_observation_nested_as_it_ran():
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("http", method="POST") as root:
        with tracer.span("graph.classify", agent="a2_intent_classifier") as step:
            step.attributes["route"] = "rag"
        with tracer.span("graph.draft", agent="a1_supervisor"):
            pass
    http, graph, classify, draft = client.observations
    assert [o.name for o in client.observations] == ["http", "LangGraph", "A2 classify", "A1 draft"]
    # FRIIS's tree, with the run of the graph between the request and its steps.
    assert graph.parent is http and classify.parent is graph and draft.parent is graph
    # One Langfuse trace per request, found by the request ID.
    assert {o.trace_id for o in client.observations} == {f"trace-of-{root.trace_id}"}
    # What the step decided, and the name FRIIS's own log has for it.
    assert classify.updates["metadata"] == {
        "agent": "a2_intent_classifier",
        "route": "rag",
        "request_id": root.trace_id,
        "span": "graph.classify",
    }
    assert [o.span for o in (http, classify, draft)] == ["http", "graph.classify", "graph.draft"]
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


def test_at_start_the_observer_learns_what_langfuse_holds_for_friis(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Asked once, when the process starts: which published skill versions are this code,
    and the definition of each score. A step then links to its skill and a score is
    written against its definition, with no further question to Langfuse."""
    from friis.observability.tracing import trace_scores
    from friis.skills import all_skills, skill_name
    from friis.skills.publish import digest

    caplog.set_level(logging.INFO, logger="friis.trace")
    for key, value in KEYS.items():
        monkeypatch.setenv(key, value)
    skills = all_skills()
    asked: list[str] = []

    def skill(name: str, *, label: str) -> Any:
        asked.append(name)
        files = [SimpleNamespace(path=p, sha256hash=digest(c)) for p, c in skills[name].items()]
        return SimpleNamespace(version=3, labels=[label], files=files)

    def configs(*, page: int, limit: int) -> Any:
        asked.append("score configs")
        held = SimpleNamespace(
            id="cfg-escalated", name="escalated", data_type="BOOLEAN", min_value=None,
            max_value=None, is_archived=False,
        )  # fmt: skip
        return SimpleNamespace(data=[held])

    client = FakeLangfuse()
    client.api = SimpleNamespace(  # type: ignore[attr-defined]
        unstable=SimpleNamespace(skills=SimpleNamespace(get=skill)),
        score_configs=SimpleNamespace(get=configs),
    )
    observer = observer_from_environment(connect=lambda **_: client)
    assert observer is not None
    assert "Steps link to 4 published skills" in caplog.text
    assert "Scores are written against 1 score configs" in caplog.text
    questions = len(asked)
    tracer = Tracer(sinks=[], observers=[observer])
    with tracer.span("http"):
        with tracer.span("graph.retrieve"):
            pass
        trace_scores(escalated=1.0, confidence=0.9)
    http, _graph, retrieve = client.observations
    linked = json.loads(retrieve.attributes["langfuse.observation.skills_available"])
    assert linked == [{"name": skill_name("document_retrieval"), "version": 3}]
    assert http.held == {
        "escalated": {"config_id": "cfg-escalated", "data_type": "BOOLEAN"},
        "confidence": {},
    }
    assert len(asked) == questions  # nothing was asked of Langfuse while tracing


def test_what_langfuse_holds_cannot_be_read_and_tracing_goes_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Langfuse's skills and score configs are a help to the reader of a trace, never a
    condition of sending one: unread, a step links to no skill and a score is a number."""
    from friis.observability.tracing import trace_scores

    caplog.set_level(logging.WARNING, logger="friis.trace")
    for key, value in KEYS.items():
        monkeypatch.setenv(key, value)

    def down(*_: Any, **__: Any) -> Any:
        raise TimeoutError("Langfuse did not answer")

    client = FakeLangfuse()
    client.api = SimpleNamespace(  # type: ignore[attr-defined]
        unstable=SimpleNamespace(skills=SimpleNamespace(get=down)),
        score_configs=SimpleNamespace(get=down),
    )
    observer = observer_from_environment(connect=lambda **_: client)
    assert observer is not None
    assert "skills were not read (TimeoutError)" in caplog.text
    assert "score configs were not read (TimeoutError)" in caplog.text
    tracer = Tracer(sinks=[], observers=[observer])
    with tracer.span("http"):
        with tracer.span("graph.retrieve"):
            pass
        trace_scores(escalated=1.0)
    http, _graph, retrieve = client.observations
    assert retrieve.attributes == {} and http.scores == {"escalated": 1.0}
    assert http.held == {"escalated": {}} and http.ended == 1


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
    observer = LangfuseObserver(client)
    monkeypatch.setattr(app_module, "observer_from_environment", lambda **_: observer)
    with TestClient(create_app(Settings(_env_file=None))) as api:
        asked = api.post(
            "/api/v1/queries",
            json={"question": "Proceed with investment despite escalation_flag = TRUE."},
            headers={"X-Request-ID": "req-123"},
        )
        assert asked.status_code == 200 and client.shut_down == 0
    sent_for_it = [o for o in client.observations if o.trace_id == "trace-of-req-123"]
    spans, names = [o.span for o in sent_for_it], [o.name for o in sent_for_it]
    assert spans[0] == "http" and {"graph.guard", "graph.classify", "graph.triggers"} <= set(spans)
    # The trace opens on the run of the graph, and its first step hangs under it (F84).
    assert names[:2] == ["LangGraph", "guard"] and sent_for_it[1].parent is sent_for_it[0]
    assert sent_for_it[0].kind == "chain" and names.count("LangGraph") == 1
    assert sent_for_it[0].updates["metadata"]["request"] == "POST /api/v1/queries"
    assert {"A2 classify", "A1 draft", "A8 verify", "A7 triggers"} <= set(names)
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
async def test_embedding_worker_preserves_parent_and_every_call_is_a_billed_request():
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
    with tracer.span("http", method="POST"):
        for _ in range(2):
            await asyncio.to_thread(embedder.embed, ["private policy text"])
    embedder._client.close()
    # Nothing is cached: the same text embedded twice is two requests, both counted.
    root, embedding, again = client.observations
    assert embedding.parent is root and embedding.kind == "embedding"
    assert again.parent is root and again.kind == "embedding"
    assert embedding.updates["usage_details"] == {"input": 12}
    assert (
        b'friis_embedding_tokens_total{model="text-embedding-3-small"} 24.0' in metrics.render()[0]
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


def test_a_private_requests_text_is_not_sent_whatever_the_switch_says():
    """ADR-021: what a visitor asks, and what is quoted to them, stays in FRIIS."""
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client, capture_content=True)])
    with tracer.span("http", kind="question") as root:
        trace_private()
        root.content |= {"input": {"question": "What is the cap?"}, "output": {"answer": "12%"}}
        with tracer.span("graph.draft") as step:
            step.attributes["grade"] = "correct"
            step.content["output"] = "The cap is 12%."
    with tracer.span("graph.draft") as another:  # the next request's text is its own matter
        another.content["output"] = "The limit is 8%."
    private = [o for o in client.observations if o.updates.get("output") != "The limit is 8%."]
    assert len(private) == len(client.observations) - 1
    assert all("input" not in o.updates and "output" not in o.updates for o in private)
    # What a step decided is sent as before: it never holds text.
    [draft] = [o for o in private if o.span == "graph.draft"]
    assert draft.updates["metadata"]["grade"] == "correct"


def test_marking_a_request_private_outside_one_does_nothing():
    trace_private()  # no request, no error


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
    monkeypatch.setattr(app_module, "observer_from_environment", lambda **_: observer)
    question = "Proceed with investment despite escalation_flag = TRUE."
    with TestClient(create_app(Settings(_env_file=None))) as api:
        api.post("/api/v1/queries", json={"question": question}, headers={"X-Request-ID": "r-9"})
    sent = [o for o in client.observations if o.trace_id == "trace-of-r-9"]
    steps = {o.span: o.updates for o in sent if o.span}
    # The run of the graph shows what went into it and what came out, as the request does.
    [graph] = [o.updates for o in sent if o.name == "LangGraph"]
    assert graph["input"] == steps["http"]["input"] and graph["output"] == steps["http"]["output"]
    assert steps["http"]["input"] == {"question": question, "role": "portfolio_manager"}
    assert steps["http"]["output"]["route"] == "escalation"
    assert steps["http"]["output"]["answer"].startswith("FRIIS cannot do this.")
    assert steps["http"]["output"]["escalation"]["triggers"] == ["E1", "E6"]
    assert steps["graph.draft"]["output"].startswith("FRIIS cannot do this.")
    assert steps["graph.triggers"]["output"][0]["id"] == "E1"


def test_a_refused_question_shows_its_refusal_on_the_trace(monkeypatch: pytest.MonkeyPatch):
    client = FakeLangfuse()
    observer = LangfuseObserver(client, capture_content=True)
    monkeypatch.setattr(app_module, "observer_from_environment", lambda **_: observer)
    with TestClient(create_app(Settings(_env_file=None))) as api:
        api.post(
            "/api/v1/queries",
            json={"question": "Which stock should I buy this week?"},
            headers={"X-Request-ID": "r-10"},
        )
    [run] = [o for o in client.observations if o.span == "http" and o.trace_id == "trace-of-r-10"]
    assert run.updates["output"]["route"] == "refused"
    # The first row is the run of the graph; the request it arrived as is beside it.
    assert (run.name, run.kind) == ("LangGraph", "chain") and "name" not in run.updates
    assert run.updates["metadata"]["request"] == "POST /api/v1/queries"
    [guard] = [o for o in client.observations if o.span == "graph.guard"]
    assert (guard.name, guard.kind, guard.updates["level"]) == ("guard", "guardrail", "WARNING")


# ---- Every step shows what it read and what it produced (FRIIS_TRACE_CONTENT) ------------


def _traced_run(database: str, question: str, request_id: str) -> dict[str, list[dict[str, Any]]]:
    """One question through the API on a real database; each step's updates, by the name
    FRIIS logs the step under."""
    client = FakeLangfuse()
    observer = LangfuseObserver(client, capture_content=True)
    settings = Settings(_env_file=None, ticket_store="postgres", database_url=database)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(app_module, "observer_from_environment", lambda **_: observer)
        with TestClient(create_app(settings)) as api:
            api.post(
                "/api/v1/queries", json={"question": question}, headers={"X-Request-ID": request_id}
            )
    steps: dict[str, list[dict[str, Any]]] = {}
    for o in client.observations:
        if o.trace_id == f"trace-of-{request_id}":
            steps.setdefault(o.span or o.name, []).append(o.updates)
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
    monkeypatch.setattr(app_module, "observer_from_environment", lambda **_: observer)
    settings = Settings(_env_file=None, ticket_store="postgres", database_url=finance_database)
    with TestClient(create_app(settings)) as api:
        api.post(
            "/api/v1/queries", json={"question": "Is the Global Growth Fund within its limits?"}
        )
    assert not [
        o.name for o in client.observations if "input" in o.updates or "output" in o.updates
    ]


# ---- Filing a trace so it can be found (Nov 24) ----------------------------------------------


class Filed:
    """A stand-in `Filer`: records which observation was labelled with what."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def __call__(self, observation: Any, labels: dict[str, Any]) -> Any:
        from contextlib import nullcontext

        self.calls.append((observation, dict(labels)))
        return nullcontext()


def test_a_probe_is_logged_and_never_becomes_a_trace():
    """A scraper polls /metrics every 15 s: sent as traces, they buried the questions."""
    client, logged = FakeLangfuse(), []
    tracer = Tracer(sinks=[logged.append], observers=[LangfuseObserver(client)])
    with tracer.span("http", method="GET", probe=True), tracer.span("db.check"):
        pass
    assert client.observations == []  # neither the probe nor a step inside it
    assert [s.name for s in logged] == ["db.check", "http"]  # still in FRIIS's own log


def test_a_trace_is_filed_under_its_name_user_session_and_tags_and_graded():
    from friis.observability.tracing import trace_labels, trace_scores

    client, filed = FakeLangfuse(), Filed()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client, filed=filed)])
    with tracer.span("http"):
        with tracer.span("graph.guard"):  # nothing is known yet: nothing to label
            pass
        trace_labels(name="question", user_id="u-1", session_id="thread-9", tags=["role:cio"])
        with tracer.span("graph.classify"):
            trace_labels(tags=["route:rag", "UC-01", "role:cio"])  # a tag is kept once
        trace_scores(confidence=0.93, escalated=0.0)
    http, _graph, _guard, _classify = client.observations
    whole = {
        "trace_name": "question",
        "user_id": "u-1",
        "session_id": "thread-9",
        "tags": ["friis", "role:cio", "route:rag", "UC-01"],
    }
    # Every step says it is FRIIS's, from the first one: the Langfuse project holds
    # other work, and a filter on that tag is FRIIS's traces, steps and scores. A step
    # started once the labels are known also carries who asked and where; the root gets
    # them all at its end, because it started before anyone knew who asked. The trace's
    # name is the root's alone to give: a question's ends with its route, which the
    # first steps cannot know.
    first = {"tags": ["friis"]}
    step = {"user_id": "u-1", "session_id": "thread-9", "tags": ["friis", "role:cio"]}
    assert filed.calls == [(None, first), (None, step), (http, whole)]
    assert http.scores == {"confidence": 0.93, "escalated": 0.0}
    assert http.held == {"confidence": {}, "escalated": {}}  # no definition: plain numbers
    assert http.ended == 1


def test_a_score_is_written_against_its_definition_when_its_value_fits_it():
    """Langfuse holds a score to its score config: a yes/no score is shown as yes or no
    and charted as a true-rate, and a rate has its range. A value that does not fit is
    written as the plain number it always was, never lost to a definition."""
    from friis.observability.langfuse_setup import ScoreLink
    from friis.observability.tracing import trace_scores

    definitions = {
        "confidence": ScoreLink("cfg-confidence", "NUMERIC", 0.0, 1.0),
        "escalated": ScoreLink("cfg-escalated", "BOOLEAN"),
        "verified": ScoreLink("cfg-verified", "BOOLEAN"),
        "human.accuracy": ScoreLink("cfg-human", "CATEGORICAL"),
    }
    client = FakeLangfuse()
    observer = LangfuseObserver(client, scores=definitions)
    tracer = Tracer(sinks=[], observers=[observer])
    with tracer.span("http"):
        trace_scores(confidence=0.93, escalated=1.0, verified=0.5, summarised=1.0)
    [http] = client.observations
    assert http.scores == {"confidence": 0.93, "escalated": 1.0, "verified": 0.5, "summarised": 1.0}
    assert http.held == {
        "confidence": {"config_id": "cfg-confidence", "data_type": "NUMERIC"},
        "escalated": {"config_id": "cfg-escalated", "data_type": "BOOLEAN"},
        "verified": {},  # 0.5 is no yes and no no
        "summarised": {},  # nobody defined it
    }
    assert observer.against("confidence", 1.2) == {}  # outside its range
    assert observer.against("human.accuracy", 1.0) == {}  # a person's to choose, not code's
    # An evaluation grades a finished trace from outside it, against the same definitions.
    sent: list[dict[str, Any]] = []
    client.create_score = lambda **score: sent.append(score)  # type: ignore[attr-defined]
    observer.score("q-1", {"confidence": 0.4, "code.task_success": 1.0, "judge.accuracy": None})
    assert sent == [
        {
            "trace_id": "trace-of-q-1",
            "name": "confidence",
            "value": 0.4,
            "config_id": "cfg-confidence",
            "data_type": "NUMERIC",
        },
        {"trace_id": "trace-of-q-1", "name": "code.task_success", "value": 1.0},
    ]


def test_labels_and_scores_outside_a_trace_do_nothing():
    from friis.observability.tracing import trace_labels, trace_scores

    trace_labels(name="question", tags=["x"])
    trace_scores(confidence=1.0)


def test_a_failed_score_does_not_lose_the_trace(caplog: pytest.LogCaptureFixture):
    from friis.observability.tracing import trace_scores

    class NoScores(FakeLangfuse):
        def start_observation(self, **kw: Any) -> Any:
            observation = super().start_observation(**kw)
            observation.score_trace = lambda **_: (_ for _ in ()).throw(RuntimeError("down"))
            return observation

    client = NoScores()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("http") as span:
        span.attributes["status"] = 200
        trace_scores(confidence=0.5)
    [http] = client.observations
    assert http.updates["metadata"]["status"] == 200 and http.ended == 1


def test_an_evaluation_can_grade_a_finished_trace_by_its_request_id():
    scored: list[dict[str, Any]] = []
    client = FakeLangfuse()
    client.create_score = lambda **kw: scored.append(kw)  # type: ignore[attr-defined]
    LangfuseObserver(client).score("eval-abc", {"code.task_success": 1.0, "code.rows_match": None})
    assert scored == [
        {"trace_id": "trace-of-eval-abc", "name": "code.task_success", "value": 1.0}
    ]  # a check that could not judge the item sends no score


def test_a_question_in_the_api_is_filed_by_role_thread_route_and_outcome(
    monkeypatch: pytest.MonkeyPatch,
):
    client, filed = FakeLangfuse(), Filed()
    observer = LangfuseObserver(client, filed=filed)
    monkeypatch.setattr(app_module, "observer_from_environment", lambda **_: observer)
    with TestClient(create_app(Settings(_env_file=None))) as api:
        api.get("/health")
        api.get("/metrics")
        asked = api.post(
            "/api/v1/queries",
            json={
                "question": "Proceed with investment despite escalation_flag = TRUE.",
                "thread_id": "thread-42",
            },
            headers={"X-Request-ID": "req-777", "X-FRIIS-Role": "risk_manager"},
        )
        assert asked.status_code == 200
    # Only the question is a trace: the two polls are not.
    assert {o.trace_id for o in client.observations} == {"trace-of-req-777"}
    root = client.observations[0]
    [whole] = [labels for observation, labels in filed.calls if observation is root]
    assert whole["trace_name"] == "LangGraph · escalation" and whole["session_id"] == "thread-42"
    assert not [labels for observation, labels in filed.calls if "trace_name" in labels][1:]
    assert whole["user_id"] == "role:risk_manager"
    assert {"role:risk_manager", "route:escalation", "UC-10", "escalated"} <= set(whole["tags"])
    assert root.scores["escalated"] == 1.0 and "confidence" in root.scores


# ---- How a question reads in Langfuse: LangGraph's and LangChain's words (Nov 25, F60) -------


def test_a_question_reads_in_langgraph_and_langchain_words():
    """FRIIS runs its steps on LangGraph and uses none of LangChain's model, tool or
    retriever classes. In Langfuse its own steps carry the names and the types a reader
    of LangChain traces knows, and LangGraph's own identifiers for each node."""
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("http", method="POST") as root:
        with tracer.span("graph.guard", langgraph_node="guard", langgraph_step=1):
            pass
        with tracer.span(
            "graph.classify",
            agent="a2_intent_classifier",
            langgraph_node="classify",
            langgraph_step=2,
        ):
            with tracer.span(
                "llm.complete",
                observation_type="generation",
                version="a2_intent_classifier.v5",
                model="gpt-5-mini",
            ):
                pass
        with tracer.span(
            "graph.retrieve",
            agent="a3_document_retrieval",
            langgraph_node="retrieve",
            langgraph_step=4,
        ):
            with tracer.span(
                "tool.hybrid_search", observation_type="tool", attempt=1, detail="search"
            ):
                with tracer.span(
                    "embedding.batch", observation_type="embedding", model="text-embedding-3-small"
                ):
                    pass
        with tracer.span("graph.verify", agent="a8_answer_verifier"):
            pass
        with tracer.span(
            "graph.escalate", agent="a7_escalation_manager", langgraph_node="triggers"
        ):
            pass
        root.attributes |= {"route": "/api/v1/queries/stream", "status": 200}
    shown = [(o.name, o.kind) for o in client.observations]
    assert shown == [
        ("http", "span"),
        ("LangGraph", "chain"),
        ("guard", "guardrail"),
        ("A2 classify", "agent"),
        ("ChatModel a2_intent_classifier.v5", "generation"),
        ("A3 retrieve", "agent"),
        ("hybrid_search (search)", "retriever"),
        ("Embeddings text-embedding-3-small", "embedding"),
        ("A8 verify", "evaluator"),
        ("A7 escalate", "tool"),
    ]
    http, graph, guard, classify, model, retrieve, search, embedding, verify, escalate = (
        client.observations
    )
    # The request holds the run, the run holds the steps, a step holds what it called.
    assert graph.parent is http and {guard.parent, classify.parent, verify.parent} == {graph}
    assert model.parent is classify and search.parent is retrieve and embedding.parent is search
    # The request says what was asked for, once its route is known.
    assert http.updates["name"] == "POST /api/v1/queries/stream"
    # The run lists its steps in the order they started, and closes before the request.
    assert graph.updates["metadata"] == {
        "request_id": root.trace_id,
        "steps": ["guard", "classify", "retrieve", "verify", "escalate"],
    }
    assert graph.ended == 1
    # A step's model call, search and embedding carry the step's LangGraph identifiers.
    for inside, node, step in (
        (model, "classify", 2),
        (search, "retrieve", 4),
        (embedding, "retrieve", 4),
    ):
        assert inside.updates["metadata"]["langgraph_node"] == node
        assert inside.updates["metadata"]["langgraph_step"] == step
    assert "langgraph_node" not in verify.updates["metadata"]  # none was given: none is invented
    assert escalate.updates["metadata"]["langgraph_node"] == "triggers"  # the node it ran in


@pytest.mark.anyio
async def test_a_tool_call_says_which_use_it_is_and_which_attempt():
    from friis.tools.guarded import call_tool

    client, calls = FakeLangfuse(), 0
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])

    async def query() -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("dropped")
        return 3

    with tracer.span("http"), tracer.span("graph.query_data", agent="a4_portfolio_analytics"):
        await call_tool("sql_query", query, detail="holdings_with_risk")
        await call_tool("web_search", query)
    names = [(o.name, o.kind) for o in client.observations[3:]]
    assert names == [
        ("sql_query (holdings_with_risk) · PostgreSQL", "tool"),
        ("sql_query (holdings_with_risk), attempt 2 · PostgreSQL", "tool"),
        ("web_search", "tool"),
    ]


def test_a_graph_run_outside_a_request_is_shown_the_same_way():
    """An evaluated item has no HTTP request: the item is the run of the graph, and its
    steps hang under it as they do under a question."""
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("evaluation.item", item_id="GQ-001"), tracer.span("graph.guard"):
        pass
    item, guard = client.observations
    assert (item.name, item.kind, guard.name) == ("LangGraph", "chain", "guard")
    assert guard.parent is item and item.span == "evaluation.item"
    assert item.updates["metadata"]["steps"] == ["guard"] and "name" not in item.updates
    assert "request" not in item.updates["metadata"]  # there was none


def test_a_question_opens_on_the_run_and_every_call_names_its_service():
    """Asked for on Nov 26 (F84): "which agent calls which API". The first row of a
    question's trace is the run of the graph, the request is kept beside it, and a call
    that leaves the process ends with the service it went to."""
    from friis.observability.tracing import trace_labels

    client, filed = FakeLangfuse(), Filed()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client, filed=filed)])
    with tracer.span("http", method="POST", kind="question") as root:
        trace_labels(name="question", user_id="role:cio")
        with tracer.span("graph.classify", agent="a2_intent_classifier"):
            with tracer.span(
                "llm.complete",
                observation_type="generation",
                version="a2_intent_classifier.v5",
                model="gpt-5-mini",
                service="azure_openai",
            ):
                pass
            trace_labels(tags=["route:rag"])
        with tracer.span("graph.retrieve", agent="a3_document_retrieval"):
            with tracer.span("tool.hybrid_search", observation_type="tool", detail="search"):
                with tracer.span(
                    "embedding.batch",
                    observation_type="embedding",
                    model="text-embedding-3-small",
                    service="azure_openai",
                ):
                    pass
                with tracer.span("vector.search", observation_type="tool", service="astra-db"):
                    pass
                with tracer.span("keyword.search", observation_type="tool", service="postgresql"):
                    pass
        root.attributes |= {"route": "/api/v1/queries/stream", "status": 200}
    assert [(o.name, o.kind) for o in client.observations] == [
        ("LangGraph", "chain"),
        ("A2 classify", "agent"),
        ("ChatModel a2_intent_classifier.v5 · Azure OpenAI", "generation"),
        ("A3 retrieve", "agent"),
        ("hybrid_search (search)", "retriever"),
        ("Embeddings text-embedding-3-small · Azure OpenAI", "embedding"),
        ("VectorStore search · Astra DB", "retriever"),
        ("keyword search · PostgreSQL", "retriever"),
    ]
    run, classify, model, retrieve, search, embedding, vectors, keywords = client.observations
    # No row between the run and its steps, and each call under the step that made it.
    assert classify.parent is run and retrieve.parent is run and model.parent is classify
    assert {embedding.parent, vectors.parent, keywords.parent} == {search}
    assert run.updates["metadata"]["request"] == "POST /api/v1/queries/stream"
    assert run.updates["metadata"]["steps"] == ["classify", "retrieve"] and run.ended == 1
    # The model call is linked to the prompt version that made it, by name and number.
    assert (model.updates["prompt"].name, model.updates["prompt"].version) == (
        "a2_intent_classifier",
        5,
    )
    assert not model.updates["prompt"].is_fallback and "prompt" not in classify.updates
    # The trace is named by the run and the route it took, once, by its first row.
    named = [(o, labels["trace_name"]) for o, labels in filed.calls if "trace_name" in labels]
    assert named == [(run, "LangGraph · rag")]


def test_the_warm_up_search_at_start_is_no_trace():
    """Each start runs one search to open its connections. It was sent as a trace of its
    own, 24 of them in one day beside the questions (F84)."""
    client, logged = FakeLangfuse(), []
    tracer = Tracer(sinks=[logged.append], observers=[LangfuseObserver(client)])
    with tracer.span("retrieval.warmup", scope="startup"), tracer.span("tool.hybrid_search"):
        pass
    assert client.observations == []
    assert [s.name for s in logged] == ["tool.hybrid_search", "retrieval.warmup"]


@pytest.mark.parametrize(
    ("span", "decided", "level", "line"),
    [
        (
            "graph.guard",
            {"blocked": "prompt_injection"},
            "WARNING",
            "refused by the guard: prompt_injection",
        ),
        (
            "graph.classify",
            {"decided_by": "fail_closed", "route": "escalation"},
            "WARNING",
            "no plan could be made: the question went to a person",
        ),
        ("graph.classify", {"decided_by": "model", "route": "rag"}, None, None),
        ("graph.retrieve", {"grade": "incorrect"}, "WARNING", "the search found no strong clause"),
        (
            "graph.retrieve",
            {"grade": "correct", "withheld": ["FRIIS-DOC-002 §4"]},
            "WARNING",
            "text that gave instructions was withheld",
        ),
        (
            "graph.query_data",
            {"masked": ["risk_description"]},
            "WARNING",
            "text that gave instructions was withheld",
        ),
        ("graph.verify", {"verdict": "fixable"}, "WARNING", "verdict: fixable"),
        ("graph.critique", {"verdict": "dropped"}, "WARNING", "verdict: dropped"),
        # The access rule refusing a question about someone else's portfolio (Task 44).
        (
            "graph.access",
            {"blocked": "not_your_portfolio", "limited_to": 4},
            "WARNING",
            "refused by the guard: not_your_portfolio",
        ),
        # What went as it should says nothing; an escalation has its own tag and score.
        ("graph.guard", {"blocked": None}, None, None),
        ("graph.access", {"blocked": None, "limited_to": 4}, None, None),
        ("graph.retrieve", {"grade": "ambiguous", "withheld": []}, None, None),
        ("graph.verify", {"verdict": "pass"}, None, None),
        ("graph.triggers", {"triggers": ["E8"]}, None, None),
    ],
)
def test_an_outcome_worth_a_second_look_is_a_warning_on_its_step(span, decided, level, line):
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("http"), tracer.span(span) as step:
        step.attributes |= decided
    update = client.observations[-1].updates
    assert (update.get("level"), update.get("status_message")) == (level, line)


@pytest.mark.parametrize(
    ("status", "level"), [(200, None), (403, "WARNING"), (422, "WARNING"), (500, "ERROR")]
)
def test_a_request_that_was_refused_or_failed_is_marked_on_its_trace(status, level):
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("http", method="POST") as root:
        root.attributes |= {"route": "/api/v1/queries", "status": status}
    [http] = client.observations
    assert http.updates.get("level") == level
    assert http.updates.get("status_message") == (f"HTTP {status}" if level else None)


# ---- Which requests are traces: a question, and a reviewer's decision (Nov 25, F59) ---------


def test_a_request_that_is_no_question_is_logged_and_never_becomes_a_trace():
    """The web client loading a page: 17 of the 18 traces of an afternoon, each a lone
    "http", with the one question among them."""
    client, logged = FakeLangfuse(), []
    tracer = Tracer(sinks=[logged.append], observers=[LangfuseObserver(client)])
    with tracer.span("http", method="GET", log_only=True), tracer.span("db.read"):
        pass
    assert client.observations == []
    assert [s.name for s in logged] == ["db.read", "http"]  # still in FRIIS's own log


def test_only_a_question_and_a_decision_reach_the_trace_store(monkeypatch: pytest.MonkeyPatch):
    from friis.observability.langfuse_setup import ScoreLink, score_kinds

    # Langfuse's definition of each score, as FRIIS publishes it (score_kinds).
    published = {
        kind.name: ScoreLink(f"cfg-{kind.name}", kind.data_type, kind.min_value, kind.max_value)
        for kind in score_kinds()
    }
    client, filed = FakeLangfuse(), Filed()
    observer = LangfuseObserver(client, filed=filed, scores=published)
    monkeypatch.setattr(app_module, "observer_from_environment", lambda **_: observer)
    cio, v1 = {"X-FRIIS-Role": "cio"}, "/api/v1"
    with TestClient(create_app(Settings(_env_file=None))) as api:
        # What the web client reads to draw a page, and a tool check: none is a trace.
        assert api.get(f"{v1}/version").status_code == 200
        assert api.get(f"{v1}/policy/escalation-triggers").status_code == 200
        assert api.post(f"{v1}/tools/risk-tier", json={"score": 78}).status_code == 200
        asked = api.post(
            f"{v1}/queries",
            json={
                "question": "Proceed with investment despite escalation_flag = TRUE.",
                "thread_id": "t-7",
            },
            headers={"X-Request-ID": "q-1"},
        )
        ticket = asked.json()["escalation"]["ticket_id"]
        assert api.get(f"{v1}/escalations", headers=cio).status_code == 200  # the queue: no trace
        decided = api.post(
            f"{v1}/escalations/{ticket}/decision",
            json={"outcome": "rejected", "note": "No current assessment."},
            headers=cio | {"X-Request-ID": "d-1"},
        )
        assert decided.status_code == 200
        # FRIIS's own record still has every request, each marked for what it is.
        kept = {root.attributes["route"]: root.attributes for root in api.app.state.tracer.roots()}
    assert {o.trace_id for o in client.observations} == {"trace-of-q-1", "trace-of-d-1"}
    assert kept[f"{v1}/version"]["log_only"] and kept[f"{v1}/tools/risk-tier"]["log_only"]
    assert kept[f"{v1}/escalations"]["log_only"]
    assert "log_only" not in kept[f"{v1}/queries"]
    assert "log_only" not in kept[f"{v1}/escalations/{{ticket_id}}/decision"]
    # The decision is filed like a question: who decided, in which conversation, the
    # ticket's triggers and how it ended. Its note is text, and text was not switched on.
    [decision] = [o for o in client.observations if o.trace_id == "trace-of-d-1"]
    assert decision.updates["name"] == f"POST {v1}/escalations/{{ticket_id}}/decision"
    labels = next(
        labels for observation, labels in reversed(filed.calls) if observation is decision
    )
    assert labels == {
        "trace_name": "decision",
        "user_id": "role:cio",
        "session_id": "t-7",
        "tags": ["friis", "role:cio", "E1", "E6", "outcome:rejected"],
    }
    assert "No current assessment" not in str(decision.updates)
    # Every score the question wrote fits the definition FRIIS publishes for it, so
    # none is written as a plain number: a yes/no score is a BOOLEAN, a rate a NUMERIC.
    question = next(
        o
        for o in client.observations
        if o.trace_id == "trace-of-q-1" and o.parent is not o
        if o.scores
    )
    assert set(question.scores) == {
        "confidence",
        "verified",
        "escalated",
        # the two SLOs one question can be held to
        "slo.answer_ms",
        "slo.latency_met",
        "slo.cost_usd",
        "slo.cost_met",
    }
    assert question.scores["slo.cost_met"] == 1.0 and question.scores["slo.answer_ms"] > 0
    assert {name: held["data_type"] for name, held in question.held.items()} == {
        "confidence": "NUMERIC",
        "verified": "BOOLEAN",
        "escalated": "BOOLEAN",
        "slo.answer_ms": "NUMERIC",
        "slo.latency_met": "BOOLEAN",
        "slo.cost_usd": "NUMERIC",
        "slo.cost_met": "BOOLEAN",
    }


def test_the_access_rule_is_shown_as_a_guardrail_like_the_guard_it_runs_in():
    # Task 44: the access rule is code in the guard node, not an agent.
    from datetime import UTC, datetime

    from friis.observability.langfuse_trace import shown_as
    from friis.observability.tracing import Span

    def span(name: str) -> Span:
        return Span(
            name=name, trace_id="t", span_id="s", parent_id="p", started_at=datetime.now(UTC)
        )

    assert shown_as(span("graph.access")) == ("access", "guardrail")
    assert shown_as(span("graph.guard")) == ("guard", "guardrail")


def test_the_judges_call_is_shown_as_an_evaluator_with_its_prompt():
    """In an experiment the judge model's call is a step of the item's trace (Nov 26):
    its scores were in Langfuse, and nothing showed what it had read or cost."""
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("evaluation.judge", item_id="GQ-001"):
        with tracer.span(
            "llm.complete",
            observation_type="generation",
            version="eval_judge.v1",
            model="gpt-5-mini",
            service="azure_openai",
        ):
            pass
    judge, model = client.observations
    assert (judge.name, judge.kind) == ("LLM judge", "evaluator") and model.parent is judge
    assert model.name == "ChatModel eval_judge.v1 · Azure OpenAI"
    assert (model.updates["prompt"].name, model.updates["prompt"].version) == ("eval_judge", 1)


def test_the_planner_and_each_specialist_point_at_their_published_skills():
    """Langfuse's skills are FRIIS's specialists (Nov 26). The planner's steps say which
    skills they could choose from, a specialist's step says which skill it is, and a
    step that is neither says nothing."""
    import json

    from friis.observability.langfuse_trace import SKILLS_AVAILABLE

    in_use = {
        "friis-document-retrieval": 3,
        "friis-portfolio-analytics": 1,
        "friis-risk-assessment": 2,
        # friis-compliance-validation is not published as this code: it links to nothing
    }
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client, skills=in_use)])
    with tracer.span("http", method="POST", kind="question"):
        with tracer.span("graph.guard"):
            pass
        with tracer.span("graph.classify", agent="a2_intent_classifier"):
            with tracer.span(
                "llm.complete", observation_type="generation", version="a2_intent_classifier.v5"
            ):
                pass
        with tracer.span("graph.retrieve", agent="a3_document_retrieval"):
            with tracer.span("tool.hybrid_search", observation_type="tool"):
                pass
        with tracer.span("graph.comply", agent="a6_compliance_validator"):
            pass
        with tracer.span("graph.summarise", agent="a1_supervisor"):
            with tracer.span(
                "llm.complete", observation_type="generation", version="a1_answer_summary.v1"
            ):
                pass
    run, guard, classify, planner, retrieve, search, comply, summarise, summary = (
        client.observations
    )
    could_choose = [
        {"name": "friis-document-retrieval", "version": 3},
        {"name": "friis-portfolio-analytics", "version": 1},
        {"name": "friis-risk-assessment", "version": 2},
    ]
    for step in (classify, planner):
        assert json.loads(step.attributes[SKILLS_AVAILABLE]) == could_choose
    assert json.loads(retrieve.attributes[SKILLS_AVAILABLE]) == could_choose[:1]
    assert retrieve.updates["metadata"]["skills"] == ["friis-document-retrieval v3"]
    for step in (run, guard, search, comply, summarise, summary):
        assert SKILLS_AVAILABLE not in step.attributes
        assert "skills" not in step.updates.get("metadata", {})


def test_with_no_skill_published_no_step_points_at_one():
    client = FakeLangfuse()
    tracer = Tracer(sinks=[], observers=[LangfuseObserver(client)])
    with tracer.span("http", kind="question"), tracer.span("graph.retrieve"):
        pass
    assert all(o.attributes == {} for o in client.observations)
