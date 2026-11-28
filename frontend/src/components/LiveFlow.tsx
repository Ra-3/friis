"use client";

import { useState } from "react";

import type { RequestTrace } from "../api/types";
import { TechStack } from "./TechStack";

/**
 * Live monitoring: the path the newest question took, drawn from its own steps on the
 * service. Three pictures of the same run: the process (guardrails, agents, the outcome),
 * the architecture (the layers a request goes down through, top to bottom, and the
 * services it called) and the user flow (what the person who asked lived through, lane
 * by lane: the asker, FRIIS, the reviewer). A fourth tab, the tech stack, is no picture:
 * components/TechStack.tsx.
 *
 * A box is a step and a diamond is a decision, with how it went written beside it.
 * Cobalt is code and violet is GPT-5 Mini, as everywhere else. Nothing is lit from a plan
 * or an expectation: a box is lit when a step of that name ran, and a decision says what
 * that step decided.
 */
type Step = RequestTrace["steps"][number];
export type FlowMode = "process" | "architecture" | "user";
/** The panel's tabs: the three pictures, and the tech stack, which is no picture. */
export type Tab = FlowMode | "stack";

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
  /** What a step decided, by its name: the first step of that name. */
  said: (name: string, key: string) => unknown;
  /** Why the guardrails refused, in words: "advice request". */
  reason: string | null;
  /** The plan's stages as A1 sent them out: "A3 ∥ A4 → A5". Empty when no specialist went. */
  stages: string;
  /** A summary was written, checked and kept. */
  summarised: boolean;
}

interface Box {
  id: string;
  label: string;
  hint: string;
  /** The steps of a run that light this box; "*" lights it for any run. */
  steps: string[];
  /** It may ask GPT-5 Mini: violet in a run where it did, cobalt where code settled it. */
  model?: boolean;
  /** A decision, drawn as a diamond. */
  decision?: boolean;
  /** Where a flow starts or ends, drawn with round ends. */
  end?: boolean;
  /** In a picture that runs down: beside its row's decision, where that decision's "no" leads. */
  side?: boolean;
  /** In a picture with lanes: whose lane it stands in, by the lane's place in `lanes`. */
  lane?: number;
  /** Lit only when this says so, where a step having run is not enough. */
  lit?: (run: Run) => boolean;
  /** What stands under its name, in place of the time its steps took. */
  says?: (run: Run) => string | null;
  /** Not done in this run, and the next thing to happen: drawn dashed. */
  waits?: (run: Run) => boolean;
}

/** How a line is drawn and lit, where joining two boxes is not all of it. */
interface How {
  /** The line goes round the rows on this side: its two ends are layers apart. */
  round?: "left" | "right";
  /** The start's step made this call: the line is lit only when a step of its end ran
      under a step of its start, or is one (a tool's query is also the database's). */
  calls?: boolean;
}

type Link = [from: string, to: string, answer?: string, how?: How];

/** A band of a picture that runs down: its rows `from` to `to` are one layer. */
interface Layer {
  name: string;
  about: string;
  from: number;
  to: number;
}

/** Who does a thing: a band across a picture that runs left to right. */
interface Lane {
  name: string;
  about: string;
}

/** `columns` run left to right. In a picture that runs `down` they are rows, top to
    bottom, and `layers` name the bands they stand in. With `lanes` a column's boxes stand
    each in its own lane, so the picture says who did what. `links` name each line and,
    after a decision, the answer it stands for; without them every box is joined to every
    box of the next column. */
