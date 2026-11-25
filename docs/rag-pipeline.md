# FRIIS RAG Pipeline

Nov 13, 2026 · how FRIIS finds, quotes and checks policy text · Prototype 1 (Tracker Tasks 16 and 23) · ADR-002, ADR-007, ADR-008

## 1. In one minute

- **Job.** RAG answers the policy side of a question: what the seven FRIIS policy documents say, quoted and cited to the section. Portfolio facts come from SQL, and numeric limits come from `config/policy_limits.yaml`. RAG never computes a number.
- **Ingestion:**
    - pdfplumber reads tables first;
    - each table row becomes one chunk with its column headers;
    - text is split at the documents' numbered sections into parent and clause chunks;
    - the result is 374 chunks, each with a stable ID and an exact citation.
- **Retrieval (agent A3):**
    - glossary expansion of the question;
    - vector search (top 20) and PostgreSQL full-text search (top 20);
    - reciprocal rank fusion, then the best chunk of each section, keeping the top 5 sections (Nov 24; it replaced MMR, review log F44);
    - a corrective grade, with one LLM rewrite if the result is weak and a hand-off to a person (E9) if it is still weak.
- **Generation and checks.** A1 writes claim-by-claim JSON with sources. A8 checks in code that every number comes from a source and every claim cites something that was actually retrieved.
- **Stack:**
    - text-embedding-3-small, 1536 dimensions;
    - Astra DB for vectors;
    - PostgreSQL (Neon) for the chunk text, citations and keyword index;
    - no RAG framework: our own code, orchestrated by LangGraph.
- **Status:**
    - built and tested with offline stand-ins: hashing embeddings and an in-memory vector store;
    - the OpenAI key and the Astra token are not set yet;
    - search takes about 0.1 s.
- **Quality so far** (stand-in embeddings, so a floor):
    - recall@5 is 0.473 overall and 0.773 on policy questions, against a target of 0.75;
    - context precision is 0.173, against a target of 0.70.
- **Before Astra and the LLM are switched on:** three defects must be fixed (§12, G1–G3).

## 2. Where RAG sits

FRIIS has two knowledge paths. Policy text goes through RAG; portfolio facts go through allow-listed SQL (A4). An answer can use both.

| Route | Uses RAG? | Clauses quoted in the offline answer |
| --- | --- | --- |
| `rag` (UC-01) | Yes: the whole answer | 5 |
| `hybrid` (UC-03, UC-04) | Yes, with SQL | 2 |
| `multi_agent` (UC-05 to UC-09) | Yes, with SQL and A5/A6 | 2 |
| `sql` (UC-02) | No | 0 |
| `escalation` (UC-10) | No: the request is refused | 0 |

```mermaid
%%{init: {"flowchart": {"useMaxWidth": false, "nodeSpacing": 30, "rankSpacing": 30}}}%%
flowchart TB
  Q["Question"] --> A2["A2 classify<br/>(rules, then gpt-5-mini)"]
  A2 -->|"rag, hybrid, multi_agent"| A3["A3 retrieve<br/>hybrid search"]
  A2 -->|"sql, hybrid, multi_agent"| A4["A4 query_data<br/>allow-listed SQL"]
  A3 --> A1["A1 draft<br/>claims with sources"]
  A4 --> A1
  A1 --> A8["A8 verify<br/>numbers and sources, in code"]
  A8 --> A7["A7 triggers E1–E9"]
```

## 3. The corpus

There are seven synthetic policy PDFs in `data/documents/`, mostly tables. Each gets a fixed ID, `FRIIS-DOC-001` to `FRIIS-DOC-007`.

| ID | Document | Chunks |
| --- | --- | --- |
| FRIIS-DOC-001 | Investment Strategy & Portfolio Allocation Guide | 63 |
| FRIIS-DOC-002 | Risk Management & Exposure Policy | 52 |
| FRIIS-DOC-003 | Regulatory Compliance & Financial Governance Policy | 48 |
| FRIIS-DOC-004 | Market Analysis & Investment Research Guide | 59 |
| FRIIS-DOC-005 | Portfolio Monitoring & Performance Evaluation Guide | 60 |
| FRIIS-DOC-006 | Basel III Risk Management Summary | 46 |
| FRIIS-DOC-007 | Investment Risk Assessment Framework | 46 |
| | **Total** (corpus `corpus-eb98c77a7efc`) | **374** |

