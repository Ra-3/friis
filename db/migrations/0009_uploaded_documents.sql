-- 0009 · Uploaded policy documents (ADR-018, the owner's decision D27 of Nov 28).
-- With uploads on (FRIIS_UPLOADS=on) a person may add a PDF to the corpus. Its passages
-- go into document_chunks beside the seven documents that ship with FRIIS, and its
-- vectors into the same vector store, so every question finds it.
--
-- A shipped document is FRIIS-DOC-001 to 099; an uploaded one gets the next free number
-- from FRIIS-DOC-101. One row here says what each upload is: the file's name and a hash
-- of it (the file itself is not kept), who uploaded it and when, and whether it is
-- shared.
--   shared      every question searches it: an upload by one of the four roles, at once
--   not shared  only its uploader's questions read it: an upload by a visitor in a
--               protected view (ADR-016), until a reviewer who may act shares it
-- A passage that is not shared carries its uploader in document_chunks.only_for, and
-- both searches refuse it to anybody else. NULL there means every reader, which is what
-- every passage of the shipped documents has.

ALTER TABLE document_chunks DROP CONSTRAINT document_chunks_doc_id_check;
ALTER TABLE document_chunks
    ADD CONSTRAINT document_chunks_doc_id_check CHECK (doc_id ~ '^FRIIS-DOC-[0-9]{3}$');
ALTER TABLE document_chunks ADD COLUMN only_for VARCHAR(255) CHECK (only_for <> '');

CREATE TABLE uploaded_documents (
    doc_id VARCHAR(20) PRIMARY KEY CHECK (doc_id ~ '^FRIIS-DOC-[1-9][0-9]{2}$'),
    name VARCHAR(120) NOT NULL CHECK (name <> ''),
    sha256 CHAR(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    corpus_version VARCHAR(40) NOT NULL,
    pages SMALLINT NOT NULL CHECK (pages > 0),
    chunks SMALLINT NOT NULL CHECK (chunks > 0),
    uploaded_by VARCHAR(255) NOT NULL CHECK (uploaded_by <> ''),
    uploaded_role VARCHAR(50) NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    shared BOOLEAN NOT NULL,
    shared_by VARCHAR(255),
    shared_at TIMESTAMPTZ,
    CHECK (shared = (shared_at IS NOT NULL))
);

-- The last number given to an upload. A number is never given twice, also after its
-- document was removed: an answer or a ticket that cites FRIIS-DOC-101 must never come to
-- mean another document. One row, updated in the statement that stores an upload, so a
-- refused upload uses no number.
CREATE TABLE upload_numbers (
    only_row BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (only_row),
    last SMALLINT NOT NULL CHECK (last BETWEEN 100 AND 999)
);
INSERT INTO upload_numbers (last) VALUES (100);

-- The same file is stored once for each person, and shared once: two copies of one
-- document in every reader's search would crowd other sources out of an answer.
CREATE UNIQUE INDEX uploaded_documents_own_file_idx ON uploaded_documents (uploaded_by, sha256);
CREATE UNIQUE INDEX uploaded_documents_shared_file_idx ON uploaded_documents (sha256) WHERE shared;
