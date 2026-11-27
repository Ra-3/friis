"use client";

import { useState } from "react";

import type { RequestTrace } from "../api/types";

/**
 * Live monitoring: the path the newest question took, drawn from its own steps on the
 * service. Two pictures of the same run: the process (guardrails, agents, the outcome)
 * and the architecture (the layers a request crosses and the services it called).
 * Cobalt is code and violet is GPT-5 Mini, as everywhere else. A box is lit only when a
 * step of that name ran; nothing here is drawn from a plan or an expectation.
 */
type Step = RequestTrace["steps"][number];
export type FlowMode = "process" | "architecture";

interface Box {
  id: string;
  label: string;
  hint: string;
  /** The steps of a run that light this box; "*" lights it for any run. */
  steps: string[];
  model?: boolean;
}

/** Left to right; boxes in one column ran at the same stage. */
export const PROCESS: Box[][] = [
  [{ id: "guard", label: "Input guardrail", hint: "in code", steps: ["graph.guard", "graph.access"] }],
  [{ id: "classify", label: "A2 plans", hint: "the plan", steps: ["graph.classify"], model: true }],
  [{ id: "plan", label: "A1 supervises", hint: "stage by stage", steps: ["graph.plan"] }],
  [
    { id: "retrieve", label: "A3 documents", hint: "hybrid search", steps: ["graph.retrieve"] },
    { id: "query_data", label: "A4 data", hint: "SQL templates", steps: ["graph.query_data"] },
  ],
  [
    { id: "assess", label: "A5 risk", hint: "tier, limits", steps: ["graph.assess"] },
    { id: "comply", label: "A6 compliance", hint: "approval route", steps: ["graph.comply"] },
  ],
  [{ id: "draft", label: "A1 drafts", hint: "cited evidence", steps: ["graph.draft"] }],
  [{ id: "verify", label: "A8 checks", hint: "the draft", steps: ["graph.verify"] }],
  [{ id: "output_guard", label: "Output guardrail", hint: "numbers, wording", steps: ["guardrail.output"] }],
  [{ id: "triggers", label: "A7 triggers", hint: "E1 to E9", steps: ["graph.triggers"] }],
  [
    { id: "summary", label: "Summary", hint: "then checked", steps: ["graph.summarise", "graph.critique"], model: true },
    { id: "ticket", label: "Ticket", hint: "to a person", steps: ["graph.escalate"] },
  ],
];

export const ARCHITECTURE: Box[][] = [
  [{ id: "browser", label: "Browser", hint: "static pages", steps: ["*"] }],
  [{ id: "nginx", label: "nginx", hint: "rate limit", steps: ["*"] }],
  [{ id: "api", label: "FastAPI", hint: "login, trace", steps: ["*"] }],
  [{ id: "graph", label: "LangGraph", hint: "one bounded run", steps: ["graph.guard"] }],
  [
    { id: "openai", label: "Azure OpenAI", hint: "GPT-5 Mini", steps: ["llm.complete", "embedding.batch"], model: true },
    { id: "astra", label: "Vector store", hint: "Astra DB", steps: ["vector.search"] },
    { id: "postgres", label: "PostgreSQL", hint: "rows, tickets", steps: ["keyword.search", "tool.sql_query", "graph.escalate"] },
    { id: "langfuse", label: "Langfuse", hint: "the trace", steps: ["langfuse"] },
  ],
];

const W = 96;
const H = 44;
const GAP_X = 14;
const GAP_Y = 12;
const PAD = 8;

interface Placed extends Box {
  x: number;
  y: number;
  ran: Step[];
  lit: boolean;
  /** `warn`: a guardrail stopped something here. `bad`: a step failed. */
  tone: "code" | "model" | "warn" | "bad";
}

