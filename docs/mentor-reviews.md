# FRIIS Mentor Reviews

Nov 6, 13 and 15, 2026, and the core deliverables list of Nov 27 · the mentor's questions in one record · merged Nov 25, 2026

Each section keeps the answers as they were given on its date. Where the build has moved on, a line marked **Since then** says what is true today. For the current design, read the [architecture](architecture.md), the [RAG pipeline](rag-pipeline.md) and the [backend walkthrough](backend-walkthrough.md).

## The sessions at a glance

| Date | Subject | Code as of | Asked |
| --- | --- | --- | --- |
| Nov 6 | Backend wiring: what was built and tested | steps 1–5 of ADR-005 | A status brief, six decisions |
| Nov 13 | RAG, determinism and evaluation | `32ae68d` (Prototype 1) | Seven questions |
| Nov 15 | RAG storage and multi-agent design | `4ee9c5e` | Eleven questions (R1–R5, M1–M6) |
| Nov 27 | The core deliverables list | `64c5a54` | 32 items by course: eleven answered on Nov 15, 21 answered here |

## What has changed since these answers

| Answer given | True today |
| --- | --- |
| Rank fusion, then MMR, keeps the top 5 chunks (Nov 13) | Rank fusion, then the best chunk of each section. MMR was replaced on Nov 24 (review log F44) |
| Embeddings are cached by a hash of the text (Nov 13) | Nothing is cached ([ADR-012](adr/ADR-012-model-on-every-question-nothing-cached.md)) |
| A2 calls the model only when no rule decides (Nov 13, 15) | A2 asks GPT-5 Mini on every question; a route that the rules settle still stands |
| A router over fixed sequential routes; the parallel steps wait for D1 (Nov 15) | A supervisor (A1) over four specialists, with two parallel stages ([ADR-013](adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)). The mentor's confirmation is still open (D1) |
| The model writes the answer from the evidence (Nov 13) | Code renders the answer from the evidence ([ADR-010](adr/ADR-010-evidence-rendered-answers.md)). The model writes only a short summary, which A8 checks |
| A8 runs only code checks (Nov 13, 15) | A8 also asks the model to check the summary. Its verdict can drop a summary and nothing else |
| The judge model cannot be gpt-5-mini (Nov 6, 13) | The owner chose gpt-5-mini as the judge on Nov 20 (D3). Reports say so, because it may score its own model kindly |
| RAGAS will score RAG quality (Nov 13) | RAGAS was not adopted. FRIIS's own judge (`friis.evaluation.judge`) and code checks score every SLO |
| Astra DB and Langfuse wait for keys (Nov 13, 15) | Langfuse is live since Nov 15 and Astra DB since Nov 20 |
| 14 of 20 SLOs are not measured (Nov 13) | Every SLO is measured. Latency is the one that fails ([readiness review](production-readiness.md)) |
| Streamlit UI, 15 endpoints, 271 tests (Nov 6) | A React web client on Next.js, 28 operations, 1,280 backend tests |

## Nov 6 · Backend wiring

**What was built that day**

- The backend was wired through step 5 of 12 ([ADR-005](adr/ADR-005-protocols-and-cloud.md)): Swagger as the reviewed contract, one event stream for every question, a request ID on every response, two SSE streams, Prometheus metrics, and tickets in PostgreSQL with an append-only audit log.
- 15 endpoints were live. Both question endpoints failed closed to an E9 ticket, because the agent graph did not exist yet.
- Two review findings were closed: CR-03 (request IDs on errors) and CR-05 (tickets lost on restart).

**How it was tested**

| Measure | Nov 6 |
| --- | --- |
| Tests | 271 passing, in twelve layers from property tests to chaos and mutation testing |
| Branch coverage | 98.6% (CI fails under 95%) |
| Mutation score | 553 of 564 planted bugs caught; the other 11 cannot change behaviour |
| Races | 40 reviewers racing across two connection pools record exactly one decision |
| Load (laptop, 50 users, 20 s) | On PostgreSQL: 355 requests/s, question P95 528 ms, zero errors |
| Security | bandit clean, no known vulnerable dependency |

