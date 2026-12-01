"""Traces in Langfuse (Tracker Task 20, FR-32): each step of a request, as it happens.

FRIIS's own tracer (observability/tracing.py) stays the source: it names the spans and
writes them to the log. `LangfuseObserver` hears each span start and end and mirrors it
as a Langfuse observation, nested the same way, so one request is one Langfuse trace.
The trace ID is derived from the request ID, so the `X-Request-ID` a user quotes finds
the trace.

What is sent: the step's name, its timing, and what it decided (route, grade, verdict,
triggers, the writer). With FRIIS_TRACE_CONTENT=1 the text is sent too, so the dashboard
shows every model call in full: the question and the answer on the trace, the prompt and
the reply on each generation, the clauses and rows each step read. It is off by default;
turn it on only where the data may leave the machine (FRIIS's data is synthetic).

A trace is filed so it can be found (Nov 24): its name ("question"), the user, the
conversation as the session, tags (route, use case, escalated) and scores (A8's
confidence, verified, escalated). The steps set these as they learn them
(tracing.trace_labels, trace_scores).

Only a question and a reviewer's decision become traces (Nov 25, review log F59). The
middleware marks every other request `log_only`, and a poll `probe`: both stay in the
log and the metrics, and neither is sent. Page loads had buried the questions.

In Langfuse a question reads in LangGraph's and LangChain's words (Nov 25, F60), and
since Nov 26 its trace opens on the run of the graph and every call to another service
says which one (F84):

    LangGraph                                   chain      the trace "LangGraph · rag"
      guard                                     guardrail
      A2 classify                               agent
        ChatModel a2_intent_classifier.v5 · Azure OpenAI           generation
      A3 retrieve                               agent
        hybrid_search (search)                  retriever
          Embeddings text-embedding-3-small · Azure OpenAI         embedding
          VectorStore search · Astra DB         retriever
          keyword search · PostgreSQL           retriever
      A4 query_data                             agent
        sql_query (holdings_with_risk) · PostgreSQL                tool
      A8 verify                                 evaluator

The request a question arrived as ("POST /api/v1/queries/stream", its status) is in the
metadata of that first row. A reviewer's decision runs no graph and keeps its request as
the first row.

FRIIS uses LangGraph to run the graph and none of LangChain's model, tool or retriever
classes, so these are its own steps under the names a reader of such traces knows
(`shown_as`). Each observation keeps the name FRIIS logs it under as `span` in its
metadata, and a step's `langgraph_node` and `langgraph_step` are LangGraph's own. A model
call is linked to the prompt version that made it (`prompt_ref`), which is published to
Langfuse's prompt management under the same name and number (friis.prompts.publish).

It is on only when LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL are
all set and Langfuse accepts them at startup. Otherwise FRIIS says why once and runs
as before. A Langfuse failure never fails a request: the SDK sends in the background,
and every call here is guarded.
"""

import importlib
import json
import logging
import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any

from friis import __version__
from friis.observability.langfuse_setup import APP, ScoreLink, config_links
from friis.observability.tracing import Span
from friis.orchestration.plan import SPECIALISTS
from friis.skills import PLANNER, skill_name

log = logging.getLogger("friis.trace")

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")
# Seconds the SDK waits on Langfuse, for the startup key check and for each batch of
# spans it sends in the background. At the SDK's default of 5 a batch was dropped
# during a 360-question run from a laptop a continent away (Nov 24): spans went missing
# from a trace with nothing but one log line to say so. Sending is off the request
# path, so a longer wait costs a request nothing.
TIMEOUT_S = 20
CONTENT_SWITCH = "FRIIS_TRACE_CONTENT"
MAX_CONTENT_CHARS = 20_000  # one field; enough for a prompt with its evidence


def _bounded(value: Any) -> Any:
    """JSON-safe content, a long string or structure cut to a readable size."""
    plain = json.loads(json.dumps(value, default=str))
    text = plain if isinstance(plain, str) else json.dumps(plain, ensure_ascii=False)
    if len(text) <= MAX_CONTENT_CHARS:
        return plain
    return text[: MAX_CONTENT_CHARS - 6] + " [cut]"


