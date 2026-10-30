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

## Definition of Done

A task is done when:

1. The code is reviewed and merged through a merge request.
2. CI is green: ruff, mypy and pytest.
3. New behaviour has tests; safety rules (escalation, no approvals, citations) have explicit tests.
4. Docs are updated: README status, blueprint or an ADR when the design changes.
5. The tracker task is marked Done with a link to the evidence.
