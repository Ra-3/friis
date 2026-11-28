"use client";

import { useState } from "react";

import type { RequestTrace } from "../api/types";

/**
 * Live monitoring: the path the newest question took, drawn from its own steps on the
 * service. Three pictures of the same run: the process (guardrails, agents, the outcome),
 * the architecture (the layers a request crosses and the services it called) and the
 * user flow (what the person who asked lived through).
 *
 * A box is a step and a diamond is a decision, with how it went written under it.
 * Cobalt is code and violet is GPT-5 Mini, as everywhere else. Nothing is lit from a plan
 * or an expectation: a box is lit when a step of that name ran, and a decision says what
 * that step decided.
 */
type Step = RequestTrace["steps"][number];
export type FlowMode = "process" | "architecture" | "user";

/** What one run says about itself, read once from its steps. */
export interface Run {
  trace: RequestTrace;
  ran: (...names: string[]) => Step[];
  /** The input guardrail or the access rule stopped the question before any agent. */
  refused: boolean;
  /** A ticket was written: the question went to a person. */
  handed: boolean;
  /** The triggers that fired (E1 to E9), as A7 named them. */
  triggers: string[];
  /** The checked answer went out as it stands. */
  answered: boolean;
  /** Who asked, in words: the role on the request. */
  asker: string | null;
}

interface Box {
  id: string;
  label: string;
  hint: string;
  /** The steps of a run that light this box; "*" lights it for any run. */
  steps: string[];
  model?: boolean;
  /** A decision, drawn as a diamond. */
  decision?: boolean;
  /** Lit only when this says so, where a step having run is not enough. */
  lit?: (run: Run) => boolean;
  /** What stands under its name, in place of the time its steps took. */
  says?: (run: Run) => string | null;
  /** Not done in this run, and the next thing to happen: drawn dashed. */
  waits?: (run: Run) => boolean;
}

/** `links` name each line and, after a decision, the answer it stands for. Without them
    every box is joined to every box of the next column. */
export interface View {
  columns: Box[][];
  gap: number;
  links?: [from: string, to: string, answer?: string][];
}

const GUARD = ["graph.guard", "graph.access"];
const passed = (run: Run) => (run.refused ? "stopped" : "passed");

/** Left to right; boxes in one column ran at the same stage. */
export const PROCESS: View = {
  gap: 14,
  columns: [
    [{ id: "guard", label: "Input guard", hint: "in code", steps: GUARD, decision: true, says: passed }],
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
    [
      {
        id: "output_guard",
        label: "Output guard",
        hint: "numbers, wording",
        steps: ["guardrail.output"],
        decision: true,
        says: (run) => (run.ran("guardrail.output").some(stopped) ? "held back" : "clean"),
      },
    ],
    [
      {
        id: "triggers",
        label: "A7 triggers",
        hint: "E1 to E9",
        steps: ["graph.triggers"],
        decision: true,
        says: (run) => (run.triggers.length ? run.triggers.join(" ") : "none fired"),
      },
    ],
    [
      { id: "summary", label: "Summary", hint: "then checked", steps: ["graph.summarise", "graph.critique"], model: true },
      { id: "ticket", label: "Ticket", hint: "to a person", steps: ["graph.escalate"] },
    ],
  ],
};