GRAPH = "LangGraph"  # what LangChain's own handler calls a run of a graph in a trace

# Langfuse's types, where a step is more than a plain span. Langfuse can then tell an
# agent from a tool from a model call, and it draws its agent graph for any trace that
# has a typed step. A graph step not listed here is an agent's.
KINDS = {
    "graph.guard": "guardrail",  # refuses a prompt injection or an advice request
    "graph.access": "guardrail",  # refuses a question about someone else's portfolio
    "guardrail.output": "guardrail",  # a number no source holds, wording FRIIS never uses
    "graph.verify": "evaluator",  # A8 checks the draft
    "graph.critique": "evaluator",  # A8 checks the summary
    "graph.escalate": "tool",  # one action: the ticket is written
    "tool.hybrid_search": "retriever",  # looks something up and changes nothing
    "vector.search": "retriever",  # the vector store's part of a hybrid search
    "keyword.search": "retriever",  # the full-text index's part
}
# The service a call goes to, as a reader knows it. The code says where a call goes in
# its own words (`service` on the span; a tool that always asks one service is named
# here), and the name of the step in a trace ends with it: "which agent called which
# API" is then read off the tree.
SERVICES = {
    "azure_openai": "Azure OpenAI",
    "openai": "OpenAI",
    "astra-db": "Astra DB",
    "in-memory": "in memory",
    "postgresql": "PostgreSQL",
}
TOOL_SERVICE = {"tool.sql_query": "postgresql"}
# Langfuse's span attribute for the skills a step had to choose from, a JSON list of
# {"name", "version"} (skill management, Nov 2026). FRIIS's skills are its specialists
# (friis.skills): the planner's steps could choose any of them, and a specialist's step
# is its own.
SKILLS_AVAILABLE = "langfuse.observation.skills_available"
# Roots that are no request and no evaluation item: they stay in the log. The warm-up
# search at each start was a trace of its own, 24 of them in one day (F84).
LOG_ONLY_ROOTS = {"retrieval.warmup"}
# LangGraph's own identifiers for a node (orchestration/graph.py reads them from the
# run). A step's model calls, tools and embeddings carry them too, as they do in a trace
# made by LangChain's handler, so "every generation of node classify" is one filter.
NODE_IDS = ("langgraph_node", "langgraph_step")


def runs_the_graph(span: Span) -> bool:
    """Whether a root span is itself a run of the graph: a question's request, or an
    evaluation item. Its trace then opens on `LangGraph`, as one made by LangChain's
    handler does, and the steps hang directly under it."""
    return span.parent_id is None and (
        span.name == "evaluation.item" or span.attributes.get("kind") == "question"
    )


def _at(span: Span) -> str:
    """ " · Azure OpenAI": the service a call goes to, or nothing when it stays in code."""
    word = span.attributes.get("service") or TOOL_SERVICE.get(span.name)
    service = SERVICES.get(str(word))
    return f" · {service}" if service else ""