**What testing found.** Eight defects and eight test gaps, all fixed:

| # | Defect | Impact |
| --- | --- | --- |
| F6 | `limit_check` reported 16.76% + 7.40% + 0.84% = 25.00% as breaching a 25% limit | A compliant portfolio would have been escalated |
| F7 | The reviewer queue returned every ticket ever opened | Under load it slowed everything: 323 → 528 requests/s once bounded |
| F4 | `{"score": false}` returned Tier 1; negative allocations passed every limit | Wrong risk tiers from bad input |
| F8 | A NUL character in a question became a 500 on PostgreSQL | One store crashed where the other accepted |
| F1–F3, F5 | Contract errors: a missing `Allow` header, an optional header marked required, undocumented statuses | Clients built from Swagger would be wrong |
| M1–M8 | Tests that would not notice a planted bug, such as E7 firing on either condition instead of both | Gaps closed; mutation score 93.6% → 98.0% |

**Decisions asked for**

1. The API decisions M1–M9 ([API reference](api.md)).
2. The order of the remaining steps: the agent core (model client, RAG, graph) before gRPC and login.
3. Payments: scope, provider and test mode only.
4. Docker for RAG, because the local PostgreSQL lacked pgvector.
5. The embedding model and the judge model.
6. The open review findings ([review log](review-log.md)).

**Since then:** the agent core was built first, as proposed. The embedding model is `text-embedding-3-small` and the vectors are in Astra DB, so pgvector was not needed. Login is built (Auth0, [ADR-011](adr/ADR-011-login-with-auth0.md)); a real tenant is still the owner's to create. No payment provider has been chosen.

## Nov 13 · RAG, determinism and evaluation

### 1. What framework is used for RAG?

**None.** FRIIS does not use LangChain or LlamaIndex retrievers. The pipeline is its own code in `src/friis/retrieval/`:

| Part | Used for |
| --- | --- |
| pdfplumber | Reading the seven policy PDFs, tables included |
| `text-embedding-3-small` (1536 dimensions) | Embeddings |
| Astra DB (collection `friis_chunks`, cosine) | Vector store |
| PostgreSQL (`document_chunks`) | Chunk text, citations, the keyword index |
| LangGraph | Runs the agents; A3 calls retrieval as its tool |

Why its own code: every step is a short function that can be tested alone, ties are broken by chunk ID so results repeat, and citations come from stored metadata, never from the model.

### 2. What pattern do ingestion and retrieval use?

**Ingestion follows the documents' structure.**

1. **Tables first.** Each table row becomes one chunk with its column headers, so a limit is never separated from what it limits.
2. **Sections, not token counts.** Text is split at the numbered headings. Each section is a parent chunk and each clause a child chunk (parent–child, or "small-to-big").
3. **Metadata on every chunk:** document, section, page, a stable chunk ID, and the corpus version (a hash of the PDF bytes).
4. **Split storage:** text and the keyword index in PostgreSQL, vectors in Astra DB.

The result is 374 chunks from 7 documents.

**Retrieval is hybrid search with a corrective grade.**

1. **Query understanding, with no model:** a glossary adds the documents' own wording.
2. **Two searches:** vector similarity (top 20) and PostgreSQL full-text search (top 20).
3. **Fusion:** reciprocal rank fusion (k = 60) merges the two lists, and the top 5 are kept.
4. **Small-to-big:** each hit carries its parent section as context; the citation stays on the clause.
5. **Corrective grade:** on a weak result the model rewrites the query once. If it is still weak, the question goes to a person (E9).
6. **Known conflicts first:** when a question touches one of the seven known policy conflicts ([ADR-002](adr/ADR-002-policy-conflicts.md)), both clauses are quoted and the stricter rule applies.

**Since then:** step 3 keeps the best chunk of each section instead of using MMR. Measured with the real embedding model on Nov 25: context precision 0.763 and recall 0.834. The table of Course 5's RAG patterns is now in the [backend walkthrough](backend-walkthrough.md), section 7.

