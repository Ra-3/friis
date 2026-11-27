# Reasoning effort and the plan preview, asked live (Nov 27, 2026)

GPT-5 Mini (`gpt-5-mini-2025-08-07`) on Azure OpenAI, East US 2, asked from the owner's laptop (about 420 ms from the model's region), once, on a throwaway database (`friis_ui_plan`: finance-v2 and the 374 chunks), vectors in memory. The service was the working tree of Nov 27 after commit `7903526`, with `QueryRequest.reasoning`, `QueryRequest.also` and `POST /api/v1/queries/plan`.

These are checks that three new features work with the real model. **They are not an SLO measurement**: too few questions, one run, and the laptop was in use. Every SLO figure in the other reports is for the default, `minimal`.

## 1. Does a raised effort fit its allowance?

A raised effort gets more output tokens (1,024 at `low`, 4,096 at `medium`) and more time (2 and 4 times each call's limit). Six questions were asked through `POST /api/v1/queries`. Every model call finished (`finish: completed`); none was cut off and none timed out.

| Question | Reasoning | Complete response | A2 plan (output tokens) | A1 summary | A8 check |
| --- | --- | --- | --- | --- | --- |
| Maximum drawdown, Medium-risk portfolio | default | 8.9 s | 2.7 s (42) | 2.5 s (130) | 1.8 s (35) |
| The same | orchestrator `low` | 10.1 s | 2.2 s (57) | 4.6 s (387) | 2.9 s (232) |
| The same | orchestrator `medium` | 12.2 s | 2.6 s (138) | 5.9 s (551) | 3.3 s (267) |
| The same | specialists `medium` | 9.5 s | 2.3 s (42) | 2.3 s (126) | 4.5 s (35) |
| Continue investing in high-volatility assets | default | 3.3 s | 2.0 s (53) | none | none |
| The same | both `medium` | 5.6 s | 4.4 s (329) | none | none |

The largest reply was 551 output tokens against an allowance of 4,396 (300 for the prompt and 4,096 for the effort).

**Each side reaches only its own calls.** With specialists at `medium` and the orchestrator at the default, the planner's call was sent `reasoning_effort: minimal`. On a lookup no rule names ("Which portfolio manager has the most portfolios?"), A4's call was sent `medium` (154 output tokens, 3.6 s) while the planner stayed at `minimal`. On most questions no specialist asks the model at all, so the specialists' setting changes nothing there.

## 2. Does a raised effort change the plan?

Each question's plan was asked for six times at each effort through `POST /api/v1/queries/plan` (72 previews, $0.0230 in all).

| Question | `minimal` | `low` | `medium` |
| --- | --- | --- | --- |
| Should we continue investing in high-volatility assets given current market conditions? | 6 of 6 `risk_exposure` (UC-05) | 3 of 6 UC-05, 3 of 6 `investment_alignment` (UC-09) | 2 of 6 UC-05, 4 of 6 UC-09 |
| Is the current portfolio allocation aligned with diversification rules? | 6 of 6 UC-03 | 6 of 6 UC-03 | 6 of 6 UC-03 |
| Which investments exceed risk thresholds defined in policy? | 6 of 6 UC-04 | 6 of 6 UC-04 | 6 of 6 UC-04 |
| What is the maximum drawdown allowed for a Medium-risk portfolio? | 6 of 6 UC-01 | 6 of 6 UC-01 | 6 of 6 UC-01 |

The route and the specialists were the same in all 72 (the full review for the first question: A3, A4, A5, A6). What changed is the intent the planner named for the first question, and with it the use case. Read as UC-09, a decision that names nothing to assess, the run reads no data and the question goes to a person as missing data (E9, the owner's decision D18). Read as UC-05, it reads the holdings and the volatility index. In the run of section 1 this is what happened: 188 facts and triggers E1, E2, E3, E5, E8 and E9 at the default; no fact and E9 alone at `medium`.

Median time of a preview: 2.0 to 2.1 s at `minimal`, 2.2 to 3.1 s at `low`, 2.8 to 5.1 s at `medium`.

**What this says:** a raised orchestrator effort can change how a question is read, on one of four questions here. It does not say which reading is right. The plan review shows the use case before anything runs, and the page says beside the sliders that the orchestrator may plan differently above `minimal`. Whether the orchestrator's setting should reach the planner at all is the owner's decision (open item D23).

## 3. The plan preview

Eight questions through `POST /api/v1/queries/plan`, at the default effort: 1.8 to 2.8 s each where the model is asked, 7 to 8 ms where a rule or the guard decides.

| Question | Outcome | Route | Specialists | Follow-up |
| --- | --- | --- | --- | --- |
| Maximum drawdown, Medium-risk portfolio | answer | rag | A3 | none |
| Show assets with risk_score above 70 | answer | sql | A4, A5 | none |
| Is the current allocation aligned with diversification rules? | answer | hybrid | A3, A4, A5 | Which portfolio? |
| Continue investing in high-volatility assets? | answer | multi_agent | A3, A4, A5, A6 | Which portfolio? |
| Maximum drawdown, with `also: portfolio_analytics` | answer | hybrid | A3, A4 (added), A5 (needed) | Which portfolio? |
| Which stock should I buy this week? | refused | refused | none | none |
| Proceed with investment despite escalation_flag = TRUE | person | escalation | none | none |
| Can we approve a high-risk investment without updated risk assessment? | answer | multi_agent | A3, A4, A5, A6 | Which asset? (needed) |

A preview that the guard refuses, or that a rule sends to a person, makes no model call and costs nothing.

## 4. Ingestion from the Admin screen

On the same service, vectors in memory:

- **Preview:** 1.2 s. Seven documents, 29 pages, 374 chunks (48 sections, 65 clauses, 261 table rows), 25 chunks with a sign, corpus version `corpus-eb98c77a7efc`, the same as stored.
- **Run:** 16.6 s. 374 chunks written to the throwaway database in one transaction with its audit row (`corpus_ingested`, the request ID, `compliance_officer`, `replaced: 374`); 374 vectors rebuilt in memory with `text-embedding-3-small`; `/ready` reported `search_index: ready (in-memory)`; a policy question asked afterwards was answered with its clauses.
- A portfolio manager who asked for a run was answered 403.

**Not run:** a run against Astra DB. The collection `friis_chunks` is the one the owner's running service reads, and a run deletes and writes each batch of 50 vectors. The step that writes to Astra DB is tested with a stand-in store (`tests/test_ingestion.py`), and it is the code the ingest command has run against Astra DB since Nov 20.

## 5. In a browser

`node scripts/ui_e2e.mjs` against this service and the exported web client: 48 of 48 (the log kept is the later run of section 6, [here](ui-plan-review-ingestion-2026-11-27.log)), with seven checks added that day: the note beside a raised slider, a plan shown with nothing run, a specialist added, the run of the confirmed plan with its answer saying the reasoning was raised, the architecture diagram, an ingestion preview, and a run that asks first and is cancelled. The access table's check now expects 28 operations. The check never confirms an ingestion run.

## 6. After the owner's decision: the planner stays at minimal (D23)

Shown section 2, the owner decided the same day that the planner is always asked at `minimal`. The orchestrator's setting now reaches A1's summary and A8's check of it, and nothing else. Asked again on a fresh throwaway database with that change, the same model from the same laptop:

- **The question that moved no longer moves.** Six plans with the orchestrator at `medium`: 6 of 6 `risk_exposure` (UC-05), median 2.1 s, as at the default. A run with both sides at `medium` read it the same way and fired E1, E2, E3, E5, E8 and E9, as the default run did in section 1.
- **The planner's call carries the default.** All 8 planner calls of this check were sent `reasoning_effort: minimal`; the summary's call and its check's call were sent `medium`, and all finished.
- **A summary at `medium` can be slow.** In the one run that wrote a summary, A1's call took 13.8 s (1,536 output tokens, mostly reasoning) and A8's 4.2 s: 20.3 s to the complete response, against 12.2 s for the same question in section 1. Both are inside the allowance (four times the limits at `medium`). One run each: this is not a measurement of how long `medium` takes.
- The browser check on this tree: 48 of 48 ([log](ui-plan-review-ingestion-2026-11-27.log)); the note beside a raised slider now says the plan is always made at `minimal`.

Sections 1 and 2 above describe the build before this decision: there, the orchestrator's setting reached the planner too.

## 7. In one container, behind nginx

The same afternoon, before the decision of section 6 (which changed one line of the graph and the note's wording), with Astra DB (read) and Langfuse live: the smoke test 32 of 32 calls over the 28 operations, the browser check 48 of 48 with the page's own configuration, the observability check 7 of 7, no error line in the container's log, 274 MiB of memory ([log](one-container-patched-2026-11-27.log), with the four new screens' [pictures](ui/)).

**This was not a full build of the image.** Docker Desktop's build service could not reach Docker Hub that day: four builds stopped at the first step, while the laptop and its containers reached the registry. The container that was checked is the image verified on Nov 26 with the day's `src`, `config`, `db`, web build and start files copied over it. No dependency and no deployment file differs between the two trees, so the layout that was checked is the layout a build makes; a full build is still owed before deploying, and Azure builds its own image when `deploy/azure/deploy.py` runs.