def shown_as(span: Span) -> tuple[str, str]:
    """The name and the Langfuse type a span is shown under.

    a question's request LangGraph                                        chain
    graph.classify       A2 classify                                      agent
    graph.guard          guard                                            guardrail
    llm.complete         ChatModel a2_intent_classifier.v5 · Azure OpenAI generation
    tool.sql_query       sql_query (holdings_with_risk) · PostgreSQL      tool
    tool.hybrid_search   hybrid_search (rewrite)                          retriever
    embedding.batch      Embeddings text-embedding-3-small · Azure OpenAI embedding
    vector.search        VectorStore search · Astra DB                    retriever
    keyword.search       keyword search · PostgreSQL                      retriever
    anything else        its own name                        what it says it is, or span
    """
    if runs_the_graph(span):
        return GRAPH, "chain"
    said = span.attributes
    family, _, what = span.name.partition(".")
    if family == "graph":
        # An agent's ID is "a2_intent_classifier"; a person reads "A2".
        agent = str(said.get("agent") or "").split("_", 1)[0].upper()
        return f"{agent} {what}".strip(), KINDS.get(span.name, "agent")
    if family == "llm":
        return f"ChatModel {said.get('version', what)}{_at(span)}", "generation"
    if family == "embedding":
        return f"Embeddings {said.get('model', what)}{_at(span)}", "embedding"
    if family == "tool":
        detail = f" ({said['detail']})" if said.get("detail") else ""
        again = f", attempt {said['attempt']}" if int(said.get("attempt") or 1) > 1 else ""
        return f"{what}{detail}{again}{_at(span)}", KINDS.get(span.name, "tool")
    if span.name == "evaluation.judge":
        return "LLM judge", "evaluator"
    if family == "guardrail":
        # "Output guardrail (answer)": what code refuses in a text before it goes out.
        detail = f" ({said['detail']})" if said.get("detail") else ""
        return f"{what.capitalize()} guardrail{detail}", "guardrail"
    if span.name == "vector.search":
        return f"VectorStore search{_at(span)}", KINDS[span.name]
    if span.name == "keyword.search":
        return f"keyword search{_at(span)}", KINDS[span.name]
    return span.name, str(said.get("observation_type", "span"))


@dataclass(frozen=True)
class PromptRef:
    """What the SDK reads of a prompt to link a generation to it. FRIIS's prompt files
    are published to Langfuse under the same name and version number, and a run never
    reads one back: what runs is the reviewed file."""

    name: str
    version: int
    is_fallback: bool = False


def prompt_ref(key: object) -> PromptRef | None:
    """ "a2_intent_classifier.v5" as the prompt and the version Langfuse knows it by."""
    name, _, version = str(key or "").rpartition(".v")
    return PromptRef(name, int(version)) if name and version.isdigit() else None


def skills_of(span: Span) -> list[str]:
    """The skills a step has to do with, by Langfuse's names for them: the planner's
    steps and its model call could choose any specialist, a specialist's step is its
    own skill, and every other step has none."""
    family, _, what = span.name.partition(".")
    planning = (family == "graph" and what in ("classify", "plan")) or (
        span.name == "llm.complete"
        and str(span.attributes.get("version", "")).startswith(f"{PLANNER}.")
    )
    if planning:
        return [skill_name(name) for name in SPECIALISTS]
    if family != "graph":
        return []
    return [skill_name(name) for name, (node, _) in SPECIALISTS.items() if node == what]


def _request(span: Span) -> str | None:
    """The request a root span served, once its route is known:
    "POST /api/v1/queries/stream". The span starts as "http", before any route matched."""
    method, route = span.attributes.get("method"), span.attributes.get("route")
    return f"{method} {route}" if span.name == "http" and method and route else None


def _notice(span: Span) -> tuple[str, str] | None:
    """The level and the line for an outcome worth a second look, read from what the step
    decided, so that a filter on level finds the traces where one happened: a failure, a
    refusal, a question nothing could plan, text that gave orders, a search that found
    nothing strong, a draft or a summary that did not pass. An escalation is not one: it
    has its own tag and score."""
    said = span.attributes
    if span.status == "error":
        return "ERROR", span.error or "error"
    status = said.get("status")
    if span.parent_id is None and isinstance(status, int) and status >= 400:
        return ("ERROR" if status >= 500 else "WARNING"), f"HTTP {status}"
    if said.get("blocked"):
        return "WARNING", f"refused by the guard: {said['blocked']}"
    if said.get("decided_by") == "fail_closed":
        return "WARNING", "no plan could be made: the question went to a person"
    if said.get("withheld") or said.get("masked"):
        return "WARNING", "text that gave instructions was withheld"
    if said.get("grade") == "incorrect":
        return "WARNING", "the search found no strong clause"
    if said.get("verdict") in ("fixable", "escalate", "revise", "dropped"):
        return "WARNING", f"verdict: {said['verdict']}"
    return None