export const ARCHITECTURE: View = {
  gap: 18,
  columns: [
    [{ id: "browser", label: "Browser", hint: "static pages", steps: ["*"] }],
    [{ id: "nginx", label: "nginx", hint: "one address", steps: ["*"] }],
    // A request over the limit is answered 429 by nginx and never reaches the API, and one
    // without a valid login is answered 401 before a run starts: a request that has steps
    // here passed both.
    [{ id: "limit", label: "Rate limit", hint: "120 a minute", steps: ["*"], decision: true, says: () => "passed" }],
    [{ id: "api", label: "FastAPI", hint: "request ID, trace", steps: ["*"] }],
    [{ id: "login", label: "Login", hint: "the token's role", steps: ["*"], decision: true, says: (run) => run.asker ?? "passed" }],
    [{ id: "graph", label: "LangGraph", hint: "one bounded run", steps: ["graph.guard"] }],
    [{ id: "guards", label: "Guardrails", hint: "input, access", steps: GUARD, decision: true, says: passed }],
    [
      { id: "openai", label: "Azure OpenAI", hint: "GPT-5 Mini", steps: ["llm.complete", "embedding.batch"], model: true },
      { id: "astra", label: "Vector store", hint: "Astra DB", steps: ["vector.search"] },
      { id: "postgres", label: "PostgreSQL", hint: "rows, tickets", steps: ["keyword.search", "tool.sql_query", "graph.escalate"] },
      { id: "langfuse", label: "Langfuse", hint: "the trace", steps: ["langfuse"] },
    ],
  ],
};

const AGENTS = [
  "graph.classify",
  "graph.plan",
  "graph.retrieve",
  "graph.query_data",
  "graph.assess",
  "graph.comply",
  "graph.draft",
  "graph.verify",
  "graph.triggers",
];

/** What the person who asked lived through, and what waits for a reviewer. */
export const USER: View = {
  gap: 30,
  columns: [
    [{ id: "signs_in", label: "Signs in", hint: "a role", steps: ["*"], says: (run) => run.asker }],
    [{ id: "asks", label: "Asks", hint: "a question", steps: ["*"], says: () => "a question" }],
    [{ id: "allowed", label: "Allowed?", hint: "guardrails", steps: GUARD, decision: true, says: (run) => (run.refused ? "no" : "yes") }],
    [
      { id: "works", label: "FRIIS works", hint: "agents, tools", steps: AGENTS, says: (run) => `${run.ran(...AGENTS).length} steps` },
      { id: "refused", label: "Refused", hint: "told why", steps: GUARD, lit: (run) => run.refused, says: () => "told why" },
    ],
    [
      {
        id: "person",
        label: "A person?",
        hint: "triggers",
        steps: ["graph.triggers"],
        decision: true,
        says: (run) => (run.handed ? `yes: ${run.triggers.join(" ")}`.trim() : "no"),
      },
    ],
    [
      {
        id: "reads",
        label: "Reads answer",
        hint: "checked, cited",
        steps: ["graph.draft"],
        lit: (run) => run.answered,
        says: (run) => `after ${seconds(run.trace.answer_ms ?? run.trace.duration_ms)}`,
      },
      { id: "with_person", label: "With a person", hint: "a ticket", steps: ["graph.escalate"], says: () => "ticket opened" },
    ],
    [
      { id: "summary", label: "Reads summary", hint: "if one is kept", steps: ["graph.summarise"], model: true },
      // The reviewer's decision is another request, with a trace of its own.
      { id: "reviewer", label: "Reviewer signs", hint: "sign-off queue", steps: [], waits: (run) => run.handed },
    ],
  ],
  links: [
    ["signs_in", "asks"],
    ["asks", "allowed"],
    ["allowed", "works", "yes"],
    ["allowed", "refused", "no"],
    ["works", "person"],
    ["person", "reads", "no"],
    ["person", "with_person", "yes"],
    ["reads", "summary"],
    ["with_person", "reviewer"],
  ],
};

export const VIEWS: Record<FlowMode, View> = { process: PROCESS, architecture: ARCHITECTURE, user: USER };
const NAMES: [FlowMode, string][] = [
  ["process", "Process flow"],
  ["architecture", "Architecture flow"],
  ["user", "User flow"],
];

const W = 96;
const H = 44;
const GAP_Y = 12;
const PAD = 8;
const RISE = 8; // how far a diamond's points stand above and below its box

