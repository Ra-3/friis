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

/** The steps FRIIS has taken so far, in order, while a question runs. */
export function ProgressTrail({ events, running }: { events: QueryEvent[]; running: boolean }) {
  return (
    <ol className="trail" aria-label="Progress" aria-live="polite">
      {events.map((event) => (
        <li key={event.seq}>{describe(event)}</li>
      ))}
      {running && <li className="trail__waiting">Working…</li>}
    </ol>
  );
}
