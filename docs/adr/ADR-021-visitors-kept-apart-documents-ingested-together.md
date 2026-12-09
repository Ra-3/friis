# ADR-021: Visitors kept apart, and documents ingested together

- Date: Dec 1, 2026
- Status: Implemented on Dec 1 at the owner's decision D31. Checked on the laptop: in tests; with the real models, as one visitor in a browser and as two visitors and a reviewer over HTTP; and by the browser check with two uploads. **On the live site since Dec 1** (revision `friis--0000013`, image `friis:1454484-202612011113`), with approval by email still off ([log](../../eval/reports/sprint9-2026-12-01/azure-image-only-deploy-2026-12-01.log)). Not seen by any check: a real Google login, two visitors on the live site, an upload's writes to Astra DB (open items A16 and A17), and a private upload that was removed because its day was over on a running service (the tests move the clock in the database)
- Related: ADR-016 (open seats and the protected view, which this changes in two places), ADR-018 (uploaded documents, which this changes in four), ADR-019 (the document screener), ADR-020 (the Documents screen), ADR-012 (nothing cached), FR-13 and FR-14 (ingestion and retrieval)

## Context

On Dec 1 the owner asked to let the first five Google logins in without waiting, and then: "i want to upload document and run ingestion , if i upload a document it should do the ingestion by allowing to add maximum of 5 pdfs ingested it together with a button by giving a validation to prompt the ingestion button after uploading of document. how do i make sure the other documents are removed for other users so that it stays multi tenant , for POC it will work for 2 to 3 users". And, after the proposal below: "switch it on today , let them upload max hard cap on users is 5 only".

Before anything was proposed, the code was tried as two visitors would use it, on a throwaway database. One uploads a private document and asks about it; the other looks.

| What the second visitor could see of the first's | Before this record |
| --- | --- |
| The document, its passages, its name in the history, its text in their own answers | No |
| The whole conversation | **Yes.** A visitor holds a Chief Investment Officer's role, and a reviewer reads any conversation |
| The tickets, with the question, the quoted passages and the file's name | **Yes.** ADR-018 names it as a limit, accepted when no visitor could get in |
| Who asked (the ID of their Google account) and in which conversation, on the Operations screen | **Yes**, and that ID opens the conversation |
| A document uploaded by one of the four roles | **Yes**, shared at once by the owner's decision D27 |

Three things also stood in the way of five documents together: a person could hold three; the public image's rate limit refused the fifth of five quick uploads; and when two people uploaded at the same moment, one was refused.

## Decision

**One visitor is kept apart from another**

1. **A tenant is one login.** There is no organisation and no team. Whose something is, is the ID of the login that made it, read from the token and never from a request.
2. **A visitor reads their own conversations, and no other.** Another's is answered like one that does not exist. One of the three reviewer roles still reads any.
3. **A visitor's queue holds the tickets their own questions opened, and no other.** A ticket's packet says who asked (`user_id`), and the limit is part of the SQL that reads tickets, so another's never leaves the database. A ticket from before this record says nobody and is no visitor's.
4. **On the Operations screen a visitor is told that others asked, and not who, nor in which conversation.** The counts, the timings and the steps stay: they hold no text.
5. **Every upload is its uploader's alone until a reviewer shares it,** one of the four roles' as well. This replaces "shared at once" (D27). With login off, which is development only, nobody is known and an upload is everybody's, as before.
6. **What a visitor asks, reads and is told is never sent to Langfuse,** whatever `FRIIS_TRACE_CONTENT` says. Their traces are: steps, times, decisions, tokens and cost.
7. **One test holds all of it.** Two visitors use the API, and every call of the contract that reads is searched for anything of the first's: the document's text, its name, the question, the account's ID, the conversation's. A new call that reads is searched by the same test, with nothing to add.

**What is uploaded does not stay**

8. **An upload nobody has shared is removed by itself after 24 hours** (`FRIIS_UPLOADS_KEEP_HOURS`; 0 keeps it): its vectors, then its passages, with an audit row and one line in the history, as when a person removes it. The service looks at its start, and again when the next one is due; with none held it asks the database nothing, because Neon pauses a database nobody asks (F103).
9. **"Remove all my documents"** on the Documents screen removes each of the reader's own, after asking once.
10. **The page says until when each is kept.**

**Up to five documents together**

11. **Chosen, checked, then ingested.** A reader chooses up to five PDFs. Each is checked, and nothing is stored. When at least one has passed, the page says so and offers one button, "Ingest N documents". They are ingested one after another; one that is refused stops none of the others.
12. **The check is the upload's own first half** (`POST /api/v1/documents?check=true`): the file is read by the child process and screened by A9 as an upload is, orders, masks and subject, and the reply says what would be kept. It writes nothing, uses no number and leaves no record. What it would refuse, it refuses in the words an upload does.
    - It embeds only the passages the measure reads (24 at most), so a check costs a fraction of an upload.
    - The files stay in the browser until they are ingested. A list that is left behind leaves nothing on the service, so there is nothing to clean up and nothing to leak.
