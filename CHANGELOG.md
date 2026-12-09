# Changelog

What changed in FRIIS, release by release, newest first. Each release is one of the tracker's prototypes or the go-live; the commit named beside it is the state it describes. Findings (`F..`) are in the [review log](docs/review-log.md) and decisions (`D..`, `ADR-..`) in [docs/adr](docs/adr) and the [open items](docs/tracker/open-items.yaml).

**Tags:** `v0.1`, `v0.2` and `v0.9` were set on Nov 27, 2026, on the commits named below, and `v1.0` waits for the go-live. The package's own version stays `0.1.0` until then: it is written into the API's reviewed contract, and moves with `v1.0`.

## 1.0: go-live (not released)

FRIIS is at a public address since Nov 27 (tracker Task 56, open item A7), checked there with a login of each role, and its latency is measured where it runs (D9). The site's login is at Auth0 since that evening, and a login got in the same day (A9, closed by the owner on Nov 28). The release waits for the tag.

**Since 0.9, not yet tagged** (the night of Nov 27; review log F100 to F104):

- **Deployed** to Azure Container Apps, with `--build local`, `--image-only`, a check that logs in (`scripts/cloud_check.py`) and SLO 4 measured where it runs.
- **Live flow** on the Operations screen: the newest question's path as a process flow, an architecture flow and a user flow, each decision a diamond that says how it went (F106). The architecture flow is a control flow diagram from top to bottom, layer by layer, and a call's line is lit only when the call was made (F109).
- **Diagrams in the dark theme:** boxes lighter than the panel under them, on the live flow, the run graph and Admin's architecture diagram (F110).
- **The user flow in three lanes** (asker, FRIIS, reviewer), each box saying what its step decided (F111).
- **A Tech stack tab** on the live flow: the libraries and packages, how Python wires one question, where RAG comes in, and the seven agentic design patterns, marked where the newest question used them (F112).
- **One gap between a screen's blocks** on every screen; the live flow no longer touches the tiles above it (F113).
- **Sign-off queue:** a waiting ticket's decision box is a popup behind a round button, as on the Ask screen (F107).
- **In a trace:** the output guardrail as a step of its own, and the two SLOs one question can be held to (`slo.answer_ms`, `slo.latency_met`, `slo.cost_usd`, `slo.cost_met`).
- **In Langfuse:** four code evaluators generated from the app's own tables, with two rules; datasets that describe themselves, and a third, `friis-reworded-v7`.
- **An agent's call is tried three times at most.**
- The dashboard times the checked answer, the figure SLO 4 measures (F101).

**Nov 30, found by the checks before that deployment** (review log F130 to F132):

- **Fixed:** the Operations summary could answer 500 when a request ended while it was read.
- **The way back across a migration:** `deploy/undo-0008-0011.sql`, and the runbook says when an older image alone is not enough.
- **SLO 4 measured with uploads on**, twice, beside the live site (F133): 2.950 s and 2.431 s on a single route (3 s), 2.618 s and 2.559 s multi-agent (6 s).

**On the live site since Dec 1, its open seats not switched on** (ADR-021; review log F134 to F139):

- **Fixed:** an upload whose file name holds a number, or whose page begins under a numbered heading of the page before, could send a good answer to a person (F138).
- **One visitor sees nothing of another's:** conversations and tickets are their own, and Operations does not say who asked. Until now a visitor could read another's conversation and the tickets that quote a private upload.
- **Every upload is its uploader's alone** until a reviewer shares it, one of the four roles' as well, and one that nobody shares is removed by itself after a day. "Remove all my documents" removes them at once.
- **Up to five PDFs together:** chosen, checked with nothing stored, then ingested with one button (`?check=true` on the upload call). A person holds five, uploads wait their turn, and a file there is no room for is refused before it is read.
- **At most five visitors** are in at once, however each got in (`FRIIS_VISITORS_MAX`).
- **What a visitor asks is never sent to Langfuse,** whatever `FRIIS_TRACE_CONTENT` says.
- No migration, and no new operation (38).

**On the live site since Nov 30, not switched on** (built on Nov 28; ADR-016; review log F121 to F123):

- **Open seats and approval by email**, behind `FRIIS_ACCESS_APPROVAL=email`: the first five Google logins get in by themselves, and for every later account the owner gets an email with Approve and Deny. Three operations (`askAccess`, `readAccessRequest`, `decideAccessRequest`), migration 0008, and a page outside the login, `/access/`.
- **The protected view:** whoever gets in this way is a Chief Investment Officer who reads and asks, and may not decide a ticket or run the ingestion (`cio_protected` in the token, `CallerInfo.protected`).
- **Auth0's post-login Action is a file** with its own tests, `deploy/auth0/post-login.js` (`make action`).
- `deploy/azure/deploy.py --approval` puts the new keys and settings on the app that exists and touches nothing else.

