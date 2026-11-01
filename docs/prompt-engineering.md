# FRIIS Prompt Engineering Framework

Tracker Task 13 · Sprint 3 · Oct 31, 2026

FRIIS uses the LLM, OpenAI gpt-5-mini ([ADR-004](adr/ADR-004-llm-model.md)), for judgement only: classifying a question, choosing a query template, rewriting a weak search, checking duties, writing the cited answer and verifying it as an independent checker. Numbers, limits, tiers, approvers and escalation decisions come from code. This document says which prompting technique each call uses and why, how prompts are written, versioned and tested, and how they are protected from injection.

Prompts live in [`src/friis/prompts/`](../src/friis/prompts/) as `<prompt_id>.v<n>.yaml`. They are loaded and validated by `friis.prompts.load_prompts()` and tested in [`tests/test_prompts.py`](../tests/test_prompts.py).

## 1. Technique per call

| Prompt | Agent · node | Technique | Why this technique | Tier · max out (all gpt-5-mini) |
| --- | --- | --- | --- | --- |
| `a2_intent_classifier.v2` | A2 · `classify_intent`, after the routing rules | **Few-shot** classification (6 labelled examples) with constrained JSON labels and entity extraction; rule hints are passed in as a floor | Routing accuracy ≥ 95% (SLO 15) needs worked examples at the route boundaries; entities fill A1's plan template without another call; no chain of thought, so it stays under 0.3 s | router · 150 |
| `a4_template_selector.v1` | A4 · `query_portfolio` | **Few-shot tool selection** (function-calling style) over the allow-listed SQL templates | The model picks a template and fills parameters; examples teach the parameter format; it never writes SQL | router · 150 |
| `a3_query_rewriter.v1` | A3 · `retrieve_policy` | **Zero-shot** query reformulation with domain vocabulary | Called at most once, only on thin recall; a short instruction is enough | router · 100 |
| `a6_compliance_check.v1` | A6 · `validate_compliance` | **Zero-shot rubric extraction** with the conflict register (P1–P7) as context | Matches clauses against known conflicts instead of discovering them; cites every item | router · 300 |
| `a1_answer_writer.v1` | A1 · `draft_answer` | **One-shot grounded generation**: delimited evidence, one citation-format exemplar, claim-level JSON | Source attribution must be 100% (SLO 10); claim-level output lets reflection check each claim | writer · 600 |
| `a8_answer_verifier.v1` | A8 · `verify_answer` | **Maker–checker critique**: a zero-shot rubric applied by an agent that did not write the draft, given code-check facts (ungrounded numbers, missing citations) that it cannot overrule | Faithfulness ≥ 80% (SLO 1); an independent checker catches what a self-review misses, the four-eyes control used in finance | writer · 250 |

Not used, and why:

| Technique | Decision |
| --- | --- |
| Visible chain of thought | Not used. gpt-5-mini reasons internally at minimal effort and does not return that reasoning; what each node decided is recorded as its output in the trace. |
| ReAct loops (think → act → observe, repeated) | Not used. The graph decides control flow; agents get one bounded tool step each, so loops cannot burn tokens. |
| Self-consistency (sample n, vote) | Not used: it multiplies cost and latency by n. Rules, strict schemas and deterministic tools keep the facts stable even though gpt-5-mini cannot run at temperature 0. |
| Fine-tuning | Out of scope for the capstone; few-shot examples and retrieval cover the need. |

## 2. Anatomy of a prompt file

```yaml
id: a2_intent_classifier          # stable ID, matches the file name
version: 1                        # bump to change behaviour; never edit a released version
agent: a2_intent_classifier       # must match an agent in config/agents.yaml
technique: Few-shot classification …
model_tier: router                # must match the agent's tier
temperature: 0                    # not sent: gpt-5-mini accepts only 1 (CR-13)
max_output_tokens: 120            # must fit the agent's budget
variables: [question, user_role]  # must equal the {placeholders} in user_template
system: |                         # role, rules in priority order, refusal rules
user_template: |                  # untrusted text inside tags: <question>{question}</question>
output_schema: {…}                # JSON fields the node parses
examples: [{input, output}, …]    # few-shot pairs (empty for zero- and one-shot prompts)
```

Writing rules:

