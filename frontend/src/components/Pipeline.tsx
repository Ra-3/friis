"use client";

import { type CSSProperties, type KeyboardEvent, useId, useState } from "react";

import type { QueryEvent, Route, Specialist } from "../api/types";
import { Icon, type IconName } from "./Icon";

/** Every step a question can take, in the order the graph runs them. `hint` is what the
    step does, in a few words, for the diagram before any question has run. `asks` marks
    the steps that ask GPT-5 Mini; everything else is code. */
const STEPS = {
  guard: { id: "Code", label: "Guard", hint: "screens the question", asks: false, what: "Code, not an agent: screens the question for injections and advice requests" },
  classify: { id: "A2", label: "Classify", hint: "proposes the plan", asks: true, what: "Routing rules and GPT-5 Mini label the question and propose the specialists" },
  plan: { id: "A1", label: "Plan", hint: "fixes the plan", asks: false, what: "The supervisor checks the proposal against the rules and fixes the plan" },
  A3: { id: "A3", label: "Retrieve", hint: "policy documents", asks: false, what: "Searches the policy documents" },
  A4: { id: "A4", label: "Query data", hint: "portfolio database", asks: false, what: "Runs allow-listed SQL on the portfolio database" },
  A5: { id: "A5", label: "Assess risk", hint: "tiers and limits", asks: false, what: "Tiers, limits and approval routes, by code" },
  A6: { id: "A6", label: "Compliance", hint: "regulatory duties", asks: false, what: "Regulatory duties and compliance flags" },
  draft: { id: "A1", label: "Draft", hint: "renders the evidence", asks: false, what: "The supervisor renders the answer from the evidence" },
  verify: { id: "A8", label: "Verify", hint: "numbers and sources", asks: false, what: "Checks every number, source and wording in the draft" },
  triggers: { id: "A7", label: "Escalate", hint: "triggers E1 to E9", asks: false, what: "Applies the triggers E1 to E9" },
  summary: { id: "A1", label: "Summarise", hint: "a short summary", asks: true, what: "GPT-5 Mini restates the evidence in two or three sentences" },
  critique: { id: "A8", label: "Critique", hint: "checks the summary", asks: true, what: "Code, then GPT-5 Mini, check the summary against the evidence" },
} as const;

export type StepKey = keyof typeof STEPS;
export type NodeState = "done" | "active" | "waiting" | "skipped" | "stopped";
/** Who settled a finished step: code, or GPT-5 Mini. `warn` marks the step where a
    question left the usual path: a trigger fired, a draft or a summary did not pass. */
export type NodeTone = "code" | "model" | "warn" | "bad";

export interface NodeView {
  key: StepKey;
  id: string;
  label: string;
  hint: string;
  what: string;
  asks: boolean;
  state: NodeState;
  tone: NodeTone | null;
  note: string | null;
  ms: number | null;
}

export interface StageView {
  key: string;
  nodes: NodeView[];
  /** Said under a stage whose specialists ran at the same time. */
  together: boolean;
}

/** The specialists are always drawn in the same two columns: who starts, and who
    reads their results. The plan says which of them run, and whether side by side. */
const COLUMNS: Specialist[][] = [
  ["A3", "A4"],
  ["A5", "A6"],
];
/** The specialists of each route. The API sends the plan itself (`planned`); this is
    only for an API from before it did, so its runs still show who ran. */
const ROUTE_PLAN: Record<Route, Specialist[][]> = {
  rag: [["A3"]],
  sql: [["A4"], ["A5"]],
  hybrid: [["A3"], ["A4"], ["A5"]],
  multi_agent: [["A3"], ["A4"], ["A5"], ["A6"]],
  escalation: [],
  refused: [],
};
const FOUND: Record<Specialist, string> = { A3: "clauses", A4: "rows", A5: "findings", A6: "flags" };
const DECIDED_BY: Record<string, string> = {
  rule: "by a rule",
  model: "by GPT-5 Mini",
  stand_in: "by the stand-in",
  fail_closed: "nothing fitted",
  guardrail: "by the guard",
  access: "by the access rule",
};

interface Done {
  note: string | null;
  ms: number | null;
  tone?: NodeTone;
}

/**
 * Where a run stands, from the events the stream has sent so far. `times` holds when
 * each event arrived (milliseconds since the question was sent). A step's time is the
 * wait since the step before it; a specialist's is the wait since its stage went out,
 * so two that ran together both count from the same moment.
 */
