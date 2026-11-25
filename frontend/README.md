# FRIIS web client

The React client for FRIIS (Tracker Task 30). It replaced the Streamlit chat on Nov 14, 2026.

| Screen | Address | What it does |
| --- | --- | --- |
| Ask | `#/ask` | Sends a question to `POST /api/v1/queries/stream` and shows each step while it runs. The answer sheet says who decides (answered by FRIIS, with a person, or refused) and lists its sources beside the text. |
| Sign-off queue | `#/queue` | For a risk manager, a compliance officer or the CIO: the tickets, one ticket's six-part context packet, and the decision form. |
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

An answer is a filed sheet (`src/components/AnswerSheet.tsx`): who decides (FRIIS answered, a person has it, or it was refused), each policy clause as a quotation under its reference, database rows as a table, the numbered sources, the confidence against the 0.70 line below which a person decides, and the routing slip: each step of the run signed by the agent that did it, with who chose the route (a rule or the model). The request ID under it finds the same run in the API's logs and in Langfuse. `src/answer.ts` reads the answer's lines into those parts; a line it does not recognise stays a paragraph.

## Hosting

The build is plain static files and makes no assumption about its host:

- every asset path is relative (`base: "./"` in `vite.config.ts`), so it runs under any path, such as `https://<user>.github.io/<repository>/`;
- screens are named in the URL hash (`#/queue`), so the host needs no rewrite rules;
- the fonts are bundled, so the page calls no third party.

## Not built yet

- **Sign-in.** The role is chosen in the page and sent as `X-FRIIS-Role`, as Swagger's Authorize button does. JWT login is a planned backend step (CR-06); the role switch goes when it lands.
- **Conversation history from the server.** The page keeps one thread per visit and shows its own earlier answers; it does not yet reload a thread through `GET /api/v1/threads/{thread_id}`.
