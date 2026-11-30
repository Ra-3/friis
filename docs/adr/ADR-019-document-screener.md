# ADR-019: The document screener, an agent for uploads

- Date: Nov 29, 2026
- Status: Implemented on Nov 29 at the owner's decision D28. Part of uploads, so off unless `FRIIS_UPLOADS=on`. Checked on the laptop: in tests, in a browser, and once live against GPT-5 Mini and text-embedding-3-small with vectors in memory. **On the live site since Nov 30** (revision `friis--0000009`, image `friis:8111a04-202611301622`), and switched on there with uploads the same day (revision `friis--0000010`). Decision 10, the comparison in an answer, was added the same day and asked live eleven times. The measure was read back from Astra DB the same day, with no write. On Nov 30 the one-container image was checked with uploads on and the real models, at half a processor and 1 GiB, vectors in memory. Not seen by any check: an upload's vectors written to Astra DB (open item A17)
- Related: ADR-018 (uploaded policy documents, which this changes in one place), ADR-013 (the answer is the evidence), ADR-008 (2 to 3 tools for an agent), ADR-012 (nothing cached), ADR-004 (the model), FR-26 (retrieved text is data)

## Context

Uploads were built on Nov 28 (ADR-018) with three guards on a file: it is read by a child process with limits, hidden characters are removed, and the whole document is refused if any passage gives its reader an order. Nothing was taken out of a document, and nothing checked what it was about: a CV or a recipe would be stored and searched like a policy.

On Nov 29 the owner asked: "can i add more policy documents in the ask screen with guardrails and make an agent to rectify or redact unwanted information make sure its relevant to other documents ingested". Asked what the agent should take out, what should become of a document about another subject, and when uploads should be switched on, the owner chose:

- **Take out:** personal data, keys and passwords, and passages that give orders. The last against the recommendation: until now such a document was refused whole.
- **A document about another subject:** refuse it.
- **Switch uploads on:** after the agent is built, and asked again before anything goes live.

What stood in the way of "rectify": FRIIS quotes stored text as policy (ADR-013). A word that GPT-5 Mini wrote into a document would be quoted as the document's own.

## Decision

1. **A ninth agent, the document screener (A9), works on an upload before anything of it is stored.** It is declared like the other eight (`config/agents.yaml`: its tools, its caps, its pinned prompt) under `upload_agents`, not under `agents`. It is no step of a question: no route sends it out, and the caps of a question (eight model calls) do not count it.
2. **Three tools, all code, each called once**, in this order:
   - `withhold_orders` takes out every passage that gives its reader an order.
   - `redact_text` masks personal data and keys.
   - `corpus_relevance` counts how many passages are close to a passage of the seven shipped documents.
3. **It takes out, masks and refuses. It rewrites nothing.** A mask is a fixed mark that code puts in place of a span, `[removed: email address]`. GPT-5 Mini returns one of two labels and no text, and its reply is held to a schema that allows nothing else.
4. **A passage that gives an order is taken out whole**, not cut: what stood beside an order is not kept either. The guard is the one every search uses (`guardrails/evidence.py`), reading the text as written and with look-alike letters folded.
   - A heading that gives an order titles nothing: what stood under it takes the document's name. A file name that gives one is replaced by "Uploaded document.pdf".
   - **A document that lost a passage is never shared at once, whoever uploaded it.** It is its uploader's alone until a reviewer who may act has read what is left, and the pages named, and shares it. The text that was taken out is stored nowhere.
   - A document of which nothing is left is refused.