# Applies a trace's labels the SDK's way: `filed(observation, labels)` is a context
# manager; inside it the labels are set on `observation` (when given) and on every
# observation started. None in tests: the stand-in client has no labels to set.
Filer = Callable[[Any, dict[str, Any]], AbstractContextManager[None]]


class LangfuseObserver:
    def __init__(
        self,
        client: Any,
        capture_content: bool = False,
        filed: Filer | None = None,
        traces_url: str | None = None,
        skills: dict[str, int] | None = None,
        scores: dict[str, ScoreLink] | None = None,
    ) -> None:
        self._client = client
        self.capture_content = capture_content
        self._filed = filed
        # Score name -> its definition in Langfuse (langfuse_setup.config_links), read
        # once when the process starts. A score with none is written as a plain number.
        self._scores = scores or {}
        # Skill name -> its version in Langfuse that is this code (skills.publish.in_use),
        # read once when the process starts. A skill not in it is linked to nothing.
        self._skills = skills or {}
        self._linked: dict[str, list[dict[str, Any]]] = {}  # span ID -> the skills it points at
        # "https://cloud.langfuse.com/project/<id>/traces/": a trace's page is this
        # address followed by its ID. Learned once, at startup.
        self.traces_url = traces_url
        self._open: dict[str, Any] = {}  # span ID -> its Langfuse observation, until it ends
        self._roots: dict[str, Span] = {}  # trace ID -> its root span, until that ends
        # trace ID -> the run of the graph ("LangGraph") and the steps it has started,
        # where the root is not the run itself (a script that runs the graph)
        self._graphs: dict[str, tuple[Any, list[str]]] = {}
        # trace ID -> the steps started so far, where the root is the run itself
        self._steps: dict[str, list[str]] = {}
        self._ids: dict[str, dict[str, Any]] = {}  # span ID -> its node's LangGraph identifiers
        self._warned = False

    def start(self, span: Span) -> None:
        try:
            name, kind = shown_as(span)
            options = {"name": name, "as_type": kind}
            if span.parent_id is not None:
                parent = self._open.get(span.parent_id)
                if parent is None:
                    return  # its trace is not sent (a probe, or a request kept to the log)
                root = self._roots.get(span.trace_id)
                # Labels known so far go on each step, so Langfuse's filters and its
                # cost-by-user totals include the step and its model calls. The trace's
                # name is the root's to give, once: it ends with the route.
                with self._labelled(None, root, name=False):
                    if span.name.startswith("graph.") and span.parent_id == getattr(
                        root, "span_id", None
                    ):
                        if root is not None and runs_the_graph(root):
                            self._steps.setdefault(span.trace_id, []).append(
                                span.name.removeprefix("graph.")
                            )
                        else:
                            parent = self._graph(span, parent)
                    observation = parent.start_observation(**options)
            elif span.attributes.get("probe") or span.attributes.get("log_only"):
                return  # a poll, or a request that is no question: in the log, never a trace
            elif span.name in LOG_ONLY_ROOTS:
                return  # no request and no evaluation item: in the log, never a trace
            elif span.name in ("evaluation.item", "evaluation.judge") and _has_active_context():
                # An SDK experiment owns the root. Join its task observation so the
                # dataset item, graph, generations and scores share one trace.
                # HTTP requests must not inherit an ambient HTTP-client/test span:
                # their root is always derived from FRIIS's own request ID.
                self._roots[span.trace_id] = span
                observation = self._client.start_observation(**options)
            else:
                self._roots[span.trace_id] = span
                trace_id = self._client.create_trace_id(seed=span.trace_id)
                observation = self._client.start_observation(
                    trace_context={"trace_id": trace_id}, **options
                )
            self._open[span.span_id] = observation
            self._point_at_skills(observation, span)
            own = {key: span.attributes[key] for key in NODE_IDS if key in span.attributes}
            self._ids[span.span_id] = own or self._ids.get(span.parent_id or "", {})
        except Exception as exc:  # tracing must never break the traced code
            self._warn(exc)

    def _point_at_skills(self, observation: Any, span: Span) -> None:
        """Say on a step which published skills it had to do with. The SDK has no call
        for it yet, so the attribute is set on the SDK's OpenTelemetry span, which it
        keeps as `_otel_span` (as `file_with_sdk` uses it)."""
        linked = [
            {"name": name, "version": self._skills[name]}
            for name in (skills_of(span) if self._skills else [])
            if name in self._skills
        ]
        otel = getattr(observation, "_otel_span", None)
        if linked and otel is not None:
            otel.set_attribute(SKILLS_AVAILABLE, json.dumps(linked))
            self._linked[span.span_id] = linked

    def _graph(self, span: Span, request: Any) -> Any:
        """The run of the graph as one observation that holds its steps: opened under the
        request when the first step starts, and closed with the request. It exists only
        here: FRIIS's own tracer keeps no span open across the stream's `yield`s."""
        run = self._graphs.get(span.trace_id)
        if run is None:
            run = self._graphs[span.trace_id] = (
                request.start_observation(name=GRAPH, as_type="chain"),
                [],
            )
        run[1].append(span.name.removeprefix("graph."))
        return run[0]

    def _sends_text(self, span: Span) -> bool:
        """Whether what a step read and wrote is sent: the switch is on and the request is
        nobody's private business (a visitor's is, ADR-021). A step whose request is not
        known any more sends none."""
        root = span if span.parent_id is None else self._roots.get(span.trace_id)
        return self.capture_content and root is not None and not root.labels.get("private")

    def _end_graph(self, root: Span) -> None:
        run = self._graphs.pop(root.trace_id, None)
        if run is None:
            return
        observation, steps = run
        try:
            update: dict[str, Any] = {"metadata": {"request_id": root.trace_id, "steps": steps}}
            if self._sends_text(root):  # what went into the graph, and what came out
                update |= {
                    k: _bounded(root.content[k]) for k in ("input", "output") if k in root.content
                }
            observation.update(**update)
        finally:
            observation.end()

    def end(self, span: Span) -> None:
        observation = self._open.pop(span.span_id, None)
        ids = self._ids.pop(span.span_id, {})
        linked = self._linked.pop(span.span_id, [])
        try:
            steps = None
            if span.parent_id is None:
                self._roots.pop(span.trace_id, None)
                steps = self._steps.pop(span.trace_id, None)
                self._end_graph(span)
        except Exception as exc:
            self._warn(exc)
        if observation is None:
            return
        try:
            decided = json.loads(json.dumps(span.attributes, default=str))
            update: dict[str, Any] = {
                "metadata": decided | ids | {"request_id": span.trace_id, "span": span.name}
            }
            if linked:  # readable beside the link: "friis-risk-assessment v1"
                update["metadata"]["skills"] = [f"{s['name']} v{s['version']}" for s in linked]
            if runs_the_graph(span):
                # The first row is the run: say which request it was, and its steps in
                # the order they started.
                update["metadata"] |= {"steps": steps or []}
                if (request := _request(span)) is not None:
                    update["metadata"]["request"] = request
            elif (renamed := _request(span)) is not None:
                update["name"] = renamed
            for key in ("model", "model_parameters", "usage_details", "cost_details", "version"):
                if key in decided:
                    update[key] = decided[key]
            if span.name == "llm.complete" and (prompt := prompt_ref(decided.get("version"))):
                update["prompt"] = prompt  # Langfuse links the call to that prompt version
            if self._sends_text(span):
                for key in ("input", "output"):
                    if key in span.content:
                        update[key] = _bounded(span.content[key])
            if (notice := _notice(span)) is not None:
                update |= {"level": notice[0], "status_message": notice[1]}
            try:
                observation.update(**update)
                if span.parent_id is None:
                    # The root started before anyone knew who asked or where the
                    # question went: file the trace now, and grade it.
                    with self._labelled(observation, span):
                        pass
                    for name, value in span.scores.items():
                        observation.score_trace(
                            name=name, value=float(value), **self.against(name, float(value))
                        )
            finally:
                observation.end()
        except Exception as exc:
            self._warn(exc)

    def _labelled(
        self, observation: Any, root: Span | None, name: bool = True
    ) -> AbstractContextManager[None]:
        labels = _labels(root) if root is not None else {}
        if not name:
            labels.pop("trace_name", None)
        if self._filed is None or not labels:
            return nullcontext()
        return self._filed(observation, labels)

    def trace_url(self, request_id: str) -> str | None:
        """Where this request's trace is in Langfuse: the dashboard links to it."""
        if not self.traces_url:
            return None
        return f"{self.traces_url}{self._client.create_trace_id(seed=request_id)}"

    def against(self, name: str, value: float) -> dict[str, str]:
        """What to pass with a score so Langfuse holds it to its definition (its score
        config): a yes/no score is then shown as yes or no, and a rate has its range.
        Nothing for a score with no definition, or a value its definition does not fit."""
        link = self._scores.get(name)
        return link.for_value(value) if link is not None else {}

    def score(self, request_id: str, scores: dict[str, float | None]) -> None:
        """Grade a finished trace from outside it: an evaluation's checks of an answer."""
        try:
            trace_id = self._client.create_trace_id(seed=request_id)
            for name, value in scores.items():
                if value is not None:
                    self._client.create_score(
                        trace_id=trace_id,
                        name=name,
                        value=float(value),
                        **self.against(name, float(value)),
                    )
        except Exception as exc:
            self._warn(exc)

    def shutdown(self) -> None:
        """Send what is still buffered; called once, when the API stops."""
        try:
            self._client.shutdown()
        except Exception as exc:
            self._warn(exc)

    @property
    def client(self) -> Any:
        """The configured client, for explicit dataset experiments only."""
        return self._client

    def _warn(self, exc: Exception) -> None:
        if not self._warned:  # once: a Langfuse outage must not flood the log
            self._warned = True
            log.warning("Langfuse did not take a span (%s); requests go on", type(exc).__name__)


