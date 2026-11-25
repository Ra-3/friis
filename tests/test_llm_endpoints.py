"""Where FRIIS sends its model calls: Azure OpenAI, OpenAI, or nowhere (llm.endpoint).

No network: httpx's MockTransport answers in place of the service and records each
request, so the tests see the exact URL, key and model name FRIIS would send.
"""

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from friis.llm.client import LLMUnavailable, OfflineLLM, client_from_environment
from friis.llm.usage import Usage
from friis.prompts import load_prompts
from friis.retrieval.embeddings import DIMENSIONS, HashingEmbedder, embedder_from_environment

MODEL = "gpt-5-mini-2025-08-07"  # FRIIS's own name for the model (settings, prices)
AZURE = "https://friis-test.openai.azure.com/"
ENVIRONMENT = (
    "OPENAI_API_KEY",
    "AZURE_OPENAI_ENDPOINT",
    "AZURE_OPENAI_API_KEY",
    "AZURE_OPENAI_CHAT_DEPLOYMENT",
    "AZURE_OPENAI_EMBEDDING_DEPLOYMENT",
)
CLASSIFY = {"question": "Show assets with risk_score above 70.", "user_role": "risk_manager"}


@pytest.fixture(autouse=True)
def no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)


def _serve(monkeypatch: pytest.MonkeyPatch, answer: Any) -> None:
    """FRIIS's HTTP clients reach `answer` instead of the network."""
    transport = httpx.MockTransport(answer)
    real_async, real_sync = httpx.AsyncClient, httpx.Client
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real_async(transport=transport, **kw))
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_sync(transport=transport, **kw))


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[httpx.Request]]:
    """Every request FRIIS's HTTP clients make, answered by a stand-in for the service."""
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/embeddings"):
            body = json.loads(request.content)
            return httpx.Response(
                200, json={"data": [{"embedding": [0.0] * DIMENSIONS} for _ in body["input"]]}
            )
        text = json.dumps({"route": "sql", "intent": "explicit_lookup"})
        return httpx.Response(
            200,
            json={
                "output": [{"content": [{"text": text}]}],
                "usage": {"input_tokens": 200, "output_tokens": 30},
            },
        )

    _serve(monkeypatch, answer)
    yield requests


async def _classify(usage: Usage) -> Any:
    prompt = load_prompts()["a2_intent_classifier"]
    return await client_from_environment(MODEL).complete(
        prompt, CLASSIFY | {"rule_hints": "explicit_lookup"}, usage=usage
    )


def test_without_a_key_friis_uses_its_offline_stand_ins() -> None:
    assert isinstance(client_from_environment(MODEL), OfflineLLM)
    assert isinstance(embedder_from_environment(), HashingEmbedder)


@pytest.mark.anyio
async def test_an_openai_key_sends_friis_model_name_to_the_openai_api(
    sent: list[httpx.Request], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    await _classify(Usage())
    (request,) = sent
    assert str(request.url) == "https://api.openai.com/v1/responses"
    assert request.headers["Authorization"] == "Bearer sk-test"
    assert json.loads(request.content)["model"] == MODEL


@pytest.mark.anyio
async def test_azure_is_sent_the_deployment_name_and_priced_under_friis_model_name(
    sent: list[httpx.Request], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", AZURE)
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "azure-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")  # Azure wins when both are set
    usage = Usage()
    reply = await _classify(usage)
    (request,) = sent
    assert str(request.url) == "https://friis-test.openai.azure.com/openai/v1/responses"
    assert request.headers["Authorization"] == "Bearer azure-test"
    assert "api-version" not in request.url.params  # the v1 API needs none
    assert json.loads(request.content)["model"] == "gpt-5-mini"  # Azure's default name
    # Prices, usage and reports keep FRIIS's name, whatever the deployment is called.
    assert reply.model == MODEL and set(usage.by_model) == {MODEL} and usage.cost_usd > 0


@pytest.mark.anyio
async def test_a_renamed_azure_deployment_is_read_from_the_environment(
    sent: list[httpx.Request], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", AZURE)
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "azure-test")
    monkeypatch.setenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "friis-chat")
    monkeypatch.setenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "friis-embed")
    await _classify(Usage())
    embedder = embedder_from_environment()
    embedder.embed(["Tier 4 limit"])
    assert [json.loads(r.content)["model"] for r in sent] == ["friis-chat", "friis-embed"]
    assert embedder.name == "text-embedding-3-small"  # the label reports carry


