"use client";

import Link from "next/link";
import { type CSSProperties, useState } from "react";

import { readAnswer, type Block } from "../answer";
import type { Citation, QueryEvent, QueryResponse, Summary, TriggerRule } from "../api/types";
import { ROUTE_LABELS } from "../roles";
import { fromUpload } from "../screening";
import { useToast } from "../ui/Toasts";
import { Figures } from "./Figures";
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
  // No model key is set: the keyword stand-in gave the label. It is code, not the model.
  stand_in: "Route chosen by the offline stand-in",
  guardrail: "Stopped by the input guardrail",
  // The question names a portfolio the caller does not manage (Task 44).
  access: "Stopped by the access rule",
  fail_closed: "Nothing could route it",
};
/** Below this confidence FRIIS hands the question to a person (trigger E9). */
const CONFIDENCE_FLOOR = 0.7;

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
  /** Reviewers can open the request in the operations dashboard, and the ticket in the queue. */
  reviewer?: boolean;
  /** The checked answer is out and its summary is still being written. */
  pending?: boolean;
}

/** A source's place in the list, so a quoted clause can point at it: [1], [2], … */
function sourceNumbers(response: QueryResponse): Map<string, number> {
  const numbers = new Map<string, number>();
  for (const citation of response.citations ?? []) {
    const key = keyOf(citation);
    if (!numbers.has(key)) numbers.set(key, numbers.size + 1);
  }
  return numbers;
}

/** A citation as a clause is quoted under it: "FRIIS-DOC-001 §2". */
function keyOf(citation: Citation): string {
  return `${citation.doc} §${citation.section.replace(/^§/, "")}`;
}

const SEARCHES: Record<string, string> = { vector: "the vector search", keyword: "the keyword search" };

/** How a passage was found, in a sentence (ADR-018); null for a clause a tool applied,
    which was not searched for. */
function foundBy(citation: Citation | undefined): string | null {
  const how = citation?.found_by ?? [];
  if (how.includes("cited")) return "Named by a rule for this question";
  const searches = how.map((name) => SEARCHES[name]).filter(Boolean);
  return searches.length > 0 ? `Found by ${searches.join(" and ")}` : null;
}

/** A table row quoted from a document reads "Column: value; Column: value": its pairs.
    A value may hold a semicolon of its own ("Breach Action: Rebalance; risk review"):
    a part with no column name belongs to the value before it. */