def trace_name(root: Span) -> str | None:
    """What a trace is listed under. A question's is the run of the graph and the route
    it took, "LangGraph · rag", as LangChain's handler names a run "LangGraph"; before a
    route is known it is "LangGraph". Anything else keeps the name it was filed under
    ("decision", "evaluation GQ-001")."""
    if root.attributes.get("kind") != "question":
        filed: str | None = root.labels.get("name")
        return filed
    tags = root.labels.get("tags") or []
    route = next((t.removeprefix("route:") for t in tags if t.startswith("route:")), None)
    return f"{GRAPH} · {route}" if route else GRAPH


def _labels(root: Span) -> dict[str, Any]:
    """A root span's labels under the names the Langfuse SDK gives them."""
    found = {
        "trace_name": trace_name(root),
        "user_id": root.labels.get("user_id"),
        "session_id": root.labels.get("session_id"),
        # A copy, because the root's list still grows; FRIIS's own tag comes first.
        "tags": [APP, *(root.labels.get("tags") or [])],
    }
    return {key: value for key, value in found.items() if value}


@contextmanager
def file_with_sdk(observation: Any, labels: dict[str, Any]) -> Iterator[None]:
    """The real `Filer`: Langfuse's propagate_attributes sets trace labels on the
    current span and on every span started inside it. To label an observation that
    already exists (a root, at its end) it is made the current span first; that needs
    the SDK's OpenTelemetry span, which it keeps as `_otel_span` (no public name)."""
    sdk: Any = importlib.import_module("langfuse")
    with ExitStack() as stack:
        if observation is not None:
            otel: Any = importlib.import_module("opentelemetry.trace")
            stack.enter_context(otel.use_span(observation._otel_span, end_on_exit=False))
        stack.enter_context(sdk.propagate_attributes(**labels))
        yield


