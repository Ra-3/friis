-- 0003 · Document chunks for RAG (Tracker Task 16, ADR-007).
-- PostgreSQL is the system of record for the chunks: their text, provenance and the
-- keyword index. Their vectors live in the vector store (Astra DB, or the in-memory
-- stand-in), keyed by chunk_id. Citations always come from these rows.

CREATE TABLE document_chunks (
    chunk_id VARCHAR(80) PRIMARY KEY,
    corpus_version VARCHAR(40) NOT NULL,
    doc_id VARCHAR(20) NOT NULL CHECK (doc_id ~ '^FRIIS-DOC-00[1-7]$'),
    section VARCHAR(4) NOT NULL,
    section_title TEXT NOT NULL,
    page INTEGER NOT NULL CHECK (page > 0),
    kind VARCHAR(12) NOT NULL CHECK (kind IN ('section', 'clause', 'table_row')),
    parent_id VARCHAR(80) REFERENCES document_chunks (chunk_id) DEFERRABLE INITIALLY DEFERRED,
    text TEXT NOT NULL CHECK (length(text) > 0),
    search TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', section_title || ' ' || text)) STORED
);

CREATE INDEX document_chunks_search_idx ON document_chunks USING GIN (search);
CREATE INDEX document_chunks_doc_section_idx ON document_chunks (doc_id, section);