| Chunk kind | Count | Average length | Longest |
| --- | --- | --- | --- |
| `table_row` | 261 (70%) | 169 characters | 232 |
| `clause` | 65 | 128 characters | 285 |
| `section` (the parent) | 48 | 173 characters | 293 |

Chunks are small, at most about 300 characters, so five of them fit easily in a prompt and a citation points at one rule.

## 4. Ingestion

Run it with `uv run python -m friis.retrieval ingest`. The code is in `src/friis/retrieval/ingest.py`, `embeddings.py`, `vector_store.py` and `search.py`.

```mermaid
%%{init: {"flowchart": {"useMaxWidth": false, "nodeSpacing": 30, "rankSpacing": 30}}}%%
flowchart TB
  P["7 policy PDFs"] --> R["Read each page:<br/>tables, then lines outside them"]
  R --> T["Table rows: header + row,<br/>one chunk each"]
  R --> H["Numbered headings<br/>open a section"]
  H --> S["Section chunk: title + intro"]
  H --> C["Clause chunk per bullet"]
  T --> M["Stable ID, citation, page,<br/>parent link"]
  S --> M
  C --> M
  M --> PG[("PostgreSQL<br/>document_chunks")]
  M --> V[("Astra DB friis_chunks<br/>or in memory")]
```

### 4.1 Reading a page

- **Tables first.** `page.find_tables()` finds each table with more than one row. Text lines inside a table's box are skipped, so a table is never read twice. Lines and tables are then processed top to bottom.
- **Clipped cells (CR-17).** A table cell too narrow for its text is clipped in the PDF, but its characters are still there and run into the next cell. Each cell is therefore read by *runs*: the characters of one PDF string, in drawing order, belong to the cell the string starts in. Ligatures ("ﬁ") are expanded.
- **Noise removed:** the footer ("Internal Use Only", "v1.0 | 2025"), page numbers and the "Synthetic Data" banner.

### 4.2 Chunking: structure first, never a fixed token count

| Kind | Made from | Example (real) |
| --- | --- | --- |
| `section` | A heading that matches `^([1-9])\.\s+([A-Z].{2,90})$`, plus its introduction lines before the first bullet or table | `FRIIS-DOC-002:4`: "Risk Exposure Limits by Portfolio Category." |
| `clause` | One bullet (•, ■) or paragraph; a line that wraps is joined until it ends with "." or ":" | `FRIIS-DOC-007:4:clause:3`: "Rapid Score Increase: Two consecutive daily risk score increases of >10 points trigger enhanced due diligence requirements." |
| `table_row` | One row, written as "Header: value; Header: value" so it keeps its columns | `FRIIS-DOC-002:4:row:4`: "Risk Parameter: VaR (95%, 1-day); Low Risk Portfolio: 0.5%; Medium Risk Portfolio: 1.0%; High Risk Portfolio: 2.0%; Escalation Trigger: Exceed limit 2 days in a row" |

Every clause and row points to its section through `parent_id`. That is the "small-to-big" link: search matches the small chunk, and the section supplies context.

### 4.3 Metadata and storage

Chunks live in PostgreSQL (migration `0003_document_chunks.sql`), which is the system of record for text and citations:

| Column | Purpose |
| --- | --- |
| `chunk_id` | A stable ID, such as `FRIIS-DOC-002:4:row:4` (document : section : kind : number) |
| `doc_id`, `section`, `section_title`, `page` | The citation (`FRIIS-DOC-002 §4`) and the page; a check constraint allows only the 7 document IDs |
| `kind`, `parent_id` | `section`, `clause` or `table_row`, and the link to the parent section |
| `text` | The chunk text |
| `search` | A generated `tsvector` over the title and text (English stemming), with a GIN index for keyword search |
| `corpus_version` | A hash of the PDF bytes, so the same files always give the same chunks |

- **Replacing the corpus.** `write_chunks` replaces the whole corpus in one transaction, so the store never holds half of two versions.
- **When to re-ingest.** The corpus version hashes the PDFs, not the parser. After a change to `ingest.py`, re-ingest every database that holds chunks.

### 4.4 Embeddings and the vector store (ADR-007)