@pytest.mark.anyio
async def test_a_deployment_azure_does_not_have_fails_closed_as_llm_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A mistyped deployment name is a 404 from Azure; the graph then escalates (E9)."""
    _serve(
        monkeypatch, lambda _: httpx.Response(404, json={"error": {"code": "DeploymentNotFound"}})
    )
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", AZURE)
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "azure-test")
    monkeypatch.setenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "gpt-5-mini-typo")
    with pytest.raises(LLMUnavailable, match=f"{MODEL}: HTTPStatusError"):
        await _classify(Usage())


def test_embeddings_go_to_the_same_service_as_the_model(
    sent: list[httpx.Request], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    embedder_from_environment().embed(["Tier 4 limit"])
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", AZURE)
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "azure-test")
    embedder_from_environment().embed(["Tier 4 limit"])
    assert [str(r.url) for r in sent] == [
        "https://api.openai.com/v1/embeddings",
        "https://friis-test.openai.azure.com/openai/v1/embeddings",
    ]
    assert [json.loads(r.content)["model"] for r in sent] == ["text-embedding-3-small"] * 2


@pytest.mark.parametrize(
    ("present", "missing"),
    [
        ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY"),
        ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT"),
    ],
)
def test_half_an_azure_configuration_is_an_error_not_a_quiet_fallback(
    present: str, missing: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(present, AZURE if present.endswith("ENDPOINT") else "azure-test")
    with pytest.raises(ValueError, match=missing):
        client_from_environment(MODEL)
    with pytest.raises(ValueError, match=missing):
        embedder_from_environment()


# ---- What each request asks for (Nov 24: refined model calls) -------------------------------


@pytest.mark.anyio
async def test_a_request_carries_the_examples_a_strict_schema_and_stores_nothing(
    sent: list[httpx.Request], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The classifier prompt is few-shot: its examples must reach the model (they were
    in the file and never sent). Its reply is bound to a strict JSON Schema, and the
    service is told to keep no copy."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    await _classify(Usage())
    body = json.loads(sent[0].content)
    prompt = load_prompts()["a2_intent_classifier"]
    assert prompt.examples and all(e.input in body["instructions"] for e in prompt.examples)
    assert body["text"]["format"] == {
        "type": "json_schema",
        "name": "a2_intent_classifier",
        "schema": prompt.json_schema,
        "strict": True,
    }
    assert body["store"] is False
    assert body["max_output_tokens"] == prompt.max_output_tokens


@pytest.mark.anyio
async def test_a_prompt_without_a_json_schema_asks_for_a_json_object_and_describes_it(
    sent: list[httpx.Request], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    prompt = load_prompts()["a3_query_rewriter"]
    assert prompt.json_schema is None
    await client_from_environment(MODEL).complete(
        prompt, {"question": "risk tier for 78?", "first_query": "risk tier"}, usage=Usage()
    )
    body = json.loads(sent[0].content)
    assert body["text"]["format"] == {"type": "json_object"}
    assert "Answer with JSON matching" in body["instructions"]


@pytest.mark.anyio
async def test_a_reply_cut_off_at_the_output_limit_is_unavailable_and_still_billed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F31: a reply cut off mid-JSON cannot be read. The service says so (`incomplete`),
    FRIIS records the tokens it was billed, and the caller falls back or escalates."""
    cut = {
        "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
        "output": [{"type": "reasoning"}],
        "usage": {"input_tokens": 200, "output_tokens": 60},
    }
    _serve(monkeypatch, lambda _: httpx.Response(200, json=cut))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    usage = Usage()
    with pytest.raises(LLMUnavailable, match="cut off \\(max_output_tokens\\)"):
        await _classify(usage)
    assert usage.calls == 1 and usage.output_tokens == 60 and usage.cost_usd > 0


@pytest.mark.anyio
async def test_a_reply_that_is_json_but_not_an_object_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = {"output": [{"content": [{"text": '["rag"]'}]}], "usage": {}}
    _serve(monkeypatch, lambda _: httpx.Response(200, json=body))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    with pytest.raises(LLMUnavailable, match="ValueError"):
        await _classify(Usage())


def test_every_embedding_call_asks_the_model_and_its_cost_joins_the_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing is cached (owner decision, Nov 24): the same text twice is two requests.
    Inside `using(usage)` each request's tokens and cost are the question's (SLO 17),
    without counting as an LLM call."""
    from friis.llm.usage import using

    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        texts = json.loads(request.content)["input"]
        vectors = [{"embedding": [0.0] * DIMENSIONS} for _ in texts]
        return httpx.Response(200, json={"data": vectors, "usage": {"prompt_tokens": 9}})

    _serve(monkeypatch, answer)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    embedder = embedder_from_environment()
    usage = Usage()
    with using(usage):
        embedder.embed(["Tier 4 limit"])
        embedder.embed(["Tier 4 limit", "Tier 4 limit"])  # repeated in one call: sent once
    assert len(sent) == 2
    assert [json.loads(r.content)["input"] for r in sent] == [["Tier 4 limit"]] * 2
    assert usage.embedding_tokens == 18 and usage.calls == 0
    assert usage.cost_usd == usage.embedding_cost_usd > 0
    assert usage.by_model == {}  # the LLM metrics are fed from by_model: embeddings stay out
