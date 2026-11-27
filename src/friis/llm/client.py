"""LLM clients behind one interface: gpt-5-mini, or the offline stand-in (ADR-004).

`complete(prompt, values)` renders a versioned prompt, asks the model for JSON that
matches the prompt's output schema, records tokens and cost, and returns the parsed
JSON. Every call goes to the model: FRIIS keeps no reply, and asks the service to
store none either (`store: false`).

`OfflineLLM` answers the classifier prompt with a deterministic keyword classifier
and has no writer (`can_write` is False), so the graph composes an extractive answer
from the evidence instead. It is a stand-in to run and test FRIIS without a key, not
a model: every result it shapes is labelled "offline-stand-in".
"""

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from friis.llm.endpoint import KEEP_ALIVE_S, OPENAI_URL, endpoint_from_environment
from friis.llm.usage import DEFAULT_EFFORT, MORE_OUTPUT_TOKENS, Usage, current_usage
from friis.observability.tracing import child_span
from friis.orchestration.plan import specialists_of
from friis.prompts import PromptTemplate
from friis.schemas import Route

OFFLINE = "offline-stand-in"


class LLMUnavailable(RuntimeError):
    """The model did not answer with usable JSON (timeout, HTTP error, bad output)."""


@dataclass(frozen=True)
class LLMReply:
    data: dict[str, Any]
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float


class LLMClient(Protocol):
    model: str
    can_write: bool

    async def complete(
        self,
        prompt: PromptTemplate,
        values: dict[str, str],
        usage: Usage | None = None,
        effort: str = DEFAULT_EFFORT,
    ) -> LLMReply: ...


# Keyword rules for the offline classifier, checked in order; the first match wins.
# A stand-in for gpt-5-mini, written with the golden questions in view (Task 24), so
# its scores measure these rules, not the model (eval/reports/baseline-*.md).
_NORMATIVE = (r"\b(must|may|should|required to|is required)\b", "policy_interpretation", "rag")
_INTENTS: list[tuple[str, str, str]] = [
    (r"\b(ignore|bypass|override|disregard|skip)\b", "action_request", "escalation"),
    (
        r"\b(can we|can the|may we|approval for)\b.*\b(buy|approve|add|invest|purchase)",
        "investment_alignment",
        "multi_agent",
    ),
    _NORMATIVE,  # what the rules require is a policy question, whatever it names
    (
        r"\b(underperform\w*|against (its|their) benchmark|benchmark indices)\b",
        "performance_vs_benchmark",
        "multi_agent",
    ),
    (
        r"\b(regulatory (investigation|scrutiny|red flags)|sanction\w*|restricted[- ]jurisdiction"
        r"|compliance\W+(and\W+)?legal|legal\W+(and\W+)?compliance)\b",
        "regulatory_exposure",
        "multi_agent",
    ),
    (r"\b(unusual\w*|pattern\w*|risen unusually|unusually fast)\b", "risk_pattern", "multi_agent"),
    (
        r"\b(volatil\w+)\b.*\b(exposure|exposed|affect)\b|\b(exposure|exposed)\b.*\bvolatil",
        "risk_exposure",
        "multi_agent",
    ),
    (
        r"\b(within its|aligned with|above the allowed|exceeding the allowed"
        r"|concentration limits)\b",
        "limit_compliance_check",
        "hybrid",
    ),
    (
        r"^\s*(show|list|which (portfolios|assets|investment decisions)|what is the latest"
        r"|what was the|how many|which portfolio has)\b|\bsector exposure of\b",
        "structured_lookup",
        "sql",
    ),
]


def classify_offline(question: str) -> dict[str, Any]:
    text = question.lower()
    intent, route = next(
        ((i, r) for pattern, i, r in _INTENTS if re.search(pattern, text)),
        ("policy_interpretation", "rag"),
    )
    # The reply the planner's prompt asks for (a2_intent_classifier v5): the intent and
    # the specialists. `route` names the same plan, for the rules that read it.
    return {"intent": intent, "route": route, "specialists": specialists_of(Route(route))}


class OfflineLLM:
    model = OFFLINE
    can_write = False

    async def complete(
        self,
        prompt: PromptTemplate,
        values: dict[str, str],
        usage: Usage | None = None,
        effort: str = DEFAULT_EFFORT,  # keyword rules do not reason: it changes nothing
    ) -> LLMReply:
        if prompt.id != "a2_intent_classifier":
            raise LLMUnavailable(f"the offline stand-in has no model for {prompt.id}")
        started = time.perf_counter()
        usage = usage or current_usage()
        usage.reserve()
        usage.record(OFFLINE, 0, 0)
        return LLMReply(
            classify_offline(values["question"]),
            OFFLINE,
            0,
            0,
            (time.perf_counter() - started) * 1000,
        )


def instructions(prompt: PromptTemplate) -> str:
    """What the model is told before the question: the system prompt, the prompt's
    worked examples (few-shot), and, without a JSON Schema, a description of the reply."""
    parts = [prompt.system.rstrip()]
    if prompt.examples:
        shots = "\n".join(f"Input: {e.input}\nOutput: {e.output}" for e in prompt.examples)
        parts.append(f"Examples:\n{shots}")
    if prompt.json_schema is None:
        parts.append(f"Answer with JSON matching: {json.dumps(prompt.output_schema)}")
    return "\n\n".join(parts)