- **What is embedded:** "section title: chunk text". The title acts as a short context header, so a bare table row still says which table it came from.
- **The model:** `text-embedding-3-small`, 1536 dimensions, called in batches of 50. Nothing is cached (owner decision, Nov 24): every call asks the model, so a question asked twice is embedded twice. It is used only when `AZURE_OPENAI_*` or `OPENAI_API_KEY` is set; on Azure the request names the deployment.
- **The stand-in until then:** `HashingEmbedder`, a feature-hashing embedder.
    - It hashes words and word pairs into 1536 signed buckets and normalises the vector.
    - It is deterministic, but it knows no meanings, only shared words. Every number measured with it is labelled "stand-in" and treated as a floor.
- **The vector store:**
    - **Astra DB:** collection `friis_chunks`, cosine similarity, `_id` = `chunk_id`, plus `doc_id`, `section` and `corpus_version`. It is used when `ASTRA_DB_API_ENDPOINT` and `ASTRA_DB_APPLICATION_TOKEN` are set.
    - **Otherwise in memory:** the API builds the in-memory index from PostgreSQL on the first question, in about 70 ms for 374 chunks.

## 5. Retrieval (agent A3)

The code is `src/friis/retrieval/query.py`, `search.py` and `ranking.py`, called from the graph's `retrieve` node.

```mermaid
%%{init: {"flowchart": {"useMaxWidth": false, "nodeSpacing": 30, "rankSpacing": 30}}}%%
flowchart TB
  Q["Question"] --> U["1 · Glossary expansion<br/>(no LLM)"]
  U --> D["2a · Vector search, top 20"]
  U --> K["2b · Keyword search, top 20"]
  D --> F["3 · Rank fusion (k = 60)"]
  K --> F
  F --> M["4 · One hit per section: top 5"]
  M --> P["5 · Fetch the rows and<br/>their parent sections"]
  P --> G{"6 · Grade"}
  G -->|"correct or ambiguous"| OUT["Evidence to A1"]
  G -->|"incorrect, policy question"| RW["One LLM rewrite,<br/>search again"]
  RW -->|"still incorrect"| E9["Not covered:<br/>to a person (E9)"]
```

1. **Query understanding.** `config/glossary.yaml` maps 15 question phrases to the documents' wording, and the expansions are appended to the search text. For example, "concentration limit" adds "single issuer limit" and "max single asset allocation". There is no LLM call, so the same question always searches the same text.
2. **Two searches over the same chunks:**
    - **Dense:** the search text's vector against the vector store, top 20 by cosine similarity.
    - **Keyword:** PostgreSQL full-text search, top 20, ranked by `ts_rank_cd`. `plainto_tsquery` stems the words and drops stop words, and its ANDs are turned into ORs, because a question rarely shares every word with the clause that answers it.
3. **Reciprocal rank fusion.** Each chunk scores Σ 1 / (60 + rank) across the two lists. No score scales need tuning, and a chunk both searches found rises to the top.
4. **One hit per section** (Nov 24, replacing MMR). The fused ranking is read from the top, keeping the best chunk of each section until five sections are chosen (`best_per_section`). The rows of one table are near-duplicates, so without this five hits were often five rows of one table. Nothing is lost: each hit arrives with every row of its section, and the rows the question points at are quoted with it. MMR (diversity 0.3) was meant to do the same, but it weighed a fused score of about 0.02 against a similarity of up to 1, so after the first hit it chose the chunk least like those chosen. On the 84 golden questions that search the documents, the labelled sections among the five hits went from 0.53 to 0.77 (review log F44).
5. **Rows and parents.** One SQL query fetches the 5 chunks and their parent sections' text.
6. **Corrective grade.** There is no reranker yet, so the signal is agreement. A chunk that both searches found counts as strong:
    - two or more strong chunks grade "correct";
    - one grades "ambiguous";
    - none grades "incorrect".
7. **What happens on "incorrect":**
    - **On a policy (`rag`) question:**
        - A3 asks gpt-5-mini once for a rewrite (`a3_query_rewriter`, at most 100 output tokens) and searches again.
        - If the result is still "incorrect", the answer says "Not established: the policy documents do not cover this question" and a person gets it (E9).
        - Without a model there is no rewrite, and the question goes straight to E9.
    - **On the hybrid and multi-agent routes:** the grade only lowers the confidence.
