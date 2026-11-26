# FRIIS web client

The web client for FRIIS (Tracker Task 30): React on Next.js, built with Turbopack and exported as static files. It replaced the Streamlit chat on Nov 14, 2026, and moved from Vite to Next.js on Nov 25 ([ADR-014](../docs/adr/ADR-014-nextjs-static-export.md)).

| Screen | Address | What it does |
| --- | --- | --- |
| Ask | `/` | A conversation. Sends a question to `POST /api/v1/queries/stream` and lights the run graph while it runs. Each answer is a card that says who decides (answered by FRIIS, with a person, or refused), with tabs for the answer, its sources and the trace of the run. `/?ask=<question>` opens with that question in the box, never sent. |
| Sign-off queue | `/queue/` | For a risk manager, a compliance officer or the CIO: the tickets (waiting, decided or all, with a search), one ticket's six-part context packet, and the decision form. The rail shows how many wait. `/queue/?ticket=<id>` opens one ticket. |
| Operations | `/operations/` | For the same three roles: the service against its targets, the recent requests with each one's steps (a question or a decision also links to its Langfuse trace), the log, and a live feed. `/operations/?request=<id>` opens one request, and the address follows the request that is open. |
| Admin | `/admin/` | For the same three roles, read-only: what the service runs on, its agents and what each may spend, the prompts and tools, the policy numbers, who may call each operation, and what the database holds. |
| Service status | `/status/` | The API's readiness checks and version, and which API this page talks to. |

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
| `npm run lint` | ESLint, with Next.js's rules. |
| `npm run typecheck` | TypeScript, strict. |
| `npm run test` | Vitest and Testing Library. |
| `npm run build` | `next build --turbopack`: the static site, in `out/`. |
| `npm run preview` | Serves `out/` on port 5173, as a plain file server would. |

## How it is put together

Next.js is the build tool and the router. The build is a static export (`output: "export"` in `next.config.ts`): plain files, no Node.js in production. The API stays FastAPI.

| Where | What is there |
| --- | --- |
| `src/app/` | One folder for each address. A `page.tsx` there is the address and its title, nothing more. `layout.tsx` is the document every address shares: the fonts, the stylesheets and the script that applies the reader's theme before the first paint. |
| `src/desk/` | The frame every screen is drawn in. `Desk.tsx` finds the API, asks it how to log in, and gives each screen the API and who is asking (`useDesk()`). `Shell.tsx` is the rail, the keys and the command palette. `screens/` holds each address's screen, which reads the address's query. |
| `src/views/`, `src/components/`, `src/charts/` | The screens and their parts. A view takes the API and the role as arguments, so it is tested on its own. |
| `src/ui/` | Movement (`motion.tsx`) and the notices at the corner (`Toasts.tsx`). |
| `src/styles/` | `tokens.css` (every colour, as a pair), `base.css`, `shell.css`, `run.css`, `answer.css`, `screens.css`. |

**The page is drawn in the browser.** At build time there is no API and no reader, so each address's HTML is the opening screen. Nothing may read the browser's storage while the page is first drawn: a remembered choice is read with `useRemembered` (`src/storage.ts`), which React keeps in step with what was drawn at build time.

**Each address loads its own screen.** `src/app/queue/page.tsx` imports only the queue, so a page does not download the other screens.

## How it stays in step with the API

- **Types come from the contract.** `src/api/schema.ts` is generated from `docs/openapi.json`, the reviewed contract. After an API change, run `npm run api:generate` and fix what no longer compiles. Never edit `schema.ts` by hand.
- **Tests use the contract's examples.** `src/test/contract.ts` reads the example responses out of `docs/openapi.json`. The backend's tests hold those examples to what the API really returns, so a screen tested on them is tested on real responses.
- **The tests run without Next.js.** `src/test/setup.ts` stands in for its router and its link, and switches movement off; a test names the address with `goTo()` (`src/test/navigation.ts`).

## Where the API is

The address is read at run time from `config.json`, at the site's root:

```json
{ "apiUrl": "http://localhost:8000" }
```

