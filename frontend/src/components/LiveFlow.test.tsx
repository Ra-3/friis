import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { RequestTrace } from "../api/types";
import { opsTrace } from "../test/contract";
import { ARCHITECTURE, LiveFlow, place, PROCESS, USER, type View } from "./LiveFlow";

type Step = RequestTrace["steps"][number];

function step(name: string, duration_ms = 100, status = "ok", decided: Step["decided"] = {}): Step {
  return { ...opsTrace().steps[0]!, name, duration_ms, status, decided };
}

function run(steps: Step[], more: Partial<RequestTrace> = {}): RequestTrace {
  return { ...opsTrace(), model_calls: 3, answer_ms: 2300, tags: ["role:risk_manager", "route:rag"], steps, ...more };
}

/** A policy question, answered: no data, no risk review, no ticket. */
const ANSWERED = run([
  step("graph.guard", 1, "ok", { blocked: null }),
  step("graph.classify"),
  step("graph.plan"),
  step("graph.retrieve"),
  step("llm.complete"),
  step("vector.search"),
  step("graph.draft"),
  step("graph.verify"),
  step("guardrail.output", 1, "ok", { blocked: false }),
  step("graph.triggers", 1, "ok", { triggers: [] }),
  step("graph.summarise"),
  step("graph.critique"),
]);
/** A request for advice: stopped by the input guardrail before any agent. */
const REFUSED = run([step("graph.guard", 2, "ok", { blocked: "advice_request" })], { tags: ["role:portfolio_manager", "route:refused"] });
/** A limit check on which two documents disagree: handed to a person. */
const HANDED = run([
  step("graph.guard", 1, "ok", { blocked: null }),
  step("graph.classify"),
  step("graph.plan"),
  step("graph.retrieve"),
  step("graph.query_data"),
  step("keyword.search"),
  step("tool.sql_query"),
  step("graph.draft"),
  step("graph.verify"),
  step("guardrail.output", 1, "ok", { blocked: false }),
  step("graph.triggers", 1, "ok", { triggers: ["E8"] }),
  step("graph.escalate"),
]);

function box(view: View, trace: RequestTrace, id: string) {
  return place(view, trace).boxes.flat().find((item) => item.id === id)!;
}

function lit(view: View, trace: RequestTrace | null): string[] {
  return place(view, trace).boxes.flat().filter((item) => item.isLit).map((item) => item.id);
}