8. **Known conflicts first (ADR-002).** `config/policy_limits.yaml` lists seven known conflicts between the documents (P1–P7), each with a topic pattern. When a question matches one, `sections()` fetches the best-matching chunk of every conflicting section in one query, and those chunks are put first, so both sides are always quoted.
9. **Failing closed.** Every search goes through `call_tool`, with a 5 s timeout and one retry for transient errors. If the chunks are missing ("the policy documents are not indexed") or the search fails, the gap is added to `missing` and the question escalates (E9).

### Worked example

These are the real values for "What is the concentration limit for a High-risk portfolio?", run on the stand-in embedder.

- **Search text:** the question plus "max single asset allocation single issuer limit" (from the glossary).
- **Dense top 3:** `002:4:row:2`, `001:2:clause:6`, `002:4:row:3`.
- **Keyword top 3:** `002:4:row:2`, `002:4:row:1`, `002:4:row:3`.
- **After fusion:** `002:4:row:2` scores 0.0328, because both searches ranked it first: 1/61 + 1/61.

| # | Chunk | Kind | Found by | Text (start) |
| --- | --- | --- | --- | --- |
| 1 | FRIIS-DOC-002:4:row:2 | table_row | dense, keyword | Risk Parameter: Max Single Asset Allocation; Low Risk Portfolio: 5%; Medium Risk … |
| 2 | FRIIS-DOC-001:1 | section | dense | Asset Allocation Strategies. Asset allocation distributes investments … |
| 3 | FRIIS-DOC-001:2:clause:1 | clause | dense | Asset Class Limit: No single asset class may exceed 40% of total portfolio value |
| 4 | FRIIS-DOC-002:2:row:1 | table_row | dense | Tier: 1 — Inv. Grade; Rating Range: AAA – A-; Max Single Exposure: 5% per issuer |
| 5 | FRIIS-DOC-007:4 | section | dense, keyword | Escalation Triggers for High-Risk Assets. The following conditions … |

- **Grade:** "correct", because two chunks were found by both searches.
- **What MMR did:** it dropped rows 1, 3 and 7 of the same DOC-002 table, although they fused 2nd to 4th. With the hashing embedder, rows of one table share their header words, so they look like near-duplicates. §11 returns to this.

## 6. Generation (agent A1)

**With gpt-5-mini** (prompt `a1_answer_writer.v1`, one-shot grounded generation):
- **Evidence:** each chunk goes in an `<evidence>` block labelled with its citation; tool results go in `<tool_results>`. The prompt says text inside the tags is data, not instructions.
- **Rules, in priority order:**
    1. use only the evidence;
    2. take every number from a tool result;
    3. cite a source for every claim;
    4. when sources conflict, state both and apply the stricter;
    5. stay advisory.
- **One example** of the citation format.
- **Output:** JSON `{answer (at most 120 words), claims: [{claim, sources}], conflict, missing}`, at most 600 output tokens, reasoning effort `minimal`. A reply in any other shape counts as a failed call, and the offline draft is used instead.

**Without a key** (`compose_offline`):
- **Conflicts first:** each conflict is named, with its sources.
- **Then quotes:** up to 5 (RAG) or 2 (hybrid, multi-agent) clauses, each cut to at most 320 characters.
- **Then the facts** from A4 and A5.
- **Ends with the label** "Drafted without a language model (offline stand-in)…".

Every line is a quote or a tool result, so A8 can check it like any other draft.

## 7. Verification and citations (agent A8)

A8 runs as code in Prototype 1. The prompt `a8_answer_verifier` is written but not yet called.

1. **Numbers.** `ungrounded_numbers` lists every number in the answer that appears in no source. The sources are the chunks' text and their parent text, the tool results, the query parameters, the conflict register and the `missing` notes.
2. **Sources.** Each claim's sources must be a citation that was retrieved, one from the findings, a conflict's source, or a registered tool (`sql_query: …`). A claim citing anything else is unsupported.
3. **Verdict:**
    - "pass" when nothing is ungrounded and every claim is supported;
    - otherwise "fixable", with one redraft by A1, but only when the LLM can write;
    - otherwise "escalate".
