# FRIIS RAG Pipeline

Tracker Tasks 16 and 23 · how FRIIS finds, quotes and checks policy text · updated Nov 25, 2026

## 1. In one minute

- **What it is for:** answering a policy question from the seven policy PDFs, never from the model's memory.
- **Ingestion, once:** the PDFs become 374 small chunks that follow the documents' own structure. The text and citations go to PostgreSQL, and a vector for each chunk goes to Astra DB.
- **Retrieval, on a question:** a search by meaning and a search by words run together. Their ranks are fused, and the best chunk of each of the five best sections is kept.
- **Correction:** a weak result gets one query rewrite by GPT-5 Mini. If it is still weak, the question goes to a person.
- **Generation:** code quotes the clauses with their citations. For a released answer the model adds a short summary, which may only restate those clauses and is checked.
- **No RAG framework:** this is FRIIS's own code in `src/friis/retrieval/`, so every step is a short function that is tested alone.

Where retrieval sits among the agents, and the table of Course 5's RAG patterns, is in the [backend walkthrough](backend-walkthrough.md), section 7. The decision to use Astra DB is [ADR-007](adr/ADR-007-astra-db-vectors.md).

## 2. The corpus

Seven synthetic policy PDFs in `data/documents/`, mostly tables. Each has a fixed ID.

| ID | Document | Chunks |
| --- | --- | --- |
| FRIIS-DOC-001 | Investment Strategy & Portfolio Allocation Guide | 63 |
| FRIIS-DOC-002 | Risk Management & Exposure Policy | 52 |
| FRIIS-DOC-003 | Regulatory Compliance & Financial Governance Policy | 48 |
| FRIIS-DOC-004 | Market Analysis & Investment Research Guide | 59 |
| FRIIS-DOC-005 | Portfolio Monitoring & Performance Evaluation Guide | 60 |
| FRIIS-DOC-006 | Basel III Risk Management Summary | 46 |
| FRIIS-DOC-007 | Investment Risk Assessment Framework | 46 |
| | **Total** | **374** |

Of the 374 chunks, 261 are table rows, 65 are clauses and 48 are sections. A chunk is at most about 300 characters, so five fit easily in a prompt and a citation points at one rule.

## 3. Ingestion

Run it with `FRIIS_DATABASE_URL=… uv run python -m friis.retrieval ingest`. Name the database on the command: without it the command uses `.env`, which is Neon `production`.

```mermaid
flowchart LR
  P["7 policy PDFs"] --> R["Read each page:<br/>tables, then lines outside them"]
  R --> T["Table row: header + row,<br/>one chunk each"]
  R --> S["Numbered heading:<br/>a section chunk"]
  S --> C["A clause chunk<br/>for each bullet"]
  T --> M["Stable ID, citation,<br/>page, parent link"]
  C --> M
  M --> PG[("PostgreSQL<br/>document_chunks")]
  M --> V[("Astra DB<br/>friis_chunks")]
```

**Chunking follows structure, never a fixed token count.**

| Kind | Made from | Example |
| --- | --- | --- |
| `section` | A numbered heading and its introduction | `FRIIS-DOC-002:4`: "Risk Exposure Limits by Portfolio Category." |
| `clause` | One bullet or paragraph | `FRIIS-DOC-007:4:clause:3`: "Rapid Score Increase: Two consecutive daily risk score increases of >10 points trigger enhanced due diligence requirements." |
| `table_row` | One row, written as "Header: value; Header: value" | `FRIIS-DOC-002:4:row:4`: "Risk Parameter: VaR (95%, 1-day); Low Risk Portfolio: 0.5%; …" |

- **Tables first.** A table is read as a table, and the text lines inside its box are skipped, so nothing is read twice. A limit is never separated from what it limits.
- **Clipped cells.** A cell too narrow for its text is clipped in the PDF. Each cell is read by its PDF text strings, so it keeps its full text (review log CR-17).
- **Parent links.** Every clause and row points to its section. Search matches the small chunk, and the section supplies context ("small-to-big").

**What PostgreSQL stores** (`document_chunks`, the system of record for text and citations):