export function runStages(events: QueryEvent[], running: boolean, times: number[] = []): StageView[] {
  const done = new Map<StepKey, Done>();
  let planned: Specialist[][] | null = null;
  let route: Route | null = null;
  let refused = false;
  let released = false;
  let answered = false;
  let summaryTried = false;
  let last = 0; // when the step before this one ended
  let stageBegan = 0; // when the specialists' current stage went out
  let stageEnded = 0; // the latest report of that stage
  let inStage = -1;
  const since = (now: number | undefined, from: number) =>
    now == null ? null : Math.max(0, now - from);

  events.forEach((event, index) => {
    const now = times[index];
    switch (event.type) {
      case "routed":
        refused = event.route === "refused";
        route = event.route;
        done.set("guard", { note: refused ? "refused" : "passed", ms: null, tone: refused ? "bad" : "code" });
        if (!refused) {
          done.set("classify", {
            note: DECIDED_BY[event.decided_by] ?? null,
            ms: since(now, last),
            tone: event.decided_by === "model" ? "model" : event.decided_by === "fail_closed" ? "warn" : "code",
          });
        }
        break;
      case "planned": {
        planned = event.stages;
        const count = event.stages.flat().length;
        done.set("plan", {
          note: count === 0 ? "no specialist" : `${count} specialist${count === 1 ? "" : "s"}`,
          ms: null,
        });
        stageBegan = now ?? last;
        stageEnded = stageBegan;
        inStage = 0;
        break;
      }
      case "evidence": {
        const stage = planned?.findIndex((agents) => agents.includes(event.agent)) ?? -1;
        if (stage > inStage) {
          stageBegan = stageEnded; // the next stage went out when the last report came in
          inStage = stage;
        }
        done.set(event.agent, { note: `${event.items} ${FOUND[event.agent]}`, ms: since(now, stageBegan) });
        stageEnded = Math.max(stageEnded, now ?? stageEnded);
        break;
      }
      case "drafted":
        done.set("draft", { note: event.attempt > 1 ? `attempt ${event.attempt}` : null, ms: null });
        break;
      case "verified":
        done.set("verify", {
          note: `${event.verdict}, ${event.confidence.toFixed(2)}`,
          ms: null,
          tone: event.verdict === "pass" ? "code" : "warn",
        });
        break;
      case "escalated":
        done.set("triggers", { note: event.triggers.join(" "), ms: null, tone: "warn" });
        break;
      case "released":
        released = true;
        done.set("triggers", { note: "no trigger", ms: null });
        break;
      case "summarised":
        summaryTried = true;
        done.set("summary", { note: event.attempt > 1 ? "rewritten" : "written", ms: since(now, last), tone: "model" });
        break;
      case "critiqued": {
        const words = { pass: "passed", revise: "sent back", dropped: "dropped" }[event.verdict];
        if (!summaryTried) done.set("summary", { note: "none written", ms: null, tone: "warn" });
        done.set("critique", {
          note: words,
          ms: since(now, last),
          tone: event.verdict === "dropped" ? "warn" : event.checked_by === "model" ? "model" : "code",
        });
        break;
      }
      case "answered":
        answered = true;
        if (!refused && !done.has("triggers")) done.set("triggers", { note: "no trigger", ms: null });
        break;
      default:
        break;
    }
    if (now != null) last = now;
  });

  // No plan was sent: once the route is known, it says which specialists run.
  const planOf = (): Specialist[][] | null => planned ?? (route === null ? null : ROUTE_PLAN[route]);
  const plan = planOf();
  const inPlan = (agent: Specialist) => plan === null || plan.some((stage) => stage.includes(agent));
  const skipped = (key: StepKey): boolean => {
    if (refused) return key !== "guard";
    if (key === "A3" || key === "A4" || key === "A5" || key === "A6") return !inPlan(key);
    // A summary is written only for an answer that was released as it stands.
    if (key === "summary" || key === "critique") return answered && !released;
    return false;
  };
  const order: { key: string; steps: StepKey[] }[] = [
    { key: "guard", steps: ["guard"] },
    { key: "classify", steps: ["classify"] },
    { key: "plan", steps: ["plan"] },
    ...COLUMNS.map((agents, index) => ({ key: `specialists-${index}`, steps: agents as StepKey[] })),
    { key: "draft", steps: ["draft"] },
    { key: "verify", steps: ["verify"] },
    { key: "triggers", steps: ["triggers"] },
    { key: "summary", steps: ["summary"] },
    { key: "critique", steps: ["critique"] },
  ];
  // The steps at work now: everything unfinished in the first stage that is not done.
  // Two specialists of one stage are both at work, which is how "together" looks live.
  let working: string | null = null;
  if (running) {
    working = order.find((stage) => stage.steps.some((key) => !done.has(key) && !skipped(key)))?.key ?? null;
  }
  return order.map((stage) => {
    const ran = stage.steps.filter((key) => !skipped(key));
    return {
      key: stage.key,
      together: planned !== null && ran.length > 1 && planned.some((agents) => ran.every((key) => agents.includes(key as Specialist))),
      nodes: stage.steps.map((key) => {
        const finished = done.get(key);
        let state: NodeState = "waiting";
        if (finished) state = refused && key === "guard" ? "stopped" : "done";
        else if (skipped(key)) state = "skipped";
        else if (stage.key === working) state = "active";
        return {
          key,
          ...STEPS[key],
          state,
          tone: finished ? (finished.tone ?? "code") : null,
          note: finished?.note ?? null,
          ms: finished?.ms ?? null,
        };
      }),
    };
  });
}