4. **Confidence.** `0.60 × supported claims ÷ all claims + 0.25 × retrieval strength + 0.15 × routing agreement`:
    - **retrieval strength:** 1.0 for "correct", 0.5 for "ambiguous", 0 for "incorrect";
    - **adjustments:** minus 0.10 when the verdict is "fixable"; capped at 0.50 when a number is ungrounded or the verdict is "escalate";
    - **floor:** below 0.70, E9 sends the answer to a person.

**Citations in the response.** Citations in the API response are built from chunk metadata: `{"doc": "FRIIS-DOC-002", "section": "4", "page": 2}`. A source string becomes a citation only if it matches `^FRIIS-DOC-\d{3} §\S+$`, so the model cannot invent a citation format.

## 8. Determinism

Every step before generation is code, with fixed tie-breaks:
- the glossary expansions are sorted;
- full-text results are ordered by rank, then chunk ID;
- the vector store sorts by similarity, then chunk ID;
- fusion scores are rounded to 10 places and tied on chunk ID;
- equal fused scores are taken in chunk-ID order;
- the stand-in embedder hashes, and the real model returns the same vector for the same text (no vector is kept).

The same question on the same corpus version therefore retrieves the same chunks in the same order. Only the wording of a gpt-5-mini answer can vary (ADR-004), and A8's checks hold on every run. SLO 20 (repeatability, at least 98%) measures this once the LLM runs.

## 9. Performance

| Step | Measured (local PostgreSQL, in-memory vectors, stand-in embedder) |
| --- | --- |
| Building the in-memory index (374 chunks) | 70 ms, once per server start |
| One hybrid search (two searches, fusion, MMR, rows) | 89–128 ms over 5 questions |
| A whole single-route answer, P95 | 0.85 s (baseline, 96 questions); 1.12 s multi-agent |

Against Neon, each SQL round trip adds about 175 ms on a normal day. A search makes two: the keyword search and the row fetch.

## 10. Evaluation

| Check | How | Value today |
| --- | --- | --- |
| Recall@5 (SLO 6, target 0.75) | `python -m friis.retrieval validate --items eval/golden_v1.jsonl`: the share of the golden set's expected sections among the top-5 citations | 0.473 (96 questions); 0.773 on policy questions, 0.365 hybrid, 0.285 high-risk, 0.167 escalation |
| Context precision (SLO 3, target 0.70) | The share of top-5 chunks from an expected section | 0.173 |
| Labelled clauses cited | Evaluation harness, Prototype 1 on all 120 questions | 0.913 |
| Every number from a source | The same harness | 1.000 (120 questions) |
| Faithfulness, answer relevance, context precision and recall (SLOs 1, 2, 3, 6) | RAGAS with a judge model that is not gpt-5-mini | Not measured: needs the LLM key and a judge (decision D3) |

- **A floor, not the real figure.** The recall and precision numbers use the hashing stand-in, so they are not what text-embedding-3-small will give. Re-measure them as soon as the key exists.
- **Questions with no expected section in the top 5:** 26, listed in `eval/reports/retrieval-2026-11-12_080142.md`.

## 11. Course 5 requirements

| Requirement | Status |
| --- | --- |
| Astra DB as the vector database | Code written (`AstraVectorStore`). Not connected yet: no token, and two defects block it (G2, G3). |
| text-embedding-3-small | Code written (`OpenAIEmbedder`). Waits for the OpenAI key. |
| A defined ingestion strategy | Table-first, structure-aware chunking with parent links (§4) |
| A defined retrieval strategy | Hybrid search, rank fusion, one hit per section, a corrective grade (§5) |
| Factual, deterministic outputs | Citations from metadata, numbers checked in code, fixed tie-breaks (§7, §8) |
| Patterns | Hybrid, corrective and agentic RAG are built. Self-RAG is partial: A8's code checks are built, and the rubric prompt isn't called yet. Graph RAG is partial: the conflict register exists, and the rule graph is planned. |

## 12. Known gaps and findings

Found while writing this document. The owner decides on each and makes the fixes. G1 to G3 must be fixed before the LLM or Astra is switched on.