def _has_active_context() -> bool:
    """Check OTEL directly: the SDK's get_current_trace_id logs a warning when absent."""
    try:
        context = importlib.import_module("opentelemetry.trace").get_current_span()
        return bool(context.get_span_context().is_valid)
    except ImportError:
        return False


def observer_from_environment(
    connect: Callable[..., Any] | None = None, environment: str = "local"
) -> LangfuseObserver | None:
    """The Langfuse observer when its three keys are set and accepted, otherwise None.

    `environment` labels every trace (FRIIS_ENVIRONMENT for the API, "evaluation" for an
    evaluation run), so a dashboard can keep them apart.
    """
    found = {key: os.environ.get(key) for key in KEYS}
    missing = [key for key, value in found.items() if not value]
    if len(missing) == len(KEYS):
        return None  # Langfuse is not configured: nothing to say
    try:
        if missing:
            raise ValueError(f"not set: {', '.join(missing)}")
        if connect is None:  # the optional "observability" extra
            connect = importlib.import_module("langfuse").Langfuse
        client = connect(
            public_key=found["LANGFUSE_PUBLIC_KEY"],
            secret_key=found["LANGFUSE_SECRET_KEY"],
            base_url=found["LANGFUSE_BASE_URL"],
            timeout=TIMEOUT_S,
            # Langfuse filters by both: local runs apart from deployed ones, per version.
            environment=environment,
            release=__version__,
        )
        if not client.auth_check():
            raise PermissionError("the keys were not accepted")
    except Exception as exc:  # FRIIS starts without Langfuse; the reason is logged once
        reason = str(exc) if isinstance(exc, ValueError | PermissionError) else type(exc).__name__
        log.warning("Langfuse is not connected (%s): traces stay in the log", reason)
        return None
    content = os.environ.get(CONTENT_SWITCH, "").strip().lower() in ("1", "true", "yes", "on")
    log.info(
        "Langfuse is connected: traces go to %s%s",
        found["LANGFUSE_BASE_URL"],
        " with question, prompt and answer text" if content else "",
    )
    return LangfuseObserver(
        client,
        capture_content=content,
        filed=file_with_sdk,
        traces_url=_traces_url(client),
        skills=_skills_in_use(client),
        scores=_score_definitions(client),
    )