13. **A person holds five uploads** (three until now), and the service 50. A file there is no room for is refused before it is read: until now it was read, screened and embedded first.
14. **Uploads wait their turn.** FRIIS still reads one file at a time. The next one waits for up to 90 seconds in place of being refused; and one that loses its number to another that ended at the same moment takes the next number in place of being refused. Both limits still hold exactly.
15. **The public image lets 60 upload calls a minute through for an address, 20 at once** (6 and 3 until now). Five files are ten calls. What bounds the work is the reading, one file at a time.

**At most five visitors**

16. **No more than five visitors are in at once** (`FRIIS_VISITORS_MAX`), however each got in: a login takes no seat beyond it, and an approval from an email is refused with the reason. Removing one makes room for an approval; a seat itself is still never given back. The four roles, given at Auth0, are not counted.

## Approaches considered

| How visitors are kept apart | Why, or why not |
| --- | --- |
| **An owner on every row, in the table and the collection that exist (chosen)** | It was built for documents already (`only_for`), and adds no step to a question. Its cost: every statement must keep the rule, so a test holds each one to it, and the sweep above looks at what comes out |
| A collection in Astra DB and a schema in PostgreSQL for each user | The strongest wall around documents. Each question would search two collections, the shared one and the reader's: one more call to Astra DB, where SLO 4 stood at 2.95 s of 3 s (F133). And it would not have closed a single one of the leaks above, which are conversations, tickets and IDs |
| Documents in memory for one visit | Nothing to delete afterwards. A restart loses them, nothing reaches Astra DB, and the leaks above stay |
| Row-level security in PostgreSQL | The database itself refuses. It needs the reader's ID set on the connection before each statement: a second round trip for each one, against FRIIS's one statement for one operation (F9, F10). Worth it beyond a proof of concept |

| Where the files wait between the check and the ingestion | Why, or why not |
| --- | --- |
| **In the browser (chosen)** | Nothing is stored that nobody asked to store. Each file is sent twice, and read twice: about a second each |
| On the service, as passages not yet searchable | Sent once. A table more, with private text in it that must be cleaned up when its owner does not come back |
| Not at all: the page looks at the file's type and size, and ingestion decides | The smallest change. A check that cannot say "this is a scan" or "this is about something else" is not the validation that was asked for |

## Consequences

- **ADR-016 changes in two places.** Its decision 7, "they see every screen a CIO sees", stands for the screens and not for what others did: a visitor's queue and conversations are their own. And an approval by email now has a limit.
- **ADR-018 changes in four.** Decision 3 (one of the four roles' is shared at once), decision 8 (three uploads, and the second of two told to try again), the limit that a private upload's passages are read by everybody who reads the queue, and six uploads a minute.
- **The owner's own uploads are private too, and go after a day** unless they are shared. Anything that should stay is shared.
- **The first start with this code removes what is older than a day and was never shared,** on the database it starts on. Look at the Documents screen before deploying.
- **What is kept after a document is removed:** what an answer quoted from it stays on a ticket for good (an approval's evidence is not erased), and in the conversation for 30 days. Both are read by their asker and by reviewers, and by no other visitor. The history keeps the name, for the uploader and reviewers.
- **A reviewer who may act still reads everything:** every ticket, every conversation, every upload that waits. That is what sign-off is.
- **Two visitors share what is shared:** the seven policy documents, the portfolio data, and what a reviewer shares. The data is synthetic and the same for everybody.
- **What bounds the cost.** A visitor who uploads and removes in a loop spends an embedding call for each. One file is read at a time, the calls are limited for each address, and there are five visitors whose addresses the owner knows.
- **An approval and a first login in the same instant could pass the limit of five together.** The count is part of each statement, and the two are different statements. The owner alone approves. It is left, and said in the code.
- **No migration.** Who asked is in a ticket's packet, beside the role it already held; when an upload ends is counted from when it came. So the image before this one can be put back with no undo.
- **A question's path does not change:** no step, no query and no model call of a question is touched, so no SLO figure moves.
- **The contract keeps its 38 operations.** `uploadDocument` gains `check`, `decideAccessRequest` a 409, a document `kept_until`, and the list's limits `keep_hours`.
- **Not decided here:** organisations with several logins, sharing with one other person, row-level security, a limit on what one person may spend in a day, and erasing what a ticket quoted.
