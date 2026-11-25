# FRIIS web client

The React client for FRIIS (Tracker Task 30). It replaced the Streamlit chat on Nov 14, 2026.

| Screen | Address | What it does |
| --- | --- | --- |
| Ask | `#/ask` | A conversation. Sends a question to `POST /api/v1/queries/stream` and lights the agent pipeline while it runs. Each answer is a card that says who decides (answered by FRIIS, with a person, or refused), with tabs for the answer, its sources and the trace of the run. |
| Sign-off queue | `#/queue` | For a risk manager, a compliance officer or the CIO: the tickets (waiting, decided or all, with a search), one ticket's six-part context packet, and the decision form. The navigation shows how many wait. |
| Operations | `#/operations` | For the same three roles: the service against its targets, the recent requests with each one's steps (a question or a decision also links to its Langfuse trace), the log, and a live feed. `#/operations?request=<id>` opens one request. |
| Service status | `#/status` | The API's readiness checks and version, and which API this page talks to. |

## Run it

```bash
npm ci
npm run dev        # http://localhost:5173, with the API on http://localhost:8000
```

The API accepts this origin by default. For any other origin, set `FRIIS_CORS_ORIGINS` on the API, for example `'["https://<user>.github.io"]'`.

## Commands

| Command | What it checks or does |
| --- | --- |
| `npm run check` | Everything below, in order. CI runs this. |
| `npm run api:check` | Regenerates `src/api/schema.ts` from `../docs/openapi.json` and fails if it changed: the client and the contract must agree. |
| `npm run lint` | ESLint. |
| `npm run typecheck` | TypeScript, strict. |
| `npm run test` | Vitest and Testing Library. |
| `npm run build` | The static site, in `dist/`. |

## How it stays in step with the API

- **Types come from the contract.** `src/api/schema.ts` is generated from `docs/openapi.json`, the reviewed contract. After an API change, run `npm run api:generate` and fix what no longer compiles. Never edit `schema.ts` by hand.
- **Tests use the contract's examples.** `src/test/contract.ts` reads the example responses out of `docs/openapi.json`. The backend's tests hold those examples to what the API really returns, so a screen tested on them is tested on real responses.

## Where the API is

The address is read at run time from `config.json`, served next to `index.html`:

```json
{ "apiUrl": "http://localhost:8000" }
```

One build therefore runs against any backend: replace that file when deploying, and nothing is compiled in. If the file is missing, the client falls back to `http://localhost:8000`.

## Signing in

The client does not decide how to log in: it asks the API (`GET /api/v1/auth/config`) when it opens, so the page and the API cannot disagree (`src/App.tsx`, `src/auth.ts`).

- **`auth0`**: one button leaves for Auth0's own login page (Authorization Code with PKCE). This page never sees a password. It comes back with an access token for the FRIIS API, held in memory only, sends it with every request, and asks the API who that token is (`GET /api/v1/auth/me`) to know the role. The Auth0 SDK is downloaded only in this mode. A login that Auth0 accepts and FRIIS does not (no FRIIS role) is said plainly, with a way to log out.
- **`jwt`**: FRIIS's own email-and-password form; the session lasts for the tab.
- **`header`** (development): no login; the role is chosen in the page.

## What an answer shows

An answer is a card (`src/components/AnswerSheet.tsx`):

- **The head:** who decides (FRIIS answered, a person has it, or it was refused), what was read, who chose the route (a rule or GPT-5 Mini), and the confidence against the 0.70 line below which a person decides. A refusal shows no confidence: a rule decided it before any agent ran.
- **The run diagram** (`src/components/Pipeline.tsx`), in two rows. "Plan and gather": the guard, A2's classification, A1's plan, and the specialists the plan sent out. Two specialists in one column went out together, joined by a fork and marked "at the same time"; one the plan left out is dashed, "not needed". "Write and check": the draft, its verification, the triggers, and the summary with its critique. Each step is done, working, waiting or not needed, with what it found and how long it took. It is built from the stream's events, so it moves while the question runs, and two specialists of one stage are shown working at once. Before any question it says what each step does.
- **Answer.** First the summary, when there is one: two or three sentences in FRIIS's own words, each pointing at the numbered sources it rests on. GPT-5 Mini writes it and A8 checks it; while it is being written the card already shows the checked evidence (the stream's `released` event), and if its check did not pass, the card says so. Then the evidence: each policy clause as a quotation under its reference, and database rows as a table; a column heading sorts it. `src/answer.ts` reads the answer's lines into those parts; a line it does not recognise stays a paragraph.
- **Sources:** numbered. A reference such as `[2]` in the summary or beside a clause opens this tab with that source marked.
- **Trace:** each step signed by the agent that did it (the plan, what GPT-5 Mini proposed, each report, the summary and its critique), and the request ID, to copy. A reviewer opens the same request on the Operations dashboard from here.

