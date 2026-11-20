# ADR-007: Astra DB for vectors, text-embedding-3-small for embeddings

Status: Accepted · Nov 12, 2026 (owner's decision, Course 5 requirement)

## Context

The Course 5 notes require **Astra DB** as the vector database and **text-embedding-3-small** as the embedding model. The design until now kept vectors in PostgreSQL with pgvector, next to the chunks' text ([ADR-005](ADR-005-protocols-and-cloud.md)). Retrieval is hybrid: dense search and keyword search, fused deterministically (reciprocal rank fusion, then MMR), then small-to-big context and a corrective grade. That fusion is already built and tested in `retrieval/ranking.py`.

## Decision

1. **Astra DB holds the chunk embeddings.**
   - One collection, `friis_chunks`: 1536 dimensions, cosine similarity.
   - Each document stores `chunk_id`, `doc_id`, `section` and `corpus_version` with the vector, enough to filter and to join back to the chunk.
2. **PostgreSQL (Neon) stays the system of record for the chunks.**
   - It holds their text, metadata, page and table-row provenance, and the keyword (full-text) index.
   - Citations always come from here, never from the vector store.
3. **FRIIS fuses the two result lists itself** with the existing deterministic ranking. Neither store's own ranking decides the order.
4. **Embeddings:** `text-embedding-3-small` (1536 dimensions), batched at ingestion and cached by text hash, so re-ingesting unchanged chunks costs nothing.
5. **Offline by default.**
   - The vector store sits behind a small interface (`upsert`, `search`, `delete_corpus`).
   - Tests run against an in-memory implementation with the same contract, so no test needs the network or a token.
   - The Astra implementation is used only when `ASTRA_DB_API_ENDPOINT` and `ASTRA_DB_APPLICATION_TOKEN` are set.

## Consequences

- **Two datastores to keep in step.** A chunk exists in PostgreSQL before its vector is written to Astra, and ingestion records the `corpus_version` in both. A vector whose chunk is missing is ignored at query time.
- **Vectors don't branch with Neon.** A Neon branch shares the `production` collection unless ingestion writes a branch-specific `corpus_version`.
- **Keys:** the owner provides an Astra token and an OpenAI key (or Neon's AI Gateway) when the evaluation runs live. Until then, ingestion and retrieval are tested with recorded embeddings.
- **Course 5 compliance:** Astra DB as the vector database and text-embedding-3-small as the embedding model, as required. The hybrid, corrective and agentic (query rewrite) retrieval steps are unchanged.

## Update, Nov 20, 2026: in use

The owner's database `FRIIS_SLO` (us-east-2, the same region as the model) holds collection `friis_chunks`: 1536 dimensions, cosine, 374 vectors from text-embedding-3-small, written by `python -m friis.retrieval ingest`. FRIIS creates the collection on first use and writes in batches of 50. Astra reports cosine similarity rescaled to 0–1; FRIIS converts it back, so rankings match the in-memory store. A search costs one request; the vectors MMR compares are fetched with it, and keyword-only candidates' vectors in one more request. Retrieval on the golden set through Astra: policy recall 0.796, context precision 0.211 ([report](../../eval/reports/retrieval-2026-11-20_123149.md)).

