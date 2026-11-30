"""What FRIIS is configured to do, and what its database holds: the Admin page's views.

Both are read-only. The configuration is files (config/*.yaml, the prompt files), read
when the process starts and changed by a commit and a restart: nothing here can be
changed over HTTP. Nothing here is a secret either: no key, no address with a
password, no prompt's text, and no question or answer.

- `configuration(...)`: the agents and what each may spend, the prompts pinned and when
  the graph calls each, the registered tools, the graph's switches and its plan, and
  the SLO targets. Built from the same objects the graph runs on, so the page cannot
  say something the service does not do.
- `data_overview(...)`: counts of what the database holds (the corpus by document, the
  reference tables, tickets by status, conversations), in one statement and so one
  round trip (review log F9).
"""

import json
from datetime import datetime
from typing import Any, Literal

import yaml
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from friis.agents.budgets import Budgets
from friis.db.migrate import discover
from friis.orchestration.graph import PROMPTS_CALLED
from friis.orchestration.plan import ROUTE_PLAN, SPECIALISTS, STAGES, STEP_AGENT, short_id
from friis.prompts import PromptTemplate
from friis.retrieval import screening
from friis.schemas import REVIEWER_ROLES, Role, Route
from friis.settings import Settings
from friis.tools import TOOLS

Access = Literal["anyone", "every_role", "reviewers", "acting_reviewers"]


class ServiceFacts(BaseModel):
    name: str
    version: str
    environment: str
    started_at: datetime = Field(description="When this process started")
    auth_mode: Literal["header", "jwt", "auth0"]
    llm: Literal["Azure OpenAI", "OpenAI", "offline stand-in"] = Field(
        description="Where model calls go; the stand-in when no key is set"
    )
    model: str = Field(description="The model snapshot FRIIS names in reports and prices")
    embedding_model: str
    database: str | None = Field(description="Which database serves requests; none in memory mode")
    search_index: str | None = Field(description="Whether document search is ready, and where")
    tracing: Literal["langfuse", "log only"]
    trace_content: bool = Field(description="Whether question and answer text is sent to Langfuse")
    external_tools: bool = Field(description="Whether web search and market data may be called")


class Timeouts(BaseModel):
    single_route: float
    multi_agent: float
    hard_stop: float
    summary: float


class GraphFacts(BaseModel):
    """The graph's switches and budget (config/agents.yaml, `graph:`), and its plan."""

    answer_writer: Literal["evidence", "hybrid", "model"]
    summary_critic: Literal["model", "code"]
    execution: Literal["parallel", "sequential"]
    classify_with_model: Literal["always", "when_rules_do_not_settle"]
    max_llm_calls: int
    max_cost_usd: float
    recursion_limit: int
    reflection_retries: int
    step_retries_on_error: int
    timeout_s: Timeouts
    stages: list[list[str]] = Field(description="The plan's stages by agent: [[A3, A4], [A5, A6]]")
    routes: dict[str, list[str]] = Field(
        description="Each route, and the agents its plan sends out"
    )


class AgentCard(BaseModel):
    id: str = Field(description="The agent's ID in config/agents.yaml")
    short: str = Field(description="As people write it: A2")
    name: str
    steps: list[str] = Field(
        description="The graph steps it does; for the document screener, its step of an upload"
    )
    tools: list[str]
    model_tier: Literal["router", "writer", "none"]
    prompts: list[str] = Field(description="The prompts pinned for it, as `id.v<version>`")
    max_steps: int
    max_llm_calls: int
    max_tool_calls: int
    max_input_tokens: int
    max_output_tokens: int
    timeout_s: float


class PromptCard(BaseModel):
    id: str
    version: int = Field(description="The version pinned in config/agents.yaml")
    key: str
    agent: str
    technique: str
    model_tier: Literal["router", "writer"]
    max_output_tokens: int
    variables: list[str]
    examples: int = Field(description="Worked examples sent with it (few-shot)")
    strict_schema: bool = Field(description="Whether the reply is held to a JSON Schema")
    called: str | None = Field(description="When it is called; null when it never is")


class ToolCard(BaseModel):
    name: str
    summary: str
    used_by: list[str] = Field(description="The agents that may call it")


class SloTarget(BaseModel):
    name: str
    group: str
    op: str
    target: float | dict[str, float]
    sprint: int


class RoleCard(BaseModel):
    role: Role
    reviewer: bool = Field(description="May open the queue, decide tickets and see this page")


