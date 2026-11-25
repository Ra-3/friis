import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { QueryEvent } from "../api/types";
import { citedAnswer } from "../test/contract";
import { Pipeline, runStages, type NodeView } from "./Pipeline";

/** Every step of the run, by its key ("A3", "draft", …). */
function steps(events: QueryEvent[], running: boolean, times?: number[]): Record<string, NodeView> {
  return Object.fromEntries(
    runStages(events, running, times).flatMap((stage) => stage.nodes.map((node) => [node.key, node])),
  );
}

const FULL_REVIEW: QueryEvent[] = [
  { seq: 1, type: "received", thread_id: null },
  { seq: 2, type: "routed", route: "multi_agent", risk_level: "high", decided_by: "model" },
  { seq: 3, type: "planned", stages: [["A3", "A4"], ["A5", "A6"]], proposed: ["A3", "A4", "A5", "A6"] },
];

describe("runStages", () => {
  it("before the first step, the guard is working and everything else waits", () => {
    const now = steps([], true);
    expect(now.guard!.state).toBe("active");
    expect(Object.values(now).filter((node) => node.state === "waiting")).toHaveLength(11);
  });

  it("shows two specialists of one stage at work together, and times each from when the stage went out", () => {
    const sent = steps(FULL_REVIEW, true, [10, 1400, 1401]);
    expect(sent.classify).toMatchObject({ state: "done", note: "by GPT-5 Mini", ms: 1390 });
    expect(sent.plan).toMatchObject({ state: "done", note: "4 specialists" });
    // A3 and A4 went out together: both are at work, and A5 and A6 wait for them.
    expect([sent.A3!.state, sent.A4!.state]).toEqual(["active", "active"]);
    expect([sent.A5!.state, sent.A6!.state]).toEqual(["waiting", "waiting"]);

    // The rows came back first (30 ms), the clauses 900 ms after the stage went out.
    const back = steps(
      [
        ...FULL_REVIEW,
        { seq: 4, type: "evidence", agent: "A4", items: 12 },
        { seq: 5, type: "evidence", agent: "A3", items: 5 },
        { seq: 6, type: "evidence", agent: "A5", items: 3 },
      ],
      true,
      [10, 1400, 1401, 1431, 2301, 2302],
    );
    expect(back.A4).toMatchObject({ state: "done", note: "12 rows", ms: 30 });
    expect(back.A3).toMatchObject({ state: "done", note: "5 clauses", ms: 900 });
    // The second stage went out when the last report of the first came in.
    expect(back.A5).toMatchObject({ state: "done", note: "3 findings", ms: 1 });
    expect(back.A6!.state).toBe("active");
  });

  it("says which stages ran together, from the plan", () => {
    const stages = runStages(FULL_REVIEW, true);
    expect(stages.filter((stage) => stage.together).map((stage) => stage.nodes.map((node) => node.id))).toEqual([
      ["A3", "A4"],
      ["A5", "A6"],
    ]);
    // One at a time (execution: sequential): the same specialists, none of them together.
    const inTurn = runStages(
      [{ seq: 1, type: "planned", stages: [["A3"], ["A4"], ["A5"], ["A6"]], proposed: null }],
      true,
    );
    expect(inTurn.some((stage) => stage.together)).toBe(false);
  });

  it("marks the specialists a plan leaves out, and the second draft", () => {
    const now = steps(
      [
        { seq: 1, type: "routed", route: "sql", risk_level: null, decided_by: "rule" },
        { seq: 2, type: "planned", stages: [["A4"], ["A5"]], proposed: ["A4", "A5"] },
        { seq: 3, type: "evidence", agent: "A4", items: 3 },
        { seq: 4, type: "evidence", agent: "A5", items: 1 },
        { seq: 5, type: "drafted", attempt: 2 },
        { seq: 6, type: "verified", verdict: "pass", confidence: 0.9 },
        { seq: 7, type: "escalated", ticket_id: "t-1", triggers: ["E2", "E9"], assigned_to: "Risk Manager" },
        { seq: 8, type: "answered", response: citedAnswer() },
      ],
      false,
    );
    expect(now.A3!.state).toBe("skipped"); // a lookup reads no documents
    expect(now.A6!.state).toBe("skipped");
    expect(now.draft).toMatchObject({ state: "done", note: "attempt 2" });
    expect(now.verify!.note).toBe("pass, 0.90");
    expect(now.triggers!.note).toBe("E2 E9");
    // A question a person decides gets no summary.
    expect([now.summary!.state, now.critique!.state]).toEqual(["skipped", "skipped"]);
  });

  it("follows the summary: written, sent back, rewritten, passed", () => {
    const released: QueryEvent[] = [
      { seq: 1, type: "routed", route: "rag", risk_level: null, decided_by: "model" },
      { seq: 2, type: "planned", stages: [["A3"]], proposed: ["A3"] },
      { seq: 3, type: "evidence", agent: "A3", items: 5 },
      { seq: 4, type: "drafted", attempt: 1 },
      { seq: 5, type: "verified", verdict: "pass", confidence: 1 },
      { seq: 6, type: "released", response: citedAnswer() },
    ];
    const writing = steps(released, true);
    expect(writing.triggers).toMatchObject({ state: "done", note: "no trigger" });
    expect(writing.summary!.state).toBe("active");

    const sentBack = steps(
      [
        ...released,
        { seq: 7, type: "summarised", attempt: 1 },
        { seq: 8, type: "critiqued", attempt: 1, verdict: "revise", checked_by: "model", problems: 1 },
      ],
      true,
    );
    expect(sentBack.summary).toMatchObject({ state: "done", note: "written" });
    expect(sentBack.critique).toMatchObject({ state: "done", note: "sent back" });

    const passed = steps(
      [
        ...released,
        { seq: 7, type: "summarised", attempt: 2 },
        { seq: 8, type: "critiqued", attempt: 2, verdict: "pass", checked_by: "model", problems: 0 },
      ],
      false,
      [0, 1, 2, 3, 4, 5, 2300, 4100],
    );
    expect(passed.summary).toMatchObject({ note: "rewritten", ms: 2295 });
    expect(passed.critique).toMatchObject({ note: "passed", ms: 1800 });
  });

  it("says so when no summary was written and the check dropped it", () => {
    const now = steps(
      [
        { seq: 1, type: "routed", route: "rag", risk_level: null, decided_by: "model" },
        { seq: 2, type: "released", response: citedAnswer() },
        { seq: 3, type: "critiqued", attempt: 1, verdict: "dropped", checked_by: "code", problems: 1 },
      ],
      false,
    );
    expect(now.summary!.note).toBe("none written");
    expect(now.critique!.note).toBe("dropped");
  });

  it("still shows who ran when an older API sends no plan", () => {
    // A page can be newer than its API (review log F52): the route says the rest.
    const now = steps(
      [
        { seq: 1, type: "routed", route: "rag", risk_level: null, decided_by: "model" },
        { seq: 2, type: "evidence", agent: "A3", items: 5 },
        { seq: 3, type: "drafted", attempt: 1 },
        { seq: 4, type: "verified", verdict: "pass", confidence: 1 },
        { seq: 5, type: "answered", response: citedAnswer() },
      ],
      false,
    );
    expect(now.A3!.state).toBe("done");
    expect([now.A4!.state, now.A5!.state, now.A6!.state]).toEqual(["skipped", "skipped", "skipped"]);
    expect(now.plan!.state).toBe("waiting"); // no plan was reported, and none is invented
  });

  it("stops at the guard when a question is refused: no agent runs", () => {
    const now = steps(
      [
        { seq: 1, type: "routed", route: "refused", risk_level: null, decided_by: "guardrail" },
        { seq: 2, type: "answered", response: citedAnswer() },
      ],
      false,
    );
    expect(now.guard!.state).toBe("stopped");
    const rest = Object.values(now).filter((node) => node.key !== "guard");
    expect(rest.every((node) => node.state === "skipped")).toBe(true);
  });

  it("says no trigger fired when the answer was released", () => {
    const now = steps(
      [
        { seq: 1, type: "routed", route: "rag", risk_level: null, decided_by: "rule" },
        { seq: 2, type: "answered", response: citedAnswer() },
      ],
      false,
    );
    expect(now.triggers).toMatchObject({ state: "done", note: "no trigger" });
  });
});

