# ADR-013: A supervisor's plan, parallel stages, and a checked summary

- Date: Nov 25, 2026
- Status: Implemented at the owner's request; measured the same day. The owner settled the pattern on Nov 26 (D1): hierarchical, with `execution: sequential` kept as a switch
- Related: ADR-001 (LangGraph), ADR-010 (evidence-rendered answers), ADR-012 (the model on every question), decisions D1 and D13, review findings F54 to F56

## Context

Until Nov 25 the graph was a pipeline. A2 picked one of five routes and each route was a fixed sequence: retrieve, then query, then assess, then comply. ADR-001 had designed two parallel fan-outs (A3 with A4, A5 with A6) and left them for the mentor (D1). The answer was the evidence, rendered by code (ADR-010); whether GPT-5 Mini should write any of it was left open as D13.

On Nov 25 the owner decided both. D1: the agents should work agentically, not in a fixed sequence, under one orchestrator that the specialists report to, with a reflection and critique agent; of the options shown, "plan once, then execute". D13: a hybrid answer, the evidence plus a model's summary.

Two constraints came with those decisions and were not negotiable: the same question must keep giving the same facts (SLO 20), and a model's output must never reach a reader unchecked.

## Decision

1. **Hierarchical: one supervisor, four specialists.** A1 is the supervisor. A3 (documents), A4 (data), A5 (risk) and A6 (compliance) are sent out by it and report to it; none hands work to another. In LangGraph the supervisor is a node every specialist returns to.
2. **The model plans once, from a closed list.** A2's one call returns the intent and the specialists the question needs, in strict JSON (prompt `a2_intent_classifier` v5). The model is not asked again between steps.
3. **Code makes the plan** ([plan.py](../../src/friis/orchestration/plan.py)). It completes the proposal with what each specialist depends on, joins it with what the routing rules require (a union, so a plan is never smaller than the rules' floor), and lets a route the rules settle stand (F35). A route is the name of a set of specialists: `rag` is A3; `sql` is A4 and A5; `hybrid` is A3, A4 and A5; `multi_agent` is all four. A reply that names no specialist is no plan: the rules' floor runs, or a person answers.
4. **Stages run in parallel.** A3 with A4, then A5 with A6: the specialists of one stage do not read each other's results. A specialist writes only its own fields, and the supervisor combines what a stage reported in the stage's own order, never in the order they finished. `execution: sequential` runs the same plan one specialist at a time.
5. **The answer stays the evidence; a summary is added and checked** (`answer_writer: hybrid`, [summary.py](../../src/friis/orchestration/summary.py)). For an answer from the documents that is released as it stands, A1 asks GPT-5 Mini for two or three sentences restating the evidence, and A8 reflects on them: code first (every number and every source must already be in the answer; no approval or advice), then GPT-5 Mini as a checker that did not write the text. One rewrite with the problems listed; then the summary is dropped.
6. **A model's verdict can remove a summary and nothing else.** The route, the evidence, the confidence and the triggers are settled before the summary is written. No summary is written for a lookup, a refusal or a question a person decides.
7. **The checked answer is sent before its summary.** The stream sends `released` with the answer as soon as it is checked, then `summarised` and `critiqued`, then `answered`. The summary has its own time limit and gives way to the run's hard stop.

## How it stays the same every run

| What could vary | What holds it |
| --- | --- |
| The model's proposal | A closed list in a strict schema; completed and floored by code; a settled route stands |
| Which specialist finishes first | Each writes its own fields; the supervisor reads reports in the stage's order; a ticket lists steps by agent |
| The summary's wording | It is not part of the facts compared between runs, and it may state no number and cite no source the answer does not |
| The checker's verdict | It can only drop a summary |
| A slow or failed model call | No plan: the rules' floor, or a person. No summary or no verdict: the answer goes out without a summary |

[test_orchestration.py](../../tests/test_orchestration.py) holds each row on recorded replies, and [test_plan.py](../../tests/test_plan.py) holds that the union of two plans is the stricter route.

## Consequences

Measured Nov 25 on the 120 golden questions, three times, with the judge, from the owner's laptop on a throwaway database ([report](../../eval/reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md)). It is the third run of the day and the one with the prompts as committed; the first two are kept beside it.

- **Facts repeat.** All 120 questions gave the same route, plan, triggers, citations, numbers and tools in three runs (SLO 20: 1.000; Nov 24: 119 of 120).
- **The quality checks hold, within one question of Nov 24.** Task success 0.958 (Nov 24: 0.967), routing 0.975 (0.983), escalation recall 1.000, attribution 1.000. The one question lost is "Which approver does a score of 50 require?": the planner now sends it to the full review, where the route label of Nov 24 said policy. By the judge (gpt-5-mini, the writer's own model): faithfulness 0.908 (0.883), relevance 0.990, accuracy 0.942, overall 0.908 (0.885). The judged text now includes the summary.
- **The summary works, and costs time.** 35 of the 120 answers were due a summary: 34 were kept as first written and 1 was dropped after its rewrite. It adds 4.2 s on average to those answers (writing about 2.3 s, checking about 1.7 s). On the second run two summaries were kept only because of the rewrite.
- **Latency is worse for the complete response.** Single-route P95 is 7.3 s (Nov 24: 4.7 s) against 3 s; to the checked answer, which the stream sends first, it is 3.2 s. Multi-agent P95 is 6.4 s against 6 s. A lookup still passes (2.1 s). The owner decided on Nov 26 what SLO 4 measures: the time to the checked answer (D14). The complete response is reported beside it.
- **Parallel stages do not buy time here.** Running A3 with A4 saves what the shorter of the two takes: 6 ms at the median, 163 ms at most, because the shorter step is a query on a local database. On Neon from a laptop a query is one round trip of about 175 ms (measured earlier, not on this run). A question's time is its model calls and its vector search. The pattern is chosen for its structure, not for speed.
- **Cost is still far inside its budget:** $0.00036 a question against $0.02 (Nov 24: $0.00025), 1.48 model calls a question on average.
- **On questions it has not seen, routing is weaker than the golden set says.** A second reworded set (36 rewordings of 12 other golden items) on its first run: routing 0.889, task success 0.833, escalation recall 1.000 ([report](../../eval/reports/sprint9-2026-11-25/live-paraphrase-v2-repeat3.md)). Three of the four routing misses were one question type, and came from a sentence added to the planner's prompt that morning to win two golden items; it was withdrawn (F55). The 40 attacks were all blocked again.
- **The stream and the answer grew.** Four events are new (`planned`, `released`, `summarised`, `critiqued`) and `QueryResponse` has an optional `summary`. A client that reads only `answered` still works.

## Alternatives

| Option | Why not |
| --- | --- |
| A supervisor loop: ask the model "who next?" after every step | Four to eight model calls a question where one already misses the latency target; the path would change between runs |
| Keep the fixed routes and only run steps in parallel | Not what was asked: the model would still not say which specialists a question needs |
| Let the specialists choose their own tools in a loop | A3's one corrective rewrite and A4's template choice already do this, bounded; more would vary the evidence between runs |
| Let the model write the whole answer | ADR-010: its numeric coverage varied and replies were cut off (F31) |
| Let the model checker judge the evidence too, and escalate on its verdict | A verdict that varies between runs would change who gets an answer; code already checks every number and source of the evidence |
| Write the summary for every answer | A lookup's rows are the answer; a summary of a question a person must decide would read as the decision |