describe("LiveFlow", () => {
  it("lights only the steps the question ran", () => {
    expect(lit(PROCESS, ANSWERED)).toEqual(["guard", "classify", "plan", "retrieve", "draft", "verify", "output_guard", "triggers", "summary"]);
    expect(lit(PROCESS, HANDED)).toEqual(["guard", "classify", "plan", "retrieve", "query_data", "draft", "verify", "output_guard", "triggers", "ticket"]);
  });

  it("lights nothing before a question was asked", () => {
    for (const view of [PROCESS, ARCHITECTURE, USER]) expect(lit(view, null)).toEqual([]);
    render(<LiveFlow trace={null} moving />);
    expect(screen.getByText("Ask a question, and its path is drawn here.")).toBeInTheDocument();
  });

  it("marks a step that failed, in colour and in words", () => {
    const failed = run([...ANSWERED.steps, step("graph.query_data", 5000, "error")]);
    expect(box(PROCESS, failed, "query_data")).toMatchObject({ tone: "bad", note: "failed · 5.0 s" });
  });

  it("draws a decision as a diamond that says how it went", () => {
    // The three decisions of the process: let in, let out, and whether a person is needed.
    expect(PROCESS.columns.flat().filter((item) => item.decision).map((item) => item.id)).toEqual(["guard", "output_guard", "triggers"]);
    expect(box(PROCESS, ANSWERED, "guard")).toMatchObject({ tone: "code", note: "passed" });
    expect(box(PROCESS, ANSWERED, "output_guard").note).toBe("clean");
    expect(box(PROCESS, ANSWERED, "triggers").note).toBe("none fired");
    expect(box(PROCESS, HANDED, "triggers").note).toBe("E8");
    // A guardrail that stopped something is amber, and says so.
    expect(box(PROCESS, REFUSED, "guard")).toMatchObject({ tone: "warn", note: "stopped" });
    const held = run([...ANSWERED.steps.filter((one) => one.name !== "guardrail.output"), step("guardrail.output", 1, "ok", { blocked: true })]);
    expect(box(PROCESS, held, "output_guard")).toMatchObject({ tone: "warn", note: "held back" });
    // A clause withheld by the evidence guardrail marks the specialist that read it.
    const withheld = run([step("graph.retrieve", 300, "ok", { withheld: ["FRIIS-DOC-003 §2"] })]);
    expect(box(PROCESS, withheld, "retrieve")).toMatchObject({ tone: "warn", note: "stopped · 300 ms" });
    const { container } = render(<LiveFlow trace={ANSWERED} moving={false} />);
    expect(container.querySelectorAll("polygon")).toHaveLength(3);
  });

  it("shows the layers a request crossed, its three gates and the services it called", () => {
    expect(lit(ARCHITECTURE, { ...ANSWERED, langfuse_url: null })).toEqual([
      "browser",
      "nginx",
      "limit",
      "api",
      "login",
      "graph",
      "guards",
      "openai",
      "astra",
    ]);
    // A request that has steps passed nginx's limit and the login; the login names the role.
    expect(box(ARCHITECTURE, ANSWERED, "limit").note).toBe("passed");
    expect(box(ARCHITECTURE, ANSWERED, "login").note).toBe("risk manager");
    expect(box(ARCHITECTURE, ANSWERED, "guards").note).toBe("passed");
    // A refused question stops at the guardrails: no service was called.
    expect(lit(ARCHITECTURE, { ...REFUSED, langfuse_url: null })).toEqual(["browser", "nginx", "limit", "api", "login", "graph", "guards"]);
    expect(box(ARCHITECTURE, REFUSED, "guards")).toMatchObject({ tone: "warn", note: "stopped" });
    expect(lit(ARCHITECTURE, HANDED)).toContain("postgres");
  });

  it("follows the person who asked: an answer, a refusal, or a person", () => {
    expect(lit(USER, ANSWERED)).toEqual(["signs_in", "asks", "allowed", "works", "person", "reads", "summary"]);
    expect(box(USER, ANSWERED, "signs_in").note).toBe("risk manager");
    expect(box(USER, ANSWERED, "allowed").note).toBe("yes");
    // classify, plan, retrieve, draft, verify, triggers: the guard is no agent's step.
    expect(box(USER, ANSWERED, "works").note).toBe("6 steps");
    expect(box(USER, ANSWERED, "person").note).toBe("no");
    expect(box(USER, ANSWERED, "reads").note).toBe("after 2.3 s");
    expect(box(USER, ANSWERED, "reviewer")).toMatchObject({ isLit: false, isNext: false, note: "sign-off queue" });

    expect(lit(USER, REFUSED)).toEqual(["signs_in", "asks", "allowed", "refused"]);
    expect(box(USER, REFUSED, "allowed")).toMatchObject({ tone: "warn", note: "no" });
    expect(box(USER, REFUSED, "refused")).toMatchObject({ tone: "warn", note: "told why" });

    expect(lit(USER, HANDED)).toEqual(["signs_in", "asks", "allowed", "works", "person", "with_person"]);
    expect(box(USER, HANDED, "person").note).toBe("yes: E8");
    expect(box(USER, HANDED, "with_person").note).toBe("ticket opened");
    // The reviewer's decision is another request: it waits, and is drawn so.
    expect(box(USER, HANDED, "reviewer")).toMatchObject({ isLit: false, isNext: true, note: "waits" });
  });

  it("names every line of the user flow, and each end is a box of it", () => {
    const ids = new Set(USER.columns.flat().map((item) => item.id));
    for (const [from, to] of USER.links!) expect(ids.has(from) && ids.has(to)).toBe(true);
    // After a decision each line says which answer it stands for.
    const answers = USER.links!.filter(([from]) => ["allowed", "person"].includes(from)).map(([, , answer]) => answer);
    expect(answers).toEqual(["yes", "no", "no", "yes"]);
  });

  it("offers the three pictures, and opens the question's steps", async () => {
    const onOpen = vi.fn();
    const { container } = render(<LiveFlow trace={HANDED} moving onOpen={onOpen} />);
    expect(screen.getByText(/3 model calls, 2.3 s to the checked answer/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Architecture flow" }));
    expect(screen.getByText("Azure OpenAI")).toBeInTheDocument();
    expect(screen.getByText("Rate limit")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "User flow" }));
    expect(screen.getByText("Allowed?")).toBeInTheDocument();
    expect(screen.getByText("yes: E8")).toBeInTheDocument();
    expect(container.querySelectorAll(".flow__answer")).toHaveLength(4);
    expect(container.querySelector(".flow__box--next")?.textContent).toContain("Reviewer signs");
    // The path taken moves: one dot on each line between two lit boxes.
    expect(container.querySelectorAll(".flow__packet")).toHaveLength(5);
    await userEvent.click(screen.getByRole("button", { name: "Open its steps" }));
    expect(onOpen).toHaveBeenCalledWith(HANDED.request_id);
  });
});
