import type { QueryResponse, TriggerRule } from "../api/types";
import { ROUTE_LABELS } from "../roles";

type State = "answered" | "person" | "refused";

export function stateOf(response: QueryResponse): State {
  if (response.route === "refused") return "refused";
  return response.escalation.required ? "person" : "answered";
}

const STATE_TITLES: Record<State, string> = {
  answered: "Answered by FRIIS",
  person: "With a person",
  refused: "Refused",
};

interface Props {
  question: string;
  response: QueryResponse;
  /** The meaning of each trigger (E1 to E9), from the API; IDs alone are shown without it. */
  triggers?: TriggerRule[];
}

/** One answer with who decides, what it read, and its sources beside it. */
export function AnswerSheet({ question, response, triggers = [] }: Props) {
  const state = stateOf(response);
  const { escalation } = response;
  const citations = response.citations ?? [];
  const provenance = response.data_provenance ?? [];
  const meaning = new Map(triggers.map((rule) => [rule.id, rule.when]));

  return (
    <article className={`sheet sheet--${state}`} aria-label={`Answer: ${STATE_TITLES[state]}`}>
      <header className="sheet__state">
        <p className="sheet__state-title">{STATE_TITLES[state]}</p>
        <p className="sheet__state-detail">
          {state === "answered" && "Every claim below cites its source. FRIIS advises; it approves nothing."}
          {state === "refused" && "FRIIS did not act on this request, and no ticket was opened."}
          {state === "person" && (
            <>
              {escalation.assigned_to ?? "A reviewer"} decides.
              {escalation.ticket_id && (
                <>
                  {" "}
                  Ticket <span className="sheet__ticket">{escalation.ticket_id}</span>
                </>
              )}
            </>
          )}
        </p>
      </header>

      <div className="sheet__body">
        <section className="sheet__answer">
          <h2 className="sheet__question">{question}</h2>
          {response.answer.split("\n").map((line, index) => (
            <p key={index}>{line}</p>
          ))}

          {state === "person" && (escalation.triggers ?? []).length > 0 && (
            <div className="sheet__why">
              <h3>Why it went to a person</h3>
              <ul>
                {(escalation.triggers ?? []).map((id) => (
                  <li key={id}>
                    <span className="sheet__trigger">{id}</span>
                    {meaning.get(id) ?? "See the escalation policy."}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <aside className="sheet__sources" aria-label="Sources">
          <h3>Sources</h3>
          {citations.length === 0 && provenance.length === 0 ? (
            <p className="quiet">None: nothing was read for this reply.</p>
          ) : (
            <ul>
              {citations.map((citation) => (
                <li key={`${citation.doc}-${citation.section}`}>
                  {citation.doc} §{citation.section.replace(/^§/, "")}
                  {citation.page != null && <span className="quiet">, page {citation.page}</span>}
                </li>
              ))}
              {provenance.map((source, index) => (
                <li key={`${source.table}-${index}`}>
                  {source.table}
                  <span className="quiet"> (database, read by {source.tool})</span>
                </li>
              ))}
            </ul>
          )}
          <dl className="sheet__facts">
            <div>
              <dt>What FRIIS read</dt>
              <dd>{ROUTE_LABELS[response.route]}</dd>
            </div>
            {response.risk_level && (
              <div>
                <dt>Risk level</dt>
                <dd>{response.risk_level}</dd>
              </div>
            )}
            <div>
              <dt>Confidence</dt>
              <dd>{response.confidence.toFixed(2)} of 1.00</dd>
            </div>
          </dl>
        </aside>
      </div>
    </article>
  );
}