One build therefore runs against any backend: replace that file when deploying, and nothing is compiled in. If the file is missing, the client falls back to `http://localhost:8000`. An address with no host means this site's own: the one-container image answers `{ "apiUrl": "/" }`, and its nginx passes the API's paths on (`src/config.ts`, [deploy/README.md](../deploy/README.md#one-container-one-address)).

## Signing in

The client does not decide how to log in: it asks the API (`GET /api/v1/auth/config`) when it opens, so the page and the API cannot disagree (`src/desk/Desk.tsx`, `src/auth.ts`).

- **`auth0`**: no secret is involved: this page is static files, so the Auth0 application is a Single Page Application and proves itself with a one-time PKCE code, never a client secret. One button leaves for Auth0's own login page (Authorization Code with PKCE), and "Create an account" for its sign-up page. This page never sees a password. It comes back to the site's root with an access token for the FRIIS API, held in memory only, sends it with every request, and asks the API who that token is (`GET /api/v1/auth/me`) to know the role. The Auth0 SDK is downloaded only in this mode. A login that Auth0 accepts and FRIIS does not (no FRIIS role) is said plainly, with a way to log out. An account that has no role yet sees "Your account is waiting for approval" and "Check again": an administrator approves it by giving it a role at Auth0, and the page knows the case by the problem's `type`, not by its words.
- **`jwt`**: FRIIS's own email-and-password form; the session lasts for the tab.
- **`header`** (development): no login; the role is chosen in the rail.

## What an answer shows

An answer is a card (`src/components/AnswerSheet.tsx`):

- **The head:** who decides (FRIIS answered, a person has it, or it was refused), what was read, who chose the route (a rule, GPT-5 Mini, or the offline stand-in when no model key is set) or what stopped it (the input guardrail, or the access rule for a portfolio that is not the caller's), and a dial for the confidence with a tick at 0.70, the line below which a person decides. A refusal shows no confidence: a rule decided it before any agent ran. A reviewer whose question went to a person gets a link to its ticket.
- **The run graph** (`src/components/Pipeline.tsx`), in two rows joined by wires. "Plan and gather": the guard, A2's classification, A1's plan, and the specialists the plan sent out. Two specialists in one column went out together, joined by a fork and marked "at the same time"; one the plan left out is dashed, "not needed". "Write and check": the draft, its verification, the triggers, and the summary with its critique. Each step is done, working, waiting or not needed, with what it found and how long it took. It is built from the stream's events, so it moves while the question runs. A finished step is blue where code settled it and violet where GPT-5 Mini did; a spark marks the steps that ask the model. The arrow keys move between steps, and a step under the pointer or in focus says what it does. Before any question a light walks the path.
- **Answer.** First the summary, when there is one: two or three sentences in FRIIS's own words, each pointing at the numbered sources it rests on. GPT-5 Mini writes it and A8 checks it; while it is being written the card already shows the checked evidence (the stream's `released` event), and if its check did not pass, the card says so. Then the evidence: each policy clause as a quotation under its reference, and database rows as a table; a column heading sorts it. A source's number and the clause it stands for light up together. `src/answer.ts` reads the answer's lines into those parts; a line it does not recognise stays a paragraph.
- **The scope,** when there is one: a portfolio manager who has logged in reads their own portfolios only, and the card says which ("Limited to the 4 portfolios you manage: …"), so fewer rows are never mistaken for all of them.
- **Sources:** numbered. A number in the summary or beside a clause opens this tab with that source marked.
- **Trace:** each step signed by the agent that did it and when it arrived, and the request ID, to copy. A reviewer opens the same request on the Operations dashboard from here.

## The operations dashboard

`src/views/OperationsView.tsx`, for reviewers. It reads four endpoints, `GET /api/v1/ops/summary`, `/requests`, `/requests/{request_id}` and `/logs`, every five seconds while "Live" is on, and the live feed (`/ops/stream`, server-sent events).

- **Six figures,** each counted up to: questions, P95 latency on a single route (target 3 s) and on a full risk review (6 s), cost a question (target $0.02), model calls and tokens, server errors. Under the server errors a second figure, "Not ready", counts the times `/ready` answered 503: the service was starting, and no request failed. A figure with a target has a bar: the tick in the middle is the target, so a bar past the tick has missed it, and it turns red.
- **Charts** (`src/charts/`, hand-drawn SVG, no chart library): seconds per question as dots against the target line, with the band above the line shaded, and bars for questions by route and tickets by trigger. One hue; every value is printed, so nothing depends on hovering. A dot opens that question's steps.
- **Requests:** the questions first, every other request one click away. "Steps" opens a drawer with the request's steps as a timeline, where two specialists that ran together start at the same point; a model call is violet and everything else blue, as on the run graph. A step opens to show what it decided. "Langfuse" opens the same trace there, where the text is (with `FRIIS_TRACE_CONTENT=1`).
- **Log** and **Live feed:** the service's recent log lines by level, and requests, tickets and the last minute's numbers as they happen.

The dashboard shows what a step decided, never a question or an answer, and only what the API process holds since it started. History is in Langfuse and Prometheus.

## The Admin screen

`src/views/AdminView.tsx`, for reviewers, over `GET /api/v1/admin/configuration` and `/admin/data`, with the policy numbers from `GET /api/v1/policy/limits` and `/policy/escalation-triggers`. It is read-only: the configuration is files, changed by a commit and a restart.

| Tab | What it shows |
| --- | --- |
| Overview | What this process runs on (version, when it started, sign-in, model, database, document search, traces); the graph's four switches with every setting each can take; what one question may spend; the targets. |
| Agents | A map of the eight agents: the supervisor over its four specialists. Choose an agent for its steps, tools, prompts and budget; choose a route to see whom its plan sends out. An agent is marked as asking the model only if the graph calls one of its prompts. |
| Prompts and tools | Each pinned prompt with when the graph calls it, or that it never does; each tool with who may call it. A prompt's text is never sent to the page. |
| Policy | The risk tiers, the limits each document states side by side, who must approve, and the triggers E1 to E9. |
| Access | Every operation against every role, read from the API's own checks. |
| Data | Which database, its migrations, the corpus by document, the reference tables by rows, tickets, conversations. |

## Finding your way without the pointer

- **Ctrl+K (or Cmd+K)** opens the command palette (`src/desk/CommandPalette.tsx`): go to a screen, start from an example question, change the theme or the role, sign out, or open a request by its ID.
- **`g` then a letter** goes to a screen: `a` Ask, `q` queue, `o` Operations, `d` Admin, `s` status. **`/`** goes to the question box. Neither fires while you type in a field.

## Look and movement

The rules are stated at the top of `src/styles/tokens.css`:

1. **Type says where words come from.** Bricolage Grotesque is a heading or a figure, IBM Plex Sans is FRIIS speaking, IBM Plex Serif is a policy document being quoted, IBM Plex Mono is an identifier. All are bundled.
2. **Two colours say who did it:** cobalt is what code did, violet is what GPT-5 Mini did. The run graph, the request timeline, the summary and the agent map all use them the same way.
3. **Three colours say how it ended:** green where FRIIS answered, amber where a person has the question, red where it was refused or failed. Always with words or an icon.

**Themes.** Every colour is one pair, `light-dark(light, dark)`, and the root's `color-scheme` picks the half in use. With no choice made the page follows the device, live. The control in the rail shows System, Light and Dark and marks the one in force (`src/theme.ts`); a choice sets `data-theme`, which only sets `color-scheme`. A script in the document's head applies a remembered choice before the first paint (`src/themeScript.ts`). Add a colour as a pair, never as a rule under a theme selector: on Nov 25 the light theme left the rail dark because one part of the page had its own dark colours (review log F53). `light-dark()` needs a browser from 2024 or later. Every text colour was checked against every surface it sits on, in both themes: 114 pairs, all at or above their contrast floor.

**Movement** shows what changed: a step lighting as the run reaches it, a figure counting up, a drawer sliding in, the marker in the rail moving to the screen you opened. It is CSS where CSS can do it and `motion` where something leaves the page or changes place (`src/ui/motion.tsx`). A reader who asks their device for less motion gets none. An element that moves is written `m.div`, imported from `src/ui/motion.tsx`, never `motion.div`: what makes it move is loaded after the page is shown (`LazyMotion`, strict, which refuses the full component at run time), and that keeps 16 kB out of every first load.

One rule to keep: an arrival animation holds its first frame and leaves nothing behind (`backwards`, never `both`). A transform that stays makes the element the frame of every fixed thing inside it; the request drawer is drawn at the end of the document for the same reason (`Overlay`).

## Debugging a screen

The Playwright MCP server is in the repository's `.mcp.json` (`playwright`, headless Chrome, an in-memory profile). In Claude Code it gives a browser to drive: open a page, read its console messages and network requests, take a screenshot, set the device's theme (`browser_emulate_media`). Reproduce a reported fault there before changing code; both faults of Nov 25 (F52, F53) were found that way.

Two things to know when a screen looks wrong:

- **The API does not reload; this client does.** After a backend change, restart `./start.sh`. A page that is newer than its API says "The API is older than this page" where it used to say "Not Found".
- `scripts/ui_e2e.mjs` fails on any refused request and any console error, so a 404 no screen shows is still caught.

## Hosting

The build is plain static files in `out/`:

- every screen is a folder with its own `index.html`, so the host needs no rewrite rules; an unknown address gets `404.html`;
- scripts, styles and fonts are under `/_next/static/` with a hash in their names, so they may be cached for good;
- the fonts are bundled, so the page calls no third party;
- a site served under a sub-path is built with `FRIIS_BASE_PATH` (GitHub Pages: `/<repository>`). The API's address is not compiled in;
- the one-container image serves these same files from nginx beside the API, at one address (`deploy/single/`).

## Not built yet

- **A real Auth0 login.** The Auth0 screens (log in, create an account, waiting for approval) are built and tested against a stand-in. The owner's tenant exists and passes the check; no login has got a user in yet (open item A9). Until then the API runs in `header` mode and the role is chosen in the page.
- **Conversation history from the server.** The page keeps one thread per visit and shows its own earlier answers; it does not yet reload a thread through `GET /api/v1/threads/{thread_id}`. Leaving the Ask screen ends the conversation on the page.