class OperationAccess(BaseModel):
    operation_id: str
    method: str
    path: str
    summary: str
    access: Access = Field(
        description=(
            "Read from the route's own dependencies: no role, any role, a reviewer, or a "
            "reviewer who may act (not a visitor in a protected view)"
        )
    )


class Configuration(BaseModel):
    service: ServiceFacts
    graph: GraphFacts
    agents: list[AgentCard] = Field(description="The eight agents of a question")
    upload_agents: list[AgentCard] = Field(
        description=(
            "Agents outside a question's run: the document screener, which works on an"
            " uploaded document (ADR-019)"
        )
    )
    prompts: list[PromptCard]
    tools: list[ToolCard]
    slos: list[SloTarget]
    roles: list[RoleCard]
    operations: list[OperationAccess]


def graph_facts(budgets: Budgets) -> GraphFacts:
    graph = budgets.graph
    agent_of = {name: agent for name, (_, agent) in SPECIALISTS.items()}
    return GraphFacts(
        **graph.model_dump(exclude={"timeout_s"}),
        timeout_s=Timeouts(**graph.timeout_s.model_dump()),
        stages=[[agent_of[name] for name in stage] for stage in STAGES],
        routes={
            route.value: [agent_of[name] for name in SPECIALISTS if name in ROUTE_PLAN[route]]
            for route in Route
            if route in ROUTE_PLAN
        },
    )


def agent_cards(
    budgets: Budgets, prompts: dict[str, PromptTemplate], of_an_upload: bool = False
) -> list[AgentCard]:
    """The eight agents of a question, or with `of_an_upload` the ones outside it. A
    question's agent does graph steps (plan.STEP_AGENT); the screener's step is its own."""
    cards = []
    for agent, budget in (budgets.upload_agents if of_an_upload else budgets.agents).items():
        steps = [step for step, owner in STEP_AGENT.items() if owner == agent]
        cards.append(
            AgentCard(
                id=agent,
                short=short_id(agent),
                # "a2_intent_classifier" reads "Intent classifier".
                name=agent.split("_", 1)[1].replace("_", " ").capitalize(),
                steps=budget.nodes if of_an_upload else steps,
                prompts=sorted(p.key for p in prompts.values() if p.agent == agent),
                **budget.model_dump(exclude={"nodes"}),
            )
        )
    return cards


def prompt_cards(prompts: dict[str, PromptTemplate]) -> list[PromptCard]:
    return [
        PromptCard(
            id=p.id,
            version=p.version,
            key=p.key,
            agent=p.agent,
            technique=p.technique,
            model_tier=p.model_tier,
            max_output_tokens=p.max_output_tokens,
            variables=p.variables,
            examples=len(p.examples),
            strict_schema=p.json_schema is not None,
            called=PROMPTS_CALLED.get(p.id)
            or (screening.CALLED if p.id == screening.PROMPT else None),
        )
        for p in sorted(prompts.values(), key=lambda p: p.id)
    ]


def tool_cards(budgets: Budgets) -> list[ToolCard]:
    return [
        ToolCard(
            name=tool.name,
            summary=tool.summary,
            used_by=[
                short_id(a)
                for a, b in (budgets.agents | budgets.upload_agents).items()
                if tool.name in b.tools
            ],
        )
        for tool in TOOLS.values()
    ]


def slo_targets(settings: Settings) -> list[SloTarget]:
    """The targets in config/slos.yaml, which the evaluation and the dashboard read too."""
    with (settings.agents_path.parent / "slos.yaml").open(encoding="utf-8") as f:
        return [SloTarget(**slo) for slo in yaml.safe_load(f)["slos"]]


def role_cards() -> list[RoleCard]:
    return [RoleCard(role=role, reviewer=role in REVIEWER_ROLES) for role in Role]


# ---- What the database holds ---------------------------------------------------------------


class DocumentCount(BaseModel):
    doc_id: str
    chunks: int
    sections: int


class Corpus(BaseModel):
    version: str | None = Field(description="A hash of the PDFs the chunks were cut from")
    chunks: int
    documents: list[DocumentCount]


class Dataset(BaseModel):
    version: str
    loaded_at: datetime


class Migrations(BaseModel):
    applied: int
    on_disk: int


class Conversations(BaseModel):
    threads: int
    turns: int