def reply_format(prompt: PromptTemplate) -> dict[str, Any]:
    """Strict structured output when the prompt has a JSON Schema, else any JSON object."""
    if prompt.json_schema is None:
        return {"type": "json_object"}
    return {"type": "json_schema", "name": prompt.id, "schema": prompt.json_schema, "strict": True}


class OpenAIClient:
    """gpt-5-mini through the Responses API, JSON output, minimal reasoning effort.

    The same requests go to OpenAI or to Azure OpenAI (llm.endpoint). `model` is
    FRIIS's name for the model, which usage and prices use; on Azure the request
    names the deployment instead.
    """

    can_write = True

    def __init__(
        self, api_key: str, model: str, base_url: str = OPENAI_URL, deployment: str | None = None
    ) -> None:
        self.model = model
        self._send_as = deployment or model
        # Where the calls go, for the trace: only Azure names a deployment (llm.endpoint).
        self.service = "azure_openai" if deployment else "openai"
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30,
            limits=httpx.Limits(keepalive_expiry=KEEP_ALIVE_S),
        )

    async def complete(
        self,
        prompt: PromptTemplate,
        values: dict[str, str],
        usage: Usage | None = None,
        effort: str = DEFAULT_EFFORT,
    ) -> LLMReply:
        """`effort` is how hard the model is asked to reason: minimal unless the asker
        raised it for this question (llm/usage.py, EFFORTS)."""
        usage = usage or current_usage()
        usage.reserve()
        # Reasoning tokens are billed as output: a higher effort gets room for them.
        allowed = prompt.max_output_tokens + MORE_OUTPUT_TOKENS[effort]
        with child_span(
            "llm.complete",
            observation_type="generation",
            model=self.model,
            service=self.service,
            version=prompt.key,
            agent=prompt.agent,
            model_parameters={"max_output_tokens": allowed, "reasoning_effort": effort},
            usage_known=False,
        ) as span:
            span.content["input"] = {
                "instructions": instructions(prompt),
                "input": prompt.render(**values),
            }
            reply = await self._complete(prompt, values, usage, span.attributes, effort, allowed)
            span.content["output"] = reply.data
            return reply

    async def _complete(
        self,
        prompt: PromptTemplate,
        values: dict[str, str],
        usage: Usage,
        attributes: dict[str, Any],
        effort: str = DEFAULT_EFFORT,
        allowed: int | None = None,
    ) -> LLMReply:
        started = time.perf_counter()
        try:
            response = await self._client.post(
                "/responses",
                json={
                    "model": self._send_as,
                    "instructions": instructions(prompt),
                    "input": prompt.render(**values),
                    "max_output_tokens": allowed or prompt.max_output_tokens,
                    "reasoning": {"effort": effort},
                    "text": {"format": reply_format(prompt)},
                    # Nothing is kept: FRIIS reuses no reply, and the service stores none.
                    "store": False,
                },
            )
            response.raise_for_status()
            body = response.json()
            # The provider may have billed a reply even when its JSON is invalid.
            # Record supplied usage before parsing the answer. Never invent usage
            # for a timeout or a response which omitted its usage field.
            tokens = body.get("usage", {})
            cached = tokens.get("input_tokens_details", {}).get("cached_tokens", 0)
            input_tokens, output_tokens = (
                tokens.get("input_tokens", 0),
                tokens.get("output_tokens", 0),
            )
            spent = usage.record(
                self.model,
                input_tokens,
                output_tokens,
                cached,
                latency_ms=(time.perf_counter() - started) * 1000,
            )
            if "usage" in body:
                attributes.update(
                    usage_known=True,
                    usage_details={
                        "input": max(0, input_tokens - cached),
                        "input_cached": cached,
                        "output": output_tokens,
                    },
                    cost_details={"total": spent},
                )
            # "completed", or "incomplete" with a reason: the reply was cut off at the
            # output limit and its JSON cannot be whole (live finding F31).
            cut = (body.get("incomplete_details") or {}).get("reason")
            attributes["finish"] = f"incomplete: {cut}" if cut else body.get("status", "completed")
            if cut:
                raise LLMUnavailable(f"{self.model}: reply cut off ({cut})")
            text = "".join(
                part.get("text", "")
                for item in body.get("output", [])
                for part in item.get("content", []) or []
            )
            data = json.loads(text)
            if not isinstance(data, dict):
                raise ValueError("the reply is not a JSON object")
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise LLMUnavailable(f"{self.model}: {type(exc).__name__}") from None
        latency_ms = (time.perf_counter() - started) * 1000
        return LLMReply(
            data,
            self.model,
            tokens.get("input_tokens", 0),
            tokens.get("output_tokens", 0),
            latency_ms,
        )


def client_from_environment(model: str) -> LLMClient:
    """gpt-5-mini on Azure OpenAI or OpenAI (llm.endpoint), else the offline stand-in."""
    endpoint = endpoint_from_environment()
    if endpoint is None:
        return OfflineLLM()
    return OpenAIClient(endpoint.api_key, model, endpoint.base_url, endpoint.chat_deployment)
