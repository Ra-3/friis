# ADR-005: Protocols, RAG placement and cloud readiness

Status: Accepted · Sprint 3 · Nov 6, 2026

## Context

The backend is wired up step by step from here. FRIIS will speak REST, server-sent events (SSE) and gRPC, and will receive webhooks from a payment provider for a subscription service. Each protocol has to earn its place, keep the core rules intact (agents never call each other; only `POST /api/v1/queries` reaches the LLM) and keep working when FRIIS later moves to a cloud host. No cloud provider is chosen yet.

## Decision

| Protocol | Used for | Not used for | Contract | Step |
| --- | --- | --- | --- | --- |
| REST (HTTP + JSON) | Every request and response: questions, login, sign-off decisions, tools, subscription status | Long-running pushes | `docs/openapi.json` and Swagger at `/docs` | 1 |
| SSE | A live operations feed: log tail and SLO metrics (latency, cost per question, escalation rate), for reviewers and admins only, redacted; optionally each answer's progress | Storing logs or metrics: Langfuse keeps traces, and Prometheus scrapes `GET /metrics` | Swagger, as `text/event-stream` responses | 4 |
| Webhook (inbound HTTPS POST) | The payment provider tells FRIIS that a payment or subscription changed, at `POST /api/v1/payments/webhook` | Taking payments: the user pays on the provider's hosted checkout page, and FRIIS never sees card details | Swagger (it is an ordinary route) | 7 |
| gRPC | Between the FastAPI gateway and the agent service: the LangGraph graph runs in its own container, and the gateway calls it once per question, with progress events streamed back | Calls between agents: they keep sharing `FriisState` in one process, so checkpoints, `interrupt()` and resume keep working | A `.proto` file, with server reflection so `grpcurl` and Postman can list the methods | 8 |

**One service, many doors.** Every protocol is a thin adapter over the same use case. The service yields one typed series of events; REST returns the last one, SSE forwards each one, and gRPC maps them to proto messages. Validation, escalation and audit cannot differ between protocols.

**Swagger is the reviewed contract.** Every operation has a readable `operationId` (`askQuestion`, `decideEscalation`), named examples taken from the starter data and checked against the code, error responses documented as `application/problem+json`, the `X-Request-ID` and `X-Response-Time-ms` headers, and the role as one security scheme (the Authorize button). `tests/test_openapi.py` fails when the running app no longer matches `docs/openapi.json`, so every API change is a reviewable diff.

**The payment webhook** verifies the provider's signature before reading the body, records each provider event ID once (a repeated delivery changes nothing), answers within the provider's timeout and does the rest after replying. The user's screen learns the result from a REST call (`GET` of the subscription status) when the provider redirects back. The paywall is a FastAPI dependency on the paid routes that answers `402 Payment Required`.

**Store only what FRIIS needs.** Each stored field must serve login, the paywall, audit or idempotency:

| Stored | Why |
| --- | --- |
| User: email, password hash, role, created and last-login times | Login and role-based access |
| Subscription: provider customer ID, provider subscription ID, plan, status, current period end | The paywall |
| Payment event: provider event ID, event type, received time, outcome | Processing each event once, and audit |

Never stored: card numbers or any card details (not even brand or last four digits), bank or UPI details, billing addresses, phone numbers, names beyond what login needs, raw webhook payloads, and plain-text passwords. Logs redact email addresses and provider IDs. Deleting a user removes their user and subscription rows; payment events keep only the provider IDs needed for audit.

**RAG lives in the agent service.** A3 and A6 call the retrieval pipeline in process. Ingestion (parse, chunk, embed, index into pgvector) runs as an offline job, started by a command or the admin endpoint `POST /api/v1/ingestions`. Neither the gateway nor any protocol adapter touches the index. The embedding model must be chosen before ingestion is built, because it fixes the vector dimension.

**Cloud-ready provisions, applied in every step:**

