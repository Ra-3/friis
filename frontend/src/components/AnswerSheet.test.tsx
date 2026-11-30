import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { QueryEvent, QueryResponse } from "../api/types";
import { citedAnswer, failClosed, summarisedAnswer } from "../test/contract";
import { AnswerSheet, stateOf } from "./AnswerSheet";

const QUESTION = "Is the Global Growth Fund within its concentration limits?";
const TRIGGERS = [
  { id: "E8", when: "Sources give different rules", goes_to: "Risk Manager", source: "Master brief" },
  { id: "E9", when: "Confidence below 0.70, or required data missing", goes_to: "Human analyst", source: "Master brief" },
];

describe("AnswerSheet", () => {
  it("shows a cited answer with its sources and why a person has it", async () => {
    const response = citedAnswer(); // the contract's example: cited, and escalated (E8)
    render(<AnswerSheet question={QUESTION} response={response} triggers={TRIGGERS} />);

    expect(screen.getByRole("article", { name: "Answer: With a person" })).toBeInTheDocument();
    expect(screen.getByText(/Apple Inc \(8\.5%\)/)).toBeInTheDocument();
    expect(screen.getByText("Policy documents and portfolio data")).toBeInTheDocument();
    // Confidence is shown against the line below which a person decides (0.70).
    const meter = screen.getByRole("meter", { name: "Confidence" });
    expect(meter).toHaveAttribute("aria-valuenow", "0.92");
    expect(screen.getByText(/at or above 0\.70/)).toBeInTheDocument();
    expect(screen.getByText("Sources give different rules")).toBeInTheDocument();
    expect(screen.getByText(response.escalation.ticket_id!)).toBeInTheDocument();
    // The sources are one tab away, and the tab says how many there are.
    expect(screen.queryByRole("region", { name: "Sources" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /^Sources/ }));
    const sources = within(screen.getByRole("region", { name: "Sources" }));
    expect(sources.getByText("FRIIS-DOC-001 §2")).toBeInTheDocument(); // never "§§2"
    expect(sources.getByText("portfolio_holdings")).toBeInTheDocument();
  });

  it("draws an answer's figures above its evidence, and none for an answer that has none", async () => {
    const { unmount } = render(
      <AnswerSheet question={QUESTION} response={citedAnswer()} triggers={TRIGGERS} />,
    );
    const figures = within(screen.getByRole("region", { name: "Figures" }));
    expect(figures.getAllByRole("figure")).toHaveLength(2);
    const holdings = figures.getByRole("figure", {
      name: "Global Growth Fund: holdings against the strictest limit",
    });
    expect(within(holdings).getAllByRole("row", { hidden: true })[1]).toHaveTextContent(
      "Apple Inc8.5%5%Over its limit",
    );
    // The evidence keeps its own heading under them, so the two are never read as one.
    expect(screen.getByRole("heading", { name: "Evidence" })).toBeInTheDocument();
    unmount();

    render(<AnswerSheet question={QUESTION} response={summarisedAnswer()} />);
    expect(screen.queryByRole("region", { name: "Figures" })).not.toBeInTheDocument();
  });

  it("says a person decides when FRIIS could not check its answer", async () => {
    render(<AnswerSheet question={QUESTION} response={failClosed()} triggers={TRIGGERS} />);
    expect(screen.getByText("With a person")).toBeInTheDocument();
    // No database, but the question names a known conflict (ADR-002): its clauses are
    // cited and the strictest rule goes to a Risk Manager (E8), with E9 for the gap.
    expect(screen.getByText(/then Risk Manager decides/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /^Sources/ }));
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
      citations: [{ doc: "FRIIS-DOC-001", section: "8", page: null, uploaded: false }],
      data_provenance: [],
      escalation: { required: false, triggers: [], assigned_to: null, ticket_id: null },
    };
    render(<AnswerSheet question="Which stock should I buy?" response={refused} />);
    expect(screen.getByRole("article", { name: "Answer: Refused" })).toBeInTheDocument();
    expect(screen.getByText(/no ticket was opened/)).toBeInTheDocument();
    expect(screen.queryByText("Why it went to a person")).not.toBeInTheDocument();
    // A rule refused it before any agent ran: there is no confidence to show.
    expect(screen.queryByRole("meter")).not.toBeInTheDocument();
    expect(screen.queryByText(/Confidence is/)).not.toBeInTheDocument();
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

  it("quotes a clause under its reference, numbered to its source", async () => {
    const response = {
      ...base,
      answer:
        "FRIIS-DOC-001 §2 (Diversification Principles): Single Issuer Limit: 10% of portfolio.",
      citations: [{ doc: "FRIIS-DOC-001", section: "2", page: 3, uploaded: false }],
    };
    render(<AnswerSheet question={QUESTION} response={response} />);
    expect(screen.getByText("Single Issuer Limit: 10% of portfolio.").tagName).toBe("BLOCKQUOTE");
    // The reference opens the Sources tab with that source marked.
    await userEvent.click(screen.getByRole("button", { name: "Source 1" }));
    expect(screen.getByRole("tab", { name: /^Sources/ })).toHaveAttribute("aria-selected", "true");
    const sources = within(screen.getByRole("region", { name: "Sources" }));
    expect(sources.getByText("FRIIS-DOC-001 §2").closest("li")).toHaveClass("sources__lit");
    expect(sources.getByText(/page 3/)).toBeInTheDocument();
  });

  it("says where each source is from and which search found it, and marks an uploaded one", async () => {
    const response: QueryResponse = {
      ...base,
      figures: [],
      answer: [
        "FRIIS-DOC-101 §p1c (2. Limits): A single vendor may hold at most 15% of client records.",
        "FRIIS-DOC-002 §4 (Drawdown Limits): The maximum drawdown is 8%.",
        "Compiled from cited policy clauses and calculated findings.",
      ].join("\n"),
      citations: [
        {
          doc: "FRIIS-DOC-101",
          section: "p1c",
          page: 1,
          uploaded: true,
          title: "Vendor Risk Policy.pdf",
          found_by: ["vector", "keyword"],
        },
        { doc: "FRIIS-DOC-002", section: "4", page: 3, uploaded: false, found_by: ["keyword"] },
        { doc: "FRIIS-DOC-001", section: "2", page: null, uploaded: false, found_by: ["cited"] },
        { doc: "FRIIS-DOC-007", section: "2", page: null, uploaded: false, found_by: [] },
      ],
      data_provenance: [],
    };
    render(<AnswerSheet question={QUESTION} response={response} />);
    // An uploaded document is marked where it is quoted: it is not one of the seven.
    const quoted = (text: RegExp) => within(screen.getByText(text).closest("figure")!);
    expect(quoted(/A single vendor may hold/).getByText("Uploaded")).toBeInTheDocument();
    expect(quoted(/The maximum drawdown is 8%/).queryByText("Uploaded")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: /^Sources/ }));
    const [upload, shipped, named, applied] = within(
      screen.getByRole("region", { name: "Sources" }),
    ).getAllByRole("listitem");
    expect(upload).toHaveTextContent("FRIIS-DOC-101 §p1c");
    expect(upload).toHaveTextContent("Uploaded document: Vendor Risk Policy.pdf, page 1");
    expect(upload).toHaveTextContent("Found by the vector search and the keyword search");
    expect(shipped).toHaveTextContent("Policy document, page 3");
    expect(shipped).toHaveTextContent("Found by the keyword search");
    // A section a rule names for this question was not searched for; nor was a clause a tool applied.
    expect(named).toHaveTextContent("Named by a rule for this question");
    expect(applied).toHaveTextContent("Policy document");
    expect(applied).not.toHaveTextContent(/Found by|Named by/);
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
      citations: [{ doc: "FRIIS-DOC-002", section: "4", page: 3, uploaded: false }],
    };
    render(<AnswerSheet question={QUESTION} response={response} />);
    expect(screen.getByText("Medium Risk Portfolio").tagName).toBe("DT");
    expect(screen.getByText("8%").tagName).toBe("DD");
    expect(screen.getByRole("cell", { name: "78" })).toHaveClass("figure");
    expect(screen.getByRole("cell", { name: "Nvidia" })).not.toHaveClass("figure");
  });

  it("keeps a value's own semicolons with the value", () => {
    const response = {
      ...base,
      answer:
        "FRIIS-DOC-005 §4 (Drawdown Analysis & Recovery Policy): Portfolio Type: Medium Risk; Breach Action: Rebalance; risk review; committee notified; Review Authority: Risk Manager + PM",
      citations: [{ doc: "FRIIS-DOC-005", section: "4", page: 2, uploaded: false }],
    };
    render(<AnswerSheet question={QUESTION} response={response} />);
    expect(screen.getByText("Breach Action").tagName).toBe("DT");
    expect(screen.getByText("Rebalance; risk review; committee notified").tagName).toBe("DD");
    expect(screen.getByText("Risk Manager + PM").tagName).toBe("DD");
  });

  it("warns when confidence is below the line for an answer", () => {
    render(<AnswerSheet question={QUESTION} response={{ ...base, confidence: 0.5 }} />);
    expect(screen.getByText(/below 0\.70: a person decides\./)).toBeInTheDocument();
  });

  it("sorts database rows by a column, as numbers where they are numbers", async () => {
    const response = {
      ...base,
      answer: [
        "3 rows from asset_risk_logs.",
        "- asset_name: Nvidia; risk_score: 78",
        "- asset_name: Apple Inc; risk_score: 9",
        "- asset_name: Tesla; risk_score: 100",
      ].join("\n"),
    };
    render(<AnswerSheet question={QUESTION} response={response} />);
    // The rows of the evidence, by their caption: a figure's own table is another table.
    const table = within(screen.getByRole("table", { name: "3 rows from asset_risk_logs." }));
    const names = () => table.getAllByRole("row").slice(1).map((row) => (row as HTMLTableRowElement).cells[0]!.textContent);
    expect(names()).toEqual(["Nvidia", "Apple Inc", "Tesla"]); // as FRIIS returned them
    await userEvent.click(screen.getByRole("button", { name: /risk score/ }));
    expect(names()).toEqual(["Apple Inc", "Nvidia", "Tesla"]); // 9 < 78 < 100, not "100" < "78"
    expect(screen.getByRole("columnheader", { name: /risk score/ })).toHaveAttribute("aria-sort", "ascending");
    await userEvent.click(screen.getByRole("button", { name: /risk score/ }));
    expect(names()).toEqual(["Tesla", "Nvidia", "Apple Inc"]);
    await userEvent.click(screen.getByRole("button", { name: /asset name/ }));
    expect(names()).toEqual(["Apple Inc", "Nvidia", "Tesla"]); // text sorts by letter
  });
});