def _skills_in_use(client: Any) -> dict[str, int]:
    """Which published version of each skill is this code, asked of Langfuse once, here,
    at startup. No answer is no link, never a reason to run without tracing."""
    try:
        publish: Any = importlib.import_module("friis.skills.publish")
        found: dict[str, int] = publish.in_use(client)
    except Exception as exc:
        log.warning("Langfuse's skills were not read (%s): steps link to none", type(exc).__name__)
        return {}
    if found:
        log.info("Steps link to %d published skills in Langfuse", len(found))
    return found


def _score_definitions(client: Any) -> dict[str, ScoreLink]:
    """Langfuse's definition of each score, asked once, here, at startup. No answer is
    scores written as plain numbers, never a reason to run without tracing."""
    try:
        found = config_links(client)
    except Exception as exc:
        log.warning(
            "Langfuse's score configs were not read (%s): scores are plain numbers",
            type(exc).__name__,
        )
        return {}
    if found:
        log.info("Scores are written against %d score configs in Langfuse", len(found))
    return found


NO_TRACE = "0" * 32


def _traces_url(client: Any) -> str | None:
    """The address of the project's traces. The SDK asks Langfuse for the project once
    (here, at startup) and builds a trace's address from it; a link is then made locally."""
    try:
        probe = client.get_trace_url(trace_id=NO_TRACE)
    except Exception:  # no link is not a reason to run without tracing
        return None
    return str(probe).removesuffix(NO_TRACE) if probe else None
