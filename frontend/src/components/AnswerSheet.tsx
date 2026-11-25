import { readAnswer, type Block } from "../answer";
import type { QueryEvent, QueryResponse, TriggerRule } from "../api/types";
import { ROUTE_LABELS } from "../roles";
import { RunSlip } from "./RunSlip";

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
/** Below this confidence FRIIS hands the question to a person (trigger E9). */
export const CONFIDENCE_FLOOR = 0.7;

interface Props {
  question: string;
  response: QueryResponse;
  /** The meaning of each trigger (E1 to E9), from the API; IDs alone are shown without it. */
  triggers?: TriggerRule[];
  /** The steps of the run, as the stream sent them; the routing slip shows them. */
  events?: QueryEvent[];
  /** Finds this request in the API's logs and traces. */
  requestId?: string | null;
}

/** A source's place in the list, so a quoted clause can point at it: [1], [2], … */
function sourceNumbers(response: QueryResponse): Map<string, number> {
  const numbers = new Map<string, number>();
  for (const citation of response.citations ?? []) {
    const key = `${citation.doc} §${citation.section.replace(/^§/, "")}`;
    if (!numbers.has(key)) numbers.set(key, numbers.size + 1);
  }
  return numbers;
}

/** A table row quoted from a document reads "Column: value; Column: value": its pairs. */
function fields(text: string): [string, string][] | null {
  const pairs = text.split("; ").map((pair): [string, string] | null => {
    const at = pair.indexOf(": ");
    return at > 0 ? [pair.slice(0, at), pair.slice(at + 2)] : null;
  });
  return pairs.length > 1 && pairs.every((pair) => pair !== null) ? (pairs as [string, string][]) : null;
}

/** True when every value in a column is a figure, so the column is set to the right. */
function isFigures(rows: string[][], column: number): boolean {
  return rows.every((row) => /^-?[\d,.]+%?$/.test(row[column] ?? ""));
}

function BlockView({ block, numbers }: { block: Block; numbers: Map<string, number> }) {
  switch (block.kind) {
    case "clause": {
      const number = numbers.get(block.citation);
      const row = fields(block.text);
      return (
        <figure className="clause">
          {row ? (
            <blockquote>
              <dl className="clause__fields">
                {row.map(([name, value]) => (
                  <div key={name}>
                    <dt>{name}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            </blockquote>
          ) : (
            <blockquote>{block.text}</blockquote>
          )}
          <figcaption>
            {block.citation}, {block.title}
            {number != null && (
              <a className="clause__ref" href={`#source-${number}`} aria-label={`Source ${number}`}>
                [{number}]
              </a>
            )}
          </figcaption>
        </figure>
      );
    }
    case "rows":
      return (
        <div className="rows__scroll">
          <table className="rows">
            {block.count && <caption>{block.count}</caption>}
            <thead>
              <tr>
                {block.columns.map((column, index) => (
                  <th key={column} scope="col" className={isFigures(block.rows, index) ? "figure" : undefined}>
                    {column.replaceAll("_", " ")}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, index) => (
                <tr key={index}>
                  {row.map((value, cell) => (
                    <td key={cell} className={isFigures(block.rows, cell) ? "figure" : undefined}>
                      {value}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "handoff":
      return <p className="sheet__handoff">{block.text}</p>;
    case "gap":
      return <p className="sheet__gap">{block.text}</p>;
    case "note":
      return <p className="quiet">{block.text}</p>;
    case "text":
      return <p>{block.text}</p>;
  }
}

/** How sure FRIIS is, against the line below which a person decides instead. */
function Confidence({ value }: { value: number }) {
  const below = value < CONFIDENCE_FLOOR;
  return (
    <div className="meter">
      <div
        className={`meter__track${below ? " meter__track--below" : ""}`}
        role="meter"
        aria-label="Confidence"
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={value}
      >
        <span className="meter__fill" style={{ width: `${Math.round(value * 100)}%` }} />
        <span className="meter__floor" style={{ left: `${CONFIDENCE_FLOOR * 100}%` }} />
      </div>
      <p>
        {value.toFixed(2)} of 1.00
        <span className="quiet">
          {" "}
          {below
            ? `Below ${CONFIDENCE_FLOOR.toFixed(2)}: a person decides.`
            : `At or above ${CONFIDENCE_FLOOR.toFixed(2)}, the line for an answer.`}
        </span>
      </p>
    </div>
  );
}

/** One answer with who decides, what it read, how it got there, and its sources beside it. */
export function AnswerSheet({ question, response, triggers = [], events = [], requestId }: Props) {
  const state = stateOf(response);
  const { escalation } = response;
  const citations = response.citations ?? [];
  const provenance = response.data_provenance ?? [];
  const meaning = new Map(triggers.map((rule) => [rule.id, rule.when]));
  const numbers = sourceNumbers(response);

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
          {readAnswer(response.answer).map((block, index) => (
            <BlockView key={index} block={block} numbers={numbers} />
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

        <aside className="sheet__margin">
          <section aria-label="Sources">
            <h3>Sources</h3>
            {citations.length === 0 && provenance.length === 0 ? (
              <p className="quiet">None: nothing was read for this reply.</p>
            ) : (
              <ol className="sources">
                {[...numbers.entries()].map(([citation, number]) => {
                  const page = citations.find(
                    (c) => `${c.doc} §${c.section.replace(/^§/, "")}` === citation,
                  )?.page;
                  return (
                    <li key={citation} id={`source-${number}`}>
                      {citation}
                      {page != null && <span className="quiet">, page {page}</span>}
                    </li>
                  );
                })}
                {provenance.map((source, index) => (
                  <li key={`${source.table}-${index}`}>
                    {source.table}
                    <span className="quiet"> (database, read by {source.tool})</span>
                  </li>
                ))}
              </ol>
            )}
          </section>

          <dl className="sheet__facts">
            <div>
              <dt>What FRIIS read</dt>
              <dd>{ROUTE_LABELS[response.route]}</dd>
            </div>
            {response.risk_level && (
              <div>
                <dt>Risk level</dt>
                <dd className={`risk risk--${response.risk_level}`}>{response.risk_level}</dd>
              </div>
            )}
            <div>
              <dt>Confidence</dt>
              <dd>
                <Confidence value={response.confidence} />
              </dd>
            </div>
          </dl>

          {events.length > 0 && (
            <section>
              <h3>How FRIIS got here</h3>
              <RunSlip events={events} running={false} />
            </section>
          )}
          {requestId && (
            <p className="quiet sheet__trace">
              Request ID, to find this run in the logs and traces:{" "}
              <span className="address">{requestId}</span>
            </p>
          )}
        </aside>
      </div>
    </article>
  );
}
