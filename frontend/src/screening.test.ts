import { describe, expect, it } from "vitest";

import type { DocumentScreening } from "./api/types";
import { fromUpload, screeningSaid } from "./screening";

const CLEAN: DocumentScreening = {
  masked: {},
  withheld_pages: [],
  measured: 24,
  related: 21,
  judged_by: "measure",
};

describe("what the document screener did, in words", () => {
  it("says nothing for a document that was never screened", () => {
    expect(screeningSaid(null)).toEqual([]);
    expect(screeningSaid(undefined)).toEqual([]);
  });

  it("says how the document measures against the shipped ones", () => {
    expect(screeningSaid(CLEAN)).toEqual([
      "21 of 24 passages measured are close to the policy documents that ship with FRIIS.",
    ]);
    expect(screeningSaid({ ...CLEAN, related: 9, judged_by: "model" })).toEqual([
      "9 of 24 passages measured are close to the policy documents that ship with FRIIS, and GPT-5 Mini judged it the same subject.",
    ]);
  });

  it("says so when nothing was measured", () => {
    expect(screeningSaid({ ...CLEAN, measured: 0, related: 0, judged_by: "nobody" })).toEqual([
      "Not measured against the shipped documents: no embedding model is set here.",
    ]);
  });

  it("counts what was masked, each kind with its own word", () => {
    const masked = { "email address": 2, "phone number": 1, "key or password": 3 };
    expect(screeningSaid({ ...CLEAN, masked })[0]).toBe(
      "Masked: 2 email addresses, 1 phone number, 3 keys or passwords.",
    );
  });

  it("names the pages text was taken from, and the file's name when that was it", () => {
    expect(screeningSaid({ ...CLEAN, withheld_pages: [3] })[0]).toBe(
      "Taken out: text on page 3 that gave its reader an order.",
    );
    expect(screeningSaid({ ...CLEAN, withheld_pages: [2, 5, 9] })[0]).toBe(
      "Taken out: text on pages 2, 5 and 9 that gave its reader an order.",
    );
    expect(screeningSaid({ ...CLEAN, withheld_pages: [0, 4] }).slice(0, 2)).toEqual([
      "The file's own name gave an order and is not kept.",
      "Taken out: text on page 4 that gave its reader an order.",
    ]);
  });
});

describe("which of an answer's sources is an uploaded document's", () => {
  it("tells by the document's number: FRIIS's own are below 100", () => {
    expect(fromUpload("FRIIS-DOC-101 §p1b")).toBe(true);
    expect(fromUpload("FRIIS-DOC-250 §p3")).toBe(true);
    expect(fromUpload("FRIIS-DOC-007 §2")).toBe(false);
    expect(fromUpload("sql_query: portfolio_returns_monthly")).toBe(false);
  });
});