class DataOverview(BaseModel):
    database: str | None = Field(description="Which database this is; none in memory mode")
    migrations: Migrations | None
    dataset: Dataset | None = Field(description="The finance dataset loaded, and when")
    corpus: Corpus | None
    tables: dict[str, int] = Field(description="Rows in each reference table")
    tickets: dict[str, int] = Field(description="Tickets by status")
    audit_rows: int = Field(description="Rows in the append-only audit log")
    conversations: Conversations
    users: int = Field(description="FRIIS's own accounts (jwt mode); Auth0 keeps its own")


# The reference tables finance-v2 fills (python -m friis.db load-data), in the order the
# page lists them: the same seven as friis.db.migrate.REFERENCE_TABLES, which a test holds.
REFERENCE_TABLES = (
    "portfolios",
    "assets",
    "portfolio_holdings",
    "asset_risk_logs",
    "investment_decisions",
    "market_indicators",
    "portfolio_returns_monthly",
)
# One count for each reference table. A table's name is put in as an identifier, quoted
# by psycopg, never pasted into the text: the way friis.db.migrate names them too.
_TABLE_COUNTS = sql.SQL(", ").join(
    sql.SQL("(SELECT count(*) FROM {table}) AS {table}").format(table=sql.Identifier(table))
    for table in REFERENCE_TABLES
)
# One statement: every count is a scalar subquery, so the page costs one round trip.
_OVERVIEW = sql.SQL(
    "SELECT"
    " (SELECT coalesce(max(version), 0) FROM schema_migrations) AS applied,"
    " (SELECT to_jsonb(d) FROM (SELECT version, loaded_at FROM dataset_versions"
    " ORDER BY loaded_at DESC, version DESC LIMIT 1) d) AS dataset,"
    " (SELECT coalesce(jsonb_agg(to_jsonb(c) ORDER BY c.doc_id), '[]'::jsonb) FROM"
    " (SELECT doc_id, count(*) AS chunks, count(DISTINCT section) AS sections,"
    # What every question searches: an upload that is not shared yet is its uploader's
    # alone (ADR-018), and is not counted here, even as a number.
    " max(corpus_version) AS version FROM document_chunks WHERE only_for IS NULL"
    " GROUP BY doc_id) c) AS documents,"
    " (SELECT coalesce(jsonb_object_agg(status, n), '{{}}'::jsonb) FROM"
    " (SELECT status, count(*) AS n FROM escalations GROUP BY status) s) AS tickets,"
    " (SELECT count(*) FROM audit_log) AS audit_rows,"
    " (SELECT count(DISTINCT thread_id) FROM conversation_turns) AS threads,"
    " (SELECT count(*) FROM conversation_turns) AS turns,"
    " (SELECT count(*) FROM users) AS users,"
    " {table_counts}"
).format(table_counts=_TABLE_COUNTS)


def _plain(value: Any) -> Any:
    """A JSONB value as Python: psycopg returns it parsed, or as text on some setups."""
    return json.loads(value) if isinstance(value, str) else value


async def data_overview(pool: AsyncConnectionPool | None, database: str | None) -> DataOverview:
    """What the database holds. Without a database (FRIIS_TICKET_STORE=memory) there is
    nothing to count, and the view says so with empty figures."""
    if pool is None:
        return DataOverview(
            database=None,
            migrations=None,
            dataset=None,
            corpus=None,
            tables={},
            tickets={},
            audit_rows=0,
            conversations=Conversations(threads=0, turns=0),
            users=0,
        )
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute(_OVERVIEW)
        row = await cur.fetchone()
    if row is None:  # a SELECT of scalar subqueries always returns its one row
        raise RuntimeError("the data overview returned no row")
    documents = _plain(row["documents"])
    dataset = _plain(row["dataset"])
    # The corpus version is the shipped documents': an upload has a version of its own,
    # which sorts after it and is no hash of the PDFs the corpus was cut from.
    versions = sorted({d["version"] for d in documents if d["doc_id"] < "FRIIS-DOC-100"})
    return DataOverview(
        database=database,
        migrations=Migrations(applied=row["applied"], on_disk=len(discover())),
        dataset=Dataset(**dataset) if dataset else None,
        corpus=Corpus(
            version=versions[-1] if versions else None,
            chunks=sum(d["chunks"] for d in documents),
            documents=[
                DocumentCount(doc_id=d["doc_id"], chunks=d["chunks"], sections=d["sections"])
                for d in documents
            ],
        ),
        tables={table: row[table] for table in REFERENCE_TABLES},
        tickets={status: n for status, n in sorted(_plain(row["tickets"]).items())},
        audit_rows=row["audit_rows"],
        conversations=Conversations(threads=row["threads"], turns=row["turns"]),
        users=row["users"],
    )
