-- 0011 · When a document was last ingested, and which were removed (ADR-020, the owner's
-- decision D30 of Nov 29). The Documents screen says both.
--
-- A passage says when it was stored. The passages of one document are written in one
-- transaction, so they share the moment: it is when the document was last ingested. NULL
-- is a passage stored before this migration. Nothing kept the time then, and none is made
-- up here: the next ingestion writes it. An upload is ingested when it is uploaded, which
-- is stored, so its passages get that time.

ALTER TABLE document_chunks ADD COLUMN ingested_at TIMESTAMPTZ;
ALTER TABLE document_chunks ALTER COLUMN ingested_at SET DEFAULT now();
UPDATE document_chunks c SET ingested_at = u.uploaded_at
FROM uploaded_documents u WHERE u.doc_id = c.doc_id;

-- What is left of an uploaded document once it is removed: what it was called, how large it
-- was, and when and by which role it was added and removed. Its passages, its vectors, the
-- hash of its file and what the screener found in it are gone. The uploader stays on the
-- row because a document that was never shared is told only to them and to a reviewer who
-- may act (retrieval/uploads.py, _CHANGES). A document's number is never given twice
-- (migration 0009), so it names one line here.
CREATE TABLE removed_documents (
    doc_id VARCHAR(20) PRIMARY KEY CHECK (doc_id ~ '^FRIIS-DOC-[1-9][0-9]{2}$'),
    name VARCHAR(120) NOT NULL CHECK (name <> ''),
    pages SMALLINT NOT NULL CHECK (pages > 0),
    chunks SMALLINT NOT NULL CHECK (chunks > 0),
    uploaded_by VARCHAR(255) NOT NULL CHECK (uploaded_by <> ''),
    uploaded_role VARCHAR(50) NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL,
    shared BOOLEAN NOT NULL,
    shared_at TIMESTAMPTZ,
    removed_role VARCHAR(50) NOT NULL,
    removed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (shared = (shared_at IS NOT NULL))
);
