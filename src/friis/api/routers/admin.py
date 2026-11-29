"""The Admin page's reads, for reviewers: how FRIIS is configured, and what its database
holds (admin_view.py).

Read-only, both of them. The configuration is files, changed by a commit and a restart,
so nothing here can change how FRIIS answers. Neither carries a secret, a prompt's text,
a question or an answer.
"""

from collections.abc import Iterator, Sequence
from typing import Any

from fastapi import APIRouter, Request
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.routing import BaseRoute

from friis import __version__
from friis.admin_view import (
    Access,
    Configuration,
    DataOverview,
    OperationAccess,
    ServiceFacts,
    agent_cards,
    data_overview,
    graph_facts,
    prompt_cards,
    role_cards,
    slo_targets,
    tool_cards,
)
from friis.agents.budgets import load_budgets
from friis.api import examples
from friis.api.deps import (
    AppSettings,
    ReviewerRole,
    get_caller,
    get_role,
    require_actor,
    require_reviewer,
)
from friis.api.errors import PROBLEM_RESPONSE
from friis.llm.endpoint import endpoint_from_environment
from friis.prompts import load_prompts
from friis.retrieval.embeddings import HashingEmbedder, OpenAIEmbedder
from friis.settings import Settings

router = APIRouter(prefix="/admin", tags=["admin"], responses={403: PROBLEM_RESPONSE})


def _calls(dependant: Any) -> Iterator[Any]:
    """Every function a route depends on, however deep."""
    for needed in dependant.dependencies:
        yield needed.call
        yield from _calls(needed)


def access_of(route: APIRoute) -> Access:
    """Who may call a route, read from the route's own dependencies and so never out of
    step with what the service enforces: the reviewer check, the caller's role, or
    neither. (tests/test_access_matrix.py holds the same table, declared by hand.)"""
    calls = set(_calls(route.dependant))
    if require_actor in calls:
        return "acting_reviewers"
    if require_reviewer in calls:
        return "reviewers"
    return "every_role" if calls & {get_role, get_caller} else "anyone"


def operations(routes: Sequence[BaseRoute]) -> list[OperationAccess]:
    """Every operation in the contract, with who may call it. FastAPI keeps the routes of
    an included router apart; `iter_route_contexts` is how its own contract generator
    walks them, each with its full path."""
    listed = []
    for context in iter_route_contexts(routes):
        route = context.original_route
        if not isinstance(route, APIRoute) or not route.include_in_schema:
            continue
        for method in sorted((context.methods or set()) - {"HEAD", "OPTIONS"}):
            listed.append(
                OperationAccess(
                    operation_id=route.operation_id or route.name,
                    method=method,
                    path=context.path,
                    summary=route.summary or "",
                    access=access_of(route),
                )
            )
    return listed


def service_facts(state: Any, settings: Settings) -> ServiceFacts:
    """What this process is running on. Names only: where a database or a model is,
    never a key or an address with a password."""
    endpoint = endpoint_from_environment()
    langfuse = state.langfuse
    return ServiceFacts(
        name="friis",
        version=__version__,
        environment=settings.environment,
        started_at=state.started_at,
        auth_mode=settings.auth_mode,
        llm=(
            "offline stand-in"
            if endpoint is None
            else "Azure OpenAI"
            if endpoint.chat_deployment
            else "OpenAI"
        ),
        model=settings.writer_model,
        embedding_model=HashingEmbedder.name if endpoint is None else OpenAIEmbedder.name,
        database=state.database.summary if state.database is not None else None,
        search_index=state.retriever.status if state.retriever is not None else None,
        tracing="langfuse" if langfuse is not None else "log only",
        trace_content=bool(langfuse is not None and langfuse.capture_content),
        external_tools=settings.external_tools,
    )


@router.get(
    "/configuration",
    operation_id="getConfiguration",
    summary="How FRIIS is configured: agents, budgets, prompts, tools, plan, targets, access",
    description=(
        "What this process started with: each agent's steps, tools and budget; the prompt "
        "versions pinned and when the graph calls each; the registered tools; the graph's "
        "switches and the plan each route sends out; the SLO targets; and who may call "
        "each operation, read from the route's own dependencies. Read-only: the "
        "configuration is files, changed by a commit and a restart. No key, no prompt "
        "text, no question or answer."
    ),
    responses=examples.ADMIN_CONFIGURATION_RESPONSES,
)
def get_configuration(request: Request, settings: AppSettings, _: ReviewerRole) -> Configuration:
    budgets, prompts = load_budgets(), load_prompts()
    return Configuration(
        service=service_facts(request.app.state, settings),
        graph=graph_facts(budgets),
        agents=agent_cards(budgets, prompts),
        upload_agents=agent_cards(budgets, prompts, of_an_upload=True),
        prompts=prompt_cards(prompts),
        tools=tool_cards(budgets),
        slos=slo_targets(settings),
        roles=role_cards(),
        operations=operations(request.app.routes),
    )


@router.get(
    "/data",
    operation_id="getDataOverview",
    summary="What the database holds: the corpus, the reference data, tickets, conversations",
    description=(
        "Counts only, read in one statement: the migrations applied, the finance dataset "
        "loaded, the policy corpus by document, the rows of each reference table, tickets "
        "by status, the audit log, conversations and FRIIS's own accounts. Without a "
        "database (`FRIIS_TICKET_STORE=memory`) `database` is null and the counts are empty."
    ),
    responses={**examples.ADMIN_DATA_RESPONSES, 503: PROBLEM_RESPONSE},
)
async def get_data_overview(request: Request, _: ReviewerRole) -> DataOverview:
    state = request.app.state
    database = state.database.summary if state.database is not None else None
    return await data_overview(state.db_pool, database)