5. **What is masked:** email addresses, phone numbers, account numbers (an IBAN, or digits a word announces), card numbers, ID numbers (a US social security number, an Indian PAN, an Aadhaar or passport number a word announces), and keys or passwords (keys by their issuer's prefix, signed tokens, a private key, and a value that "password is" or "api_key =" announces).
   - Each pattern is narrow. A number is masked only where its shape says what it is (a card number passes the Luhn check, an IBAN its own) or a word beside it does. A test holds the 374 passages of the seven documents to losing nothing.
   - **Masking comes before embedding:** what is masked is sent neither to the embedding model nor to GPT-5 Mini.
   - **Not masked, because no pattern knows one:** a person's name, and a postal address.
6. **How a document's subject is settled.** Up to 24 passages, spread evenly over the document, are each measured by one vector search for the nearest passage of a shipped document. An upload is never measured against another upload. A passage is close when that cosine is 0.45 or more.
   - Half or more of the measured passages close: the same subject, and code decides.
   - A fifth or fewer: another subject, refused, and code decides.
   - Between the two: GPT-5 Mini is asked once (prompt `a9_document_screener`), from the file's name, its headings and six excerpts of what would be stored, and answers "same" or "other".
   - **No verdict is no upload.** If the model does not answer, or answers anything else, the document is refused and the uploader is told to try again (503).
7. **The line is the embedding model's own.** 0.45 was set for text-embedding-3-small from a measurement of Nov 29 (next section). The offline stand-in has no line: it scored a match report as high as a policy, so with it nothing is measured, nothing is refused for its subject, and the record says "not measured".
8. **What the screener did is kept with the document** (`uploaded_documents.screening`, migration 0010): what was masked by kind, the pages something was taken from, how many passages were measured and how many were close, and who settled the subject. Counts and page numbers only. The API returns it, the Ask screen says it after an upload, and the Documents screen (Admin's Documents tab until ADR-020) shows it to the reviewer who shares.
9. **A refusal never quotes the document.** It says the reason and the counts.
10. **An answer that quotes an uploaded document beside FRIIS's own policies says where they differ** (added the same day, at the owner's word: "retrieve it correctly factually pointing out nuances and highlighting differences"). Its summary is then a comparison: what FRIIS's own policies state, what the uploaded document states, and whether they differ, agree, or the upload adds something the policies do not state.
    - **Why it was needed.** Asked live with an upload that gives 10% where the policies give 8%, FRIIS quoted both clauses and its summary said "8%", with not a word of the uploaded document.
    - **The writer is told which lines are from an upload** (`[uploaded document]` on those lines, `summary.evidence_lines`), and is asked with a prompt of its own, `a1_upload_comparison`, in the summary's place. No model call is added.
    - **Code holds the comparison to naming both** before any model judges it (`summary_problems`): a comparison that cites no uploaded source, or none of FRIIS's own, is sent back once, like a summary with an invented number. Its numbers are held to the evidence as any summary's are.
    - **The checker has a prompt of its own too**, `a8_comparison_verifier`. It judges three things: each sentence is in the lines it cites, a stated difference compares like with like, and nothing says which document is right. Wording is named as no fault.
    - **It changes no fact.** The comparison is `QueryResponse.summary`, never part of `answer`; it is rewritten once or dropped, and the route, the evidence, the confidence and the triggers are settled before it is written. A difference from an upload opens no ticket: an upload is not a policy, and FRIIS takes no limit from it (ADR-018).
    - **An answer that quotes no upload is summarised as it always was**, with the same two prompts and the same lines. An evaluation reads no upload, so no measured figure can move.

## How the line was chosen

Measured once on Nov 29, from the laptop, with text-embedding-3-small on Azure and the 374 shipped passages in memory. Eight sample documents written for the purpose, each passage's best cosine against a shipped passage:

| Sample | Lowest | Median | Highest |
| --- | --- | --- | --- |
| A liquidity risk policy | 0.53 | 0.65 | 0.81 |
| ESG investment guidelines | 0.54 | 0.60 | 0.76 |
| A vendor risk policy (the tests' sample) | 0.37 | 0.54 | 0.71 |
| An IT security policy | 0.31 | 0.34 | 0.48 |
| A staff leave policy | 0.23 | 0.24 | 0.32 |
| A CV | 0.21 | 0.25 | 0.27 |
| A match report | 0.16 | 0.18 | 0.20 |
| A recipe | 0.12 | 0.13 | 0.15 |

Every passage of an investment policy scored 0.53 or more, and off-subject text 0.32 or less. The line is between them. With the offline stand-in the same samples overlapped (the match report's median was 0.21, the ESG guidelines' 0.21), which is why it has no line.

Then eight uploads through the service's own code, live, once ([report](../../eval/reports/sprint9-2026-11-29/screening-live-2026-11-29.md)): three policies stored, one with an email address and a phone number masked; an IT security policy, a recipe and an office notice refused by the measure; a document with a planted order stored without that passage and held for a reviewer; and a staff handbook with two investment passages in five, where the model was asked and answered "other".

**This is a small measurement.** The samples are short and were written by the screener's author. The line has not been held against real uploads.

## Approaches considered

| What the agent may do to a document | Why, or why not |
| --- | --- |
| **Take out, mask and refuse, by code; the model gives a label where the measure is undecided (chosen)** | Every stored word is the document's own. What is masked and what is taken out is the same for the same file, and a test can hold it. Its cost: a name or an address that no pattern knows stays |
| The model reads the whole document and rewrites or redacts it | It could mask a name. A word it wrote would be quoted as policy, a document of 400 passages is many calls on every upload, and two uploads of one file could be stored differently |
| The model points at spans and code masks them | It could mask a name without writing a word. It still reads the whole document on every upload, and a wrong pointer masks a limit. Not built |

| Where the agent is declared | Why, or why not |
| --- | --- |
| **Under `upload_agents`, beside the eight (chosen)** | The eight are a question's own: their model calls add up to the cap of a question, and every step of the graph belongs to one of them. A9 has the same rules and none of those sums |
| As a ninth entry of `agents` | One list. It would count an upload's model call against a question's cap of eight, which then reads nine |

## Consequences

- **ADR-018 changes in one place.** Its decision 6, "the whole document is refused if any passage gives its reader an order", becomes: the passage is taken out, and the rest waits for a reviewer. The owner chose this knowing the recommendation was to keep the refusal.
- **What that choice costs.** A document that addressed the assistant has been tampered with, and FRIIS now keeps the rest of it. What still stands: the document is private until a reviewer shares it, with the pages named in front of them; its text is quoted, never obeyed; every search runs the same guard again; and no limit comes from a document.
- **An order that no pattern matches is not taken out**, and an order split over two passages is not seen. That limit is ADR-018's, unchanged.
- **The measure says what a document is about, not whether it is right.** A document built to pass it, with enough policy passages in the sampled places, is stored. Sharing is still a reviewer's act for a visitor's upload.
- **With login off (tests and demos) nobody is known**, so a held document is read by no question until a reviewer shares it.
- **The uploader may be the reviewer who shares it.** The step is a deliberate act with the record in front of them, not a second pair of eyes.
- **What an upload costs now.** As before, an embedding call for up to 400 passages. Added: up to 24 vector searches, and for a document between the two lines one model call on a sample (the file's name, up to 15 headings and six excerpts of 240 characters). Live, an upload of five passages took under a second, and three seconds when the model was asked.
- **A question's path changes only when its evidence quotes an upload** (decision 10): the same two model calls, with the comparison's two prompts in the summary's and the checker's place. Otherwise no step, no query and no model call of a question is touched, so no SLO figure moves.
- **How the comparison behaved live** (Nov 29, GPT-5 Mini, from the laptop, eleven asks of two questions; not an SLO measurement): ten were kept on the first attempt and one was not written, because the first model call after a restart took longer than its 5 s. Every kept one named both figures with both sources. On the question both documents answer (8% against 10%), seven were kept: five said the two differ, one that the upload "adds a different figure", and one only that the upload "adds" its figure. On a question only the upload answers, all three said the policies give no figure and the upload adds one. With the plain summary's checker, before it had its own, three of four comparisons were dropped for their wording.
- **The word "differ" is the model's to use.** Code holds the comparison to naming both sources and to the evidence's numbers; it cannot tell that two clauses speak of the same thing. A reader always has both clauses quoted beneath, each marked.
- **The contract gains no operation.** `CorpusDocument` gains `screening`, the upload answers 503 when a subject could not be checked, and Admin's configuration gains `upload_agents`.
- **Migration 0010** adds one column. The container applies it when it starts with this code, and a checkout without the file then cannot start on that database, as with 0005 to 0009.
- **The model's call for an upload is in its step of the request's timeline, not in the model metrics**, which are fed from a question's usage.
- **Not decided here:** masking a person's name, leaving out single off-subject passages (offered, and not chosen), a second reviewer for a held document, and screening the seven shipped documents.
