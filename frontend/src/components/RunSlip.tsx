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

const DECIDED_BY: Record<string, string> = {
  rule: "a routing rule decided",
  model: "the language model decided",
  guardrail: "the input guardrail decided",
  fail_closed: "nothing could route it",
};

/** Who did a step: the agent's number, or the code that ran before any agent. */
export function actor(event: QueryEvent): string {
  switch (event.type) {
    case "routed":
      return event.route === "refused" ? "Guard" : "A2";
    case "evidence":
      return event.agent;
    case "drafted":
      return "A1";
    case "verified":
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
    case "evidence":
      return `${event.items} ${FOUND[event.agent] ?? "items found"}`;
    case "drafted":
      return event.attempt > 1 ? `Answer redrafted (attempt ${event.attempt})` : "Answer drafted";
    case "verified":
      return `Checked: ${VERDICTS[event.verdict] ?? event.verdict}`;
    case "escalated":
      return `Sent to ${event.assigned_to}`;
    case "answered":
      return "Reply ready";
    case "failed":
      return "The run stopped";
  }
}

/** What a step adds beyond its one line: who chose the route, which triggers fired. */
function detail(event: QueryEvent): string | null {
  if (event.type === "routed") return DECIDED_BY[event.decided_by] ?? null;
  if (event.type === "verified") return `confidence ${event.confidence.toFixed(2)}`;
  if (event.type === "escalated") return event.triggers.join(", ");
  return null;
}

/**
 * The routing slip: every step a question took through FRIIS's agents, in order, each
 * signed by the agent that did it. It builds while the question runs and stays with
 * the answer, so a reader can see how the answer was reached, not only what it says.
 */
export function RunSlip({ events, running }: { events: QueryEvent[]; running: boolean }) {
  return (
    <ol className="slip" aria-label="How FRIIS got here" aria-live="polite">
      {events.map((event) => (
        <li key={event.seq} className={`slip__step slip__step--${event.type}`}>
          <span className="slip__actor">{actor(event)}</span>
          <span className="slip__what">
            {describe(event)}
            {detail(event) && <span className="quiet"> ({detail(event)})</span>}
          </span>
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