function fields(text: string): [string, string][] | null {
  const pairs: [string, string][] = [];
  for (const part of text.split("; ")) {
    const at = part.indexOf(": ");
    const before = pairs.at(-1);
    if (at > 0) pairs.push([part.slice(0, at), part.slice(at + 2)]);
    else if (before) before[1] += `; ${part}`;
    else return null; // it does not start with a column: it is a sentence
  }
  return pairs.length > 1 ? pairs : null;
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

/** What points at a source: where it is opened from, and which one the pointer is on,
    so a sentence and the clause it rests on light up together. */
interface Pointing {
  hot: number | null;
  onHot: (number: number | null) => void;
  onSource: (number: number) => void;
}

/** A source's number. Under the pointer or in focus it lights the clause it stands
    for; chosen, it opens that source in the Sources tab. */
function Ref({ number, title, pointing }: { number: number; title?: string; pointing: Pointing }) {
  return (
    <button
      type="button"
      className={`ref${pointing.hot === number ? " ref--hot" : ""}`}
      aria-label={`Source ${number}`}
      title={title}
      onClick={() => pointing.onSource(number)}
      onPointerEnter={() => pointing.onHot(number)}
      onPointerLeave={() => pointing.onHot(null)}
      onFocus={() => pointing.onHot(number)}
      onBlur={() => pointing.onHot(null)}
    >
      {number}
    </button>
  );
}

function BlockView({
  block,
  numbers,
  pointing,
  uploaded,
}: {
  block: Block;
  numbers: Map<string, number>;
  pointing: Pointing;
  /** The citations of uploaded documents: a clause from one is marked where it is quoted. */
  uploaded: Set<string>;
}) {
  switch (block.kind) {
    case "clause": {
      const number = numbers.get(block.citation);
      const row = fields(block.text);
      return (
        <figure
          className={`clause${number != null && pointing.hot === number ? " clause--hot" : ""}`}
          onPointerEnter={() => number != null && pointing.onHot(number)}
          onPointerLeave={() => pointing.onHot(null)}
        >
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
            {uploaded.has(block.citation) && (
              <span className="chip chip--upload" title="From an uploaded document, not one that ships with FRIIS">
                Uploaded
              </span>
            )}
            {number != null && <Ref number={number} pointing={pointing} />}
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
      return <p className="answer__note">{block.text}</p>;
    case "text":
      return <p>{block.text}</p>;
  }
}

/** The dial's arc is three quarters of a circle, drawn clockwise from the lower left. */
const SWEEP = 0.75;

/** How sure FRIIS is, against the line below which a person decides instead. */
function Confidence({ value }: { value: number }) {
  const below = value < CONFIDENCE_FLOOR;
  // Where the floor's tick sits on the arc, as a point on the circle.
  const angle = (135 + 360 * SWEEP * CONFIDENCE_FLOOR) * (Math.PI / 180);
  const tick = (radius: number) => `${32 + radius * Math.cos(angle)} ${32 + radius * Math.sin(angle)}`;
  return (
    <div className={`dial${below ? " dial--below" : ""}`} title={`A person decides below ${CONFIDENCE_FLOOR.toFixed(2)}`}>
      <svg
        viewBox="0 0 64 64"
        width="64"
        height="64"
        role="meter"
        aria-label="Confidence"
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={value}
      >
        <circle className="dial__track" cx="32" cy="32" r="26" pathLength="100" strokeDasharray={`${SWEEP * 100} 100`} />
        <circle
          className="dial__fill"
          cx="32"
          cy="32"
          r="26"
          pathLength="100"
          strokeDasharray={`${Math.max(value, 0.01) * SWEEP * 100} 100`}
        />
        <path className="dial__floor" d={`M${tick(21)} L${tick(31)}`} />
      </svg>
      <span className="dial__value">{value.toFixed(2)}</span>
      <span className="dial__label">Confidence</span>
    </div>
  );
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
  pointing,
}: {
  summary: Summary | null | undefined;
  pending: boolean;
  dropped: boolean;
  numbers: Map<string, number>;
  pointing: Pointing;
}) {
  if (summary) {
    return (
      <section className="summary" aria-label="Summary">
        <p className="summary__text">
          {summary.sentences.map((sentence, index) => (
            <span key={index} className="summary__sentence" style={{ "--i": index } as CSSProperties}>
              {sentence.text}
              {sentence.sources.map((source) => {
                const number = numbers.get(source);
                return number != null ? (
                  <Ref key={source} number={number} title={source} pointing={pointing} />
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
          <Icon name="spark" size={14} />
          {summary.sentences.some((sentence) => sentence.sources.some(fromUpload))
            ? // The answer quotes an uploaded document beside FRIIS's own (ADR-019).
              "Comparison written by GPT-5 Mini: what FRIIS's own policies state beside what an uploaded document states, checked against the evidence below. FRIIS takes no limit from an upload."
            : "Summary written by GPT-5 Mini from the evidence below, and checked against it."}
        </p>
      </section>
    );
  }
  if (pending) {
    return (
      <section className="summary summary--pending" aria-label="Summary" aria-busy="true">
        <span className="skeleton" />
        <span className="skeleton skeleton--short" />
        <p className="summary__by">
          <Icon name="spark" size={14} />
          The evidence is checked. A summary of it is being written…
        </p>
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
  const toast = useToast();
  const state = stateOf(response);
  const { escalation } = response;
  const citations = response.citations ?? [];
  const provenance = response.data_provenance ?? [];
  const figures = response.figures ?? [];
  const meaning = new Map(triggers.map((rule) => [rule.id, rule.when]));
  const numbers = sourceNumbers(response);
  // Each source by its citation: where it is from, and how it was found (ADR-018).
  const cited = new Map<string, Citation>();
  for (const citation of citations) if (!cited.has(keyOf(citation))) cited.set(keyOf(citation), citation);
  const uploaded = new Set([...cited].filter(([, source]) => source.uploaded).map(([key]) => key));
  const [tab, setTab] = useState<TabId>("answer");
  const [lit, setLit] = useState<number | null>(null); // the source last opened
  const [hot, setHot] = useState<number | null>(null); // the source under the pointer
  const routed = events.find((event) => event.type === "routed");
  const below = response.confidence < CONFIDENCE_FLOOR;
  const dropped = events.some((event) => event.type === "critiqued" && event.verdict === "dropped");

  const tabs: Tab<TabId>[] = [
    { id: "answer", label: "Answer" },
    { id: "sources", label: "Sources", count: numbers.size + provenance.length },
    { id: "trace", label: "Trace" },
  ];
  const pointing: Pointing = {
    hot,
    onHot: setHot,
    onSource: (number) => {
      setLit(number);
      setTab("sources");
    },
  };

  function copy(text: string) {
    void navigator.clipboard?.writeText(text);
    toast("Request ID copied", "ok");
  }

  return (
    <article className={`answer answer--${state}`} aria-label={`Answer: ${STATE_TITLES[state]}`}>
      <header className="answer__head">
        <div className="answer__marks">
          <span className={`verdict verdict--${state}`}>
            <Icon name={STATE_ICONS[state]} size={15} />
            {STATE_TITLES[state]}
          </span>
          {state !== "refused" && <span className="chip">{ROUTE_LABELS[response.route]}</span>}
          {routed?.type === "routed" && (
            <span className={`chip ${routed.decided_by === "model" ? "chip--model" : "chip--code"}`}>
              {DECIDED_BY[routed.decided_by] ?? routed.decided_by}
            </span>
          )}
          {response.risk_level && (
            <span className={`chip risk risk--${response.risk_level}`}>Risk: {response.risk_level}</span>
          )}
          {/* Set only when the reader raised it: the measured figures are for minimal. */}
          {response.reasoning && (
            <span className="chip chip--model">
              Reasoning raised:{" "}
              {(["orchestrator", "specialists"] as const)
                .filter((side) => response.reasoning?.[side] && response.reasoning[side] !== "minimal")
                .map((side) => `${side} ${response.reasoning?.[side]}`)
                .join(", ")}
            </span>
          )}
        </div>
        {/* A portfolio manager who has logged in reads their own portfolios only: the
            answer says which, so fewer rows are never mistaken for all of them. */}
        {response.scope && (
          <p className="answer__scope" role="note" aria-label="What this answer was limited to">
            <Icon name="lock" size={14} />
            {response.scope}
          </p>
        )}
        {/* A refusal is a rule's decision before any agent runs: there is nothing to be sure of. */}
        {state !== "refused" && <Confidence value={response.confidence} />}
        <p className="answer__detail">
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
          {state === "person" && reviewer && escalation.ticket_id && (
            <Link className="answer__ticket" href={`/queue/?ticket=${encodeURIComponent(escalation.ticket_id)}`}>
              Open it in the queue
              <Icon name="arrow" size={14} />
            </Link>
          )}
        </p>
      </header>

      {events.length > 0 && <Pipeline events={events} running={pending} times={times} />}

      <Tabs tabs={tabs} active={tab} onChange={setTab} label={`Answer to: ${question}`}>
        {tab === "answer" && (
          <div className="evidence">
            <SummaryBlock
              summary={response.summary}
              pending={pending}
              dropped={dropped}
              numbers={numbers}
              pointing={pointing}
            />
            {/* The same findings, drawn by code: between the model's words and the quoted
                evidence, and under a heading of their own (ADR-017). */}
            <Figures figures={figures} />
            {(response.summary || pending || figures.length > 0) && (
              <h3 className="evidence__title">Evidence</h3>
            )}
            {readAnswer(response.answer).map((block, index) => (
              <div key={index} className="evidence__block rise" style={{ "--i": Math.min(index, 8) } as CSSProperties}>
                <BlockView block={block} numbers={numbers} pointing={pointing} uploaded={uploaded} />
              </div>
            ))}
            {state === "person" && (escalation.triggers ?? []).length > 0 && (
              <div className="why">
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
                  const source = cited.get(citation);
                  const page = source?.page;
                  const found = foundBy(source);
                  // An uploaded document is named: it is not one of those that ship with FRIIS.
                  const kind = source?.uploaded
                    ? `Uploaded document${source.title ? `: ${source.title}` : ""}`
                    : "Policy document";
                  return (
                    <li key={citation} className={lit === number ? "sources__lit" : undefined}>
                      <span className="sources__number" aria-hidden="true">
                        {number}
                      </span>
                      <Icon name="doc" size={16} />
                      <strong>{citation}</strong>
                      <span className="quiet">
                        {" "}
                        {kind}
                        {page != null && `, page ${page}`}
                      </span>
                      {found && <span className="sources__found">{found}</span>}
                    </li>
                  );
                })}
                {provenance.map((source, index) => (
                  <li key={`${source.table}-${index}`}>
                    <span className="sources__number" aria-hidden="true">
                      {numbers.size + index + 1}
                    </span>
                    <Icon name="database" size={16} />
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
              <RunSlip events={events} running={pending} times={times} />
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
                  <Link className="icon-button" href={`/operations/?request=${encodeURIComponent(requestId)}`}>
                    <Icon name="operations" size={15} />
                    <span>Open in Operations</span>
                  </Link>
                )}
              </p>
            )}
            <p className="quiet">
              The request ID finds this run in the service&apos;s log and, when connected, in Langfuse.
            </p>
          </section>
        )}
      </Tabs>
    </article>
  );
}