export interface View {
  columns: Box[][];
  gap: number;
  down?: boolean;
  layers?: Layer[];
  lanes?: Lane[];
  links?: Link[];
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

const call = (from: string, to: string, round?: How["round"]): Link => [from, to, undefined, { calls: true, round }];

/**
 * Top to bottom, as a control flow diagram: the layers a request goes down through, with
 * the flow down the middle and each gate's "no" leaving to the side.
 *
 * A request over nginx's limit is answered 429 and one without a valid login 401, and
 * neither reaches a run: a request that has steps passed both, so those two gates are
 * lit for any run and their two ends never are. The specialists' tools are a registry
 * called in the process; `python -m friis.mcp_server` serves the same read-only tools to
 * other clients, which is no step of a question.
 */
export const ARCHITECTURE: View = {
  gap: 18,
  down: true,
  columns: [
    [{ id: "user", label: "User", hint: "a question", steps: ["*"], end: true, says: (run) => run.asker }],
    [{ id: "browser", label: "Web client", hint: "static pages", steps: ["*"] }],
    [{ id: "nginx", label: "nginx", hint: "one address", steps: ["*"] }],
    [
      { id: "limit", label: "Rate limit", hint: "120 a minute", steps: ["*"], decision: true, says: () => "under it" },
      { id: "too_many", label: "429", hint: "retry later", steps: [], side: true, end: true },
    ],
    [{ id: "api", label: "FastAPI", hint: "request ID, trace", steps: ["*"] }],
    [
      { id: "login", label: "Login", hint: "the token's role", steps: ["*"], decision: true, says: (run) => run.asker ?? "valid" },
      { id: "no_login", label: "401", hint: "sign in first", steps: [], side: true, end: true },
    ],
    [
      { id: "guards", label: "Guardrails", hint: "input, access", steps: GUARD, decision: true, says: passed },
      { id: "refused", label: "Refused", hint: "told why", steps: GUARD, side: true, end: true, lit: (run) => run.refused, says: () => "told why" },
    ],
    [
      { id: "classify", label: "A2 Planner", hint: "the plan", steps: ["graph.classify"], model: true },
      { id: "supervise", label: "A1 Supervisor", hint: "stage by stage", steps: ["graph.plan", "graph.draft", "graph.summarise"] },
      { id: "verify", label: "A8 Verifier", hint: "the draft", steps: ["graph.verify", "graph.critique"] },
      {
        id: "triggers",
        label: "A7 Triggers",
        hint: "E1 to E9",
        steps: ["graph.triggers"],
        says: (run) => (run.triggers.length ? run.triggers.join(" ") : "none fired"),
      },
    ],
    [
      { id: "retrieve", label: "A3 Documents", hint: "search, rewrite", steps: ["graph.retrieve"] },
      { id: "query_data", label: "A4 Data", hint: "SQL, benchmarks", steps: ["graph.query_data"] },
      { id: "assess", label: "A5 Risk", hint: "tiers, limits", steps: ["graph.assess"] },
      { id: "comply", label: "A6 Compliance", hint: "search, web", steps: ["graph.comply"] },
    ],
    [
      { id: "search", label: "Hybrid search", hint: "cited clauses", steps: ["tool.hybrid_search"] },
      { id: "sql", label: "SQL templates", hint: "read-only", steps: ["tool.sql_query"] },
      { id: "external", label: "External tools", hint: "web, markets", steps: ["tool.web_search", "tool.benchmark_returns"] },
    ],
    [
      { id: "openai", label: "Azure OpenAI", hint: "GPT-5 Mini", steps: ["llm.complete", "embedding.batch"], model: true },
      { id: "astra", label: "Vector store", hint: "Astra DB", steps: ["vector.search"] },
      { id: "postgres", label: "PostgreSQL", hint: "rows, tickets", steps: ["keyword.search", "tool.sql_query", "graph.escalate"] },
    ],
    [
      // Langfuse's own evaluators score a question's trace once it has arrived: after the
      // run, so they wait and are never lit by it.
      { id: "evaluators", label: "Evaluators", hint: "in Langfuse", steps: [], waits: (run) => Boolean(run.trace.langfuse_url) },
      { id: "langfuse", label: "Langfuse", hint: "the trace", steps: ["langfuse"] },
    ],
  ],
  layers: [
    { name: "User application", about: "the browser", from: 1, to: 1 },
    { name: "One container", about: "one address", from: 2, to: 5 },
    { name: "Orchestration", about: "LangGraph", from: 6, to: 7 },
    { name: "Agents", about: "the specialists", from: 8, to: 8 },
    { name: "Integration", about: "tools, also over MCP", from: 9, to: 9 },
    { name: "Knowledge, storage", about: "and the model", from: 10, to: 10 },
    { name: "Observability", about: "and evaluation", from: 11, to: 11 },
  ],
  links: [
    ["user", "browser"],
    ["browser", "nginx"],
    ["nginx", "limit"],
    ["limit", "too_many", "no"],
    ["limit", "api", "yes"],
    ["api", "login"],
    ["login", "no_login", "no"],
    ["login", "guards", "yes"],
    ["guards", "refused", "no"],
    ["guards", "classify", "yes"],
    ["classify", "supervise"],
    ["supervise", "retrieve"],
    ["supervise", "query_data"],
    ["supervise", "assess"],
    ["supervise", "comply"],
    ["supervise", "verify"],
    ["verify", "triggers"],
    call("retrieve", "search"),
    call("comply", "search"),
    call("query_data", "sql"),
    call("comply", "external"),
    call("search", "openai"),
    call("search", "astra"),
    call("search", "postgres"),
    call("sql", "postgres"),
    call("classify", "openai", "left"),
    ["api", "langfuse", undefined, { round: "right" }],
    ["langfuse", "evaluators"],
  ],
};

const SPECIALISTS = ["graph.retrieve", "graph.query_data", "graph.assess", "graph.comply"];

/** What was asked, as A2 read it: the use case and the route, "UC-03 · hybrid". */
function asked(run: Run): string {
  const read = [run.said("graph.classify", "use_case"), words(run.said("graph.classify", "route"))].filter(Boolean);
  return read.length ? read.join(" · ") : "a question";
}

/**
 * What the person who asked lived through, as lanes: what the asker did and got, what
 * FRIIS did for them, and what waits for a reviewer. Each box says what its step decided:
 * who settled the plan, the stages that went out, the check's verdict, the triggers.
 *
 * The reply follows A7 whichever way it went, so its line carries no yes or no: its box
 * says which reply it was. The reviewer's turn is another request, with a trace of its
 * own: it waits, and is never lit by this one.
 */
export const USER: View = {
  gap: 20,
  lanes: [
    { name: "Asker", about: "who asked" },
    { name: "FRIIS", about: "the service" },
    { name: "Reviewer", about: "signs off" },
  ],
  columns: [
    [{ id: "signs_in", lane: 0, label: "Signs in", hint: "a role", steps: ["*"], end: true, says: (run) => run.asker }],
    [{ id: "asks", lane: 0, label: "Asks", hint: "a question", steps: ["*"], says: asked }],
    [{ id: "allowed", lane: 1, label: "Allowed?", hint: "guardrails", steps: GUARD, decision: true, says: (run) => (run.refused ? "no" : "yes") }],
    [
      { id: "refused", lane: 0, label: "Refused", hint: "told why", steps: GUARD, end: true, lit: (run) => run.refused, says: (run) => run.reason ?? "told why" },
      {
        id: "plans",
        lane: 1,
        label: "Plans",
        hint: "A2, then A1",
        steps: ["graph.classify", "graph.plan"],
        model: true,
        says: (run) => `by ${words(run.said("graph.classify", "decided_by")) ?? "code"}`,
      },
    ],
    [
      {
        id: "builds",
        lane: 1,
        label: "Builds answer",
        hint: "specialists, tools",
        steps: [...SPECIALISTS, "graph.draft"],
        says: (run) => run.stages || "no specialist",
      },
    ],
    [
      {
        id: "checks",
        lane: 1,
        label: "Checks",
        hint: "A8, by code",
        steps: ["graph.verify"],
        says: (run) => [run.said("graph.verify", "verdict"), fixed(run.said("graph.verify", "confidence"))].filter(Boolean).join(" · ") || null,
      },
    ],
    [
      {
        id: "person",
        lane: 1,
        label: "A person?",
        hint: "A7's triggers",
        steps: ["graph.triggers"],
        decision: true,
        says: (run) => (run.handed ? `yes: ${run.triggers.join(" ")}`.trim() : "no"),
      },
    ],
    [
      {
        id: "reply",
        lane: 0,
        label: "Gets the reply",
        hint: "checked, cited",
        steps: ["graph.triggers"],
        says: (run) => (run.handed ? "with a person" : `answer · ${seconds(run.trace.answer_ms ?? run.trace.duration_ms)}`),
      },
      {
        id: "summarises",
        lane: 1,
        label: "Summarises",
        hint: "A1, A8 checks",
        steps: ["graph.summarise", "graph.critique"],
        model: true,
        says: (run) => (run.summarised ? "kept" : "dropped"),
      },
      { id: "ticket", lane: 2, label: "Ticket opened", hint: "for sign-off", steps: ["graph.escalate"], says: (run) => run.triggers.join(" ") || "ticket opened" },
    ],
    [
      {
        id: "summary",
        lane: 0,
        label: "Reads summary",
        hint: "if one is kept",
        steps: ["graph.summarise"],
        end: true,
        lit: (run) => run.summarised,
        says: (run) => (typeof run.said("graph.summarise", "sentences") === "number" ? `${run.said("graph.summarise", "sentences")} sentences` : null),
      },
      // The reviewer's decision is another request, with a trace of its own.
      { id: "reviewer", lane: 2, label: "Reviewer signs", hint: "sign-off queue", steps: [], end: true, waits: (run) => run.handed },
    ],
  ],
  links: [
    ["signs_in", "asks"],
    ["asks", "allowed"],
    ["allowed", "refused", "no"],
    ["allowed", "plans", "yes"],
    ["plans", "builds"],
    ["builds", "checks"],
    ["checks", "person"],
    ["person", "reply"],
    ["person", "summarises", "no"],
    ["person", "ticket", "yes"],
    ["summarises", "summary"],
    ["ticket", "reviewer"],
  ],
};

export const VIEWS: Record<FlowMode, View> = { process: PROCESS, architecture: ARCHITECTURE, user: USER };
const NAMES: [Tab, string][] = [
  ["process", "Process flow"],
  ["architecture", "Architecture flow"],
  ["user", "User flow"],
  ["stack", "Tech stack"],
];

const W = 96;
const H = 44;
const GAP_Y = 12;
const PAD = 8;
const RISE = 8; // how far a diamond's points stand above and below its box
const END = 16; // the corners of a box where a flow starts or ends: round, with room left for its words
const CHAR = 6; // the width of one character of a note, in the mono face at its size
// A picture that runs down
const ROW_GAP = 24; // between two rows of one layer: room for an arrow
const LAYER_PAD = 8; // between a layer's edge and its rows
const LAYER_GAP = 12; // between two layers
const GUTTER = 120; // a layer's name stands here, left of its rows
const SIDE_GAP = 46; // between a decision and where its "no" leads: room for the word
const ROUND = 16; // how far a line that goes round stands clear of the widest row
// A picture with lanes
const LANE_GUTTER = 72; // a lane's name stands here, left of its boxes
const LANE_NOTE = 14; // under a diamond, for how it went
const LANE_INSET = 14; // between a lane's edge and a box: above and below it, and after the last one
const TURN = 7; // the corner of such a line

type Tone = "code" | "model" | "warn" | "bad";
const TONES: Tone[] = ["code", "model", "warn", "bad"];

interface Placed extends Box {
  x: number;
  y: number;
  ran: Step[];
  isLit: boolean;
  isNext: boolean;
  note: string;
  /** `warn`: a guardrail stopped something here. `bad`: a step failed. */
  tone: Tone;
}

/** A value a step wrote as an identifier, as a reader says it: "limit compliance check". */
function words(value: unknown): string | null {
  return typeof value === "string" && value ? value.replaceAll("_", " ") : null;
}

/** A confidence as it is printed everywhere else: two places. */
function fixed(value: unknown): string | null {
  return typeof value === "number" ? value.toFixed(2) : null;
}

function seconds(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`;
}

/** A step says what it stopped in what it decided: the guard's reason, a count, or yes. */
const STOPPED = ["blocked", "withheld", "masked"];
/** The two calls to the model's service: a completion and an embedding. */
const MODEL = ["llm.complete", "embedding.batch"];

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
  const said = (name: string, key: string) => ran(name)[0]?.decided[key];
  const named = said("graph.triggers", "triggers");
  const role = trace.tags.find((tag) => tag.startsWith("role:"))?.slice("role:".length);
  const stages = said("graph.plan", "stages");
  const stopper = ran(...GUARD).find(stopped);
  return {
    trace,
    ran,
    said,
    refused,
    reason: stopper ? (words(stopper.decided["blocked"]) ?? "told why") : null,
    // Two specialists of one stage ran at the same time; the stages ran one after another.
    stages: Array.isArray(stages) ? stages.map((stage) => (Array.isArray(stage) ? stage.join(" ∥ ") : String(stage))).join(" → ") : "",
    summarised: trace.scores["summarised"] === 1,
    handed,
    triggers: Array.isArray(named) ? named.map(String) : [],
    answered: !refused && !handed && ran("graph.draft").length > 0,
    // The role as a reader says it: "risk manager", and the one that is an abbreviation, "CIO".
    asker: role ? (role === "cio" ? "CIO" : role.replaceAll("_", " ")) : null,
  };
}

/** What stands under a box's name. The colour never says it alone: a stopped or failed
    step says so in words too. */
function noteOf(box: Box, run: Run | null, ran: Step[], isLit: boolean, tone: Tone, isNext: boolean): string {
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

interface Band {
  name: string;
  about: string;
  y: number;
  height: number;
}

/** A picture's measures: where each box stands, the bands behind the rows of one that
    runs down, and where a line that goes round those rows runs on either side. */
interface Frame {
  spots: { x: number; y: number }[][];
  width: number;
  height: number;
  down: boolean;
  bands: Band[];
  left: number;
  right: number;
}

/** Left to right, a column's boxes are stacked about the middle line. */
function across({ columns, gap }: View): Frame {
  const tallest = Math.max(...columns.map((column) => column.length));
  const height = PAD * 2 + tallest * H + (tallest - 1) * GAP_Y;
  const spots = columns.map((column, at) => {
    const top = (height - (column.length * H + (column.length - 1) * GAP_Y)) / 2;
    return column.map((_, row) => ({ x: PAD + at * (W + gap), y: top + row * (H + GAP_Y) }));
  });
  const width = PAD * 2 + columns.length * W + (columns.length - 1) * gap;
  return { spots, width, height, down: false, bands: [], left: 0, right: width };
}

/** Left to right in lanes: a column's boxes stand each in its own lane, a band with the
    lane's name on its left. A lane that holds a decision has room for the diamond's points
    and for what stands under it; in any other the boxes stand in the middle. No box
    touches its lane's edge: the last column has the same inset as the boxes have above. */
function inLanes({ columns, gap, lanes = [] }: View): Frame {
  const decides = lanes.map((_, at) => columns.flat().some((box) => box.lane === at && box.decision));
  let y = PAD;
  const bands = lanes.map(({ name, about }, at) => {
    const height = decides[at] ? LAYER_PAD * 2 + RISE * 2 + H + LANE_NOTE : H + LANE_INSET * 2;
    const band = { name, about, y, height };
    y += height + LAYER_GAP;
    return band;
  });
  const top = (lane: number) => bands[lane]!.y + (decides[lane] ? LAYER_PAD + RISE : LANE_INSET);
  const spots = columns.map((column, at) => column.map((box) => ({ x: PAD + LANE_GUTTER + at * (W + gap), y: top(box.lane ?? 0) })));
  const width = PAD * 2 + LANE_GUTTER + columns.length * W + (columns.length - 1) * gap + LANE_INSET;
  return { spots, width, height: y - LAYER_GAP + PAD, down: false, bands, left: 0, right: width };
}

/** Top to bottom, a row's boxes stand about one centre line, so the flow runs straight
    down; a `side` box stands to the right of its row. A layer's rows share a band, with
    the layer's name in the gutter on the left. */
function downward({ columns: rows, gap, layers = [] }: View): Frame {
  const half = (row: Box[]) => {
    const main = row.filter((box) => !box.side).length;
    return (main * W + (main - 1) * gap) / 2;
  };
  const rise = (row: Box[]) => (row.some((box) => box.decision) ? RISE : 0);
  const reach = Math.max(...rows.map((row) => half(row) + (row.some((box) => box.side) ? SIDE_GAP + W : 0)));
  const widest = Math.max(reach, ...rows.map(half));
  const room = ROUND + 10;
  const centre = PAD + GUTTER + room + widest;
  let y = PAD;
  const tops = rows.map((row, at) => {
    const layer = layers.find((one) => at >= one.from && at <= one.to);
    if (layer?.from === at) y += LAYER_PAD + rise(row);
    const top = y;
    y += H + (layer?.to === at ? LAYER_PAD + rise(row) + LAYER_GAP : layer ? ROW_GAP : LAYER_GAP);
    return top;
  });
  const bands = layers.map(({ name, about, from, to }) => {
    const top = tops[from]! - LAYER_PAD - rise(rows[from]!);
    return { name, about, y: top, height: tops[to]! + H + LAYER_PAD + rise(rows[to]!) - top };
  });
  const spots = rows.map((row, at) => {
    let main = 0;
    return row.map((box) => ({
      x: box.side ? centre + half(row) + SIDE_GAP : centre - half(row) + main++ * (W + gap),
      y: tops[at]!,
    }));
  });
  return {
    spots,
    width: centre + widest + room + PAD,
    height: Math.max(tops.at(-1)! + H, ...bands.map((band) => band.y + band.height)) + PAD,
    down: true,
    bands,
    left: centre - widest - ROUND,
    right: centre + widest + ROUND,
  };
}

/** Where each box stands, and what the run did there. */
export function place(view: View, trace: RequestTrace | null): Frame & { boxes: Placed[][] } {
  const run = trace ? read(trace) : null;
  const frame = view.down ? downward(view) : view.lanes ? inLanes(view) : across(view);
  const boxes = view.columns.map((column, at) =>
    column.map((box, row): Placed => {
      const ran = run ? run.ran(...box.steps) : [];
      const any = box.steps.includes("*") || (box.steps.includes("langfuse") && Boolean(trace?.langfuse_url));
      const isLit = run !== null && (box.lit ? box.lit(run) : ran.length > 0 || any);
      const isNext = run !== null && !isLit && Boolean(box.waits?.(run));
      const failed = isLit && ran.some((step) => step.status !== "ok");
      // Violet is what GPT-5 Mini did: a rule may settle the plan with no call to it.
      const asked = trace?.steps.some((step) => MODEL.includes(step.name) && [step.name, step.parent].some((name) => name != null && box.steps.includes(name)));
      const tone = failed ? "bad" : isLit && ran.some(stopped) ? "warn" : box.model && (asked || !isLit) ? "model" : "code";
      return { ...box, ...frame.spots[at]![row]!, ran, isLit, isNext, tone, note: noteOf(box, run, ran, isLit, tone, isNext) };
    }),
  );
  return { ...frame, boxes };
}

interface Line extends How {
  from: Placed;
  to: Placed;
  answer?: string;
}

/** Every line of the picture: the view's own, or each box to each box of the next column. */
function lines(view: View, columns: Placed[][]): Line[] {
  if (view.links) {
    const byId = new Map(columns.flat().map((box) => [box.id, box]));
    return view.links.map(([from, to, answer, how]) => ({ from: byId.get(from)!, to: byId.get(to)!, answer, ...how }));
  }
  return columns.slice(1).flatMap((column, at) => columns[at]!.flatMap((from) => column.map((to) => ({ from, to }))));
}

/** Whether the run went along a line: its two ends are lit, and a line that stands for a
    call is lit only when the call was made from there. Two specialists may search, and
    the line from the one that did not stays grey. */
function went({ from, to, calls }: Line): boolean {
  if (!from.isLit || !to.isLit) return false;
  if (!calls) return true;
  return to.ran.some((step) => from.steps.includes(step.name) || (step.parent != null && from.steps.includes(step.parent)));
}

/** The path the run took. With the view's own lines, those it went along; without, the
    lit boxes column by column, with the columns a run skipped left out. */
export function taken(view: View, columns: Placed[][]): Line[] {
  if (view.links) return lines(view, columns).filter(went);
  const lit = columns.map((column) => column.filter((box) => box.isLit)).filter((column) => column.length > 0);
  return lines({ ...view, links: undefined }, lit);
}

/** A line between two boxes. Across: from a box's right side to the next one's left.
    Down: from its foot to the head of the one below, along a row, or round the rows
    where its two ends are layers apart. A diamond's points stand out from its box. */
function curve({ from, to, round }: Line, frame: Frame): string {
  const sy = from.y + H / 2;
  const ty = to.y + H / 2;
  if (!frame.down) {
    const sx = from.x + W;
    const mid = (sx + to.x) / 2;
    return `M ${sx} ${sy} C ${mid} ${sy}, ${mid} ${ty}, ${to.x} ${ty}`;
  }
  if (round) {
    const [x, turn, side] = round === "left" ? [frame.left, TURN, 0] : [frame.right, -TURN, W];
    return `M ${from.x + side} ${sy} H ${x + turn} Q ${x} ${sy}, ${x} ${sy + TURN} V ${ty - TURN} Q ${x} ${ty}, ${x + turn} ${ty} H ${to.x + side}`;
  }
  if (from.y === to.y) return to.x > from.x ? `M ${from.x + W} ${sy} H ${to.x}` : `M ${from.x} ${sy} H ${to.x + W}`;
  const sx = from.x + W / 2;
  const foot = from.y + H + (from.decision ? RISE : 0);
  const tx = to.x + W / 2;
  const head = to.y - (to.decision ? RISE : 0);
  const mid = (foot + head) / 2;
  return `M ${sx} ${foot} C ${sx} ${mid}, ${tx} ${mid}, ${tx} ${head}`;
}

/** Where the answer a line stands for is written: beside the line, clear of it. */
function answerAt({ from, to }: Line, down: boolean): { x: number; y: number; anchor: "start" | "middle" | "end" } {
  // Across: beside the line's end, on the side the line does not come from.
  if (!down) return { x: to.x - 4, y: to.y + H / 2 + (to.y > from.y ? 12 : -5), anchor: "end" };
  if (from.y === to.y) return { x: (from.x + W + to.x) / 2, y: from.y + H / 2 - 5, anchor: "middle" };
  return { x: from.x + W / 2 + 7, y: from.y + H + RISE + 11, anchor: "start" };
}

/** The width a note is pressed to where it is too long for its box, or null where it fits.
    Words never reach the border: a box keeps 7 px either side, and one with round ends
    10 px, because its corners take room at the foot, where the note stands. "asks a
    question" was as wide as its box, and touched it. */
export function pressed(note: string, end = false): number | null {
  const room = W - (end ? 20 : 14);
  return note.length * CHAR > room ? room : null;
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
  const [tab, setTab] = useState<Tab>("process");
  // The tech stack is no picture: the process flow stands in for its measures, undrawn.
  const view = VIEWS[tab === "stack" ? "process" : tab];
  const frame = place(view, trace);
  const { boxes, width, height, down } = frame;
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
            <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)}>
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
      {tab === "stack" ? (
        <TechStack run={trace ? read(trace) : null} />
      ) : (
        <>
          <div className="flow__scroll">
            <svg
              className={`flow__svg${moving ? " flow__svg--moving" : ""}${down ? " flow__svg--down" : ""}`}
              viewBox={`0 0 ${width} ${height}`}
              style={{ maxWidth: width }}
              role="img"
              aria-label={said}
            >
              <defs>
                {/* Every line says which way it runs; a line the run took has its own colour's head. */}
                {["", ...TONES].map((tone) => (
                  <marker
                    key={tone}
                    id={`flow-arrow${tone && `-${tone}`}`}
                    viewBox="0 0 8 8"
                    refX="7.5"
                    refY="4"
                    markerUnits="userSpaceOnUse"
                    markerWidth="7"
                    markerHeight="7"
                    orient="auto"
                  >
                    <path className={`flow__arrow${tone && ` flow__arrow--${tone}`}`} d="M 0 0.5 L 8 4 L 0 7.5 z" />
                  </marker>
                ))}
              </defs>
              {frame.bands.map((band) => (
                <g key={band.name} className="flow__layer">
                  <rect x={PAD} y={band.y} width={width - PAD * 2} height={band.height} rx="12" />
                  <text className="flow__layer-name" x={PAD + 12} y={band.y + band.height / 2 - 1}>
                    {band.name}
                  </text>
                  <text className="flow__layer-about" x={PAD + 12} y={band.y + band.height / 2 + 12}>
                    {band.about}
                  </text>
                </g>
              ))}
              {lines(view, boxes).map((line) => {
                const at = answerAt(line, down);
                return (
                  <g key={`${line.from.id}-${line.to.id}`}>
                    <path className="flow__edge" d={curve(line, frame)} markerEnd="url(#flow-arrow)" />
                    {line.answer && (
                      <text className="flow__answer" x={at.x} y={at.y} style={{ textAnchor: at.anchor }}>
                        {line.answer}
                      </text>
                    )}
                  </g>
                );
              })}
              {path.map((line, at) => (
                <g key={`on-${line.from.id}-${line.to.id}`}>
                  <path
                    className={`flow__edge flow__edge--on flow__edge--${line.to.tone}`}
                    d={curve(line, frame)}
                    markerEnd={`url(#flow-arrow-${line.to.tone})`}
                  />
                  {moving && (
                    <circle className={`flow__packet flow__packet--${line.to.tone}`} r="3.5">
                      {/* A negative start: every dot is already on its line when the picture is drawn. */}
                      <animateMotion dur="1.6s" begin={`-${(at % 6) * 0.25}s`} repeatCount="indefinite" path={curve(line, frame)} />
                    </circle>
                  )}
                </g>
              ))}
              {boxes.flat().map((box) => {
                // How a decision went stands outside its diamond: under it across, and to its
                // left down, where the line below it and the "no" to its right leave no room.
                const beside = Boolean(box.decision) && down;
                return (
                  <g
                    key={box.id}
                    className={`flow__box flow__box--${box.tone}${box.isLit ? " flow__box--lit" : ""}${box.isNext ? " flow__box--next" : ""}`}
                  >
                    {box.decision ? (
                      <polygon points={diamond(box)} />
                    ) : (
                      <rect x={box.x} y={box.y} width={W} height={H} rx={box.end ? END : 9} />
                    )}
                    <text className="flow__label" x={box.x + W / 2} y={box.decision ? box.y + H / 2 + 4 : box.y + 18}>
                      {box.label}
                    </text>
                    <text
                      className="flow__note"
                      x={beside ? box.x - 6 : box.x + W / 2}
                      y={beside ? box.y + H / 2 + 3 : box.decision ? box.y + H + RISE + 12 : box.y + 33}
                      style={beside ? { textAnchor: "end" } : undefined}
                      // A long note in a box is pressed to the room it has; outside a diamond it has the room.
                      {...(!box.decision && pressed(box.note, box.end) ? { textLength: pressed(box.note, box.end)!, lengthAdjust: "spacingAndGlyphs" } : {})}
                    >
                      {box.note}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
          <p className="quiet">
            <span className="chip chip--code">Code</span> <span className="chip chip--model">GPT-5 Mini</span> A box is a step and a
            diamond is a decision, with how it went beside it. Lit means this question ran it, grey that it did not, and dashed
            that it waits. Amber says a guardrail stopped something there, and red that a step failed.
          </p>
        </>
      )}
    </section>
  );
}
