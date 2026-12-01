import type { CorpusDocument, DocumentChange, DocumentChanges, DocumentCheck, DocumentList } from "../api/types";

/** Documents as the API lists them, for the tests of the Documents screen. */

export const LIMITS = { megabytes: 5, pages: 40, passages: 400, each: 5, keep_hours: 24 };
export const INGESTED = "2026-11-29T15:28:00Z";

const FILES = [
  "01_Investment_Strategy_Portfolio_Allocation_Guide.pdf",
  "02_Risk_Management_Exposure_Policy.pdf",
  "03_Regulatory_Compliance_Financial_Governance_Policy.pdf",
  "04_Market_Analysis_Investment_Research_Guide.pdf",
  "05_Portfolio_Monitoring_Performance_Evaluation_Guide.pdf",
  "06_Basel_III_Risk_Management_Summary.pdf",
  "07_Investment_Risk_Assessment_Framework.pdf",
];

/** One of the seven that ship with FRIIS. */
export function shipped(n: number, changes: Partial<CorpusDocument> = {}): CorpusDocument {
  return {
    doc_id: `FRIIS-DOC-00${n}`,
    name: FILES[n - 1]!,
    uploaded: false,
    shared: true,
    yours: false,
    pages: 4,
    sections: 7,
    passages: 50 + n,
    ingested_at: INGESTED,
    ...changes,
  };
}

export const SEVEN = [1, 2, 3, 4, 5, 6, 7].map((n) => shipped(n));

/** An upload: the reader's own and shared, unless the test says otherwise. */
export function upload(changes: Partial<CorpusDocument> = {}): CorpusDocument {
  return {
    doc_id: "FRIIS-DOC-101",
    name: "Vendor Risk Policy.pdf",
    uploaded: true,
    shared: true,
    yours: true,
    pages: 2,
    sections: 4,
    passages: 7,
    uploaded_role: "portfolio_manager",
    uploaded_at: "2026-11-29T15:46:29Z",
    shared_at: "2026-11-29T15:46:29Z",
    ingested_at: "2026-11-29T15:46:29Z",
    ...changes,
  };
}

/** What a check says an upload would keep. */
export function checked(changes: Partial<DocumentCheck> = {}): DocumentCheck {
  return {
    name: "Vendor Risk Policy.pdf",
    pages: 2,
    passages: 7,
    screening: { masked: {}, withheld_pages: [], measured: 7, related: 6, judged_by: "measure" },
    ...changes,
  };
}

export function listOf(uploads: CorpusDocument[] = [], changes: Partial<DocumentList> = {}): DocumentList {
  return { uploads: "on", may_share: false, limits: LIMITS, documents: [...SEVEN, ...uploads], ...changes };
}

export function change(changes: Partial<DocumentChange> = {}): DocumentChange {
  return {
    change: "added",
    at: "2026-11-29T15:46:29Z",
    doc_id: "FRIIS-DOC-101",
    name: "Vendor Risk Policy.pdf",
    role: "portfolio_manager",
    shared: true,
    documents: 1,
    pages: 2,
    passages: 7,
    ...changes,
  };
}

export const SEVEN_INGESTED = change({
  change: "ingested",
  at: INGESTED,
  doc_id: null,
  name: null,
  role: null,
  documents: 7,
  pages: null,
  passages: 374,
});

export function historyOf(...changes: DocumentChange[]): DocumentChanges {
  return { changes, total: changes.length };
}