### 3. Is the output deterministic?

**Yes for every fact.**

| Part of the answer | How it is fixed |
| --- | --- |
| Numbers (holdings, limits, scores, returns) | SQL from allow-listed templates and a calculator. The model never writes SQL |
| Risk tier, limit checks, triggers E1–E9 | Code applies `config/policy_limits.yaml` |
| Retrieved clauses and their order | Fixed fusion and ranking; ties broken by chunk ID |
| Citations | From chunk metadata and tool names |
| Confidence | A fixed formula, below |

**Controls on the model:** a pinned snapshot (`gpt-5-mini-2025-08-07`) with minimal reasoning effort, JSON replies whose shape the code checks, labels from closed sets, and a maximum number of output tokens on every prompt.

**The confidence value:**

`confidence = 0.60 × supported claims ÷ all claims + 0.25 × retrieval strength + 0.15 × routing agreement`

- **Cap:** 0.50 when any number is ungrounded or the verifier says "escalate".
- **Floor:** below 0.70, the answer goes to a person (E9).

**Since then:** the answer's wording is fixed too, because code renders it from the evidence. Repeatability (SLO 20) is measured: the same facts in 120 of 120 questions over three live runs on Nov 25.

### 4. Is the output formatted with citations?

**Yes.** Every response is JSON (`QueryResponse`, published in Swagger) with the answer, the route, the risk level, the confidence, the citations, the data's provenance and the escalation.

- A claim about a policy cites `FRIIS-DOC-00x §n` and its page. A claim about data cites the tool and the table it read.
- Citations come from chunk metadata, so the model cannot invent a section number.
- A8 checks each claim's sources against the clauses actually retrieved and the tools actually called.

**Since then:** source attribution (SLO 10) is measured by code at 1.000.

### 5. What RAG prompt pattern is applied?

**Grounded generation with a separate checker (maker–checker).**

- **Delimited evidence:** retrieved clauses and tool results go in marked blocks, and the prompt says the text inside is data, not instructions.
- **Rules in priority order:** use only the evidence; take every number from a tool result; cite every claim; when sources conflict, state both and apply the stricter; never approve or advise a trade.
- **JSON output** with a cap on output tokens.
- **Not used, by decision:** visible chain of thought, ReAct loops, self-consistency voting, fine-tuning.

**Since then:** these rules now govern the summary prompt (`a1_answer_summary`) and its checker (`a8_answer_verifier`). The planner prompt (`a2_intent_classifier`) is few-shot and returns the intent and the specialists from closed lists. Prompts are versioned YAML files in `src/friis/prompts/`, pinned in `config/agents.yaml`.

### 6. Are we measuring SLOs?

**Yes.** The targets are in `config/slos.yaml`, the harness is `python -m friis.evaluation run`, and the golden set has 120 questions whose ground truth comes from the documents and the data, never from FRIIS. On Nov 13 six SLOs were measured, offline and without the model.

**Read with care, then and now:**

- **Routing on the golden set is an upper bound**, because the rules were tuned with those questions visible. Reworded sets test it properly (D8).
- **Small samples:** high-risk misclassification and risk classification rest on 5 and 8 questions.

**Since then:** every SLO is measured, live. The values and their reports are in the [readiness review](production-readiness.md) and [eval/README.md](../eval/README.md).

### 7. Langfuse or RAGAS?

The answer on Nov 13 was "both, for different jobs". **Since then:** Langfuse stores the datasets and a trace for each request and each evaluation item ([observability](observability.md)). RAGAS was not adopted: FRIIS's own code checks and its judge score the SLOs.

## Nov 15 · RAG storage and multi-agent design

### R1. How are embeddings stored?

Each of the 374 chunks is embedded as 1536 numbers and stored in two places:

| Store | Holds | Why |
| --- | --- | --- |
| Vector store (Astra DB) | Chunk ID, the vector, document, section, corpus version | Similarity search |
| PostgreSQL (`document_chunks`) | Chunk ID, text, section title, page, parent chunk, a full-text index | Citations and keyword search always come from here |