interface Placed extends Box {
  x: number;
  y: number;
  ran: Step[];
  isLit: boolean;
  isNext: boolean;
  note: string;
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

export function read(trace: RequestTrace): Run {
  const ran = (...names: string[]) => trace.steps.filter((step) => names.includes(step.name));
  const refused = ran(...GUARD).some(stopped);
  const handed = ran("graph.escalate").length > 0;
  const named = ran("graph.triggers")[0]?.decided["triggers"];
  const role = trace.tags.find((tag) => tag.startsWith("role:"))?.slice("role:".length);
  return {
    trace,
    ran,
    refused,
    handed,
    triggers: Array.isArray(named) ? named.map(String) : [],
    answered: !refused && !handed && ran("graph.draft").length > 0,
    asker: role ? role.replaceAll("_", " ") : null,
  };
}

/** What stands under a box's name. The colour never says it alone: a stopped or failed
    step says so in words too. */
function noteOf(box: Box, run: Run | null, ran: Step[], isLit: boolean, tone: Placed["tone"], isNext: boolean): string {
  if (isNext) return "waits";
  if (!isLit || run === null) return box.hint;
  const took = seconds(ran.reduce((sum, step) => sum + step.duration_ms, 0));
  if (tone === "bad") return `failed · ${took}`;
  const said = box.says?.(run);
  if (said) return said;
  if (tone === "warn") return `stopped · ${took}`;
  if (ran.length === 0) return box.hint;
  return ran.length > 1 ? `${ran.length} steps · ${took}` : took;
}

/** Where each box stands, and what the run did there. */
export function place(view: View, trace: RequestTrace | null): { boxes: Placed[][]; width: number; height: number } {
  const { columns, gap } = view;
  const run = trace ? read(trace) : null;
  const tallest = Math.max(...columns.map((column) => column.length));
  const height = PAD * 2 + tallest * H + (tallest - 1) * GAP_Y;
  const boxes = columns.map((column, at) => {
    const top = (height - (column.length * H + (column.length - 1) * GAP_Y)) / 2;
    return column.map((box, row): Placed => {
      const ran = run ? run.ran(...box.steps) : [];
      const any = box.steps.includes("*") || (box.steps.includes("langfuse") && Boolean(trace?.langfuse_url));
      const isLit = run !== null && (box.lit ? box.lit(run) : ran.length > 0 || any);
      const isNext = run !== null && !isLit && Boolean(box.waits?.(run));
      const failed = isLit && ran.some((step) => step.status !== "ok");
      const tone = failed ? "bad" : isLit && ran.some(stopped) ? "warn" : box.model ? "model" : "code";
      return {
        ...box,
        x: PAD + at * (W + gap),
        y: top + row * (H + GAP_Y),
        ran,
        isLit,
        isNext,
        tone,
        note: noteOf(box, run, ran, isLit, tone, isNext),
      };
    });
  });
  return { boxes, width: PAD * 2 + columns.length * W + (columns.length - 1) * gap, height };
}

interface Line {
  from: Placed;
  to: Placed;
  answer?: string;
}

/** Every line of the picture: the view's own, or each box to each box of the next column. */
function lines(view: View, columns: Placed[][]): Line[] {
  if (view.links) {
    const byId = new Map(columns.flat().map((box) => [box.id, box]));
    return view.links.map(([from, to, answer]) => ({ from: byId.get(from)!, to: byId.get(to)!, answer }));
  }
  return columns.slice(1).flatMap((column, at) => columns[at]!.flatMap((from) => column.map((to) => ({ from, to }))));
}

/** The path the run took. With the view's own lines, those whose two ends are lit; without,
    the lit boxes column by column, with the columns a run skipped left out. */
function taken(view: View, columns: Placed[][]): Line[] {
  if (view.links) return lines(view, columns).filter(({ from, to }) => from.isLit && to.isLit);
  const lit = columns.map((column) => column.filter((box) => box.isLit)).filter((column) => column.length > 0);
  return lines({ ...view, links: undefined }, lit);
}

function curve({ from, to }: Line): string {
  const sx = from.x + W;
  const sy = from.y + H / 2;
  const ty = to.y + H / 2;
  const mid = (sx + to.x) / 2;
  return `M ${sx} ${sy} C ${mid} ${sy}, ${mid} ${ty}, ${to.x} ${ty}`;
}

/** A diamond on the box's own middle line, so a line meets its point where it meets a box's side. */
function diamond(box: Placed): string {
  const cx = box.x + W / 2;
  const cy = box.y + H / 2;
  return `${box.x},${cy} ${cx},${box.y - RISE} ${box.x + W},${cy} ${cx},${box.y + H + RISE}`;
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
  const view = VIEWS[mode];
  const { boxes, width, height } = place(view, trace);
  const path = taken(view, boxes);
  const lit = boxes.flat().filter((box) => box.isLit);
  const said = trace
    ? `The newest question passed ${lit.map((box) => `${box.label} (${box.note})`).join(", ")}.`
    : "No question has been asked since this service started.";

  return (
    <section className="panel flow" aria-label="Live flow">
      <header className="flow__head">
        <h2>Live flow</h2>
        <div className="segmented" role="group" aria-label="Which picture">
          {NAMES.map(([id, name]) => (
            <button key={id} type="button" aria-pressed={mode === id} onClick={() => setMode(id)}>
              {name}
            </button>
          ))}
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
          {lines(view, boxes).map((line) => (
            <g key={`${line.from.id}-${line.to.id}`}>
              <path className="flow__edge" d={curve(line)} />
              {line.answer && (
                // Beside the line's end, on the side the line does not come from.
                <text className="flow__answer" x={line.to.x - 4} y={line.to.y + H / 2 + (line.to.y > line.from.y ? 12 : -5)}>
                  {line.answer}
                </text>
              )}
            </g>
          ))}
          {path.map((line, at) => (
            <g key={`on-${line.from.id}-${line.to.id}`}>
              <path className={`flow__edge flow__edge--on flow__edge--${line.to.tone}`} d={curve(line)} />
              {moving && (
                <circle className={`flow__packet flow__packet--${line.to.tone}`} r="3.5">
                  {/* A negative start: every dot is already on its line when the picture is drawn. */}
                  <animateMotion dur="1.6s" begin={`-${(at % 6) * 0.25}s`} repeatCount="indefinite" path={curve(line)} />
                </circle>
              )}
            </g>
          ))}
          {boxes.flat().map((box) => (
            <g
              key={box.id}
              className={`flow__box flow__box--${box.tone}${box.isLit ? " flow__box--lit" : ""}${box.isNext ? " flow__box--next" : ""}`}
            >
              {box.decision ? (
                <polygon points={diamond(box)} />
              ) : (
                <rect x={box.x} y={box.y} width={W} height={H} rx="9" />
              )}
              <text className="flow__label" x={box.x + W / 2} y={box.decision ? box.y + H / 2 + 4 : box.y + 18}>
                {box.label}
              </text>
              <text
                className="flow__note"
                x={box.x + W / 2}
                y={box.decision ? box.y + H + RISE + 12 : box.y + 33}
                // A long note in a box is pressed to the box's width; under a diamond it has the room.
                {...(!box.decision && box.note.length > 15 ? { textLength: W - 10, lengthAdjust: "spacingAndGlyphs" } : {})}
              >
                {box.note}
              </text>
            </g>
          ))}
        </svg>
      </div>
      <p className="quiet">
        <span className="chip chip--code">Code</span> <span className="chip chip--model">GPT-5 Mini</span> A box is a step and a
        diamond is a decision, with how it went under it. Lit means this question ran it, grey that it did not, and dashed
        that it waits. Amber says a guardrail stopped something there, and red that a step failed.
      </p>
    </section>
  );
}
