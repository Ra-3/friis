import { describe, expect, it } from "vitest";

import { counted, dayOf, titleOf, whenOf, whoOf } from "./documents";

describe("a document, in a reader's words", () => {
  it("takes the number and the underscores out of a policy document's file name", () => {
    const shipped = (name: string | null) => ({ doc_id: "FRIIS-DOC-003", name, uploaded: false });
    expect(titleOf(shipped("03_Regulatory_Compliance_Financial_Governance_Policy.pdf"))).toBe(
      "Regulatory Compliance Financial Governance Policy",
    );
    expect(titleOf(shipped("06_Basel_III_Risk_Management_Summary.pdf"))).toBe("Basel III Risk Management Summary");
    expect(titleOf(shipped(null))).toBe("FRIIS-DOC-003"); // its file is not on disk: its ID names it
  });

  it("leaves an upload's name as it was sent", () => {
    const upload = (name: string) => ({ doc_id: "FRIIS-DOC-101", name, uploaded: true });
    expect(titleOf(upload("2026_Q4_limits.pdf"))).toBe("2026_Q4_limits.pdf");
    expect(titleOf(upload("Regional Desk Addendum 2026.pdf"))).toBe("Regional Desk Addendum 2026.pdf");
  });

  it("writes a moment in the reader's own time zone, and nothing for one that was not kept", () => {
    const at = "2026-11-29T15:46:29.293Z";
    expect(whenOf(at)).toBe(
      new Date(at).toLocaleString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      }),
    );
    expect(dayOf(at)).toBe(
      new Date(at).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" }),
    );
    expect(whenOf(null)).toBeNull();
    expect(whenOf(undefined)).toBeNull();
  });

  it("says who by their role, and names nobody", () => {
    expect(whoOf("portfolio_manager")).toBe("a portfolio manager");
    expect(whoOf("cio")).toBe("a chief investment officer");
    expect(whoOf("cio (protected view)")).toBe("a visitor in a protected view");
    expect(whoOf("automatic")).toBe("FRIIS itself, because nobody shared it in time");
    expect(whoOf("somebody_new")).toBe("a somebody_new"); // a role this page does not know
    expect(whoOf(null)).toBeNull();
  });

  it("counts with the right word", () => {
    expect([counted(1, "page"), counted(2, "page"), counted(0, "passage")]).toEqual([
      "1 page",
      "2 pages",
      "0 passages",
    ]);
  });
});
