import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { QueryResponse } from "../api/types";
import { citedAnswer, failClosed } from "../test/contract";
import { AnswerSheet, stateOf } from "./AnswerSheet";

const QUESTION = "Is the Global Growth Fund within its concentration limits?";
const TRIGGERS = [
  { id: "E8", when: "Sources give different rules", goes_to: "Risk Manager", source: "Master brief" },
  { id: "E9", when: "Confidence below 0.70, or required data missing", goes_to: "Human analyst", source: "Master brief" },
];

describe("AnswerSheet", () => {
  it("shows a cited answer with its sources and why a person has it", () => {
    const response = citedAnswer(); // the contract's example: cited, and escalated (E8)
    render(<AnswerSheet question={QUESTION} response={response} triggers={TRIGGERS} />);

    expect(screen.getByRole("article", { name: "Answer: With a person" })).toBeInTheDocument();
    expect(screen.getByText(/Apple Inc \(8\.5%\)/)).toBeInTheDocument();
    const sources = within(screen.getByRole("region", { name: "Sources" }));
    expect(sources.getByText("FRIIS-DOC-001 §2")).toBeInTheDocument(); // never "§§2"
    expect(sources.getByText("portfolio_holdings")).toBeInTheDocument();
    expect(screen.getByText("Policy documents and portfolio data")).toBeInTheDocument();
    // Confidence is shown against the line below which a person decides (0.70).
    const meter = screen.getByRole("meter", { name: "Confidence" });
    expect(meter).toHaveAttribute("aria-valuenow", "0.92");
    expect(screen.getByText(/At or above 0\.70/)).toBeInTheDocument();
    expect(screen.getByText("Sources give different rules")).toBeInTheDocument();
    expect(screen.getByText(response.escalation.ticket_id!)).toBeInTheDocument();
  });

  it("says a person decides when FRIIS could not check its answer", () => {
    render(<AnswerSheet question={QUESTION} response={failClosed()} triggers={TRIGGERS} />);
    expect(screen.getByText("With a person")).toBeInTheDocument();
    // No database, but the question names a known conflict (ADR-002): its clauses are
    // cited and the strictest rule goes to a Risk Manager (E8), with E9 for the gap.
    expect(screen.getByText(/then Risk Manager decides/)).toBeInTheDocument();
    const sources = within(screen.getByRole("region", { name: "Sources" }));
    expect(sources.getByText("FRIIS-DOC-007 §2")).toBeInTheDocument();
  });

  it("shows a trigger by its ID alone when its meaning did not load", () => {
    render(<AnswerSheet question={QUESTION} response={failClosed()} />);
    expect(screen.getByText("E8")).toBeInTheDocument();
    expect(screen.getByText("E9")).toBeInTheDocument();
    expect(screen.getAllByText("See the escalation policy.")).toHaveLength(2);
  });

  it("marks a refusal as refused, with no ticket", () => {
    const refused: QueryResponse = {
      answer: "FRIIS gives no buy, sell or price advice.",
      route: "refused",
      confidence: 1,
      citations: [{ doc: "FRIIS-DOC-001", section: "8", page: null }],
      data_provenance: [],
      escalation: { required: false, triggers: [], assigned_to: null, ticket_id: null },
    };
    render(<AnswerSheet question="Which stock should I buy?" response={refused} />);
    expect(screen.getByRole("article", { name: "Answer: Refused" })).toBeInTheDocument();
    expect(screen.getByText(/no ticket was opened/)).toBeInTheDocument();
    expect(screen.queryByText("Why it went to a person")).not.toBeInTheDocument();
    expect(stateOf(refused)).toBe("refused");
  });

  it("marks a plain answer as answered by FRIIS", () => {
    const answered: QueryResponse = {
      ...citedAnswer(),
      escalation: { required: false, triggers: [], assigned_to: null, ticket_id: null },
    };
    render(<AnswerSheet question={QUESTION} response={answered} />);
    expect(screen.getByText("Answered by FRIIS")).toBeInTheDocument();
    expect(stateOf(answered)).toBe("answered");
  });
});

describe("AnswerSheet, evidence set as it is read", () => {
  const base = citedAnswer();

  it("quotes a clause under its reference, numbered to its source", () => {
    const response = {
      ...base,
      answer:
        "FRIIS-DOC-001 §2 (Diversification Principles): Single Issuer Limit: 10% of portfolio.",
      citations: [{ doc: "FRIIS-DOC-001", section: "2", page: 3 }],
    };
    render(<AnswerSheet question={QUESTION} response={response} />);
    expect(screen.getByText("Single Issuer Limit: 10% of portfolio.").tagName).toBe("BLOCKQUOTE");
    expect(screen.getByRole("link", { name: "Source 1" })).toHaveAttribute("href", "#source-1");
    const sources = within(screen.getByRole("region", { name: "Sources" }));
    expect(sources.getByText("FRIIS-DOC-001 §2")).toHaveAttribute("id", "source-1");
  });

  it("sets database rows as a table, one column per field", () => {
    const response = {
      ...base,
      answer:
        "2 rows from asset_risk_logs.\n- asset_name: Nvidia; risk_score: 78\n- asset_name: Apple Inc; risk_score: 72",
    };
    render(<AnswerSheet question={QUESTION} response={response} />);
    const table = within(screen.getByRole("table", { name: "2 rows from asset_risk_logs." }));
    expect(table.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "asset name",
      "risk score",
    ]);
    expect(table.getAllByRole("row")).toHaveLength(3); // the header and two rows
    expect(table.getByText("Nvidia")).toBeInTheDocument();
  });

  it("sets a quoted table row as labelled fields, and figures to the right", () => {
    const response = {
      ...base,
      answer: [
        "FRIIS-DOC-002 §4 (Risk Exposure Limits): Risk Parameter: Max Drawdown Limit; Medium Risk Portfolio: 8%",
        "1 row from asset_risk_logs.",
        "- asset_name: Nvidia; risk_score: 78",
      ].join("\n"),
      citations: [{ doc: "FRIIS-DOC-002", section: "4", page: 3 }],
    };
    render(<AnswerSheet question={QUESTION} response={response} />);
    expect(screen.getByText("Medium Risk Portfolio").tagName).toBe("DT");
    expect(screen.getByText("8%").tagName).toBe("DD");
    expect(screen.getByRole("cell", { name: "78" })).toHaveClass("figure");
    expect(screen.getByRole("cell", { name: "Nvidia" })).not.toHaveClass("figure");
  });

  it("warns when confidence is below the line for an answer", () => {
    render(<AnswerSheet question={QUESTION} response={{ ...base, confidence: 0.5 }} />);
    expect(screen.getByText(/Below 0\.70: a person decides\./)).toBeInTheDocument();
  });
});
