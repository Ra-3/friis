# Contributing

## Setup

```bash
uv sync --extra ui --extra observability
uv run pre-commit install        # ruff, mypy and gitleaks on every commit
cp .env.example .env             # never commit .env
```

## Branches and merge requests

- `main` is always releasable. Work on a short-lived branch named `<type>/<short-topic>`, for example `feat/limit-check` or `fix/e2-threshold`.
- Open a merge request into `main`; the template lists the checks. CI (lint, mypy, tests) must be green before merging.
- Protect `main` in GitLab (Settings → Repository → Protected branches) so changes land through merge requests.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/): `<type>(<scope>): <summary>`.

| Type | Use for |
| --- | --- |
| `feat` | New behaviour |
| `fix` | Bug fix |
| `docs` | Documentation only |
| `test` | Tests only |
| `refactor` | Code change with no behaviour change |
| `chore` | Tooling, CI, dependencies |

Examples: `feat(tools): add benchmark_compare`, `docs(blueprint): add ingestion flow`.

## Changing prompts, budgets, limits or the API

- **Prompts:** never edit a released prompt. Add `src/friis/prompts/<id>.v<n+1>.yaml`; the loader uses the newest. Run the golden set; a version that lowers an SLO is not merged.
- **Budgets:** edit `config/agents.yaml`; `tests/test_agent_budgets.py` checks the caps still add up.
- **Limits:** edit `config/policy_limits.yaml` and keep each rule's `source` clause.
- **API:** add a router under `src/friis/api/routers/`, include it in `create_app`, add a row to the endpoint table in `docs/api.md` and tests in `tests/test_api.py`. Breaking changes need `/api/v2`.

## Definition of Done

A task is done when:

1. The code is reviewed and merged through a merge request.
2. CI is green: lint, tests (random order, parallel, branch coverage at least 95%) and security. Before a gate, the nightly `pressure`, `load` and `mutation` jobs are green too ([Testing Framework](docs/testing.md)).
3. New behaviour has tests; safety rules (escalation, no approvals, citations) have explicit tests.
4. Docs are updated: README status, blueprint or an ADR when the design changes.
5. The tracker task is marked Done with a link to the evidence.
