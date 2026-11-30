-- Takes migrations 0008 to 0011 out of a database, so an image from before them
-- (friis:4569932-202611280621 and older) starts on it again. Such an image refuses a
-- database whose migrations it does not have on disk.
--
--   psql "<the database's direct address>" -v ON_ERROR_STOP=1 -f deploy/undo-0008-0011.sql
--
-- It undoes nothing that holds data: an account that asked for access, an upload or the
-- line of a removed one stops it, and nothing is changed. The seven policy documents'
-- passages stay. Their times of ingestion go, and are "Not recorded" after the image of
-- today has started again and applied the four migrations.
BEGIN;
SET LOCAL lock_timeout = '10s';

DO $$
BEGIN
    IF (SELECT array_agg(version ORDER BY version) FROM schema_migrations WHERE version >= 8)
        IS DISTINCT FROM ARRAY[8, 9, 10, 11] THEN
        RAISE EXCEPTION 'this script undoes exactly migrations 8 to 11; nothing was changed';
    END IF;
    IF EXISTS (SELECT FROM access_requests)
        OR EXISTS (SELECT FROM uploaded_documents)
        OR EXISTS (SELECT FROM removed_documents)
        OR (SELECT last FROM upload_numbers) <> 100
        OR EXISTS (SELECT FROM document_chunks WHERE doc_id !~ '^FRIIS-DOC-00[1-7]$') THEN
        RAISE EXCEPTION 'accounts or uploads are stored here; nothing was changed';
    END IF;
END $$;

DROP TABLE removed_documents, uploaded_documents, upload_numbers, access_requests;
ALTER TABLE document_chunks DROP COLUMN ingested_at, DROP COLUMN only_for;
ALTER TABLE document_chunks DROP CONSTRAINT document_chunks_doc_id_check;
ALTER TABLE document_chunks
    ADD CONSTRAINT document_chunks_doc_id_check CHECK (doc_id ~ '^FRIIS-DOC-00[1-7]$');
DELETE FROM schema_migrations WHERE version BETWEEN 8 AND 11;

COMMIT;