Without Astra DB keys, an in-memory store with one unit-length row per chunk stands in. In PostgreSQL with pgvector, the same thing would be a column of type `vector(1536)`.

### R2 and R3. Which operators search embeddings, and when to use each?

These are pgvector's operators. Each returns a distance, so a smaller value is a closer match.

| Operator | Measures | Use it for |
| --- | --- | --- |
| `<=>` | Cosine distance: the angle between two vectors | Text embeddings. It compares direction (meaning) and ignores length |
| `<#>` | Negative inner product | Vectors already of length 1. It then ranks exactly like cosine and is slightly cheaper |
| `<->` | L2 (Euclidean) distance | Coordinates and numeric features, where magnitude matters |

FRIIS uses cosine. `text-embedding-3-small` returns unit-length vectors, so cosine and inner product would rank the same.

### R4. Which index, and when?

| Index | How it is built | Good for | Cost |
| --- | --- | --- | --- |
| None (exact) | Every vector is compared | Up to a few thousand vectors | Slower as data grows; recall is 100% |
| IVFFlat | k-means clusters; needs data first | Large tables, fast builds, low memory | Lower recall unless more clusters are probed |
| HNSW | A layered neighbour graph, built row by row | Best speed and recall; data that keeps changing | Slower build, more memory |

With 374 chunks, exact search takes about a millisecond. In Astra DB the service manages a graph index, so FRIIS chooses only the metric.

### R5. How does indexing work internally?

**IVFFlat searches only the nearest clusters.** `lists` sets how many clusters exist and `probes` how many are searched; more probes means better recall and a slower query.

```mermaid
flowchart LR
  v["All vectors"] --> km["k-means"] --> c["Cluster centres (lists)"]
  q["Query vector"] --> near["Find the nearest centres (probes)"]
  c --> near
  near --> scan["Compare only the vectors in those clusters"] --> top["Top k"]
```

**HNSW walks a layered graph from coarse to fine**, like motorway, road, street. Each vector links to its `m` nearest neighbours, and `ef_search` sets how many candidates are kept.

```mermaid
flowchart TB
  q["Query vector"] --> a["Top layer: few nodes, long links"]
  a --> b["Middle layer: start from the closest node found"]
  b --> c["Bottom layer: every vector, short links"]
  c --> top["Top k"]
```

### M1. Which framework?

**LangGraph** ([ADR-001](adr/ADR-001-orchestration-framework.md)). Each agent is a node, and all nodes read and write one shared state. CrewAI was considered and not chosen, because FRIIS needs bounded steps and state that code can check.

### M2 to M4. How many agents, in what flow, and which pattern?

Eight agents (A1–A8), plus a guard that is code. On Nov 15 the answer was a router over five fixed sequential routes, with a reflection loop and corrective retrieval.

**Since then** ([ADR-013](adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)):

| Pattern | Where in FRIIS today |
| --- | --- |
| Hierarchical supervisor | A1 plans once and sends out A3 to A6; every specialist reports back to it |
| Parallel stages | A3 with A4, then A5 with A6 |
| Reflection, maker–checker | A8 checks A1's draft (one redraft), and A1's summary (one rewrite) |
| Corrective RAG | A3 grades its retrieval and rewrites the query once |
| Human in the loop | A7 hands any high-risk or uncertain case to a reviewer |
| Guardrails | Code before A2, on retrieved text, and on the answer's wording |

It is not ReAct: agents do not choose their next step freely. The plan comes from a closed list and code holds it to the rules' floor. The flow diagram is in the [backend walkthrough](backend-walkthrough.md), section 5.

### M5. How are cost, quality and latency optimised?

| Goal | What FRIIS does |
| --- | --- |
| Cost | Few model calls with short JSON replies; caps on calls and on spend per question |
| Quality | Code computes every number; A8 rejects an ungrounded number or an unknown source; a rejected draft is never released |
| Latency | Retrieval off the event loop; the two searches at once; connections kept open; a time limit on every model call with a fallback |

On Nov 15, live: $0.0005 a question, task success 0.708, and a policy answer in 5.3 s at the median.

