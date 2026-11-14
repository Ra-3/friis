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

## Hosting

The build is plain static files and makes no assumption about its host:

- every asset path is relative (`base: "./"` in `vite.config.ts`), so it runs under any path, such as `https://<user>.github.io/<repository>/`;
- screens are named in the URL hash (`#/queue`), so the host needs no rewrite rules;
- the fonts are bundled, so the page calls no third party.

## Not built yet

- **Sign-in.** The role is chosen in the page and sent as `X-FRIIS-Role`, as Swagger's Authorize button does. JWT login is a planned backend step (CR-06); the role switch goes when it lands.
- **Conversation history from the server.** The page keeps one thread per visit and shows its own earlier answers; it does not yet reload a thread through `GET /api/v1/threads/{thread_id}`.
