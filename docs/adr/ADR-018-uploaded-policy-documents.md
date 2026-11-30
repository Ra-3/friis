# ADR-018: Uploaded policy documents

- Date: Nov 28, 2026
- Status: Implemented on Nov 28 at the owner's decision D27. Off unless `FRIIS_UPLOADS=on`. Checked on the laptop: in tests, in a browser, and in the one-container image, offline, with uploads off and on. **Not deployed, and not switched on anywhere.** Not seen by any check: an upload written to Astra DB (its filter together with a vector search was read back from the live collection on Nov 29, with no write), a visitor's upload through a real Auth0 login, and SLO 4 with uploads on (open item A17). **Changed in one place on Nov 29** by [ADR-019](ADR-019-document-screener.md), at the owner's decision D28: a passage that gives its reader an order is taken out and the rest of the document is kept (decision 6), and before anything is stored an agent masks personal data and keys and refuses a document about another subject. **Changed in three places on Nov 29** by [ADR-020](ADR-020-documents-screen.md), at the owner's decision D30: a document is uploaded, read, shared and removed on the Documents screen, and a removed document's name is kept
- Related: ADR-007 (Astra DB holds the vectors), ADR-016 (the protected view, which this changes in one place), ADR-012 (nothing cached), ADR-005 (what may be stored), ADR-013 (the answer is the evidence), FR-13 and FR-14 (ingestion and retrieval), FR-26 (retrieved text is data)

## Context

FRIIS answers from seven policy PDFs that ship with it. Until now nothing could be added: the rule in AGENTS.md was "nothing is uploaded, and do not add an upload", because every measured figure rests on those seven documents.

On Nov 28 the owner asked: "RAG i want to upload policy documents add guardraids and have an upload button in ask to see where it can retrieve answers and have an ingestion and embedded the data in astradb". Asked where an upload should live and who may add one, the owner chose:

- **It joins the corpus:** the same table and the same Astra DB collection as the seven, searched by every question. The other choice, a store of its own, was offered as the recommended one, with what each costs.
- **Protected visitors may upload too** (the open seats and the accounts approved by email, ADR-016).
- **A visitor's upload is shared only after approval:** it answers that visitor's own questions until a reviewer who may act approves it; an upload by one of the four roles joins at once.

What stands against an upload in the code as it was: the chunks table accepts only `FRIIS-DOC-001` to `007`; the parser reads only those documents' layout; the public image refuses a request body over 64 kB; and limits and tiers come from `config/policy_limits.yaml`, never from a document's text.

## Decision

1. **Uploads are switched on by a setting, `FRIIS_UPLOADS=on`.** Off, which is the default, the three calls that change something answer 501, the page shows no upload button, and a question's vector search is the request it always was.
2. **An uploaded document joins the corpus.** Its passages go into `document_chunks` and its vectors into the Astra DB collection `friis_chunks`, embedded with text-embedding-3-small, beside the seven. A table of its own, `uploaded_documents` (migration 0009), says what each one is: its name, a hash of the file, who uploaded it and when, and whether it is shared.
   - **Its ID is the next from `FRIIS-DOC-101`, and a number is never given twice.** The numbers below 100 are the documents that ship with FRIIS. A removed upload's number stays used, so a citation in an old answer or ticket never comes to mean another document. A refused upload uses no number.
   - **A passage is cited by its page.** An uploaded document has no layout FRIIS knows, so section `p3` is its third page and `p3b` what follows the next heading on that page. A heading titles what follows it; a passage with no heading above it stands under the document's own name.