**Since then** (Nov 25, 3 × 120, GPT-5 Mini on Azure East US 2, from the laptop): $0.00036 a question, task success 0.958, and P95 3.2 s to the checked answer on a single route (7.3 s to the complete response with its summary). The 3 s target is still missed.

### M6. Handover

**Between agents:** there are no direct calls. Each agent writes its result to the shared state, and the graph's edges decide who runs next. A step that cannot get its data records a gap, which forces an escalation.

**From FRIIS to a person:**

- **When:** any of nine triggers fires, such as a risk score above 70, an override request, conflicting sources, low confidence or missing data.
- **To whom:** the trigger decides (Risk Manager, Compliance and Legal, CRO, or a human analyst).
- **With what:** a ticket with a six-part packet: the conversation, the clauses quoted, the rows read, the risk tier, the confidence and the reasoning trace.
- **Rule:** FRIIS approves nothing. A reviewer decides once.
- **Not built:** resuming the same conversation after the decision. The run ends when the ticket opens.

## Nov 27 · The core deliverables list

The list has 32 items by course. Eleven were answered on Nov 15 (R1 to R5 and M1 to M6, above). The other 21 are answered here. Each says whether FRIIS does it, so nothing is claimed that the code does not show; the [project review](project-audit.md) holds every item to its evidence.

| Group | Met | Partly | Not in FRIIS |
| --- | --- | --- | --- |
| RAG (5) | All five, answered in R1 to R5 | | |
| Multi-agent (6) | All six, answered in M1 to M6; the flow diagram is in the [project documentation](PROJECT.md), section 6.1 | | |
| Course 2 (5) | Agent control, observability platform, LCEL (one chain), frontend | Auth0: built, no real login yet | |
| Course 1 (6) | Testing, database, endpoints, data types and errors, code quality | Protocols: REST and SSE | gRPC, WebSocket |
| Cloud and platform (6) | Neon, Microsoft Foundry, Langfuse | Auth0 | GitHub Pages, Vercel |
| Optional homework (4) | Why multi-agent | Skills | PyPI, an M365 agent |

### Course 2

**1. How is a single agent's behaviour controlled?** By the harness around the model, not by the model.

| Control | In FRIIS |
| --- | --- |
| The prompt | One versioned file per prompt, pinned in `config/agents.yaml`; the reply must fit a JSON schema |
| A budget | Each agent has a limit on steps, model calls, tool calls, tokens in and out, and seconds |
| Its tools | Two or three named tools per agent, each called with a time limit and one retry (`tools/guarded.py`) |
| A closed choice | The planner picks specialists from a list of four; it cannot invent a step |
| Guardrails | Code before the model, on the text it reads, and on the answer's wording |
| A checker | A8 verifies the draft; a draft rejected twice is never released |
| Fail closed | Any error, timeout or exceeded budget becomes a ticket |

**2. Which observability platform, and what does it cover?** Langfuse.

| Area | What FRIIS keeps there |
| --- | --- |
| Prompt management | 15 prompt versions; the pinned one is labelled `production`; each model call links to its version, so cost and latency can be read per version |
| Tracing | One trace per question: each agent's step, each model call with tokens and cost, each search and tool |
| Evaluation | 31 score definitions; scores named by who judged: `code.`, `judge.`, `human.` |
| Datasets | 129 golden questions and 40 attacks |
| Automated tests | An evaluation run published as an experiment on a dataset |
| Manual tests | A queue in which a person marks each answer. Nobody has read an item yet |

**3. Auth0 and OAuth 2.0.** The web client is a single-page application, so it uses the authorization code flow with PKCE and holds no client secret.

1. The browser sends the user to Auth0 with a code challenge.
2. Auth0 logs the user in and returns a one-time code.
3. The browser exchanges the code and its verifier for an access token.
4. Every API call carries the token. The API checks its signature with Auth0's public keys (RS256), its issuer, its audience and its expiry, and reads one FRIIS role from a claim.

