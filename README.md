# FRIIS: Finance Risk & Investment Intelligence System

FRIIS answers portfolio-risk and investment-policy questions in seconds, cites every policy clause and data row it uses, and hands every high-risk decision to a person. It is the SLO-bound capstone for the NIIT *Build Autonomous Agentic AI Systems* program.

All data is synthetic. FRIIS is advisory only and gives no investment advice.

## Status

Sprint 1 (approach and setup). The [Project Approach Document](docs/FRIIS_Project_Approach_Document.md) covers Tracker Tasks 1–3. This repository is the Task 5 project setup.

| Part | State |
| --- | --- |
| Policy limits in config, each tagged with its source clause | Done ([`config/policy_limits.yaml`](config/policy_limits.yaml)) |
| Deterministic tools: `risk_tier`, `limit_check`, `approval_route`, `sql_query` | Done, tested |
| Escalation triggers E1–E9 | Done, tested |
| REST API (`/health`, `POST /query`) | Contract in place; `/query` fails closed (escalates everything) until the agent graph exists |
| Database schema (core 5 tables + extensions) and starter data | Written ([`db/init`](db/init)); not yet run against Postgres |
| Docker and database provisioning | Later |
| Chat UI | Minimal Streamlit client |
| SLO targets | Done ([`config/slos.yaml`](config/slos.yaml)) |
| Golden set | 10 of 50 queries ([`eval/`](eval)) |
| Document ingestion, retrieval, agents, LangGraph workflow, guardrails, tracing | Not started |
| Data generator fixes D1–D9 | Sprint 4 |

## Documents

- [Project Approach Document](docs/FRIIS_Project_Approach_Document.md) ([PDF](docs/FRIIS_Project_Approach_Document.pdf)): problem, scope, users and use cases, success definition and SLOs, blueprint, risks.
- [ADR-001 Orchestration framework](docs/adr/ADR-001-orchestration-framework.md) and [ADR-002 Policy conflicts](docs/adr/ADR-002-policy-conflicts.md): drafts, decided in Sprint 2.
- Capstone pack: [master brief](docs/capstone-pack/master-capstone-overview.md), [finance project brief](docs/capstone-pack/finance-project-brief.md), [dataset package](docs/capstone-pack/finance-dataset-package.md).
- Knowledge base: the seven FRIIS policy documents, DOC-001 to DOC-007, in [`data/documents`](data/documents).

## Layout

```
config/            policy limits (with source clauses) and SLO targets
data/documents/    FRIIS-DOC-001..007 PDFs (RAG corpus)
data/generator/    the pack's scaled-data generator, as shipped
db/init/           schema and starter data for finance_risk_db
docs/              approach document, ADRs, capstone pack
eval/              golden query set
src/friis/
  api/             layer 1: FastAPI
  agents/          layer 2: agents A1-A7
  orchestration/   layer 2: LangGraph workflow
  retrieval/       layer 3: ingestion and search
  tools/           layer 4: deterministic tools
  observability/   layer 5: tracing, cost, latency
  escalation/      layer 6: triggers, sign-off queue, audit log
  guardrails/      input and output checks
ui/                Streamlit chat
tests/
```

## Quickstart

Requires [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
uv sync --extra ui                           # install
uv run pytest                                # run tests
uv run ruff check .                          # lint
uv run uvicorn friis.api.main:app --reload   # API on :8000, docs at /docs
uv run streamlit run ui/app.py               # chat UI on :8501
```

The database (PostgreSQL 16 with pgvector) is not provisioned yet; Docker setup comes later. [`db/init`](db/init) holds the schema and starter data to load into it.

## Design rules

From the approach document, section 5:

- Advisory only: FRIIS recommends and routes; it never approves, executes or overrides.
- The LLM never does arithmetic: tools compute exposures, tiers and limits, and the LLM explains them.
- Read-only data access through allow-listed, parameterised queries.
- Every claim cites a document section or a data source.
- Fail closed: when unsure, escalate rather than answer.
- Policy limits live in configuration, each tagged with its source clause.