const STATE_WORDS: Record<NodeState, string> = {
  done: "done",
  active: "working",
  waiting: "waiting",
  skipped: "not needed",
  stopped: "stopped here",
};
const TONE_WORDS: Record<NodeTone, string> = {
  code: "Settled by code.",
  model: "Settled by GPT-5 Mini.",
  warn: "This is where the question left the usual path.",
  bad: "Stopped here: nothing after it ran.",
};
const STATE_ICONS: Partial<Record<NodeState, IconName>> = { done: "check", skipped: "minus", stopped: "block" };

function noteOf(node: NodeView, idle: boolean): string {
  if (idle) return node.hint; // no question yet: say what the step does
  if (node.state === "skipped") return "not needed";
  if (node.state === "active") return "working…";
  const time = node.ms != null && node.ms >= 50 ? `${(node.ms / 1000).toFixed(1)} s` : null;
  return [node.note, time].filter(Boolean).join(", ");
}

/** The run in two rows: the plan and the specialists, then the answer and its checks. */
const PHASES = [
  { title: "Plan and gather", from: 0, to: 5 },
  { title: "Write and check", from: 5, to: 10 },
];

/* The wires between two stages, drawn in a box as wide as the gap between them. A row
   with a pair is two nodes and a gap high; the sizes are the stylesheet's (run.css). */
const NODE_H = 58;
const PAIR_GAP = 10;
const WIRE_W = 34;

function wireOf(state: NodeState): string {
  return `run__wire run__wire--${state}`;
}

/** From one stage to the next. Two specialists report to the supervisor before the
    next two go out: their wires meet at a point, then part again. */
function Wires({ from, to, tall }: { from: StageView; to: StageView; tall: boolean }) {
  const height = tall ? NODE_H * 2 + PAIR_GAP : NODE_H;
  const middle = height / 2;
  const at = (stage: StageView, index: number) =>
    stage.nodes.length === 1 ? middle : index === 0 ? NODE_H / 2 : height - NODE_H / 2;
  const half = WIRE_W / 2;
  const hub = from.nodes.length > 1;
  return (
    <svg className="run__wires" viewBox={`0 0 ${WIRE_W} ${height}`} width={WIRE_W} height={height} aria-hidden="true">
      {hub
        ? from.nodes.map((node, index) => (
            <path
              key={`in-${node.key}`}
              className={wireOf(node.state === "done" ? "done" : node.state === "skipped" ? "skipped" : "waiting")}
              d={`M0 ${at(from, index)} C${half * 0.7} ${at(from, index)} ${half * 0.6} ${middle} ${half} ${middle}`}
            />
          ))
        : null}
      {to.nodes.map((node, index) => {
        const y = at(to, index);
        const start = hub ? half : 0;
        const bend = (WIRE_W - start) * 0.5 + start;
        const d = y === middle ? `M${start} ${middle} H${WIRE_W}` : `M${start} ${middle} C${bend} ${middle} ${bend} ${y} ${WIRE_W} ${y}`;
        return <path key={`out-${node.key}`} className={wireOf(node.state)} d={d} />;
      })}
      {hub && <circle className="run__hub" cx={half} cy={middle} r={2.5} />}
    </svg>
  );
}

