import { describe, expect, it } from "vitest";

import type { Figure } from "./api/types";
import { dated, said, shown } from "./figures";

describe("a figure's words", () => {
  it("prints a value with its unit, and no more decimals than it has", () => {
    expect(shown(31.2, "%")).toBe("31.2%");
    expect(shown(25, "%")).toBe("25%");
    expect(shown(-2.004, "%")).toBe("-2%");
    expect(shown(72, "score")).toBe("72");
    expect(shown(19.25, "")).toBe("19.25");
    expect(shown(12500, "")).toBe("12,500");
    expect(shown(1250000, "USD")).toBe("$1.25M");
  });

  it("prints months for monthly dates and days for the rest", () => {
    expect(dated(["2025-01-01", "2025-02-01"])).toEqual(["Jan 2025", "Feb 2025"]);
    expect(dated(["2025-02-03", "2025-02-10"])).toEqual(["3 Feb 2025", "10 Feb 2025"]);
    expect(dated(["not a date"])).toEqual(["not a date"]); // shown as it came, never guessed
  });

  it("says a pictograph in one sentence, so it never depends on its picture", () => {
    const share: Figure = {
      kind: "share",
      title: "Portfolios that breach a limit",
      count: 2,
      total: 5,
      noun: "portfolios",
      says: "breach at least one limit",
      sources: ["limit_check"],
    };
    expect(said(share)).toBe("2 of 5 portfolios breach at least one limit.");
    const ladder: Figure = {
      kind: "ladder",
      title: "Oil Futures: approval required",
      steps: [
        { label: "Level 1", detail: "Portfolio Manager" },
        { label: "Level 2", detail: "Portfolio Manager + Risk Manager" },
      ],
      at: 1,
      says: "required for this decision",
      sources: ["approval_route"],
    };
    expect(said(ladder)).toBe(
      "Level 2 (Portfolio Manager + Risk Manager), step 2 of 2: required for this decision.",
    );
  });

  it("says a chart by what it plots and what stands out", () => {
    const bars: Figure = {
      kind: "bars",
      title: "Test Fund: sector weights against the strictest limit",
      unit: "%",
      rows: [
        { label: "Technology", value: 31.2, against: 25, marked: true },
        { label: "Energy", value: 7, against: 25, marked: false },
      ],
      against: "strictest limit",
      marked: "over its limit",
      sources: ["limit_check"],
    };
    expect(said(bars)).toBe("2 rows. Technology, 31.2%, is over its limit.");
    const lines: Figure = {
      kind: "lines",
      title: "Alpha Fund: monthly return against its benchmark",
      unit: "%",
      dates: ["2025-01-01", "2025-02-01"],
      series: [
        { name: "Alpha Fund", values: [1, -2] },
        { name: "Benchmark", values: [0.5, 0.3] },
      ],
      sources: ["sql_query: portfolio_returns_monthly"],
    };
    expect(said(lines)).toBe(
      "Jan 2025 to Feb 2025. Alpha Fund ends at -2%, Benchmark ends at 0.3%.",
    );
  });
});
