import type { QueryEvent } from "../api/types";
import { ROUTE_LABELS } from "../roles";

const FOUND: Record<string, string> = {
  A3: "policy clauses found",
  A4: "rows read from the database",
  A5: "risk findings",
  A6: "compliance findings",
};

const VERDICTS: Record<string, string> = {
  pass: "the draft passed its checks",
  fixable: "the draft was sent back once",
  escalate: "the draft did not pass, so it is not released",
};

const CRITIQUES: Record<string, string> = {
  pass: "passed its check",
  revise: "sent back to be rewritten once",
  dropped: "dropped: the answer goes out without one",
};

const DECIDED_BY: Record<string, string> = {
  rule: "a routing rule decided",
  model: "the language model decided",
  stand_in: "the offline stand-in decided, with no model asked",
  guardrail: "the input guardrail decided",
  access: "the access rule decided: not the caller's portfolio",
  fail_closed: "nothing could route it",
};

/** Who did a step: the agent's number, or the code that ran before any agent. */
export function actor(event: QueryEvent): string {
  switch (event.type) {
    case "routed":
      return event.route === "refused" ? "Guard" : "A2";
    case "planned":
    case "drafted":
    case "summarised":
      return "A1";
    case "evidence":
      return event.agent;
    case "verified":
    case "critiqued":
      return "A8";
    case "escalated":
      return "A7";
    default:
      return "FRIIS";
  }
}

/** One step of the run in plain words. */
export function describe(event: QueryEvent): string {
  switch (event.type) {
    case "received":
      return "Question received";
    case "routed":
      return event.route === "refused"
        ? "Refused before any agent ran"
        : `Reading: ${ROUTE_LABELS[event.route].toLowerCase()}`;
    case "planned":
      return event.stages.length === 0
        ? "Plan: no specialist is needed"
        : `Plan: ${event.stages.map((stage) => stage.join(" with ")).join(", then ")}`;
    case "evidence":
      return `${event.items} ${FOUND[event.agent] ?? "items found"}`;
    case "drafted":
      return event.attempt > 1 ? `Answer redrafted (attempt ${event.attempt})` : "Answer drafted";
    case "verified":
      return `Checked: ${VERDICTS[event.verdict] ?? event.verdict}`;
    case "escalated":
      return `Sent to ${event.assigned_to}`;
    case "released":
      return "The checked answer was sent; a summary follows";
    case "summarised":
      return event.attempt > 1 ? "Summary rewritten" : "Summary written";
    case "critiqued":
      return `Summary ${CRITIQUES[event.verdict]}`;
    case "answered":
      return "Reply ready";
    case "failed":
      return "The run stopped";
  }
}

/** What a step adds beyond its one line: who chose the route, which triggers fired. */
function detail(event: QueryEvent): string | null {
  if (event.type === "routed") return DECIDED_BY[event.decided_by] ?? null;
  if (event.type === "planned" && event.proposed) {
    return event.proposed.length > 0 ? `GPT-5 Mini proposed ${event.proposed.join(", ")}` : "GPT-5 Mini proposed none";
  }
  if (event.type === "critiqued") {
    const by = event.checked_by === "model" ? "code, then GPT-5 Mini" : "code";
    return event.problems > 0 ? `${by}; ${event.problems} problem${event.problems === 1 ? "" : "s"}` : by;
  }
  if (event.type === "verified") return `confidence ${event.confidence.toFixed(2)}`;
  if (event.type === "escalated") return event.triggers.join(", ");
  return null;
}

/** Whether GPT-5 Mini settled the step, as far as the stream says. */
function byModel(event: QueryEvent): boolean {
  if (event.type === "routed") return event.decided_by === "model";
  if (event.type === "critiqued") return event.checked_by === "model";
  return event.type === "summarised";
}

/**
 * The routing slip: every step a question took through FRIIS's agents, in order, each
 * signed by the agent that did it. It builds while the question runs and stays with
 * the answer, so a reader can see how the answer was reached, not only what it says.
 * With `times`, each step says when it arrived, in seconds from sending.
 */
export function RunSlip({
  events,
  running,
  times,
}: {
  events: QueryEvent[];
  running: boolean;
  times?: number[];
}) {
  return (
    <ol className="slip" aria-label="How FRIIS got here" aria-live="polite">
      {events.map((event, index) => (
        <li
          key={event.seq}
          className={`slip__step slip__step--${event.type}${byModel(event) ? " slip__step--model" : ""}`}
        >
          <span className="slip__actor">{actor(event)}</span>
          <span className="slip__what">
            {describe(event)}
            {detail(event) && <span className="quiet"> ({detail(event)})</span>}
          </span>
          {times?.[index] != null && (
            <span className="slip__at" aria-hidden="true">
              {(times[index]! / 1000).toFixed(1)} s
            </span>
          )}
        </li>
      ))}
      {running && (
        <li className="slip__step slip__step--waiting">
          <span className="slip__actor" aria-hidden="true">
            …
          </span>
          <span className="slip__what">Working…</span>
        </li>
      )}
    </ol>
  );
}