**On the live site since Nov 30** (built on Nov 29; ADR-020; review log F129):

- **A Documents screen**, for every role: the seven policy documents by their PDFs' names with when each was last ingested, the uploads, and a history of what was added, shared and removed, with the PDF's name, the time and the role.
- **A policy document opens in a popup** as its own PDF, with a second tab that shows it as FRIIS reads it. An upload opens with its passages; its file is still not kept.
- **The upload is there.** Ask keeps one line with a link, and Admin's Documents tab is gone.
- **Two operations** (`readDocumentFile`, `listDocumentChanges`; 38 in all) and migration 0011 (`document_chunks.ingested_at`, `removed_documents`).
- **A removed document's name is kept**, and told only to whoever could see the document.
- **A conversation is still there** when the reader comes back to Ask from another screen.
- **Fixed:** Admin's Data tab named an upload's version as the corpus's; the smoke test could not read a reply that is not text.

**On the live site since Nov 30, switched on with uploads** (built on Nov 29; ADR-019; review log F127; part of uploads, `FRIIS_UPLOADS=on`):

- **A ninth agent, the document screener (A9)**, works on an uploaded document before anything of it is stored. Three tools that are code (`withhold_orders`, `redact_text`, `corpus_relevance`) and one GPT-5 Mini call at most (prompt `a9_document_screener`). It is declared under `upload_agents` in `config/agents.yaml`: no question's path changes.
- **A passage that gives its reader an order is taken out**, and the rest of the document is kept. Until now the whole document was refused. A document that lost a passage is its uploader's alone until a reviewer shares it, whoever uploaded it.
- **Personal data and keys are masked** with a fixed mark, `[removed: email address]`, before the text is embedded: email addresses, phone numbers, account, card and ID numbers, keys and passwords.
- **A document about another subject is refused**: its passages are measured against the seven shipped documents, and GPT-5 Mini gives one of two labels where that measure is undecided. No verdict is no upload (503).
- **What was done is kept with the document** (`CorpusDocument.screening`, migration 0010) and shown after an upload and on Admin's Documents tab. Admin's Agents tab shows the ninth agent (`upload_agents` in the configuration).
- The agent rewrites nothing: every stored word is the document's own.
- **An answer that quotes an uploaded document beside FRIIS's own policies says how they compare**: its summary states what the policies say, what the upload says, and whether they differ (prompts `a1_upload_comparison` and `a8_comparison_verifier`, asked in the summary's and the checker's place; review log F128). Code sends back a comparison that passes over either in silence.

**On the live site and switched on since Nov 30** (built on Nov 28; ADR-018; review log F125):

- **Uploaded policy documents**, behind `FRIIS_UPLOADS=on`: a PDF added from the Ask screen joins the corpus, in the same table and the same vector collection as the seven, and every question searches it. Five operations (`listDocuments`, `readDocument`, `uploadDocument`, `shareDocument`, `removeDocument`); the contract has 36.
- **A visitor's upload is their own** until a reviewer who may act shares it from Admin's new Documents tab; one of the four roles' is shared at once.
- **Guardrails on a file:** read by a child process with limits on time and memory, no file it may write and no key in its environment, and its reply checked against the limits again; text only; 5 MB, 40 pages, 400 passages; characters a screen does not draw removed, and look-alike letters folded for the guard; the whole document refused if any passage gives its reader an order (changed on Nov 29, above); the file itself not kept; three uploads a person, which holds when two end at the same moment.
- **An answer says where each source is from**: a citation carries `uploaded`, `title` and `found_by` (the vector search, the keyword search, or both), and the Sources tab shows it for every source. A ticket marks each quoted clause that comes from an uploaded document and names the document.
- **A 405 names every method its path has** (found by fuzzing: FastAPI answers for the first route of a path only).
- An evaluation reads the shipped documents only, and ingesting the seven again leaves uploads alone.

**On the live site since Nov 30** (built on Nov 28; ADR-017; review log F124):

- **Figures on an answer** (`QueryResponse.figures`): the answer's numbers, drawn. Code builds each figure beside the finding it illustrates, from the rows the question read; no model call and no query is added. Bars and lines are drawn by Recharts, which the page fetches when an answer has a chart; two pictographs (so many of so many, and a marked step) are FRIIS's own.