| # | Finding | Effect | Where |
| --- | --- | --- | --- |
| G1 | **The LLM writer doesn't see the matched chunk.** A1 sends `r.parent_text or r.text`. For a clause or row, the parent text is only the section's heading and introduction. | With gpt-5-mini, the writer would get "Risk Exposure Limits by Portfolio Category." instead of the row holding the limits, and couldn't quote the rule. The offline draft quotes the chunk itself, so no test catches this. | `orchestration/compose.py`, `compose_with_model` |
| G2 | **MMR fetches a vector for every comparison, with no cache.** Each search makes 520–680 `vector()` calls. | In memory this costs nothing. With Astra, each call is a network round trip, so a search would exceed the 5 s tool timeout and every policy question would escalate (E9). | `retrieval/search.py`, `_similarity`; `vector_store.py`, `AstraVectorStore.vector` |
| G3 | **`astrapy` is not a declared dependency.** It is in neither `pyproject.toml` nor `uv.lock`. | Setting the Astra keys fails with `ModuleNotFoundError`. | `retrieval/vector_store.py`, `pyproject.toml` |
| G4 | **The intent's document filter is computed but not used.** `understand_query` returns `doc_filter`, for example DOC-001 and DOC-002 for policy questions, and search ignores it. | Searches cover all 7 documents, which costs precision. | `retrieval/query.py`, `orchestration/graph.py` |
| G5 | **"≤" is stored as "£".** The PDFs draw "≤" in the Symbol font, and pdfplumber reads it as "£". | 4 chunks, such as "Low Risk Portfolio: £ 35". A model could read the limit as an amount in pounds. | DOC-001 §4 row 5, DOC-002 §4 rows 1 and 6, DOC-005 §1 row 6 |
| G6 | **Recall and precision are below target** (0.473 and 0.173, on the stand-in). For "What is the allocation limit for the Technology sector?", the Technology row ("Max Alloc.: 25%") is not in the top 5, so the answer never states 25%. | A likely cause to check with real embeddings: with hashing vectors, rows of one table look alike, so MMR pushes sibling rows out (see the worked example). | `retrieval/ranking.py` (diversity 0.3), the embedder |
| G7 | **No reranker.** The corrective grade uses agreement between the two searches. | The grade is a weak signal; the design calls for a reranker. | `orchestration/graph.py`, `_grade` |
| G8 | **Neon holds chunks ingested before the CR-17 fix.** | 8 rows with mixed-up cell text in production until it is re-ingested. | Neon `production`, a re-ingest with approval |
| G9 | **The architecture document's RAG section is out of date.** It still describes pgvector with HNSW, a cross-encoder reranker, contextual headers and an embedding model "not chosen yet". | Readers get the old design; this document describes what is built. | `docs/solution-architecture.md` §6 |

## 13. Next steps

1. Fix G1–G4: the writer's evidence, cached vectors for MMR, the `astrapy` dependency, and applying the document filter.
2. Once the OpenAI key is in, re-embed, re-run `retrieval validate`, and tune the MMR diversity and the candidate count on the dev split.
3. Once the Astra token is in, run `ingest`, which writes the vectors, and check the latency of one search.
4. Add a reranker, so the grade reflects relevance, not agreement.
5. Run RAGAS (SLOs 1, 2, 3, 6) once a judge model is chosen (D3).
6. Build the policy rule graph (Sprints 4–5): numeric rules extracted at ingestion, so conflicts are found by lookup.

## 14. Code map

| File | What it does |
| --- | --- |
| `src/friis/retrieval/ingest.py` | Reads the PDFs, chunks them and computes the corpus version |
| `src/friis/retrieval/embeddings.py` | `OpenAIEmbedder` (text-embedding-3-small) and the `HashingEmbedder` stand-in |
| `src/friis/retrieval/vector_store.py` | `AstraVectorStore` and `InMemoryVectorStore` behind one interface |
| `src/friis/retrieval/search.py` | Storing chunks, building the index, `HybridRetriever` (dense, keyword, search, sections) |
| `src/friis/retrieval/ranking.py` | Rank fusion, one hit per section, grading |
| `src/friis/retrieval/query.py` | Glossary expansion and the query plan |
| `src/friis/retrieval/__main__.py` | `ingest` and `validate` |
| `src/friis/orchestration/graph.py` | A3's `retrieve` node (grade, rewrite, conflicts) and A8's `verify` node |
| `src/friis/orchestration/compose.py` | A1's model and offline drafts |
| `config/glossary.yaml` | Synonyms, portfolio names, document hints |
| `config/policy_limits.yaml` | The conflict register P1–P7 and the numeric limits |
| `db/migrations/0003_document_chunks.sql` | The chunk table and its keyword index |