**State:** built, tested against a stand-in tenant, and working on the deployed site: since Nov 27 a login through the owner's Auth0 tenant gets in (A9, closed on Nov 28). The first real login, on Nov 26, was refused because the tokens carried no role then.

**4. LCEL.** LangChain Expression Language composes steps with the pipe operator, `prompt | model | parser`, and every piece can be invoked, streamed or batched the same way.

**FRIIS uses it in one place: the evaluation's judge** (`src/friis/evaluation/judge.py`, added Nov 27). Judging one answer is a straight line with no branch, which is what LCEL is for:

```python
self.chain = (
    RunnablePassthrough.assign(values=RunnableLambda(self._read))  # what the prompt needs
    | RunnablePassthrough.assign(reply=RunnableLambda(self._ask))  # the model
    | RunnableLambda(self._score)  # the reply, as scores
)
scores = await self.chain.ainvoke({"item": item, "obs": obs})
```

| Piece | What it does here |
| --- | --- |
| The pipe operator | Joins the steps: each one's output is the next one's input |
| `RunnableLambda` | Makes one of FRIIS's own functions a step |
| `RunnablePassthrough.assign` | Runs a step and adds its result to what flows on, so the last step still has the item beside the reply |
| `ainvoke`, `abatch` | Every chain gets these for free: one answer, or several at once |

- **The model step is FRIIS's own client,** not a LangChain chat model. So the prompt version, the cost per question and the trace are exactly what they were, and three live questions judged through the chain on Nov 27 read back as before.
- **Why not in a question's own path?** That path has branches, parallel stages and loops (a redraft, a rewrite), and a plan that code must hold to the rules. That is a graph, so it is LangGraph. LCEL fits the one part that is a straight line.

**5. Which frontend components?** React 19 on Next.js 16, exported as static files, in TypeScript.

| Part | What it is |
| --- | --- |
| Five screens | Ask, Sign-off queue, Operations, Admin, Service status (`frontend/src/app/`) |
| The answer card | The run graph, and tabs for the answer, its sources and its trace |
| The shell | A rail, a command palette, toasts, the request drawer (`frontend/src/desk/`, `ui/`) |
| Charts | Hand-drawn SVG: a bar list and a latency chart (`frontend/src/charts/`) |
| Login | `@auth0/auth0-spa-js` |
| Types | Generated from `docs/openapi.json`, never written by hand |

### Course 1

**1. Testing.** 1,192 backend tests and 132 web client tests. Branch coverage is 97.88%, and a build fails under 95%.

| Kind | Example |
| --- | --- |
| Unit | A risk score of 78 is Tier 4 (`test_risk_tier.py`) |
| Integration | The ticket store and the SQL tool on a real PostgreSQL (`test_postgres.py`) |
| Contract | The API against `docs/openapi.json` (`test_openapi.py`) |
| Property | Hypothesis tries inputs nobody wrote down (`test_properties.py`) |
| Concurrency and chaos | 40 reviewers racing on one ticket; the database down |
| Mutation | Small bugs planted in the money and safety logic must be caught (`scripts/mutation_gate.py`) |
| End to end | The smoke test over all 28 operations; a real browser driving the pages |

**2. Protocols.**

| Protocol | In FRIIS | Why |
| --- | --- | --- |
| REST | Yes: 25 live operations, JSON, one error shape | Simple, cacheable semantics, readable in Swagger |
| Server-sent events | Yes: the answer stream and the operations feed | The server pushes one way over plain HTTP, and the browser reconnects by itself |
| WebSocket | No | It is for two-way traffic; FRIIS's streams are one-way |
| gRPC | No | Planned for an agent service and cut ([ADR-005](adr/ADR-005-protocols-and-cloud.md)); it suits typed calls between services |
| MCP | Yes: the read-only tools, for other clients | `python -m friis.mcp_server` |

**3. Connecting to the database.** psycopg 3 with an async connection pool, opened when the application starts (`db/pool.py`). Connections are autocommit, each statement has a five-second limit, and an idle connection is tested before use. The address is Neon's direct one; a local PostgreSQL is chosen only if Neon does not answer at startup. Astra DB is reached over HTTPS with `astrapy`.

