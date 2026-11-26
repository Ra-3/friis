"""The specialists as skills: what the supervisor's plan chooses from.

A skill, in Langfuse's words, is "an instruction set to your agent" that is "not needed
on every run". FRIIS has four such things and names them itself: the specialists the
planner picks for a question (`plan.SPECIALISTS`). A1, A2, A7 and A8 run on every
question, so they are steps, not skills.

Each specialist is one skill, `friis-<specialist>`, built here from the objects the graph
runs on: the plan's tables, config/agents.yaml, the tool registry, the pinned prompts,
and the planner prompt's own sentence about the specialist, which is what the model
reads when it chooses. So a skill cannot say something the code does not do, and
nothing is written twice.

FRIIS's specialists are code: no skill is loaded at run time. The published copy
(friis.skills.publish) is a catalogue, and something a trace points at: the planner's
model call says which skills it could choose from, and a specialist's step says which
skill it is (`langfuse_trace`).
"""

import re
from typing import Any

import yaml

from friis.agents.budgets import Budgets, load_budgets
from friis.orchestration.plan import NEEDS, ROUTE_PLAN, SPECIALISTS, STAGES, STEP_AGENT
from friis.prompts import PromptTemplate, load_prompts
from friis.settings import get_settings
from friis.tools import TOOLS

PREFIX = "friis-"  # the Langfuse project also holds other work: FRIIS's skills say so
PLANNER = "a2_intent_classifier"  # the prompt that describes each specialist to the model
# Langfuse's rules for a skill (docs, Nov 2026): the name, and the size of a description.
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME, MAX_DESCRIPTION = 64, 1024


def skill_name(specialist: str) -> str:
    """ "document_retrieval" is the skill "friis-document-retrieval"."""
    return PREFIX + specialist.replace("_", "-")


def described(planner: PromptTemplate) -> dict[str, str]:
    """What the planner is told each specialist does: the lines of its own prompt."""
    found = {}
    for name in SPECIALISTS:
        said = re.search(rf"^\s*- {name}: (.+?)(?=^\s*- \w+: |^\s*$)", planner.system, re.M | re.S)
        if said is None:
            raise ValueError(f"{planner.key} does not describe the specialist {name}")
        words = " ".join(said.group(1).split())
        found[name] = words[:1].upper() + words[1:]
    return found


def _when(specialist: str) -> list[str]:
    """When the supervisor plans a specialist, read off the plan's own tables."""
    short = {name: agent for name, (_, agent) in SPECIALISTS.items()}
    routes = [route.value for route, plan in ROUTE_PLAN.items() if specialist in plan]
    stage = next(n for n, names in enumerate(STAGES, 1) if specialist in names)
    beside = [short[s] for s in STAGES[stage - 1] if s != specialist]
    needs = sorted(NEEDS.get(specialist, ()))
    needed_by = sorted(name for name, need in NEEDS.items() if specialist in need)
    lines = [
        f"- Routes that include it: {', '.join(routes)}.",
        f"- Stage {stage} of {len(STAGES)}"
        + (f", at the same time as {' and '.join(beside)}." if beside else "."),
        f"- It is always planned with: {', '.join(needs)}."
        if needs
        else "- It can be planned alone.",
    ]
    if needed_by:
        lines.append(f"- Needed by: {', '.join(needed_by)}.")
    return lines


def skill_files(
    specialist: str, budgets: Budgets, prompts: dict[str, PromptTemplate]
) -> dict[str, str]:
    """One skill's files, by path: SKILL.md, a note on each tool, each pinned prompt."""
    # PROMPTS_CALLED lives with the graph, which is heavy to import: only a builder needs it.
    from friis.orchestration.graph import PROMPTS_CALLED  # noqa: PLC0415

    node, short = SPECIALISTS[specialist]
    agent = STEP_AGENT[node]
    budget = budgets.agents[agent]
    title = specialist.replace("_", " ").capitalize()
    what = described(prompts[PLANNER])[specialist]
    own = sorted((p for p in prompts.values() if p.agent == agent), key=lambda p: p.key)
    front: dict[str, Any] = {
        "name": skill_name(specialist),
        "description": f"{what} One of the four specialists FRIIS's supervisor plans for"
        " a question about portfolio risk and investment policy.",
        "specialist": specialist,
        "agent": short,
        "allowed-tools": list(budget.tools),
    }
    body = [
        f"# {title} ({short})",
        "",
        what,
        "",
        "## When the supervisor plans it",
        "",
        *_when(specialist),
        "",
        "## What it may use",
        "",
    ]
    if budget.tools:
        body += ["| Tool | What it gives |", "| --- | --- |"]
        body += [f"| `{tool}` | {TOOLS[tool].summary} |" for tool in budget.tools]
    else:
        body.append("No tool: it works on what the other specialists found.")
    body.append("")
    if own:
        body.append("Prompts it may call (each a file in `prompts/`):")
        body += [f"- `{p.key}`: {PROMPTS_CALLED.get(p.id, 'not called by the graph')}" for p in own]
    else:
        body.append("It calls no model: tiers, limits and triggers are computed by code.")
    body += [
        "",
        "## Its limits",
        "",
        f"- Steps: at most {budget.max_steps}.",
        f"- Model calls: at most {budget.max_llm_calls}.",
        f"- Tool calls: at most {budget.max_tool_calls}.",
        f"- Time: {budget.timeout_s:g} s.",
        f"- Tokens: up to {budget.max_input_tokens} in and {budget.max_output_tokens} out.",
        "",
        "## How it reports",
        "",
        "It writes only its own part of the run and reports to the supervisor (A1), which"
        " joins a stage's reports in the stage's own order. What it cannot establish is"
        " reported as missing data, and missing data sends the question to a person (E9).",
        "",
        "---",
        "",
        "Built by `python -m friis.skills publish` from FRIIS's own definitions"
        " (`orchestration/plan.py`, `config/agents.yaml`, the tool registry, the pinned"
        " prompts). FRIIS's specialists are code: this file describes one, and is not"
        " loaded at run time.",
        "",
    ]
    header = yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=10_000)
    files = {"SKILL.md": f"---\n{header}---\n\n" + "\n".join(body)}
    for tool in budget.tools:
        files[f"tools/{tool}.md"] = (
            f"# {tool}\n\n{TOOLS[tool].summary}.\n\nWhere it lives: `{TOOLS[tool].target}`.\n"
        )
    for prompt in own:
        path = get_settings().prompts_dir / f"{prompt.key}.yaml"
        files[f"prompts/{prompt.key}.yaml"] = path.read_text(encoding="utf-8")
    return files


def all_skills() -> dict[str, dict[str, str]]:
    """Every skill by its name, each as its files by path."""
    budgets, prompts = load_budgets(), load_prompts()
    return {skill_name(s): skill_files(s, budgets, prompts) for s in SPECIALISTS}
