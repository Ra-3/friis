-- 0010 · What the document screener did to an upload (ADR-019, the owner's decision D28
-- of Nov 29). Before an uploaded document is stored, agent A9 takes out every passage
-- that gives its reader an order, masks personal data and keys, and measures the
-- document against the seven that ship with FRIIS. One JSON object beside the document
-- says what it did:
--   masked          what was masked, by kind, with how often
--   withheld_pages  the pages a passage was taken from (0 is the file's name)
--   measured        passages measured against the shipped documents; 0: not measured
--   related         of those, close to one of them
--   judged_by       "measure", "model", or "nobody" when nothing was measured
-- Counts and page numbers only: no text of the document. A document stored before this
-- migration has the empty object.

ALTER TABLE uploaded_documents ADD COLUMN screening JSONB NOT NULL DEFAULT '{}'::jsonb;