3. **Who may upload, and who reads it.**
   - **One of the four roles:** the document is shared at once, and every question searches it. Since ADR-019 with one exception: a document a passage was taken out of waits for a reviewer, like a visitor's.
   - **A visitor in a protected view:** the document is private. Only that visitor's questions search it, until a reviewer who may act (Risk Manager, Compliance Officer or CIO, not a visitor) shares it from the Admin screen. This is the one thing a protected view may change, and it changes nothing that anybody else's search reads. The record says it was a visitor's (`cio (protected view)`): in the token a visitor is a CIO.
   - **A reviewer reads before sharing.** The Documents screen (Admin's Documents tab until ADR-020) lists what waits and shows a document's passages as an answer would quote them. Sharing asks first.
   - **Removing:** the uploader removes their own; a reviewer who may act removes any.
4. **PostgreSQL decides who may read a passage; the vector filter only keeps the candidates clean.** A private passage carries its uploader (`document_chunks.only_for`). The keyword search and the statement that fetches a hit's text both refuse a passage that is somebody else's, always, whatever the setting says. The Astra DB search carries the same rule as a filter while uploads are on, so a stranger's private text cannot fill the candidates of another reader's search either.
5. **A PDF is read by a separate process with limits, and only its text is taken.** At most 5 MB, 40 pages and 400 passages; a passage is at most 1,200 characters.
   - The process has a limit on its time and its memory and is stopped when it passes them, so a file made to exhaust the service cannot. It may write no file: what it has to say goes down a pipe. It is started with an environment that holds no key.
   - **The service checks what the process sends back** against the same limits before it stores anything: more pages or passages than the limits, a passage that is too long, an ID or a kind FRIIS does not store, or a refusal the reader does not have, refuses the file.
   - One upload is read at a time, and a file that is plainly no PDF is refused before any process is started for it.
   - Nothing in a PDF is run: no script, no embedded file, no link. A scan with no text is refused, because FRIIS does not read images. A sign in a font of signs that FRIIS has no reading for is refused, as in the seven documents: a guess would be quoted as policy.
   - **These are limits, not a sandbox:** the process runs as the service's own user (see Consequences).
6. **A passage that gives its reader an order is not stored.** As built on Nov 28 the whole document was refused. Since Nov 29 ([ADR-019](ADR-019-document-screener.md)) the passage is taken out whole, the document's record names the pages, and what is left waits for a reviewer. Every passage is held to the evidence guard (`guardrails/evidence.py`) before anything is stored, and neither the record nor a refusal holds the text.
   - **Characters that a screen does not draw are removed first:** the controls, and every code point Unicode lets a display leave out (zero-width characters, the marks that turn or isolate a line's direction, variation selectors, fillers, and the tag letters, which are a copy of ASCII that no screen draws). A model reads those where a reviewer sees nothing. So the guard, the reviewer and the answer read the same text.
   - **The guard reads each passage twice:** as written, and with look-alike letters folded to the plain ones they are drawn as (full-width forms, the mathematical alphabets). What is stored is the text as written.
   - The same guard still runs on every search.
7. **The file itself is not kept.** FRIIS stores the passages, the file's name and a SHA-256 hash of it. The same file is not stored twice.
8. **A person may hold three uploads, and the service 50.** Both are settings, and both hold when two uploads end at the same moment: the second is told to try again. The calls are limited for each address in the public image, like a login.
9. **An upload cannot change a limit.** Limits, tiers, approval levels and triggers come from `config/policy_limits.yaml` and code. An uploaded policy is quoted, cited and marked; a limit check does not read it.
10. **An answer says where each passage is from, and so does a ticket.** A citation says whether its document was uploaded, by what name, and which search found the passage (the vector search, the keyword search, or both). The Sources tab shows it for every source, the seven included. A ticket marks each quoted clause that comes from an uploaded document and names the document: a reviewer decides from the ticket, and an upload must not read there as a reviewed policy.
11. **Each step leaves a row in `audit_log`:** `document_uploaded`, `document_shared`, `document_removed`, with who and which document. No passage and no file name is written to a log. Since ADR-020 a removed document's name is kept, in a table of its own and not in a log (`removed_documents`).
    - **A file's name travels in a header** (`X-FRIIS-Document-Name`, percent-encoded), never in the request's address. A server's access log writes every address it is asked for: the first version had the name as a query parameter, and the one-container image's log held it.
12. **The two stores are written in an order that can be repeated.** Upload: read, guard, embed, then one statement writes the document, its passages and the audit row, then the vectors. If the vectors cannot all be written, those that were are taken out again, the rows are removed and nothing is kept. Remove: the vectors first, then the rows. Share: the rows first, then the vectors, and the call can be made again.
13. **An evaluation reads the seven documents only.** Its retriever is built with uploads left out, in both searches, so a run measures the reviewed corpus whatever the shared collection holds.
14. **Ingesting the seven again leaves uploads alone.** The ingest command and the Admin screen's run replace the shipped documents' passages and vectors, and nothing else.

## Approaches considered

| Where an upload lives | Why, or why not |
| --- | --- |
| **In the corpus: the same table and collection, with a private state for a visitor's (chosen by the owner)** | An upload is real knowledge: every question finds it, as a reader expects of "ingested". Its cost: once anything is shared, the measured figures describe the seven documents and not the live corpus; a shared upload can crowd a real clause out of an answer; and each search carries a filter |
| A store of its own, searched only when the asker selects the document (recommended, and not chosen) | Nothing measured changes and a hostile upload reaches only its uploader. An upload is then a side-by-side comparison, not part of what FRIIS knows |
| In memory, for one conversation | Nothing to guard and nothing to store. The request was for ingestion into Astra DB |

## Consequences

- **The rule "nothing is uploaded" is replaced.** Its reason is kept another way: an evaluation leaves uploads out (decision 13), and reports say so.
- **Once a document is shared, the live service answers from more than the seven.** The golden set's figures, and SLO 3 and 6 (retrieval), describe the seven documents. The owner chose this knowing it. A shared upload can also push a real clause out of the five an answer quotes: sharing is a reviewer's act, with the document's passages in front of them.
- **ADR-016 changes in one place.** "A protected view changes nothing" becomes: nothing that anybody else's search reads. A visitor may add and remove a private upload of their own.
- **What a hostile upload can reach.** A visitor's: that visitor's own answers, the reviewer who reads it before sharing, and a ticket (next item). A full role's: every reader, at once; a role is given by the owner at Auth0. In both cases the text is data: it is quoted, never obeyed, and it changes no limit.
- **A private upload is private to searches, not to a ticket.** No other reader's search returns it. But when its uploader's question goes to a person, the ticket carries the passages the answer quoted, and everybody who reads the queue reads the ticket: the reviewers, and every protected view. The passages are marked as uploaded there. A reviewer who may act reads any upload anyway; another visitor would not otherwise. **Not built:** withholding those passages from a protected view. The same text is in a ticket's clauses, its conversation and its draft, so hiding one of the three would only look safe.
- **What is not protected against:**
  - **A document that is wrong but orderly.** FRIIS cannot know that an uploaded "policy" misstates a limit. It marks the passage as uploaded and names its document; a reviewer shares or removes it.
  - **An order written so that no pattern matches it.** The guard is a list of patterns, kept narrow so that real policy text passes. Letters of another alphabet that look like Latin ones are not folded. What still stands then: the answer is quoted evidence that code renders, the summary is checked before it is shown, and no limit comes from a document.
  - **A flaw in the PDF library that runs code from a file.** The reading process is no sandbox: it runs as the service's own user, in the same container, and code running there could read what the service can. Its limits stop a file that exhausts time or memory, and keep a reader gone wrong from leaving a file behind. What stands against the rest: `make security` checks every dependency's advisories on each run, FRIIS keeps no uploaded file (the public image's nginx holds a request's body in a temporary file of its own naming while the request lasts), and only a person who has logged in can upload.
- **What an upload costs.** Each one is an embedding call for up to 400 passages. A person who uploads and removes in a loop spends those calls; the public image allows six uploads a minute for an address, and one upload is read at a time.
- **A question's path changes while uploads are on:** the vector search carries a filter, and every search reads a larger corpus. SLO 4 is measured again where the service runs before uploads are switched on there.
- **Switched off again, nothing is removed.** What was uploaded stays stored and searched, and a private upload stays private. The vector search then carries no filter, so a private upload's vectors can take a place among another reader's candidates: never in an answer, because PostgreSQL refuses the text, but that answer may then quote one clause fewer. What should not be searched is removed before uploads are switched off.
- **A service that stops between an upload's two writes** leaves a document that only the keyword search finds. Removing it and uploading it again cures it.
- **With `FRIIS_TRACE_CONTENT=1` a quoted passage goes to Langfuse**, an uploaded one like any other.
- **The Admin screen's Data tab counts the documents every question searches:** a visitor's private upload is not among them.
- **A body over 5 MB is refused by the public image's nginx** before the API sees it, in the API's own error shape (413).
- **The contract gains five operations** and three fields on a citation.
- **Not decided here:** scanned documents, formats other than PDF, a version history of an upload, and an upload that changes `config/policy_limits.yaml`.