1. Configuration comes only from environment variables (`FRIIS_*`, `UVICORN_ROOT_PATH`). Secrets (the OpenAI key, the JWT signing key, the payment provider's API and webhook secrets) come from the environment too, filled from the cloud's secret manager later, never baked into an image.
2. Containers hold no state: tickets, checkpoints, users and subscriptions live in Postgres. The in-memory ticket store (CR-05) goes before running more than one replica. Live SSE events reach the right replica through Postgres `LISTEN/NOTIFY` before any new message broker is considered.
3. The database is plain PostgreSQL with pgvector, which the managed Postgres services of AWS, Google Cloud and Azure all offer. Schema changes become versioned migrations (tool chosen in step 5), because managed databases do not run the `db/init` scripts.
4. The policy PDFs are read through one storage interface: a local folder now, object storage later.
5. Probes: `/health` and `/ready` (which gains a database check in step 5); the gRPC agent service implements the standard gRPC health service.
6. Load balancers: gRPC needs HTTP/2 end to end; SSE needs response buffering switched off, and FastAPI's `EventSourceResponse` sends keep-alive comments; the webhook URL must be public HTTPS, so locally it is tested with the provider's CLI or a tunnel.
7. Logs go to stdout as JSON, metrics to `GET /metrics` in Prometheus format, traces to Langfuse.
8. One image runs both the gateway and the agent service, as a non-root user; the start command picks the role.
9. Behind a gateway that serves FRIIS under a sub-path, `UVICORN_ROOT_PATH` keeps Swagger and its "Try it out" calls working.
10. Only the agent service receives the model's key (`AZURE_OPENAI_*` or `OPENAI_API_KEY`); only the gateway receives the payment secrets.

**Order of work** (each step reviewed before it is committed):

1. Swagger as the reviewed contract
2. Async service and one event model
3. Middleware fix for streaming (CR-03)
4. SSE operations feed and `GET /metrics`
5. Postgres: migrations, ticket repository, `sql_query` tests (needs a running Postgres)
6. Users and JWT login over REST
7. Subscriptions: payment webhook and paywall
8. gRPC between the gateway and the agent service
9. RAG ingestion
10. RAG retrieval: hybrid search and reranking, wired into A3 and A6
11. The gpt-5-mini client (with CR-13)
12. The agent graph, with the budget guard

## Alternatives rejected

- **WebSockets.** Nothing in FRIIS needs the client to talk back over a long-lived connection: login is one request and one response, payment results arrive by webhook, and pushes to the screen go over SSE. Dropping them removes a protocol that Swagger cannot document, CORS does not protect and load balancers need extra settings for.
- **gRPC between agents.** Each hop would copy the shared state over the network, rebuild what LangGraph's checkpointer and `interrupt()` already give, and add up to 8 hops to a 3–6 s budget.
- **SSE as the store for logs and metrics.** A stream is a view; Langfuse and Prometheus remain the sources that SLO reports are computed from.
- **Storing card details for "one-click" payments.** That would put FRIIS fully under PCI DSS; the provider's hosted checkout and saved-card features keep card data with the provider.

## Consequences

- JWT login moves earlier than Sprint 8, because the operations feed and the paywall need real users. That also closes CR-06. Until step 6, the operations feed is limited to reviewer roles through the existing role header, like the ticket endpoints.
- Step 5 runs on a local PostgreSQL 15; CI uses the PostgreSQL 16 + pgvector image, and Docker Compose follows.
- FRIIS becomes two services, the gateway and the agent service, so Compose gains one container and each adapter needs its own tests.
- Swagger documents REST, SSE and the webhook; the `.proto` file documents gRPC.
- Decided in step 5: migrations are numbered SQL files run by a small built-in runner (`friis.db.migrate`): each in its own transaction, recorded with a checksum, edits refused, replicas serialised by an advisory lock. Alembic was the alternative; it would add SQLAlchemy to an app that talks to PostgreSQL through psycopg only. Tickets move to PostgreSQL behind `FRIIS_TICKET_STORE`; a database outage is a 503 with `Retry-After`, never a 500 or a hang. The vector table waits for step 9, the first step that needs pgvector.
- Still open: the payment provider, plans and prices, test mode for the capstone and mentor approval (ADR-006, before step 7); the embedding model (before step 9); CR-14 and CR-15 (before step 12).