## 0.9: Prototype 3, the product (Nov 27, 2026; Sprint 9)

Commit: the one tagged `v0.9`, which follows `d53806b`. A reviewer can use FRIIS in a browser, log in, read what the service is doing and what it runs on.

### Added

- **A web client** on Next.js 16, a static export with five screens: Ask, the sign-off queue, Operations, Admin and Service status ([ADR-014](docs/adr/ADR-014-nextjs-static-export.md)).
- **Login with Auth0**, with sign-up and the owner's approval, and FRIIS's own login as the other mode ([ADR-011](docs/adr/ADR-011-login-with-auth0.md)).
- **A portfolio manager reads their own portfolios only** ([ADR-015](docs/adr/ADR-015-a-portfolio-managers-own-portfolios.md)).
- **A supervisor's plan with two parallel stages, and a checked summary** above the evidence ([ADR-013](docs/adr/ADR-013-supervisor-plan-parallel-stages-checked-summary.md)).
- **The plan before a run**, a specialist added by the asker, two reasoning settings, and ingestion started from the Admin screen (F90 to F93).
- **Langfuse beyond traces:** prompts, skills, score definitions, a dashboard and a review queue (F86).
- **One container for a public address**, with a script for Azure Container Apps and a Blueprint for Render ([ADR-009](docs/adr/ADR-009-deployment-and-vendor-neutrality.md)).
- **A rate limit on the public address:** questions and logins, per caller (F94).
- **One LCEL chain** in the evaluation's judge (F89).

### Changed

- GPT-5 Mini is asked on every question and nothing is cached ([ADR-012](docs/adr/ADR-012-model-on-every-question-nothing-cached.md)).
- SLO 4 is the time to the checked answer (D14).
- The documents' signs are read as signs (≤, ≥, →), and the corpus was ingested again (F56).
- The planner is always asked with minimal reasoning effort (D23).
- Conversation turns older than 30 days are deleted at each start, as the documents said they were (F75).
- A summary may not tell the reader what to do (F80).
- Three wordings that reworded questions kept using are read as they are meant: what a rule requires ("need to", "required") is not a lookup, "risk limits" are the risk thresholds, and "what the fund holds" lists its holdings (F97).

### Measured

The 129 golden questions, judged, GPT-5 Mini on Azure East US 2, from the owner's laptop, Nov 26 ([report](eval/reports/sprint9-2026-11-26/live-golden-129-judged.md)): task success 0.953, routing 0.977, escalation recall 1.000, faithfulness 0.905. SLO 4 fails from the laptop: P95 3.423 s on a single route against 3 s.

## 0.2: Prototype 2, the measured build (Nov 20, 2026; Sprint 6)

Commit `eca2fbd`. A supervisor over sequential specialists, a reflection loop, and the five mandatory scenarios passing live.

### Added

- Astra DB as the vector database ([ADR-007](docs/adr/ADR-007-astra-db-vectors.md)); external tools ([ADR-008](docs/adr/ADR-008-external-tools.md)).
- The agents and the tools of each question recorded by the evaluation.
- Semgrep in `make security`; a reviewer's workbook for the evaluation sets; a reworded question set.

The judge model for SLOs 1, 2, 5 and 7 followed the same day, in the next commit (`b6dc4e0`).

### Measured

3 × 120 golden questions, live, Nov 20 ([reports](eval/reports/sprint6-2026-11-20/)): the same facts in 120 of 120, escalation recall 1.000, routing 1.000, task success 0.867.

## 0.1: Prototype 1, the first graph (Nov 14, 2026; Sprint 4)

Commit `4ee9c5e`. The agent graph in LangGraph with sequential routes, every number checked and every claim cited, and a first web client in React.

### Added

- The API (FastAPI) with one error shape, request IDs and Swagger as the reviewed contract ([ADR-003](docs/adr/ADR-003-api-design.md)).
- PostgreSQL on Neon with a warned local failover ([ADR-006](docs/adr/ADR-006-neon-database.md)); migrations; the ticket queue with its audit log.
- Ingestion of the seven policy PDFs, hybrid search, the deterministic tools, the escalation triggers E1 to E9.
- GPT-5 Mini through Azure OpenAI ([ADR-004](docs/adr/ADR-004-llm-model.md)); tracing to Langfuse; guardrails on the input, the evidence and the output.
- The golden set and the evaluation harness, with a gate in CI.
