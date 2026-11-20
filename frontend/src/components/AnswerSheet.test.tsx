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
    const sources = within(screen.getByRole("complementary", { name: "Sources" }));
    expect(sources.getByText("FRIIS-DOC-001 §2")).toBeInTheDocument(); // never "§§2"
    expect(sources.getByText("portfolio_holdings")).toBeInTheDocument();
    expect(sources.getByText("Policy documents and portfolio data")).toBeInTheDocument();
    expect(sources.getByText("0.92 of 1.00")).toBeInTheDocument();
    expect(screen.getByText("Sources give different rules")).toBeInTheDocument();
    expect(screen.getByText(response.escalation.ticket_id!)).toBeInTheDocument();
  });

  it("says a person decides when FRIIS could not check its answer", () => {
    render(<AnswerSheet question={QUESTION} response={failClosed()} triggers={TRIGGERS} />);
    expect(screen.getByText("With a person")).toBeInTheDocument();
    // No database, but the question names a known conflict (ADR-002): its clauses are
    // cited and the strictest rule goes to a Risk Manager (E8), with E9 for the gap.
    expect(screen.getByText(/then Risk Manager decides/)).toBeInTheDocument();
    const sources = within(screen.getByRole("complementary", { name: "Sources" }));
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
