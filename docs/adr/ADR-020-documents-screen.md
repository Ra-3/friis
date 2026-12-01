# ADR-020: The Documents screen

- Date: Nov 29, 2026
- Status: Implemented on Nov 29 at the owner's decision D30. Checked on the laptop: in tests, and in a browser with uploads off and on. **On the live site since Nov 30** (revision `friis--0000009`, image `friis:8111a04-202611301622`), where the upload on it was switched on the same day (`FRIIS_UPLOADS=on`, open item A17). The seven say "Not recorded" there until they are ingested again. The one-container image was checked with this code on Nov 30. Not seen by any check: a real Auth0 login on this screen
- Changed on Dec 1 by [ADR-021](ADR-021-visitors-kept-apart-documents-ingested-together.md): up to five PDFs are chosen together, checked and then ingested, and each upload says until when it is kept
- Related: ADR-018 (uploaded policy documents, which this changes in three places), ADR-019 (the document screener), ADR-014 (the web client is a static export), ADR-016 (the protected view), FR-13 (ingestion)

## Context

Until now an uploaded document was seen in two places: the strip under the question box on Ask, which also held the upload button, and a tab on Admin, which only reviewers can open. The seven policy documents were listed on that tab by their IDs, as "Ships with FRIIS". Their names were nowhere in the interface, and nobody could open one.

On Nov 29 the owner asked: "can we create a seperate tab where we can see which documents are added or removed whats the name of the pdf and when it was last ingested in the UI, keep the 7 policy documents as it is, so that we can view in a popup,keep the upload over there".

Two of those things were not recorded at all:

- **When a document was last ingested.** A passage carried no time. A run from Admin left an audit row; a run of the command left nothing.
- **A removed document's name.** Removing an upload deleted its row. The audit log kept its ID and, by ADR-018's own rule, no name.

## Decision

1. **Documents is a screen of its own** (`/documents/`), in the rail after Ask, open to every role. Every role may upload and every role's questions search these documents, so it cannot be inside Admin.
2. **The policy documents stay as they are.** The screen lists each by its PDF's name, its size and when it was last ingested. None is shared, renamed or removed from there.
3. **Each opens in a popup as its own PDF**, with a second tab that shows it as FRIIS reads it: the passages an answer may quote. The two can be held beside each other.
   - The PDF is served by a new operation, `GET /api/v1/documents/{doc_id}/file`, to a caller who has logged in. It serves the files in `data/documents` and nothing else: the ID picks one of the files FRIIS listed itself, so no part of an address is ever a path.
   - The page fetches the file with the reader's login, takes it for a PDF whatever the reply says it is, refuses one that does not begin as a PDF does, and shows it from its own memory, which is given back when the popup closes.
4. **An upload opens in the same popup with its passages alone.** Its file is still never kept (ADR-018, decision 7). Its ID and an ID no document has get the same answer from the file operation.
5. **The upload lives on this screen.** Ask keeps one line, where uploads are on: how many documents are searched, and a link here. Admin's Documents tab is gone; sharing and removing are here, and both still ask first. Where uploads are switched off, the screen says so in words.
6. **A passage says when it was stored** (`document_chunks.ingested_at`, migration 0011). The passages of one document are written in one transaction, so they share the moment. A passage stored before the migration has no time and the screen says "Not recorded": none is made up. The next ingestion writes it, from Admin or from the command. An upload's passages get the time of the upload, which was stored.
7. **A removed document leaves one line** (`removed_documents`, migration 0011): its name, its size, when and by which role it was added and removed, and whether it was shared. It is written in the statement that removes it. Its passages, its vectors, the hash of its file and what the screener found are gone, as before.
   - An upload whose vectors could not be written was never in the corpus, so it leaves no line.
   - A document's number is never given twice (ADR-018), so a line names one document for good.
8. **The history is read from what is stored** (`GET /api/v1/document-changes`): the uploads that are here, what is left of the removed ones, and when the seven were last ingested. It is no second log to keep true. Newest first, at most 100 lines, with how many there are in all.
9. **A name is as private as its document.** A document that is not shared, or was not when it was removed, is told to its uploader and to a reviewer who may act, and to nobody else. Nobody is named in the history: a line carries a role.
10. **The history is told while uploads are off as well.** What was added before stays added.
11. **A conversation is kept while another screen is open.** The way to the documents leads off the Ask screen, and leaving it used to drop the answers on it. The desk now keeps the conversation in the page's memory, for one reader: it goes with the login (in development, with the role), and a reload starts again.

## Approaches considered

| What to do about a removed document's name | Why, or why not |
| --- | --- |
| **One line in a table of its own, moved there by the removal (chosen)** | The current uploads stay a table of current uploads: no statement has to remember to leave the removed ones out. A line can be deleted by hand if a name must go |
| Keep the row and mark it removed | One table. Every count, limit, unique index and listing would have to leave the marked rows out, and one that forgot would let a removed document hold a place or block its own file |
| The name in the audit log | Nothing new to store. The audit log refuses an update or a delete (migration 0001), so a name there could never go, and its rows are not scoped to a reader |

| What the popup shows for a policy document | Why, or why not |
| --- | --- |
| **Its PDF, by the browser's own reader, with the passages in a second tab (chosen)** | The document as it is, with its tables and its drawings, at no cost to the page's size. A browser without a reader in a page shows a button to open it; the link under it does the same |
| Its passages alone | Nothing to serve. It is not the document: a table is a list of rows, and the layout is gone |
| A PDF reader of FRIIS's own in the page | The same in every browser. About half a megabyte of scripts, for seven files |

| Where the history comes from | Why, or why not |
| --- | --- |
| **Read from what is stored (chosen)** | It cannot say something the corpus does not |
| A table of events, one row for each change | It could tell more (every ingestion, not only the last). A second record of the same facts, to be written in every statement and kept in step |

## Consequences

- **ADR-018 changes in three places.** Its decision 3: a reviewer reads, shares and removes on this screen, not on Admin. Its decision 11 stands for the logs, and is no longer the whole of it: a removed document's name is kept, in a table and not in a log. And the upload is no longer under the question box.
- **What is kept about a removed document, and for how long.** The line stays until somebody deletes it by hand; nothing does. The name is what the uploader's file was called, after the screener masked what it masks: a person's name in a file name is not masked (ADR-019) and would stay here.
- **The last ingestion only.** The history has one line for the seven, with the latest time. Earlier runs are in the audit log when they came from Admin, and nowhere when they came from the command.
- **The contract gains two operations** (38 in all) and `CorpusDocument.ingested_at`. `CorpusDocument.name` is now the PDF's file name for every document; it was null for the seven.
- **Migration 0011** adds one column and one table, and fills the column for uploads. The container applies it when it starts with this code, and a checkout without the file then cannot start on that database, as with 0005 to 0010.
- **A question's path does not change:** no step, no query and no model call of a question is touched, so no SLO figure moves.
- **A visitor in a protected view** reads the seven PDFs, as they could already read every passage of them.
- **The browser shows the PDF's own title in its reader's bar**, which for these files is "(anonymous)". It is in the files, which stay as they are.
- **On a phone** the screen is one column, with the history last. Some phone browsers do not show a PDF inside a page; the link under it opens it.
- **Found while building it, and fixed** (review log F129): Admin's Data tab named an upload's version as the corpus's once one was shared, and the smoke test could not read a reply that is not text.
- **Not decided here:** a filter or a search on the history, every past ingestion, opening a cited document from an answer, and keeping an upload's file.