**4. API endpoints.** 28 operations, listed in the [project documentation](PROJECT.md), section 7.

**5. Python data types, and custom error handling.**

| Type | Count | Used for |
| --- | --- | --- |
| Pydantic `BaseModel` | 83 | Everything that crosses a boundary: requests, responses, configuration, evaluation items |
| Frozen `dataclass` | 40 | Values inside the service: a retrieved clause, a tool's result, a span |
| `Protocol` | 10 | Interfaces: a vector store, an embedder, a model client |
| Enumeration | 4 | Closed sets: routes, ticket states |
| `TypedDict` | 1 | The graph's shared state |
| `Literal`, `Annotated`, `SecretStr` | | A fixed set of values, a constrained field, a secret that never prints |

**Errors:** 17 exception types say what failed (`LLMUnavailable`, `BudgetExceeded`, `TicketAlreadyDecidedError`). `api/errors.py` turns each into one response shape, RFC 9457, with the request ID.

**6. Code quality tools.** ruff for lint and format, mypy in strict mode, bandit and semgrep for insecure patterns, pip-audit and npm audit for dependencies, eslint and tsc for the web client, pre-commit before each commit. pylint is not used: ruff does its job here.

### Cloud and platform

| Platform | State |
| --- | --- |
| Neon | In use: the production database |
| Microsoft Foundry | In use: GPT-5 Mini and `text-embedding-3-small` on Azure OpenAI, East US 2 |
| Langfuse | In use: Langfuse Cloud |
| Auth0 | In use: the deployed site's login since Nov 27, and a login gets in (A9 closed on Nov 28) |
| GitHub Pages | A workflow is written and has never run; the repository is on GitLab |
| Vercel | Not used: the web client is static files inside the one container image |
| Where FRIIS runs | Azure Container Apps, East US 2, since Nov 27: one container behind one HTTPS address |

### Optional homework

**1. A Python library on PyPI.** FRIIS builds as a package (`pyproject.toml`, hatchling), and `uv build` then `uv publish` would upload it. It has not been published.

**2. Optimising tokens with SKILL.md.** A skill keeps a short name and description in view and loads its body only when used. FRIIS's four specialists are published in that format in Langfuse. At run time the same idea is in code: the planner reads one sentence per specialist, and only the specialists it picks run. Other limits: tokens in and out per agent, the last five exchanges, the best chunk of each section. A question costs $0.00035 on average.

**3. Socratic learning with an M365 agent.** Not part of FRIIS, and not built. Such an agent is described by a name, a description, instructions and skills; a FRIIS agent has the same four parts in `config/agents.yaml`, its prompt file and its tools.

**4. Why multi-agent?**

- **Different evidence needs different tools.** Documents, SQL rows, risk rules and compliance duties each have their own specialist with two or three tools.
- **The maker is not the checker.** A8 verifies what A1 drafts.
- **Each agent has its own budget,** and a trace shows which one spent what.
- **Stages run at the same time,** which a single agent's loop cannot do.
- **The honest counterpoint:** a simple lookup needs one specialist, and FRIIS sends out only one. Most of the work is code: a lookup makes one model call, and no question may make more than eight.

## Decisions asked of the mentor, and where each stands

| Decision | Asked | Today |
| --- | --- | --- |
| D1: parallel steps or the sequential pattern | Nov 13, 15 | The owner chose the hierarchical pattern with parallel stages and it is built; on Nov 26 the owner settled it, keeping the switch to sequential |
| D2: sign-off of ADR-001 and ADR-002 for Gate 1 | Nov 13 | Closed on Nov 27 without a mentor's signature: the owner accepts both as the project's decision-maker. What reviewers say of them on Nov 28 is recorded here |
| D3: the judge model | Nov 6, 13 | Decided by the owner on Nov 20: gpt-5-mini |
| API decisions M1–M9 | Nov 6 | In the [API reference](api.md) |

Every open item is in [docs/tracker/open-items.yaml](tracker/open-items.yaml).