## The operations dashboard

`src/views/OperationsView.tsx`, for reviewers. It reads four endpoints, `GET /api/v1/ops/summary`, `/requests`, `/requests/{request_id}` and `/logs`, every five seconds while "Live" is on, and the live feed (`/ops/stream`, server-sent events).

- **Six figures** in one ruled band: questions, P95 latency on a single route (target 3 s) and on a full risk review (6 s), cost a question (target $0.02), model calls and tokens, server errors. A figure with a target has a bar: the tick in the middle is the target, so a bar past the tick has missed it, and it turns red.
- **Charts** (`src/charts/`, hand-drawn SVG, no chart library): seconds per question as dots against the target line, and bars for questions by route and tickets by trigger. One hue; every value is printed, so nothing depends on hovering. A dot opens that question's steps.
- **Requests:** the questions first, every other request one click away. "Steps" opens a drawer with the request's steps as a timeline, where two specialists that ran together start at the same point; a step opens to show what it decided (the plan shows what GPT-5 Mini proposed and what code added). "Langfuse" opens the same trace there, where the text is (with `FRIIS_TRACE_CONTENT=1`).
- **Log** and **Live feed:** the service's recent log lines by level, and requests, tickets and the last minute's numbers as they happen.

The dashboard shows what a step decided, never a question or an answer, and only what the API process holds since it started. History is in Langfuse and Prometheus.

## Look

Three rules, stated at the top of `src/styles.css`:

1. **Type says where words come from.** IBM Plex Sans is FRIIS speaking, IBM Plex Serif is a policy document being quoted, IBM Plex Mono is an identifier. All three are bundled.
2. **Colour says state and nothing else:** green where FRIIS answered, amber where a person has the question, red where it was refused or failed. One accent, cobalt, marks what can be pressed and what the run diagram has done.
3. **Lines, not shadows.** Panels are ruled; only what floats (the trace drawer, a chart's tooltip) casts a shadow.

**Themes.** Every colour is one pair, `light-dark(light, dark)`, and the root's `color-scheme` picks the half in use. With no choice made the page follows the device, live. The control in the rail shows System, Light and Dark and marks the one in force (`src/theme.ts`); a choice sets `data-theme`, which only sets `color-scheme`. `index.html` applies a remembered choice before the first paint. Add a colour as a pair, never as a rule under a theme selector: on Nov 25 the light theme left the rail dark because one part of the page had its own dark colours (review log F53). `light-dark()` needs a browser from 2024 or later.

## Debugging a screen

The Playwright MCP server is in the repository's `.mcp.json` (`playwright`, headless Chrome, an in-memory profile). In Claude Code it gives a browser to drive: open a page, read its console messages and network requests, take a screenshot, set the device's theme (`browser_emulate_media`). Reproduce a reported fault there before changing code; both faults of Nov 25 (F52, F53) were found that way.

Two things to know when a screen looks wrong:

- **The API does not reload; this client does.** After a backend change, restart `./start.sh`. A page that is newer than its API says "The API is older than this page" where it used to say "Not Found".
- `scripts/ui_e2e.mjs` fails on any refused request and any console error, so a 404 no screen shows is still caught.

## Hosting

The build is plain static files and makes no assumption about its host:

- every asset path is relative (`base: "./"` in `vite.config.ts`), so it runs under any path, such as `https://<user>.github.io/<repository>/`;
- screens are named in the URL hash (`#/queue`), so the host needs no rewrite rules;
- the fonts are bundled, so the page calls no third party.

## Not built yet

- **A real Auth0 login.** The Auth0 screen is built and tested against a stand-in; no tenant exists yet (open item A9). Until then the API runs in `header` mode and the role is chosen in the page.
- **Conversation history from the server.** The page keeps one thread per visit and shows its own earlier answers; it does not yet reload a thread through `GET /api/v1/threads/{thread_id}`.