/**
 * A question's path through FRIIS, lit as the run goes: the guard, the planner, the
 * supervisor's plan and the specialists it sent out (two in a column ran at the same
 * time); then the draft and its checks, and the summary with its critique.
 *
 * A finished step is blue where code settled it and violet where GPT-5 Mini did. The
 * arrow keys move between steps; a step in focus or under the pointer says what it does.
 */
export function Pipeline({
  events,
  running,
  times,
}: {
  events: QueryEvent[];
  running: boolean;
  times?: number[];
}) {
  const stages = runStages(events, running, times);
  const idle = events.length === 0 && !running;
  const base = useId();
  const [here, setHere] = useState<StepKey>("guard"); // the one step the Tab key stops at
  const [shown, setShown] = useState<StepKey | null>(null);

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (step == null) return;
    const nodes = [...event.currentTarget.querySelectorAll<HTMLElement>(".run__node")];
    const at = nodes.indexOf(document.activeElement as HTMLElement);
    if (at < 0) return;
    event.preventDefault();
    nodes[(at + step + nodes.length) % nodes.length]?.focus();
  }

  return (
    <div
      className={`run${idle ? " run--idle" : ""}${running ? " run--live" : ""}`}
      role="group"
      aria-label="Agent pipeline"
      onKeyDown={onKey}
    >
      {PHASES.map((phase) => {
        const row = stages.slice(phase.from, phase.to);
        const tall = row.some((stage) => stage.nodes.length > 1);
        return (
          <div key={phase.title} className="run__phase">
            <p className="run__title">{phase.title}</p>
            <ol className={`run__row${tall ? " run__row--tall" : ""}`} aria-label={phase.title}>
              {row.map((stage, index) => (
                <li
                  key={stage.key}
                  className={`run__stage${stage.nodes.length > 1 ? " run__stage--pair" : ""}`}
                  style={{ "--i": phase.from + index } as CSSProperties}
                >
                  {index > 0 && <Wires from={row[index - 1]!} to={stage} tall={tall} />}
                  {stage.nodes.map((node) => (
                    <div
                      key={node.key}
                      className={`run__node run__node--${node.state}${node.tone ? ` run__node--${node.tone}` : ""}`}
                      role="group"
                      aria-label={`${node.id} ${node.label}: ${STATE_WORDS[node.state]}`}
                      aria-describedby={shown === node.key ? `${base}-tip` : undefined}
                      tabIndex={here === node.key ? 0 : -1}
                      onFocus={() => {
                        setHere(node.key);
                        setShown(node.key);
                      }}
                      onBlur={() => setShown(null)}
                      onPointerEnter={() => setShown(node.key)}
                      onPointerLeave={() => setShown(null)}
                    >
                      <span className="run__ring" aria-hidden="true">
                        {STATE_ICONS[node.state] && <Icon name={STATE_ICONS[node.state]!} size={13} />}
                      </span>
                      <span className="run__text">
                        <span className="run__name">
                          <span className="run__id">{node.id}</span> {node.label}
                        </span>
                        <span className="run__note">{noteOf(node, idle)}</span>
                      </span>
                      {node.asks && (
                        <span className="run__asks" aria-hidden="true">
                          <Icon name="spark" size={12} />
                        </span>
                      )}
                      {shown === node.key && (
                        <span className="run__tip" role="tooltip" id={`${base}-tip`}>
                          <span className="run__tip-what">{node.what}.</span>
                          {node.asks && <span className="run__tip-asks">Asks GPT-5 Mini.</span>}
                          {node.tone && node.state !== "skipped" && (
                            <span className="run__tip-tone">{TONE_WORDS[node.tone]}</span>
                          )}
                        </span>
                      )}
                    </div>
                  ))}
                  {stage.together && <span className="run__together">at the same time</span>}
                </li>
              ))}
            </ol>
          </div>
        );
      })}
      <p className="run__key" aria-hidden="true">
        <span className="run__key-code">Settled by code</span>
        <span className="run__key-model">Settled by GPT-5 Mini</span>
        <span className="run__key-asks">
          <Icon name="spark" size={12} /> asks GPT-5 Mini
        </span>
      </p>
    </div>
  );
}
