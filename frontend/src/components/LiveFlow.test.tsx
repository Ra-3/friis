import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { RequestTrace } from "../api/types";
import { opsTrace } from "../test/contract";
import { ARCHITECTURE, LiveFlow, place, pressed, PROCESS, taken, USER, type View } from "./LiveFlow";

type Step = RequestTrace["steps"][number];

function step(name: string, duration_ms = 100, status = "ok", decided: Step["decided"] = {}): Step {
  return { ...opsTrace().steps[0]!, name, duration_ms, status, decided };
}

/** A step that ran under another: a tool's call under its specialist, a search under its tool. */
function under(parent: string, name: string): Step {
  return { ...step(name), parent };
}

function run(steps: Step[], more: Partial<RequestTrace> = {}): RequestTrace {
  return { ...opsTrace(), model_calls: 3, answer_ms: 2300, tags: ["role:risk_manager", "route:rag"], steps, ...more };
}

/** A policy question, answered: no data, no risk review, no ticket. */
const ANSWERED = run(
  [
    step("graph.guard", 1, "ok", { blocked: null }),
    step("graph.classify", 100, "ok", { route: "rag", use_case: "UC-01", decided_by: "model" }),
    step("graph.plan", 100, "ok", { stages: [["A3"]], execution: "parallel" }),
    step("graph.retrieve"),
    under("graph.classify", "llm.complete"),
    under("graph.retrieve", "tool.hybrid_search"),
    under("tool.hybrid_search", "vector.search"),
    step("graph.draft"),
    step("graph.verify", 100, "ok", { verdict: "pass", confidence: 1 }),
    step("guardrail.output", 1, "ok", { blocked: false }),
    step("graph.triggers", 1, "ok", { triggers: [] }),
    step("graph.summarise", 100, "ok", { written: true, sentences: 2 }),
    step("graph.critique", 100, "ok", { verdict: "pass" }),
  ],
  { scores: { summarised: 1 } },
);
/** A request for advice: stopped by the input guardrail before any agent. */
const REFUSED = run([step("graph.guard", 2, "ok", { blocked: "advice_request" })], { tags: ["role:portfolio_manager", "route:refused"] });
/** A limit check on which two documents disagree: handed to a person. */
const HANDED = run([
  step("graph.guard", 1, "ok", { blocked: null }),
  step("graph.classify", 100, "ok", { route: "hybrid", use_case: "UC-03", decided_by: "rule" }),
  under("graph.classify", "llm.complete"),
  step("graph.plan", 100, "ok", { stages: [["A3", "A4"], ["A6"]], execution: "parallel" }),
  step("graph.retrieve"),
  step("graph.query_data"),
  step("graph.comply"),
  under("graph.retrieve", "tool.hybrid_search"),
  under("tool.hybrid_search", "keyword.search"),
  under("graph.query_data", "tool.sql_query"),
  step("graph.draft"),
  step("graph.verify", 100, "ok", { verdict: "pass", confidence: 1 }),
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

/** The lines a run went along, as "from>to". */
function went(view: View, trace: RequestTrace): string[] {
  return taken(view, place(view, trace).boxes).map((line) => `${line.from.id}>${line.to.id}`);
}

describe("LiveFlow", () => {
  it("lights only the steps the question ran", () => {
    expect(lit(PROCESS, ANSWERED)).toEqual(["guard", "classify", "plan", "retrieve", "draft", "verify", "output_guard", "triggers", "summary"]);
    expect(lit(PROCESS, HANDED)).toEqual([
      "guard",
      "classify",
      "plan",
      "retrieve",
      "query_data",
      "comply",
      "draft",
      "verify",
      "output_guard",
      "triggers",
      "ticket",
    ]);
  });

  it("is violet only where this run asked the model", () => {
    expect(box(PROCESS, ANSWERED, "classify").tone).toBe("model");
    expect(box(ARCHITECTURE, ANSWERED, "classify").tone).toBe("model");
    expect(box(ARCHITECTURE, ANSWERED, "openai").tone).toBe("model");
    // A rule settled this plan: the planner ran, and GPT-5 Mini was not asked.
    const byRule = run(ANSWERED.steps.filter((one) => one.name !== "llm.complete"), { model_calls: 0 });
    expect(box(PROCESS, byRule, "classify")).toMatchObject({ isLit: true, tone: "code" });
    expect(box(ARCHITECTURE, byRule, "classify")).toMatchObject({ isLit: true, tone: "code" });
    expect(box(ARCHITECTURE, byRule, "openai").isLit).toBe(false);
    // No summary was written for the question handed to a person: its box is not lit at all.
    expect(box(PROCESS, HANDED, "summary").isLit).toBe(false);
  });

  it("keeps a box's words clear of its border", async () => {
    // A note that fits is left as it is; a longer one is pressed to the room, never to the border.
    expect(pressed("a question")).toBeNull();
    expect(pressed("stage by stage")).toBe(82);
    expect(pressed("request ID, trace")).toBe(82);
    // A box with round ends has less room at its foot: its words keep further from the edge.
    expect(pressed("a question", true)).toBeNull();
    expect(pressed("risk manager", true)).toBeNull();
    expect(pressed("portfolio manager", true)).toBe(76);
    // Before a question, no words of any picture stand nearer than that: a hint is pressed where it must be.
    for (const view of [PROCESS, ARCHITECTURE, USER]) {
      for (const one of view.columns.flat().filter((item) => !item.decision)) {
        const wide = pressed(one.hint, one.end) ?? one.hint.length * 6;
        expect(wide, `${one.label}: ${one.hint}`).toBeLessThanOrEqual(96 - (one.end ? 20 : 14));
      }
    }
    // The start of the architecture flow says it in words that fit, and its corners leave them room.
    expect(ARCHITECTURE.columns[0]![0]).toMatchObject({ label: "User", hint: "a question", end: true });
    const { container } = render(<LiveFlow trace={{ ...ANSWERED, tags: ["role:portfolio_manager"] }} moving={false} />);
    await userEvent.click(screen.getByRole("button", { name: "Architecture flow" }));
    // The user, and the three ends a gate's "no" leads to.
    const ends = [...container.querySelectorAll(".flow__box rect")].filter((rect) => rect.getAttribute("rx") === "16");
    expect(ends).toHaveLength(4);
    for (const rect of container.querySelectorAll(".flow__box rect")) expect(Number(rect.getAttribute("rx"))).toBeLessThan(22);
    // A long role under "User" is pressed to the room a round-ended box has.
    expect(screen.getAllByText("portfolio manager")[0]!.getAttribute("textLength")).toBe("76");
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

  it("shows the layers a request goes down through, its three gates and the services it called", () => {
    expect(lit(ARCHITECTURE, { ...ANSWERED, langfuse_url: null })).toEqual([
      "user",
      "browser",
      "nginx",
      "limit",
      "api",
      "login",
      "guards",
      "classify",
      "supervise",
      "verify",
      "triggers",
      "retrieve",
      "search",
      "openai",
      "astra",
    ]);
    // A request that has steps passed nginx's limit and the login; the login names the role.
    expect(box(ARCHITECTURE, ANSWERED, "limit").note).toBe("under it");
    expect(box(ARCHITECTURE, ANSWERED, "login").note).toBe("risk manager");
    expect(box(ARCHITECTURE, { ...ANSWERED, tags: ["role:cio"] }, "user").note).toBe("CIO");
    expect(box(ARCHITECTURE, ANSWERED, "guards").note).toBe("passed");
    expect(box(ARCHITECTURE, ANSWERED, "triggers").note).toBe("none fired");
    // A refused question stops at the guardrails, and leaves by their "no": no agent ran.
    expect(lit(ARCHITECTURE, { ...REFUSED, langfuse_url: null })).toEqual(["user", "browser", "nginx", "limit", "api", "login", "guards", "refused"]);
    expect(box(ARCHITECTURE, REFUSED, "guards")).toMatchObject({ tone: "warn", note: "stopped" });
    expect(went(ARCHITECTURE, REFUSED)).toContain("guards>refused");
    expect(lit(ARCHITECTURE, HANDED)).toEqual(expect.arrayContaining(["query_data", "sql", "postgres", "langfuse"]));
    // A request that got this far was let in: the two ends of a refusal at the door are never lit.
    for (const trace of [ANSWERED, REFUSED, HANDED]) expect(lit(ARCHITECTURE, trace)).not.toEqual(expect.arrayContaining(["too_many"]));
    for (const trace of [ANSWERED, REFUSED, HANDED]) expect(lit(ARCHITECTURE, trace)).not.toEqual(expect.arrayContaining(["no_login"]));
    // Langfuse's evaluators score the trace afterwards: they wait, and only where a trace went.
    expect(box(ARCHITECTURE, HANDED, "evaluators")).toMatchObject({ isLit: false, isNext: true, note: "waits" });
    expect(box(ARCHITECTURE, { ...HANDED, langfuse_url: null }, "evaluators").isNext).toBe(false);
  });

  it("runs the architecture from top to bottom, layer by layer", () => {
    const { boxes, bands, width, height } = place(ARCHITECTURE, null);
    expect(ARCHITECTURE.down).toBe(true);
    // Each row stands under the one before it, and the flow keeps to one centre line.
    const tops = boxes.map((row) => row[0]!.y);
    expect(tops).toEqual([...tops].sort((a, b) => a - b));
    expect(new Set(tops).size).toBe(boxes.length);
    const centre = boxes[0]![0]!.x;
    for (const id of ["browser", "nginx", "limit", "api", "login", "guards"]) expect(box(ARCHITECTURE, ANSWERED, id).x).toBe(centre);
    // A gate's "no" leaves to its right, on its own row.
    for (const [gate, no] of [["limit", "too_many"], ["login", "no_login"], ["guards", "refused"]] as const) {
      expect(box(ARCHITECTURE, ANSWERED, no).y).toBe(box(ARCHITECTURE, ANSWERED, gate).y);
      expect(box(ARCHITECTURE, ANSWERED, no).x).toBeGreaterThan(box(ARCHITECTURE, ANSWERED, gate).x + 96);
    }
    // Seven layers, one under another, each holding its own rows; every box is inside the picture.
    expect(bands.map((band) => band.name)).toEqual([
      "User application",
      "One container",
      "Orchestration",
      "Agents",
      "Integration",
      "Knowledge, storage",
      "Observability",
    ]);
    bands.slice(1).forEach((band, at) => expect(band.y).toBeGreaterThan(bands[at]!.y + bands[at]!.height));
    ARCHITECTURE.layers!.forEach((layer, at) => {
      for (const row of boxes.slice(layer.from, layer.to + 1)) {
        expect(row[0]!.y).toBeGreaterThan(bands[at]!.y);
        expect(row[0]!.y + 44).toBeLessThan(bands[at]!.y + bands[at]!.height);
      }
    });
    for (const one of boxes.flat()) expect(one.x >= 0 && one.x + 96 <= width && one.y >= 0 && one.y + 44 <= height).toBe(true);
    // The other two pictures still run left to right.
    expect(place(PROCESS, null).bands).toEqual([]);
    expect(place(USER, null).height).toBeLessThan(place(USER, null).width);
  });

  it("lights a call's line only when that step made the call", () => {
    const ids = new Set(ARCHITECTURE.columns.flat().map((item) => item.id));
    for (const [from, to] of ARCHITECTURE.links!) expect(ids.has(from) && ids.has(to)).toBe(true);
    // A3 searched; A6 ran and did not. A4 asked the database.
    const lines = went(ARCHITECTURE, HANDED);
    expect(lines).toEqual(expect.arrayContaining(["retrieve>search", "search>postgres", "query_data>sql", "sql>postgres", "api>langfuse"]));
    expect(lines).not.toContain("comply>search");
    expect(lines).not.toContain("search>astra");
    // The planner asked the model, and the search asked the vector store.
    expect(went(ARCHITECTURE, ANSWERED)).toEqual(expect.arrayContaining(["classify>openai", "search>astra"]));
    // Nothing was embedded in that run: the model's box is lit by the planner's call alone.
    expect(went(ARCHITECTURE, ANSWERED)).not.toContain("search>openai");
    // Each gate's two lines say which answer they stand for.
    const answers = ARCHITECTURE.links!.filter(([from]) => ["limit", "login", "guards"].includes(from)).map(([, , answer]) => answer);
    expect(answers).toEqual(["no", "yes", "no", "yes", "no", "yes"]);
  });

  it("follows the person who asked, lane by lane: an answer, a refusal, or a person", () => {
    expect(lit(USER, ANSWERED)).toEqual(["signs_in", "asks", "allowed", "plans", "builds", "checks", "person", "reply", "summarises", "summary"]);
    // Each box says what its step decided, as a real run writes it.
    expect(box(USER, ANSWERED, "signs_in").note).toBe("risk manager");
    expect(box(USER, ANSWERED, "asks").note).toBe("UC-01 · rag");
    expect(box(USER, ANSWERED, "allowed").note).toBe("yes");
    expect(box(USER, ANSWERED, "plans")).toMatchObject({ tone: "model", note: "by model" });
    expect(box(USER, ANSWERED, "builds").note).toBe("A3");
    expect(box(USER, ANSWERED, "checks").note).toBe("pass · 1.00");
    expect(box(USER, ANSWERED, "person").note).toBe("no");
    expect(box(USER, ANSWERED, "reply").note).toBe("answer · 2.3 s");
    expect(box(USER, ANSWERED, "summarises").note).toBe("kept");
    expect(box(USER, ANSWERED, "summary").note).toBe("2 sentences");
    expect(box(USER, ANSWERED, "reviewer")).toMatchObject({ isLit: false, isNext: false, note: "sign-off queue" });

    // Refused before any agent: the asker is told why, in the guardrail's own word.
    expect(lit(USER, REFUSED)).toEqual(["signs_in", "asks", "allowed", "refused"]);
    expect(box(USER, REFUSED, "asks").note).toBe("a question");
    expect(box(USER, REFUSED, "allowed")).toMatchObject({ tone: "warn", note: "no" });
    expect(box(USER, REFUSED, "refused")).toMatchObject({ tone: "warn", note: "advice request" });

    // Handed to a person: two stages went out, and the reply says where the question is.
    expect(lit(USER, HANDED)).toEqual(["signs_in", "asks", "allowed", "plans", "builds", "checks", "person", "reply", "ticket"]);
    expect(box(USER, HANDED, "asks").note).toBe("UC-03 · hybrid");
    expect(box(USER, HANDED, "plans").note).toBe("by rule");
    expect(box(USER, HANDED, "builds").note).toBe("A3 ∥ A4 → A6");
    expect(box(USER, HANDED, "person").note).toBe("yes: E8");
    expect(box(USER, HANDED, "reply").note).toBe("with a person");
    expect(box(USER, HANDED, "ticket").note).toBe("E8");
    // The reviewer's decision is another request: it waits, and is drawn so.
    expect(box(USER, HANDED, "reviewer")).toMatchObject({ isLit: false, isNext: true, note: "waits" });

    // A summary that was written and failed its check: FRIIS wrote it, and nobody reads it.
    const dropped = run(ANSWERED.steps, { scores: { summarised: 0 } });
    expect(box(USER, dropped, "summarises")).toMatchObject({ isLit: true, note: "dropped" });
    expect(box(USER, dropped, "summary").isLit).toBe(false);
    // A rule settled the route with no specialist: the answer is still built and checked.
    const alone = run(HANDED.steps.filter((one) => !/retrieve|query_data|comply|tool\.|keyword/.test(one.name) && one.name !== "graph.plan"));
    expect(box(USER, alone, "builds")).toMatchObject({ isLit: true, note: "no specialist" });
  });

  it("puts each box of the user flow in the lane of who did it", () => {
    const { boxes, bands, width } = place(USER, null);
    expect(bands.map((band) => band.name)).toEqual(["Asker", "FRIIS", "Reviewer"]);
    bands.slice(1).forEach((band, at) => expect(band.y).toBeGreaterThan(bands[at]!.y + bands[at]!.height));
    const deciding = new Set(boxes.flat().filter((one) => one.decision).map((one) => one.lane));
    for (const one of boxes.flat()) {
      const band = bands[one.lane!]!;
      const [above, below] = [one.y - band.y, band.y + band.height - (one.y + 44)];
      if (deciding.has(one.lane)) {
        // A diamond's points and the note under it stay inside the lane.
        expect(above).toBeGreaterThanOrEqual(8 + 8);
        expect(below).toBeGreaterThanOrEqual(8 + 14 + 8);
      } else {
        // In a lane with no decision a box stands in the middle, clear of both edges.
        expect(above).toBe(below);
        expect(above).toBeGreaterThanOrEqual(12);
      }
      // No box touches its lane's right edge: the last column stood on it (the owner's report).
      expect(width - 8 - (one.x + 96)).toBeGreaterThanOrEqual(12);
    }
    const lane = (id: string) => USER.columns.flat().find((one) => one.id === id)!.lane;
    expect(["signs_in", "asks", "refused", "reply", "summary"].map(lane)).toEqual([0, 0, 0, 0, 0]);
    expect(["allowed", "plans", "builds", "checks", "person", "summarises"].map(lane)).toEqual([1, 1, 1, 1, 1, 1]);
    expect(["ticket", "reviewer"].map(lane)).toEqual([2, 2]);
    // No two boxes share a place.
    const places = boxes.flat().map((one) => `${one.x},${one.y}`);
    expect(new Set(places).size).toBe(places.length);
  });

  it("names every line of the user flow, and each end is a box of it", () => {
    const ids = new Set(USER.columns.flat().map((item) => item.id));
    for (const [from, to] of USER.links!) expect(ids.has(from) && ids.has(to)).toBe(true);
    // After a decision a line says which answer it stands for. The reply follows A7
    // whichever way it went, so its line says neither.
    expect(USER.links!.filter(([from]) => from === "allowed").map(([, to, answer]) => [to, answer])).toEqual([
      ["refused", "no"],
      ["plans", "yes"],
    ]);
    expect(USER.links!.filter(([from]) => from === "person").map(([, to, answer]) => [to, answer])).toEqual([
      ["reply", undefined],
      ["summarises", "no"],
      ["ticket", "yes"],
    ]);
    expect(went(USER, HANDED)).toEqual(expect.arrayContaining(["person>reply", "person>ticket"]));
    expect(went(USER, HANDED)).not.toContain("person>summarises");
    expect(went(USER, ANSWERED)).toEqual(expect.arrayContaining(["person>reply", "person>summarises", "summarises>summary"]));
  });

  it("offers the three pictures and the tech stack, and opens the question's steps", async () => {
    const onOpen = vi.fn();
    const { container } = render(<LiveFlow trace={HANDED} moving onOpen={onOpen} />);
    expect(screen.getByText(/3 model calls, 2.3 s to the checked answer/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Architecture flow" }));
    expect(screen.getByText("Azure OpenAI")).toBeInTheDocument();
    expect(screen.getByText("Rate limit")).toBeInTheDocument();
    expect(screen.getByText("Orchestration")).toBeInTheDocument();
    expect(container.querySelector(".flow__svg--down")).not.toBeNull();
    expect(container.querySelectorAll(".flow__layer")).toHaveLength(7);
    // Three gates, each a diamond with a yes and a no.
    expect(container.querySelectorAll("polygon")).toHaveLength(3);
    expect(container.querySelectorAll(".flow__answer")).toHaveLength(6);
    await userEvent.click(screen.getByRole("button", { name: "User flow" }));
    expect(screen.getByText("Allowed?")).toBeInTheDocument();
    expect(screen.getByText("yes: E8")).toBeInTheDocument();
    expect(container.querySelector(".flow__svg--down")).toBeNull();
    expect(container.querySelectorAll(".flow__layer")).toHaveLength(3);
    expect(container.querySelectorAll(".flow__answer")).toHaveLength(4);
    expect(container.querySelector(".flow__box--next")?.textContent).toContain("Reviewer signs");
    // The path taken moves: one dot on each line the run went along.
    expect(container.querySelectorAll(".flow__packet")).toHaveLength(8);
    // The tech stack is no picture: four lists, read against the same question.
    await userEvent.click(screen.getByRole("button", { name: "Tech stack" }));
    expect(container.querySelector(".flow__svg")).toBeNull();
    expect(screen.getByRole("heading", { name: "Libraries and packages" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Agentic design patterns" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "User flow" }));
    await userEvent.click(screen.getByRole("button", { name: "Open its steps" }));
    expect(onOpen).toHaveBeenCalledWith(HANDED.request_id);
  });
});