| Column | Purpose |
| --- | --- |
| `chunk_id` | A stable ID: document, section, kind, number |
| `doc_id`, `section`, `section_title`, `page` | The citation (`FRIIS-DOC-002 §4`) and the page |
| `kind`, `parent_id` | The chunk's kind and its parent section |
| `text` | The chunk's text |
| `search` | A generated full-text vector over the title and text, with an index for keyword search |
| `corpus_version` | A hash of the PDF bytes |

- **The corpus is replaced in one transaction**, so the store never holds half of two versions.
- **The corpus version hashes the PDFs, not the parser.** After a change to `ingest.py`, re-ingest every database that holds chunks.
- **A sign is read by its font.** The documents draw "≤", "≥", "→", "σ", "λ" in the Symbol font and "✓", "✗" and the bullet in ZapfDingbats. The PDF library reads every font by the table for text, so they arrive as "£", "‡", "fi", "s", "l", "3", "7" and "n". `read_signs` puts the signs back before any text is built, for table cells and lines alike.

### Started from the Admin screen (Nov 27)

A reviewer can start the same pipeline from the web client: Admin, Ingestion (`POST /api/v1/ingestions`, `retrieval/ingestion.py`). It exists to show the pipeline at work, and to re-ingest without a terminal.

| | Preview the pipeline | Run it |
| --- | --- | --- |
| Reads the seven PDFs, cuts the chunks, reads the signs | Yes, for real | Yes |
| Reports each stage in numbers, with a clause and a table row as stored | Yes | Yes |
| Writes the chunks to PostgreSQL | No: says what a run would replace | Yes, in one transaction with an audit row that names the caller's role |
| Embeds and stores the vectors, rebuilds the search index | No: says where they would go | Yes |
| Connects to the vector store | No | Yes |
| Time, on the laptop, vectors in memory | 1.2 s | 16.6 s |

- **This pipeline reads the seven documents in `data/documents`, and nothing else.** The golden set's ground truth is written from them. An uploaded document comes in another way (next section), and a run of this pipeline leaves uploads alone.
- **A run asks first** in the page, and only a reviewer may start one (403 otherwise).
- **If the vector store does not answer**, the text stays stored, the report says the vectors were not written, and a second run repairs it.
- The figures are from Nov 27, on a throwaway database ([report](../eval/reports/sprint9-2026-11-27/reasoning-effort-and-plan-preview-2026-11-27.md)). A run against Astra DB has not been made from the page (open item A14).

### An uploaded document (Nov 28, ADR-018)

Off unless `FRIIS_UPLOADS=on`. A person adds up to five PDFs from the Documents screen (`POST /api/v1/documents`, `retrieval/uploads.py`), and each joins the corpus: the same table, the same vector collection, the same search. They are checked first and then ingested together ([ADR-021](adr/ADR-021-visitors-kept-apart-documents-ingested-together.md)): a check (`?check=true`, `check_upload`) runs the stages below as far as the subject, embeds only the passages the measure reads, and stores nothing.

