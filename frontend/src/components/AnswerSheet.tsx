import { useState } from "react";

import { readAnswer, type Block } from "../answer";
import type { QueryEvent, QueryResponse, Summary, TriggerRule } from "../api/types";
import { ROUTE_LABELS } from "../roles";
import { Icon, type IconName } from "./Icon";
import { Pipeline } from "./Pipeline";
import { RunSlip } from "./RunSlip";
import { Tabs, type Tab } from "./Tabs";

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
const STATE_ICONS: Record<State, IconName> = { answered: "check", person: "person", refused: "block" };
const DECIDED_BY: Record<string, string> = {
  rule: "Route chosen by a rule",
  model: "Route chosen by GPT-5 Mini",
  guardrail: "Stopped by the input guardrail",
  fail_closed: "Nothing could route it",
};
/** Below this confidence FRIIS hands the question to a person (trigger E9). */
export const CONFIDENCE_FLOOR = 0.7;

type TabId = "answer" | "sources" | "trace";

interface Props {
  question: string;
  response: QueryResponse;
  /** The meaning of each trigger (E1 to E9), from the API; IDs alone are shown without it. */
  triggers?: TriggerRule[];
  /** The steps of the run, as the stream sent them, and when each arrived. */
  events?: QueryEvent[];
  times?: number[];
  /** Finds this request in the API's logs and traces. */
  requestId?: string | null;
  /** Reviewers can open the request in the operations dashboard. */
  reviewer?: boolean;
  /** The checked answer is out and its summary is still being written. */
  pending?: boolean;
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

const FIGURE = /^-?[\d,.]+%?$/;

/** A number for sorting ("1,250.5" or "8%"), or null when the cell is text. */
function figure(cell: string): number | null {
  return FIGURE.test(cell) ? Number(cell.replace(/[,%]/g, "")) : null;
}

/** Database rows as a table. A column heading sorts by that column; again reverses it. */
function Rows({ block }: { block: Extract<Block, { kind: "rows" }> }) {
  const [sort, setSort] = useState<{ column: number; down: boolean } | null>(null);
  const numeric = block.columns.map((_, column) =>
    block.rows.every((row) => figure(row[column] ?? "") !== null),
  );
  const rows = sort
    ? [...block.rows].sort((a, b) => {
        const [x, y] = [a[sort.column] ?? "", b[sort.column] ?? ""];
        const order = numeric[sort.column]
          ? (figure(x) ?? 0) - (figure(y) ?? 0)
          : x.localeCompare(y);
        return sort.down ? -order : order;
      })
    : block.rows;

  return (
    <div className="rows__scroll">
      <table className="rows">
        {block.count && <caption>{block.count}</caption>}
        <thead>
          <tr>
            {block.columns.map((column, index) => (
              <th
                key={column}
                scope="col"
                className={numeric[index] ? "figure" : undefined}
                aria-sort={
                  sort?.column === index ? (sort.down ? "descending" : "ascending") : undefined
                }
              >
                <button
                  type="button"
                  className="rows__sort"
                  onClick={() =>
                    setSort((now) => ({ column: index, down: now?.column === index && !now.down }))
                  }
                >
                  {column.replaceAll("_", " ")}
                  <span aria-hidden="true">
                    {sort?.column === index ? (sort.down ? " ↓" : " ↑") : ""}
                  </span>
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {row.map((value, cell) => (
                <td key={cell} className={numeric[cell] ? "figure" : undefined}>
                  {value}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function BlockView({
  block,
  numbers,
  onSource,
}: {
  block: Block;
  numbers: Map<string, number>;
  onSource: (number: number) => void;
}) {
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
              <button
                type="button"
                className="clause__ref"
                aria-label={`Source ${number}`}
                onClick={() => onSource(number)}
              >
                [{number}]
              </button>
            )}
          </figcaption>
        </figure>
      );
    }
    case "rows":
      return <Rows block={block} />;
    case "handoff":
      return <p className="answer__handoff">{block.text}</p>;
    case "gap":
      return <p className="answer__gap">{block.text}</p>;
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
    <div className="meter" title={`A person decides below ${CONFIDENCE_FLOOR.toFixed(2)}`}>
      <span className="meter__label">Confidence</span>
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
      <span className="meter__value">{value.toFixed(2)}</span>
    </div>
  );
}

function copy(text: string) {
  void navigator.clipboard?.writeText(text);
}

/**
 * The summary above the evidence: FRIIS's own words, where everything beneath it is
 * quoted. Each sentence points at the numbered sources it rests on. While it is being
 * written the evidence is already shown; if its check did not pass, the card says so.
 */
function SummaryBlock({
  summary,
  pending,
  dropped,
  numbers,
  onSource,
}: {
  summary: Summary | null | undefined;
  pending: boolean;
  dropped: boolean;
  numbers: Map<string, number>;
  onSource: (number: number) => void;
}) {
  if (summary) {
    return (
      <section className="summary" aria-label="Summary">
        <p className="summary__text">
          {summary.sentences.map((sentence, index) => (
            <span key={index}>
              {sentence.text}
              {sentence.sources.map((source) => {
                const number = numbers.get(source);
                return number != null ? (
                  <button
                    key={source}
                    type="button"
                    className="clause__ref"
                    aria-label={`Source ${number}`}
                    title={source}
                    onClick={() => onSource(number)}
                  >
                    [{number}]
                  </button>
                ) : (
                  <span key={source} className="summary__data" title={source}>
                    data
                  </span>
                );
              })}{" "}
            </span>
          ))}
        </p>
        <p className="summary__by">
          Summary written by GPT-5 Mini from the evidence below, and checked against it.
        </p>
      </section>
    );
  }
  if (pending) {
    return (
      <section className="summary summary--pending" aria-label="Summary" aria-busy="true">
        <span className="summary__line" />
        <span className="summary__line summary__line--short" />
        <p className="summary__by">The evidence is checked. A summary of it is being written…</p>
      </section>
    );
  }
  if (dropped) {
    return (
      <p className="summary__none">
        No summary: the one written did not pass its check, so the evidence stands alone.
      </p>
    );
  }
  return null;
}

/** One answer: who decides, the pipeline it went through, and tabs for the answer,
    its numbered sources and the trace of the run. */
export function AnswerSheet({
  question,
  response,
  triggers = [],
  events = [],
  times,
  requestId,
  reviewer = false,
  pending = false,
}: Props) {
  const state = stateOf(response);
  const { escalation } = response;
  const citations = response.citations ?? [];
  const provenance = response.data_provenance ?? [];
  const meaning = new Map(triggers.map((rule) => [rule.id, rule.when]));
  const numbers = sourceNumbers(response);
  const [tab, setTab] = useState<TabId>("answer");
  const [lit, setLit] = useState<number | null>(null);
  const routed = events.find((event) => event.type === "routed");
  const below = response.confidence < CONFIDENCE_FLOOR;
  const dropped = events.some((event) => event.type === "critiqued" && event.verdict === "dropped");

  const tabs: Tab<TabId>[] = [
    { id: "answer", label: "Answer" },
    { id: "sources", label: "Sources", count: numbers.size + provenance.length },
    { id: "trace", label: "Trace" },
  ];

  function showSource(number: number) {
    setLit(number);
    setTab("sources");
  }

  return (
    <article className={`card card--${state}`} aria-label={`Answer: ${STATE_TITLES[state]}`}>
      <header className="card__head">
        <span className={`pill pill--${state}`}>
          <Icon name={STATE_ICONS[state]} size={15} />
          {STATE_TITLES[state]}
        </span>
        {state !== "refused" && <span className="chip">{ROUTE_LABELS[response.route]}</span>}
        {routed?.type === "routed" && (
          <span className="chip chip--quiet">{DECIDED_BY[routed.decided_by] ?? routed.decided_by}</span>
        )}
        {response.risk_level && (
          <span className={`chip risk risk--${response.risk_level}`}>Risk: {response.risk_level}</span>
        )}
        {/* A refusal is a rule's decision before any agent runs: there is nothing to be sure of. */}
        {state !== "refused" && <Confidence value={response.confidence} />}
      </header>

      <p className="card__detail">
        {state === "answered" && "Every claim cites its source. FRIIS advises; it approves nothing."}
        {state === "refused" && "FRIIS did not act on this request, and no ticket was opened."}
        {state === "person" && (
          <>
            {escalation.assigned_to ?? "A reviewer"} decides.
            {escalation.ticket_id && (
              <>
                {" "}
                Ticket <span className="mono">{escalation.ticket_id}</span>
              </>
            )}
          </>
        )}{" "}
        {state !== "refused" && (
          <span className="quiet">
            {below
              ? `Confidence is below ${CONFIDENCE_FLOOR.toFixed(2)}: a person decides.`
              : `Confidence is at or above ${CONFIDENCE_FLOOR.toFixed(2)}, the line for an answer.`}
          </span>
        )}
      </p>

      {events.length > 0 && <Pipeline events={events} running={pending} times={times} />}

      <Tabs tabs={tabs} active={tab} onChange={setTab} label={`Answer to: ${question}`}>
        {tab === "answer" && (
          <div className="answer">
            <SummaryBlock
              summary={response.summary}
              pending={pending}
              dropped={dropped}
              numbers={numbers}
              onSource={showSource}
            />
            {(response.summary || pending) && <h3 className="answer__evidence">Evidence</h3>}
            {readAnswer(response.answer).map((block, index) => (
              <BlockView key={index} block={block} numbers={numbers} onSource={showSource} />
            ))}
            {state === "person" && (escalation.triggers ?? []).length > 0 && (
              <div className="answer__why">
                <h3>Why it went to a person</h3>
                <ul>
                  {(escalation.triggers ?? []).map((id) => (
                    <li key={id}>
                      <span className="trigger">{id}</span>
                      {meaning.get(id) ?? "See the escalation policy."}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        {tab === "sources" && (
          <section className="sources" aria-label="Sources">
            {citations.length === 0 && provenance.length === 0 ? (
              <p className="quiet">None: nothing was read for this reply.</p>
            ) : (
              <ol>
                {[...numbers.entries()].map(([citation, number]) => {
                  const page = citations.find(
                    (c) => `${c.doc} §${c.section.replace(/^§/, "")}` === citation,
                  )?.page;
                  return (
                    <li key={citation} className={lit === number ? "sources__lit" : undefined}>
                      <strong>{citation}</strong>
                      <span className="quiet"> Policy document{page != null && `, page ${page}`}</span>
                    </li>
                  );
                })}
                {provenance.map((source, index) => (
                  <li key={`${source.table}-${index}`}>
                    <strong>{source.table}</strong>
                    <span className="quiet"> Database table, read by {source.tool}</span>
                  </li>
                ))}
              </ol>
            )}
            <p className="quiet">What FRIIS read: {ROUTE_LABELS[response.route]}.</p>
          </section>
        )}

        {tab === "trace" && (
          <section className="trace" aria-label="Trace">
            {events.length > 0 ? (
              <RunSlip events={events} running={pending} />
            ) : (
              <p className="quiet">The steps of this run were not recorded.</p>
            )}
            {requestId && (
              <p className="trace__id">
                <span className="quiet">Request ID</span> <span className="mono">{requestId}</span>
                <button type="button" className="icon-button" onClick={() => copy(requestId)}>
                  <Icon name="copy" size={15} />
                  <span>Copy</span>
                </button>
                {reviewer && (
                  <a className="icon-button" href={`#/operations?request=${encodeURIComponent(requestId)}`}>
                    <Icon name="operations" size={15} />
                    <span>Open in Operations</span>
                  </a>
                )}
              </p>
            )}
            <p className="quiet">
              The request ID finds this run in the service's log and, when connected, in Langfuse.
            </p>
          </section>
        )}
      </Tabs>
    </article>
  );
}
