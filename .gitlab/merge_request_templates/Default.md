## What and why

<!-- One or two sentences. Link the tracker task, e.g. "Tracker Task 16". -->

## How it was tested

- [ ] `uv run pytest` passes
- [ ] `uv run pre-commit run --all-files` passes (ruff, mypy, gitleaks)
- [ ] Golden-set or SLO impact checked, if this touches routing, retrieval, tools or escalation

## Safety checklist

- [ ] No new way for FRIIS to approve, execute or override a decision
- [ ] Every new number comes from a tool, not the LLM
- [ ] Every new claim in an answer cites a document section or data source
- [ ] New policy limits live in `config/policy_limits.yaml` with their source clause
- [ ] No secrets, keys or real data committed

## Docs

- [ ] README, blueprint or ADR updated if behaviour or architecture changed