| Stage | What happens | Where |
| --- | --- | --- |
| Read | A child process opens the PDF, with a limit on its processor time and its memory, no file it may write and no key in its environment. Text only: nothing in a PDF is run. At most 5 MB, 40 pages, 400 passages, and the service checks what the child sends back against those limits again | `retrieval/upload_reader.py`, `read_in_child` |
| Chunk | A paragraph, a bullet and a table row are each a passage, of 1,200 characters at most (a heading's first paragraph too: what is left of a longer one follows as passages of its own). A passage is cited by its page: `§p3`, and `§p3b` after the next heading on that page. A heading titles what follows it | `read_pdf` |
| Clean | Characters a screen does not draw are removed: the controls and every code point Unicode lets a display leave out, the tag letters among them, which a model reads and a reviewer does not see | `clean` |
| Screen: orders | Agent A9, the document screener ([ADR-019](adr/ADR-019-document-screener.md)). Every passage is held to the evidence guard, as written and with look-alike letters folded to plain ones. A passage that gives its reader an order is taken out whole, the record names its page, and the document then waits for a reviewer whoever uploaded it. Nothing left: refused | `screening.withhold_orders` |
| Screen: masks | Email addresses, phone numbers, account, card and ID numbers, keys and passwords are each replaced by a fixed mark, `[removed: email address]`, and counted. Nothing is rewritten. A person's name and a postal address are not masked | `guardrails/redaction.redact_text` |
| Embed | text-embedding-3-small, the section title, a colon and the passage, as for the seven, and after the masks: what was masked is not sent | `screening.screen` |
| Screen: subject | Up to 24 passages, spread over the document, are each measured by a vector search for the nearest shipped passage (never another upload). Close is a cosine of 0.45 or more. Half or more close: the same subject. A fifth or fewer: another subject, refused. Between the two GPT-5 Mini is asked once, from the name, the headings and six excerpts, for one of two labels; no verdict is no upload. With the offline stand-in nothing is measured | `screening.corpus_relevance`, prompt `a9_document_screener` |
| Store | One statement: the document's row with what the screener did, its passages and an audit row. Then the vectors. If the vectors cannot all be written, those that were are taken out and the rows are removed again | `_ADD`, `VectorStore.upsert` |

- **Its ID is the next from `FRIIS-DOC-101`, and a number is never given twice**, so a citation in an old answer never comes to mean another document.
- **Who reads it.** With login on an upload carries its uploader (`document_chunks.only_for`), whoever that is, and both searches refuse it to anybody else until a reviewer shares it from the Documents screen. With login off (development) nobody is known, and it is everybody's at once.
- **How long it stays.** One that nobody shares is removed by itself after 24 hours (`remove_expired`, `FRIIS_UPLOADS_KEEP_HOURS`): its vectors, then its passages, with an audit row and a line in the history.
- **When it was ingested, and what was removed.** A passage says when it was stored (`document_chunks.ingested_at`, migration 0011; none is made up for one stored before). A removed upload leaves one line with its name, and the Documents screen tells both ([ADR-020](adr/ADR-020-documents-screen.md)).
- **PostgreSQL has the last word.** The statement that fetches a hit's text returns no row for a private passage of somebody else's, whatever a search returned. The vector store's filter only keeps a stranger's private text out of the candidates.
- **An evaluation leaves uploads out** of both searches, so its figures describe the seven documents.
- **An upload cannot change a limit.** Limits and tiers come from `config/policy_limits.yaml`. An uploaded policy is quoted, cited and marked as uploaded, on the answer and on a ticket that quotes it.
- **The limits on how many hold exactly.** Five for a person and 50 for the service: two uploads that end at the same moment cannot pass one together, and the second, which counts again, takes the next number or is refused. Uploads are read one at a time and wait their turn.

## 4. Embeddings and Astra DB

**What is embedded:** "section title: chunk text". The title is a short context header, so a bare table row still says which table it came from. The model is `text-embedding-3-small`: 1536 numbers for each text, where texts with similar meaning get vectors that point in similar directions.

**Astra DB** is DataStax's hosted Cassandra database, reached over HTTPS through a JSON Data API. FRIIS uses it only as the vector index.

| Question | Answer |
| --- | --- |
| What it stores | One collection, `friis_chunks`, with one document for each chunk: the chunk's ID, its vector, and three labels (document, section, corpus version). Not the text |
| How a search works | FRIIS sends the question's vector and asks for the 20 nearest by cosine similarity, the angle between two vectors. One request returns chunk IDs and scores |
| Why it is fast at scale | Astra keeps a graph index over the vectors and walks it to find near neighbours, instead of comparing against every vector. With 374 chunks the speed does not matter; with millions it would |
| How the text comes back | The IDs from Astra are looked up in PostgreSQL. A citation always comes from PostgreSQL, whichever search found the chunk |
| One quirk | Astra reports cosine rescaled to 0–1, and the code converts it back (`vector_store.py`) |
| When it sleeps | The free plan hibernates an idle database, and the first requests then fail for about a minute. Startup and an evaluation wait and retry, and `GET /ready` reports `search_index` |
| Without its keys | The same interface is served by an in-memory store, which the tests use. A hashing embedder stands in for the model, and any number measured with it is labelled a stand-in |

An Astra failure is missing data: the question escalates (E9), and nothing crashes. Nothing is cached, so a question asked twice is embedded and searched twice ([ADR-012](adr/ADR-012-model-on-every-question-nothing-cached.md)).

## 5. Retrieval

The code is `src/friis/retrieval/query.py`, `search.py` and `ranking.py`, called from the graph's `retrieve` node (A3).

```mermaid
flowchart LR
  Q["Question"] --> U["1 · Query understanding<br/>glossary, no model"]
  U --> D["2a · Astra DB:<br/>20 nearest by meaning"]
  U --> K["2b · PostgreSQL:<br/>20 best by words"]
  D --> F["3 · Rank fusion"]
  K --> F
  F --> M["4 · Best chunk of each<br/>of the 5 best sections"]
  M --> P["5 · Fetch text, citation<br/>and the section's rows"]
  P --> G{"6 · Grade"}
  G -->|"correct or ambiguous"| OUT["Evidence to A1"]
  G -->|"incorrect"| RW["One rewrite by the model,<br/>search again"]
  RW -->|"still incorrect"| E9["To a person (E9)"]
```

1. **Query understanding, with no model.** A glossary adds the documents' own wording ("concentration limit" also searches "single issuer limit"), and portfolio names are resolved.
2. **Two searches at the same time.** The vector search runs in a worker thread, because its clients block. The keyword search ORs the question's terms, because a question rarely shares every word with the clause that answers it.
3. **Reciprocal rank fusion.** Each chunk scores `1 / (60 + rank)` in each list, and the scores are added. There are no score scales to tune, and a chunk both searches found rises.
4. **One hit per section.** The rows of one table are near-duplicates, so without this the five hits were often five rows of one table. This replaced MMR on Nov 24: the labelled sections found among the five hits went from 0.53 to 0.77 (review log F44).
5. **One query for the rest.** Each hit comes back with its text, its citation, its parent section and every row of its section. The rows the question points at are quoted with it, so a hit on the right table brings the right row.
6. **The grade.** A chunk that both searches found counts as strong. Two or more strong chunks grade "correct", one "ambiguous", none "incorrect". There is no reranker.

Every step breaks ties on the chunk ID, so the same question always retrieves the same chunks in the same order.

**Known conflicts first.** When a question touches one of the seven known conflicts between the documents ([ADR-002](adr/ADR-002-policy-conflicts.md)), both clauses are fetched and quoted, and the stricter rule applies (E8).

**Retrieved text is screened.** A clause that gives the reader an order is withheld, and the question goes to a person (`guardrails/evidence.py`).

## 6. Generation and verification

| Step | Who | What happens |
| --- | --- | --- |
| The answer | A1, by code | The clauses are quoted in a fixed order with their citations, and calculated findings are listed. The model does not write it ([ADR-010](adr/ADR-010-evidence-rendered-answers.md)) |
| The check | A8, by code | Every claim must cite a clause that was retrieved or a tool that ran, and every number must be in a source. A draft rejected twice is never released |
| The summary | A1, by the model | For an answer from the documents that is released as it stands: two or three sentences, each with its sources |
| The critique | A8, by code and then the model | The summary's numbers and sources must be in the answer. One rewrite, then the summary is dropped |

A citation comes from the chunk's stored metadata, so the model cannot invent a section number.

## 7. Measured quality

From the third run of Nov 25: 3 × 120 golden questions, GPT-5 Mini and `text-embedding-3-small` on Azure East US 2, Astra DB live, from the laptop ([report](../eval/reports/sprint9-2026-11-25/live-golden-plan-hybrid-repeat3-judged.md)). Both figures are by code, on the 84 questions that search the documents.

| SLO | Target | Value |
| --- | --- | --- |
| 3 Context precision: are the labelled sections ranked first | ≥ 0.70 | 0.763 |
| 6 Recall: the share of the labelled sections retrieved | ≥ 0.75 | 0.834 |
| 10 Source attribution | 1.0 | 1.000 |

Context precision is a lower bound: a helpful chunk that is not labelled counts against it.

## 8. Known gaps

| Gap | State |
| --- | --- |
| Signs drawn in the PDFs' fonts of signs were misread: "≤" stored as "£", "≥" as "‡", an arrow as "fi", a tick as "3": 25 of the 374 chunks | Fixed on Nov 26 (review log F56): `read_signs` in `ingest.py` gives each character of a sign font the sign it draws, and a sign it has no reading for stops the ingestion. Every database and Astra DB were ingested again |
| No reranker: the grade is the two searches' agreement | By design for now |
| Each search is a network round trip to Astra DB from wherever the API runs | Measure latency again once deployed (D9) |

## 9. Libraries, tools and the pipeline's depth

FRIIS's RAG pipeline is plain Python over a few small libraries. No LangChain or LlamaIndex class is in it: each stage is one function a reviewer can read, and each is a step in the trace.

| Stage | Library or service | Code |
| --- | --- | --- |
| Read a PDF's text and tables | `pdfplumber` | `ingest.py` (`parse_corpus`) |
| Read a sign drawn in a font of signs ("≤", "→") | FRIIS's own table | `ingest.read_signs` |
| Split into clauses and table rows, each with its section and page | FRIIS's own chunker | `ingest.py` (`Chunk`) |
| Name the corpus by the PDFs' content | `hashlib` (SHA-256) | `ingest.corpus_version` |
| Store the chunks' text, the citations and the keyword index | PostgreSQL through `psycopg` 3 and `psycopg_pool` | `ingestion.py` (`write_chunks`) |
| Embed, 50 texts a request | `text-embedding-3-small`, 1536 dimensions, on Azure OpenAI, called with `httpx` | `embeddings.py` (`OpenAIEmbedder`) |
| Store and search the vectors | Astra DB through `astrapy`; `numpy` cosine search in memory for tests | `vector_store.py` |
| Keyword search | PostgreSQL full-text search (`plainto_tsquery`, `ts_rank_cd`) | `search.py` (`keyword`) |
| Fuse the two rankings | Reciprocal rank fusion, k = 60, FRIIS's own | `ranking.fuse` |
| Keep the best chunk of each section, then grade the result | FRIIS's own | `ranking.best_per_section`, `grade_retrieval` |
| One corrective rewrite of a weak search | GPT-5 Mini, prompt `a3_query_rewriter` | the graph's `retrieve` step |

**Ingestion is eight stages deep, retrieval nine.** A run from the Admin screen reports each ingestion stage by name.

```mermaid
flowchart TB
    subgraph ING["Ingestion: python -m friis.retrieval ingest, or Admin"]
        direction TB
        I1["1 Read 7 PDFs (pdfplumber)"] --> I2["2 Read signs"] --> I3["3 Sections and tables"]
        I3 --> I4["4 Chunks: clauses and table rows"] --> I5["5 Corpus version (SHA-256)"]
        I5 --> I6["6 Chunks and audit row, one transaction (PostgreSQL)"]
        I6 --> I7["7 Embed, 50 a request (Azure OpenAI)"] --> I8["8 Vectors, 50 a batch (Astra DB)"]
    end
    subgraph RET["Retrieval: A3, on every document question"]
        direction TB
        R1["1 Understand the query (glossary, portfolio names)"] --> R2["2 Embed the question"]
        R2 --> R3["3 Vector search, 20 candidates (Astra DB)"]
        R1 --> R4["4 Keyword search, 20 candidates (PostgreSQL)"]
        R3 --> R5["5 Reciprocal rank fusion"]
        R4 --> R5
        R5 --> R6["6 Best chunk of each section"] --> R7["7 Grade: strong or weak"]
        R7 -->|weak, once| R8["8 Rewrite by GPT-5 Mini, search again"]
        R7 --> R9["9 Evidence guardrail, then cited clauses to A1"]
        R8 --> R9
    end
    I8 -.->|374 vectors| R3
    I6 -.->|374 chunks| R4
```

## 10. Code map

| File | Holds |
| --- | --- |
| `src/friis/retrieval/ingest.py` | Reading the PDFs and chunking |
| `src/friis/retrieval/embeddings.py` | The embedding client and the hashing stand-in |
| `src/friis/retrieval/vector_store.py` | Astra DB and the in-memory store, behind one interface |
| `src/friis/retrieval/query.py` | Query understanding: the glossary and portfolio names |
| `src/friis/retrieval/search.py` | The two searches, the fusion and the fetch |
| `src/friis/retrieval/ranking.py` | Fusion, one hit per section, the grade, the rows a question points at |
| `tests/test_retrieval.py`, `tests/test_ranking.py` | Their tests |
