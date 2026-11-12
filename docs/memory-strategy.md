# FRIIS Memory Management Strategy

Tracker Task 18 · Nov 12, 2026 · Course 5: "short-term memory: database or in-memory storage; configure agent memory"

FRIIS keeps short-term memory only: the turns of one conversation thread, so a follow-up question ("and its tech exposure?") can be understood. It keeps no long-term memory of people, no profile and no learned preferences. Every answer still comes from the documents and the data, never from what was said before.

## Decisions

| Question | Decision | Why |
| --- | --- | --- |
| Where turns live | PostgreSQL table `conversation_turns` (migration 0004), on Neon. Tests and `FRIIS_TICKET_STORE=memory` use an in-memory store with the same interface | Survives restarts and serves every replica; one statement per write ([ADR-006](adr/ADR-006-neon-database.md)) |
| What a turn holds | Thread ID, turn number, speaker (user or assistant), the text, the asking role and the request ID | The minimum to rebuild the conversation and audit it; no other personal data |
| What the prompt sees | The latest **5 exchanges** (question plus answer), cut to **6,000 characters** (about 1,500 tokens) from the oldest end | Fits A1's 6,000-token input cap alongside the evidence; most follow-ups refer to the last few turns |
| Older turns | Counted and stated ("N earlier turns omitted"), never silently dropped. Summarising them needs one LLM call, which comes with the graph as a budgeted step (CR-15) | No hidden truncation; the cost of a summary is decided, not accidental |
| How long turns are kept | 30 days, then purged | Long enough to resume a discussion; short enough to hold little |
| Who can read a thread | Any role today, through `GET /api/v1/threads/{thread_id}`; the thread's owner and reviewers once login exists (Task 43) | Login is not built yet; the endpoint says so |
| Settings | `FRIIS_MEMORY_WINDOW_EXCHANGES=5`, `FRIIS_MEMORY_MAX_CHARS=6000`, `FRIIS_MEMORY_RETENTION_DAYS=30` | Tunable without code changes |

## How it works

```mermaid
flowchart LR
  Q["POST /queries<br/>question + thread_id"] --> U["append user turn"]
  U --> RUN["answer the question"]
  RUN --> A["append assistant turn"]
  A --> DB[("conversation_turns")]
  DB --> W["window(): last 5 exchanges,<br/>≤ 6,000 characters"]
  W --> P["A1's prompt:<br/>turns + 'N earlier turns omitted'"]
  DB --> GET["GET /threads/{thread_id}<br/>turns, in_prompt, omitted"]
```

- A question without a `thread_id` is not stored.
- Thread IDs use letters, digits and `_ . : -`, up to 64 characters, on both endpoints, so every thread can be read back.
- Two answers racing on one thread get distinct turn numbers: the write takes the next number in the same statement and retries once if another writer took it first.

## Code and tests

- `src/friis/memory.py`: `window()`, `InMemoryThreadMemory`, `PostgresThreadMemory`.
- `src/friis/api/routers/threads.py`: the endpoint.
- `tests/test_memory.py`: the window's two limits, numbering, purging, the endpoint (200, 404, 422), and that a question without a thread is not stored.
