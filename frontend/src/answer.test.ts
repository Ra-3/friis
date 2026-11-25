import { describe, expect, it } from "vitest";

import { readAnswer } from "./answer";

describe("readAnswer", () => {
  it("sets a quoted clause apart from its reference", () => {
    const [clause] = readAnswer(
      "FRIIS-DOC-002 §4 (Risk Exposure Limits by Portfolio Category): Max Drawdown Limit; Medium Risk Portfolio: 8%",
    );
    expect(clause).toEqual({
      kind: "clause",
      citation: "FRIIS-DOC-002 §4",
      title: "Risk Exposure Limits by Portfolio Category",
      text: "Max Drawdown Limit; Medium Risk Portfolio: 8%",
    });
  });

  it("turns listed rows into one table under its count", () => {
    const blocks = readAnswer(
      [
        "2 rows from asset_risk_logs.",
        "- risk_id: 161; asset_name: Northgate Minerals Corp; risk_score: 93",
        "- risk_id: 28; asset_name: Emerging Market ETF; risk_score: 85",
        "… more rows, not shown here (see the data provenance).",
        "Listed from the database by code: no language model wrote this answer.",
      ].join("\n"),
    );
    expect(blocks.map((block) => block.kind)).toEqual(["rows", "note", "note"]);
    expect(blocks[0]).toEqual({
      kind: "rows",
      count: "2 rows from asset_risk_logs.",
      columns: ["risk_id", "asset_name", "risk_score"],
      rows: [
        ["161", "Northgate Minerals Corp", "93"],
        ["28", "Emerging Market ETF", "85"],
      ],
    });
  });

  it("marks who has the question and what could not be established", () => {
    const blocks = readAnswer(
      "Not established: the policy documents could not be searched (timed out after 5 s).\nPassed to Human analyst (E9).",
    );
    expect(blocks.map((block) => block.kind)).toEqual(["gap", "handoff"]);
  });

  it("keeps every line it does not recognise as a paragraph", () => {
    const lines = ["The limit is 8%.", "", "A breach escalates."];
    expect(readAnswer(lines.join("\n"))).toEqual([
      { kind: "text", text: "The limit is 8%." },
      { kind: "text", text: "A breach escalates." },
    ]);
  });

  it("says a count even when no row followed it", () => {
    expect(readAnswer("0 rows from portfolio_holdings.")).toEqual([
      { kind: "text", text: "0 rows from portfolio_holdings." },
    ]);
  });
});
