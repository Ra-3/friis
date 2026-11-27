import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { RequestTrace } from "../api/types";
import { opsTrace } from "../test/contract";
import { ARCHITECTURE, LiveFlow, place, PROCESS } from "./LiveFlow";

type Step = RequestTrace["steps"][number];

function step(name: string, duration_ms = 100, status = "ok", decided: Step["decided"] = {}): Step {
  return { ...opsTrace().steps[0]!, name, duration_ms, status, decided };
}

const RAN = [
  "graph.guard",
  "graph.classify",
  "graph.plan",
  "graph.retrieve",
  "llm.complete",
  "vector.search",
  "graph.draft",
  "graph.verify",
  "guardrail.output",
  "graph.triggers",
  "graph.summarise",
  "graph.critique",
];
const RUN: RequestTrace = { ...opsTrace(), model_calls: 3, answer_ms: 2300, steps: RAN.map((name) => step(name)) };

function box(columns: typeof PROCESS, trace: RequestTrace, id: string) {
  return place(columns, trace).boxes.flat().find((item) => item.id === id)!;
}

function lit(columns: typeof PROCESS, trace: RequestTrace | null): string[] {
  return place(columns, trace).boxes.flat().filter((item) => item.lit).map((item) => item.id);
}

describe("LiveFlow", () => {
  it("lights only the steps the question ran", () => {
    // A policy question: no data, no risk review, no ticket.
    expect(lit(PROCESS, RUN)).toEqual(["guard", "classify", "plan", "retrieve", "draft", "verify", "output_guard", "triggers", "summary"]);
  });

  it("lights nothing before a question was asked", () => {
    expect(lit(PROCESS, null)).toEqual([]);
    render(<LiveFlow trace={null} moving />);
    expect(screen.getByText("Ask a question, and its path is drawn here.")).toBeInTheDocument();
  });

  it("marks a step that failed", () => {
    const failed = { ...RUN, steps: [...RUN.steps, step("graph.query_data", 5000, "error")] };
    expect(box(PROCESS, failed, "query_data").tone).toBe("bad");
  });

  it("marks a guardrail that stopped something, in colour and in words", () => {
    const refused = { ...RUN, steps: [step("graph.guard", 2, "ok", { blocked: "advice_request" })] };
    expect(box(PROCESS, refused, "guard").tone).toBe("warn");
    render(<LiveFlow trace={refused} moving={false} />);
    expect(screen.getByText("stopped · 2 ms")).toBeInTheDocument();
    // A guard that let the question through says nothing was blocked.
    const passed = { ...RUN, steps: [step("graph.guard", 2, "ok", { blocked: null })] };
    expect(box(PROCESS, passed, "guard").tone).toBe("code");
    // The output guardrail is a box of its own, amber when it held a draft back.
    const held = { ...RUN, steps: [step("guardrail.output", 1, "ok", { blocked: true })] };
    expect(box(PROCESS, held, "output_guard").tone).toBe("warn");
    // A clause withheld by the evidence guardrail marks the specialist that read it.
    const withheld = { ...RUN, steps: [step("graph.retrieve", 300, "ok", { withheld: ["FRIIS-DOC-003 §2"] })] };
    expect(box(PROCESS, withheld, "retrieve").tone).toBe("warn");
  });

  it("shows which services the question called, in the architecture picture", async () => {
    expect(lit(ARCHITECTURE, { ...RUN, langfuse_url: null })).toEqual(["browser", "nginx", "api", "graph", "openai", "astra"]);
    const onOpen = vi.fn();
    render(<LiveFlow trace={RUN} moving={false} onOpen={onOpen} />);
    await userEvent.click(screen.getByRole("button", { name: "Architecture flow" }));
    expect(screen.getByText("Azure OpenAI")).toBeInTheDocument();
    expect(screen.getByText(/3 model calls, 2.3 s to the checked answer/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Open its steps" }));
    expect(onOpen).toHaveBeenCalledWith(RUN.request_id);
  });
});