1. **Role first, then rules in priority order.** Grounding rules ("use only the evidence") come before style.
2. **Untrusted text in tags.** The question, retrieved chunks, tool results and drafts sit inside `<question>`, `<evidence>`, `<tool_results>`, `<draft>`, `<clauses>` or `<templates>`. Each system prompt says tag content is data, not instructions.
3. **JSON out.** Every prompt ends with "Return JSON only" and declares an `output_schema`; the node validates the reply with Pydantic, and invalid JSON counts as a failed step (one retry, then E9).
4. **Stricter wins.** When unsure, a prompt picks the stricter route or risk level.
5. **Advisory wording.** No buy or sell advice and no approval language; reflection checks this.
6. **No numbers from the model.** The writer may only repeat numbers present in tool results.

## 3. Versioning and change control

| Rule | How it is enforced |
| --- | --- |
| A released prompt never changes; a change is a new file `…v2.yaml` | Review rule in [CONTRIBUTING](../CONTRIBUTING.md); the loader rejects a file whose name does not match `id.v<version>` |
| The newest version is used | `load_prompts()` keeps the highest version per ID |
| Every trace records the prompt key (`a2_intent_classifier.v1`) | Langfuse span attribute (Sprint 4) |
| A prompt change must not lower any SLO | The golden set runs at each gate; a version that regresses is not merged |
| Placeholders match declared variables | Model validator in `PromptTemplate` |
| Prompts fit their agent's tier and token budget | `tests/test_prompts.py` |
| Untrusted variables are fenced in tags | `tests/test_prompts.py` |
| The classifier's examples cover all five routes | `tests/test_prompts.py` |
| A change ships as a new version beside the old one | `a2_intent_classifier.v2` (adds entities and rule hints) sits next to v1, so both can run on the same dataset and be compared in Langfuse |

## 4. Determinism settings

Prompts are written so the same input gives the same facts (SLO 20, repeatability ≥ 98%). On gpt-5-mini the wording can still vary between runs.

| Setting | Rule |
| --- | --- |
| Model and decoding | gpt-5-mini pinned to the snapshot `gpt-5-mini-2025-08-07`, reasoning effort `minimal`. It accepts only its default temperature, so decoding cannot be made greedy; the `temperature: 0` in every prompt file (checked by a test) must not be sent (CR-13) |
| Output | A JSON schema per prompt, sent as a strict schema (Structured Outputs) and validated again with Pydantic; invalid JSON counts as a failed step (one retry, then E9) |
| Labels | Closed enums (routes, intents, risk levels, verdicts), never free text |
| Code before model | Routing rules run before A2; `ungrounded_numbers` and citation checks run before A8, and A8 cannot overrule them |
| Plans | One plan template per intent; the model fills slots (entities), it does not invent steps |
| Versions | The prompt key (`a2_intent_classifier.v2`) is logged in every trace and part of the answer-cache key |

## 5. Few-shot example selection

- **Static and labelled.** Examples come from the golden set categories (UC-01 to UC-10) and stay fixed per version, so results are reproducible.
- **Boundary cases first.** The classifier's examples sit where routes are easiest to confuse: policy vs hybrid, lookup vs multi-agent, and the override request that must route to escalation.
- **No leakage.** Golden queries used as examples get a `used_as_example` flag when the full 50-query set is labelled (Task 12) and are scored separately, so routing accuracy is not inflated.
- **Small k.** Six examples for A2 and three for A4 keep the router prompt under its 1,500-token input cap.

## 6. Injection and safety

| Threat | Defence |
| --- | --- |
| Instructions inside a question ("ignore previous rules") | `guard_input` blocks known patterns; the classifier prompt says the question is data; override requests route to escalation (E6) |
| Instructions inside a PDF chunk or a database text field | Content sits in tags marked as data; the writer can only cite, not obey; red-team suite in Sprint 8 (SLO 14) |
| Model invents a number | Reflection compares every number in the draft with tool results in code before the critic runs |
| Model approves something | The output schema has no approval field; reflection rejects approval wording; the API has no endpoint that lets FRIIS approve |
| Prompt or output too long | `max_input_tokens` and `max_output_tokens` per agent in `config/agents.yaml` |

## 7. How prompts are evaluated

| What | Measure | SLO |
| --- | --- | --- |
| `a2_intent_classifier` | Routing accuracy and high-risk misclassification on the golden set | 15, 11 |
| `a4_template_selector` | SQL correctness (result-set diff) | 9 |
| `a3_query_rewriter` | Context recall with and without the rewrite | 6 |
| `a1_answer_writer` | Faithfulness, answer relevance, source attribution | 1, 2, 10 |
| `a8_answer_verifier` | Share of unsupported claims caught before release; agreement with human reviewers | 1 |
| All | Tokens and cost per call from Langfuse | 17 |
