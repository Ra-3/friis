import type { QueryEvent, Route, Specialist } from "../api/types";

/** Every step a question can take, in the order the graph runs them. `hint` is what the
    step does, in a few words, for the diagram before any question has run. */
const STEPS = {
  guard: { id: "Code", label: "Guard", hint: "screens the question", what: "Code, not an agent: screens the question for injections and advice requests" },
  classify: { id: "A2", label: "Classify", hint: "labels it, proposes who", what: "Routing rules and GPT-5 Mini label the question and propose the specialists" },
  plan: { id: "A1", label: "Plan", hint: "fixes the plan", what: "The supervisor checks the proposal against the rules and fixes the plan" },
  A3: { id: "A3", label: "Retrieve", hint: "policy documents", what: "Searches the policy documents" },
  A4: { id: "A4", label: "Query data", hint: "portfolio database", what: "Runs allow-listed SQL on the portfolio database" },
  A5: { id: "A5", label: "Assess risk", hint: "tiers and limits", what: "Tiers, limits and approval routes, by code" },
  A6: { id: "A6", label: "Compliance", hint: "regulatory duties", what: "Regulatory duties and compliance flags" },
  draft: { id: "A1", label: "Draft", hint: "renders the evidence", what: "The supervisor renders the answer from the evidence" },
  verify: { id: "A8", label: "Verify", hint: "numbers and sources", what: "Checks every number, source and wording in the draft" },
  triggers: { id: "A7", label: "Escalate", hint: "triggers E1 to E9", what: "Applies the triggers E1 to E9" },
  summary: { id: "A1", label: "Summarise", hint: "two or three sentences", what: "GPT-5 Mini restates the evidence in two or three sentences" },
  critique: { id: "A8", label: "Critique", hint: "checks the summary", what: "Code, then GPT-5 Mini, check the summary against the evidence" },
} as const;

export type StepKey = keyof typeof STEPS;
export type NodeState = "done" | "active" | "waiting" | "skipped" | "stopped";

export interface NodeView {
  key: StepKey;
  id: string;
  label: string;
  hint: string;
  what: string;
  state: NodeState;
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
  fail_closed: "nothing fitted",
  guardrail: "by the guard",
};

/**
 * Where a run stands, from the events the stream has sent so far. `times` holds when
 * each event arrived (milliseconds since the question was sent). A step's time is the
 * wait since the step before it; a specialist's is the wait since its stage went out,
 * so two that ran together both count from the same moment.
 */
export function runStages(events: QueryEvent[], running: boolean, times: number[] = []): StageView[] {
  const done = new Map<StepKey, { note: string | null; ms: number | null }>();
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
        done.set("guard", { note: refused ? "refused" : "passed", ms: null });
        if (!refused) done.set("classify", { note: DECIDED_BY[event.decided_by] ?? null, ms: since(now, last) });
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
        done.set("verify", { note: `${event.verdict}, ${event.confidence.toFixed(2)}`, ms: null });
        break;
      case "escalated":
        done.set("triggers", { note: event.triggers.join(" "), ms: null });
        break;
      case "released":
        released = true;
        done.set("triggers", { note: "no trigger", ms: null });
        break;
      case "summarised":
        summaryTried = true;
        done.set("summary", { note: event.attempt > 1 ? "rewritten" : "written", ms: since(now, last) });
        break;
      case "critiqued": {
        const words = { pass: "passed", revise: "sent back", dropped: "dropped" }[event.verdict];
        if (!summaryTried) done.set("summary", { note: "none written", ms: null });
        done.set("critique", { note: words, ms: since(now, last) });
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
        return { key, ...STEPS[key], state, note: finished?.note ?? null, ms: finished?.ms ?? null };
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

/**
 * A question's path through FRIIS, lit as the run goes: the guard, the planner, the
 * supervisor's plan and the specialists it sent out (two in a column ran at the same
 * time); then the draft and its checks, and the summary with its critique.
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
  return (
    <div className="run" role="group" aria-label="Agent pipeline">
      {PHASES.map((phase) => (
          <div key={phase.title} className="run__phase">
            <p className="run__title">{phase.title}</p>
            <ol className="run__row" aria-label={phase.title}>
              {stages.slice(phase.from, phase.to).map((stage) => (
                <li
                  key={stage.key}
                  className={`run__stage${stage.nodes.length > 1 ? " run__stage--pair" : ""}`}
                >
                  {stage.nodes.map((node) => (
                    <div
                      key={node.key}
                      className={`run__node run__node--${node.state}`}
                      title={node.what}
                      role="group"
                      aria-label={`${node.id} ${node.label}: ${STATE_WORDS[node.state]}`}
                    >
                      <span className="run__mark" aria-hidden="true" />
                      <span className="run__name">
                        <span className="run__id">{node.id}</span> {node.label}
                      </span>
                      <span className="run__note">{noteOf(node, idle)}</span>
                    </div>
                  ))}
                  {stage.together && <span className="run__together">at the same time</span>}
                </li>
              ))}
            </ol>
          </div>
      ))}
    </div>
  );
}