describe("AnswerSheet, the run behind the answer", () => {
  const answered: QueryResponse = {
    ...citedAnswer(),
    route: "rag",
    escalation: { required: false, triggers: [], assigned_to: null, ticket_id: null },
  };
  const EVENTS: QueryEvent[] = [
    { seq: 1, type: "received", thread_id: null },
    { seq: 2, type: "routed", route: "rag", risk_level: null, decided_by: "model" },
    { seq: 3, type: "planned", stages: [["A3"]], proposed: ["A3"] },
    { seq: 4, type: "evidence", agent: "A3", items: 5 },
    { seq: 5, type: "drafted", attempt: 1 },
    { seq: 6, type: "verified", verdict: "pass", confidence: 0.92 },
    { seq: 7, type: "answered", response: answered },
  ];

  it("says when the reader raised the model's reasoning effort, and only then", () => {
    const { unmount } = render(
      <AnswerSheet
        question={QUESTION}
        response={{ ...answered, reasoning: { orchestrator: "medium", specialists: "minimal" } }}
        events={EVENTS}
      />,
    );
    // Only the side that was raised is named: minimal is what every figure was measured with.
    const raised = screen.getByText("Reasoning raised: orchestrator medium");
    expect(raised).toHaveClass("chip--model"); // violet: it changes what GPT-5 Mini did
    unmount();
    render(<AnswerSheet question={QUESTION} response={answered} events={EVENTS} />);
    expect(screen.queryByText(/Reasoning raised/)).not.toBeInTheDocument();
  });

  it("says what a portfolio manager's answer was limited to, and nothing when nothing was", () => {
    // Task 44: a portfolio manager who has logged in reads their own portfolios only.
    const scope = "Limited to the 1 portfolio you manage: Global Growth Fund.";
    const { unmount } = render(
      <AnswerSheet question={QUESTION} response={{ ...answered, scope }} events={EVENTS} />,
    );
    expect(screen.getByRole("note", { name: "What this answer was limited to" })).toHaveTextContent(scope);
    unmount();
    render(<AnswerSheet question={QUESTION} response={answered} events={EVENTS} />);
    expect(screen.queryByRole("note", { name: "What this answer was limited to" })).not.toBeInTheDocument();
  });

  it("says an access rule stopped a question about someone else's portfolio", () => {
    const refused: QueryResponse = {
      answer: "This question names the Balanced Income Fund, which you do not manage.",
      route: "refused",
      confidence: 1,
      citations: [],
      data_provenance: [],
      escalation: { required: false, triggers: [], assigned_to: null, ticket_id: null },
    };
    const stopped: QueryEvent[] = [
      { seq: 1, type: "received", thread_id: null },
      { seq: 2, type: "routed", route: "refused", risk_level: null, decided_by: "access" },
      { seq: 3, type: "answered", response: refused },
    ];
    render(<AnswerSheet question="Show the holdings of the Balanced Income Fund." response={refused} events={stopped} />);
    expect(screen.getByRole("article", { name: "Answer: Refused" })).toBeInTheDocument();
    const chip = screen.getByText("Stopped by the access rule");
    expect(chip).toHaveClass("chip--code");
    expect(screen.getByText(/which you do not manage/)).toBeInTheDocument();
  });

  it("says the offline stand-in chose the route when no model was asked, and marks it as code", () => {
    // F64: with no model key the keyword stand-in gives the label. The card used to say
    // "Route chosen by GPT-5 Mini", in the model's violet.
    const offline = EVENTS.map((event) =>
      event.type === "routed" ? { ...event, decided_by: "stand_in" as const } : event,
    );
    render(<AnswerSheet question={QUESTION} response={answered} events={offline} times={[1, 1700, 1701, 2400, 2401, 2402, 2403]} />);
    const chip = screen.getByText("Route chosen by the offline stand-in");
    expect(chip).toHaveClass("chip--code");
    expect(chip).not.toHaveClass("chip--model");
    expect(screen.queryByText("Route chosen by GPT-5 Mini")).not.toBeInTheDocument();
    const steps = within(screen.getByRole("group", { name: "Agent pipeline" }));
    expect(steps.getByLabelText("A2 Classify: done")).toHaveTextContent("by the stand-in, 1.7 s");
  });

  it("shows the agents that ran, the ones the plan left out, and who chose the route", () => {
    render(<AnswerSheet question={QUESTION} response={answered} events={EVENTS} times={[1, 1700, 1701, 2400, 2401, 2402, 2403]} />);
    expect(screen.getByText("Route chosen by GPT-5 Mini")).toBeInTheDocument();
    const steps = within(screen.getByRole("group", { name: "Agent pipeline" }));
    expect(steps.getByLabelText("A2 Classify: done")).toHaveTextContent("by GPT-5 Mini, 1.7 s");
    expect(steps.getByLabelText("A1 Plan: done")).toHaveTextContent("1 specialist");
    expect(steps.getByLabelText("A3 Retrieve: done")).toHaveTextContent("5 clauses, 0.7 s");
    expect(steps.getByLabelText("A4 Query data: not needed")).toBeInTheDocument();
    expect(steps.getByLabelText("A7 Escalate: done")).toHaveTextContent("no trigger");
    // This answer was released without a summary: nothing was written or checked.
    expect(steps.getByLabelText("A1 Summarise: not needed")).toBeInTheDocument();
  });

  it("sets the summary above the evidence, each sentence pointing at its numbered sources", async () => {
    const summarised = summarisedAnswer();
    render(<AnswerSheet question="What is the maximum drawdown?" response={summarised} />);
    const summary = within(screen.getByRole("region", { name: "Summary" }));
    expect(summary.getByText(/A Medium-risk portfolio may draw down at most 8%\./)).toBeInTheDocument();
    expect(summary.getByText(/written by GPT-5 Mini from the evidence below, and checked against it/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Evidence" })).toBeInTheDocument();
    // The second sentence rests on the second source: its marker opens that source.
    const markers = summary.getAllByRole("button", { name: "Source 2" });
    await userEvent.click(markers[0]!);
    const sources = within(screen.getByRole("region", { name: "Sources" }));
    expect(sources.getByText("FRIIS-DOC-005 §4").closest("li")).toHaveClass("sources__lit");
  });

  it("says so when the summary compares an uploaded document with FRIIS's own policies", () => {
    const base = summarisedAnswer();
    const compared: QueryResponse = {
      ...base,
      summary: {
        writer: "gpt-5-mini-2025-08-07",
        sentences: [
          { text: "FRIIS's own policies state 8%.", sources: base.summary!.sentences[0]!.sources },
          { text: "The uploaded document states 10%.", sources: ["FRIIS-DOC-101 §p1b"] },
        ],
      },
    };
    render(<AnswerSheet question={QUESTION} response={compared} />);
    const summary = within(screen.getByRole("region", { name: "Summary" }));
    expect(summary.getByText(/The uploaded document states 10%\./)).toBeInTheDocument();
    expect(
      summary.getByText(/Comparison written by GPT-5 Mini: what FRIIS's own policies state beside what an uploaded document states/),
    ).toBeInTheDocument();
    expect(summary.getByText(/FRIIS takes no limit from an upload/)).toBeInTheDocument();
    expect(summary.queryByText(/Summary written by GPT-5 Mini/)).not.toBeInTheDocument();
  });

  it("shows the checked evidence while its summary is still being written", () => {
    const released: QueryResponse = { ...summarisedAnswer(), summary: null };
    const running: QueryEvent[] = [
      { seq: 1, type: "routed", route: "rag", risk_level: null, decided_by: "model" },
      { seq: 2, type: "planned", stages: [["A3"]], proposed: ["A3"] },
      { seq: 3, type: "evidence", agent: "A3", items: 2 },
      { seq: 4, type: "drafted", attempt: 1 },
      { seq: 5, type: "verified", verdict: "pass", confidence: 1 },
      { seq: 6, type: "released", response: released },
    ];
    render(<AnswerSheet question="What is the maximum drawdown?" response={released} events={running} pending />);
    expect(screen.getByRole("region", { name: "Summary" })).toHaveAttribute("aria-busy", "true");
    expect(screen.getByText(/A summary of it is being written/)).toBeInTheDocument();
    expect(screen.getByText(/Max Drawdown Limit/)).toBeInTheDocument(); // the evidence is already there
    expect(screen.getByLabelText("A1 Summarise: working")).toBeInTheDocument();
  });

  it("says so when the summary did not pass its check", () => {
    const released: QueryResponse = { ...summarisedAnswer(), summary: null };
    const dropped: QueryEvent[] = [
      { seq: 1, type: "routed", route: "rag", risk_level: null, decided_by: "model" },
      { seq: 2, type: "released", response: released },
      { seq: 3, type: "summarised", attempt: 1 },
      { seq: 4, type: "critiqued", attempt: 1, verdict: "dropped", checked_by: "model", problems: 2 },
      { seq: 5, type: "answered", response: released },
    ];
    render(<AnswerSheet question="What is the maximum drawdown?" response={released} events={dropped} />);
    expect(screen.getByText(/No summary: the one written did not pass its check/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Summary" })).not.toBeInTheDocument();
  });

  it("gives the request ID on the Trace tab, to copy or to open in Operations", async () => {
    const writeText = vi.fn();
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<AnswerSheet question={QUESTION} response={answered} events={EVENTS} requestId="req-9" reviewer />);
    await userEvent.click(screen.getByRole("tab", { name: "Trace" }));
    const slip = screen.getByRole("list", { name: "How FRIIS got here" });
    expect(slip).toHaveTextContent("5 policy clauses found");
    await userEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("req-9");
    expect(screen.getByRole("link", { name: "Open in Operations" })).toHaveAttribute(
      "href",
      "/operations/?request=req-9",
    );
  });

  it("offers Operations to reviewers only, and the arrow keys move between tabs", async () => {
    render(<AnswerSheet question={QUESTION} response={answered} requestId="req-9" />);
    screen.getByRole("tab", { name: "Answer" }).focus();
    await userEvent.keyboard("{ArrowLeft}"); // wraps round to the last tab
    expect(screen.getByRole("tab", { name: "Trace" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("The steps of this run were not recorded.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open in Operations" })).not.toBeInTheDocument();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Answer" })).toHaveAttribute("aria-selected", "true");
  });
});