function seconds(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`;
}

/** A step says what it stopped in what it decided: the guard's reason, a count, or yes. */
const STOPPED = ["blocked", "withheld", "masked"];

function stopped(step: Step): boolean {
  return STOPPED.some((key) => {
    const said = step.decided[key];
    return Array.isArray(said) ? said.length > 0 : Boolean(said);
  });
}

/** Where each box stands, and what the run did there. */
export function place(columns: Box[][], trace: RequestTrace | null): { boxes: Placed[][]; width: number; height: number } {
  const tallest = Math.max(...columns.map((column) => column.length));
  const height = PAD * 2 + tallest * H + (tallest - 1) * GAP_Y;
  const steps = trace?.steps ?? [];
  const boxes = columns.map((column, at) => {
    const top = (height - (column.length * H + (column.length - 1) * GAP_Y)) / 2;
    return column.map((box, row): Placed => {
      const ran = steps.filter((step) => box.steps.includes(step.name));
      const lit =
        trace !== null &&
        (ran.length > 0 || box.steps.includes("*") || (box.steps.includes("langfuse") && Boolean(trace.langfuse_url)));
      const failed = ran.some((step) => step.status !== "ok");
      return {
        ...box,
        x: PAD + at * (W + GAP_X),
        y: top + row * (H + GAP_Y),
        ran,
        lit,
        tone: failed ? "bad" : ran.some(stopped) ? "warn" : box.model ? "model" : "code",
      };
    });
  });
  return { boxes, width: PAD * 2 + columns.length * W + (columns.length - 1) * GAP_X, height };
}

/** What a lit box says under its name: how often its steps ran and how long they took. */
function note(box: Placed): string {
  if (box.ran.length === 0) return box.hint;
  const took = seconds(box.ran.reduce((sum, step) => sum + step.duration_ms, 0));
  // The colour never says it alone: a stopped or failed step says so in words too.
  if (box.tone === "bad") return `failed · ${took}`;
  if (box.tone === "warn") return `stopped · ${took}`;
  return box.ran.length > 1 ? `${box.ran.length} steps · ${took}` : took;
}

function curve(from: Placed, to: Placed): string {
  const sx = from.x + W;
  const sy = from.y + H / 2;
  const ty = to.y + H / 2;
  const mid = (sx + to.x) / 2;
  return `M ${sx} ${sy} C ${mid} ${sy}, ${mid} ${ty}, ${to.x} ${ty}`;
}

/** Every pair of boxes in neighbouring columns of `columns`. */
function pairs(columns: Placed[][]): [Placed, Placed][] {
  return columns.slice(1).flatMap((column, at) => columns[at]!.flatMap((from) => column.map((to) => [from, to] as [Placed, Placed])));
}

export function LiveFlow({
  trace,
  moving,
  onOpen,
}: {
  /** The newest question's own steps; null until one was asked. */
  trace: RequestTrace | null;
  /** Off when the screen is paused: the picture then stands still. */
  moving: boolean;
  onOpen?: (requestId: string) => void;
}) {
  const [mode, setMode] = useState<FlowMode>("process");
  const { boxes, width, height } = place(mode === "process" ? PROCESS : ARCHITECTURE, trace);
  // The path taken: the lit boxes, column by column, with the columns a run skipped left out.
  const taken = pairs(boxes.map((column) => column.filter((box) => box.lit)).filter((column) => column.length > 0));
  const lit = boxes.flat().filter((box) => box.lit);
  const said = trace
    ? `The newest question passed ${lit.map((box) => box.label).join(", ")}.`
    : "No question has been asked since this service started.";

  return (
    <section className="panel flow" aria-label="Live flow">
      <header className="flow__head">
        <h2>Live flow</h2>
        <div className="segmented" role="group" aria-label="Which picture">
          <button type="button" aria-pressed={mode === "process"} onClick={() => setMode("process")}>
            Process flow
          </button>
          <button type="button" aria-pressed={mode === "architecture"} onClick={() => setMode("architecture")}>
            Architecture flow
          </button>
        </div>
      </header>
      <p className="quiet flow__says">
        {trace ? (
          <>
            The newest question, as the service ran it: {trace.model_calls} model {trace.model_calls === 1 ? "call" : "calls"},{" "}
            {seconds(trace.answer_ms ?? trace.duration_ms)} to the checked answer.{" "}
            {onOpen && (
              <button type="button" className="link" onClick={() => onOpen(trace.request_id)}>
                Open its steps
              </button>
            )}
          </>
        ) : (
          "Ask a question, and its path is drawn here."
        )}
      </p>
      <div className="flow__scroll">
        <svg
          className={`flow__svg${moving ? " flow__svg--moving" : ""}`}
          viewBox={`0 0 ${width} ${height}`}
          style={{ maxWidth: width }}
          role="img"
          aria-label={said}
        >
          {pairs(boxes).map(([from, to]) => (
            <path key={`${from.id}-${to.id}`} className="flow__edge" d={curve(from, to)} />
          ))}
          {taken.map(([from, to], at) => (
            <g key={`on-${from.id}-${to.id}`}>
              <path className={`flow__edge flow__edge--on flow__edge--${to.tone}`} d={curve(from, to)} />
              {moving && (
                <circle className={`flow__packet flow__packet--${to.tone}`} r="3.5">
                  {/* A negative start: every dot is already on its line when the picture is drawn. */}
                  <animateMotion dur="1.6s" begin={`-${(at % 6) * 0.25}s`} repeatCount="indefinite" path={curve(from, to)} />
                </circle>
              )}
            </g>
          ))}
          {boxes.flat().map((box) => (
            <g key={box.id} className={`flow__box flow__box--${box.tone}${box.lit ? " flow__box--lit" : ""}`}>
              <rect x={box.x} y={box.y} width={W} height={H} rx="9" />
              <text className="flow__label" x={box.x + W / 2} y={box.y + 18}>
                {box.label}
              </text>
              <text className="flow__note" x={box.x + W / 2} y={box.y + 33}>
                {note(box)}
              </text>
            </g>
          ))}
        </svg>
      </div>
      <p className="quiet">
        <span className="chip chip--code">Code</span> <span className="chip chip--model">GPT-5 Mini</span> A lit box is a step
        this question ran, with the time it took. A grey one did not run. Amber says a guardrail stopped something there, and
        red that a step failed.
      </p>
    </section>
  );
}