describe("Pipeline", () => {
  it("before any question, says what each step does", () => {
    render(<Pipeline events={[]} running={false} />);
    const diagram = within(screen.getByRole("group", { name: "Agent pipeline" }));
    expect(diagram.getByLabelText("Code Guard: waiting")).toHaveTextContent("screens the question");
    expect(diagram.getByLabelText("A3 Retrieve: waiting")).toHaveTextContent("policy documents");
    expect(diagram.getByRole("list", { name: "Plan and gather" })).toBeInTheDocument();
    expect(diagram.getByRole("list", { name: "Write and check" })).toBeInTheDocument();
  });

  it("marks the specialists that ran at the same time", () => {
    render(
      <Pipeline
        events={[
          ...FULL_REVIEW,
          { seq: 4, type: "evidence", agent: "A4", items: 12 },
          { seq: 5, type: "evidence", agent: "A3", items: 5 },
        ]}
        running
        times={[10, 1400, 1401, 1431, 2301]}
      />,
    );
    expect(screen.getByLabelText("A3 Retrieve: done")).toHaveTextContent("5 clauses, 0.9 s");
    expect(screen.getByLabelText("A5 Assess risk: working")).toBeInTheDocument();
    expect(screen.getByLabelText("A6 Compliance: working")).toBeInTheDocument();
    expect(screen.getAllByText("at the same time")).toHaveLength(2);
  });
});
