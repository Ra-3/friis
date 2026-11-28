"use client";

import { type CSSProperties, type FormEvent, useEffect, useRef, useState } from "react";

import { ApiProblem } from "../api/client";
import type { DecisionRequest, EscalationTicket } from "../api/types";
import { EASE_OUT, m, Overlay, Presence } from "../ui/motion";
import { Icon } from "./Icon";

/** The parts of a ticket's context packet this screen shows (escalation/packet.py). */
interface Packet {
  question?: string;
  conversation?: { speaker: string; text: string }[];
  /** `uploaded`, `document`: a passage of an uploaded document and the file's name (ADR-018). */
  clauses?: {
    citation: string;
    title: string;
    page: number | null;
    text: string;
    uploaded?: boolean;
    document?: string | null;
  }[];
  sql_results?: { template: string; table: string; row_count: number; rows: Record<string, unknown>[] }[];
  risk_tier?: { level: string | null; basis: string };
  confidence?: number;
  reasoning_trace?: ({ step: string } & Record<string, unknown>)[];
  missing?: string[];
  draft?: string;
}

interface Fired {
  id: string;
  why: string;
  goes_to: string;
  source: string;
}

/** Below this confidence FRIIS hands a question to a person (trigger E9). */
const FLOOR = 0.7;

/** "high" reads "High": the tier as a heading. */
function titled(words: string): string {
  return words.slice(0, 1).toUpperCase() + words.slice(1);
}

function fired(packet: Packet): Fired[] {
  const last = packet.reasoning_trace?.at(-1);
  const hits = last?.step === "triggers" ? last.fired : [];
  return Array.isArray(hits) ? hits.filter((hit): hit is Fired => typeof hit === "object" && hit !== null) : [];
}

function stepText(step: { step: string } & Record<string, unknown>): string {
  const details = Object.entries(step)
    .filter(([key, value]) => key !== "step" && key !== "fired" && value !== null)
    .map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`);
  return details.length ? `${step.step} (${details.join(", ")})` : step.step;
}

interface Props {
  ticket: EscalationTicket;
  /** Records the decision; null for a visitor in the protected view, who reads the
      ticket and is offered no decision (the API would refuse one too). */
  onDecide: ((decision: DecisionRequest) => Promise<void>) | null;
}

/** Everything a reviewer needs to decide one ticket, then the decision itself. */
export function TicketDetail({ ticket, onDecide }: Props) {
  const packet = ticket.context as Packet;
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // The decision box is a popup behind the round button at the corner, as the question
  // box is on the Ask screen: closed, so nothing lies over the ticket a reviewer reads.
  const [deciding, setDeciding] = useState(false);
  const noteBox = useRef<HTMLTextAreaElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const reasons = fired(packet);

  useEffect(() => {
    if (deciding) noteBox.current?.focus();
  }, [deciding]);

  function closeBox() {
    setDeciding(false);
    opener.current?.focus();
  }

  async function decide(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (onDecide === null) return; // a protected view has no decision box to send from
    const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const outcome = submitter?.value === "approved" ? "approved" : "rejected";
    setSaving(true);
    setProblem(null);
    try {
      await onDecide({ outcome, note: note.trim() });
    } catch (caught) {
      setProblem(caught instanceof ApiProblem ? caught.message : "The decision was not recorded.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <article className={`ticket ticket--${ticket.status}`} aria-label={`Ticket ${ticket.ticket_id}`}>
      <header className="ticket__head">
        <h2>{packet.question ?? "Question not recorded"}</h2>
        <p className="quiet">
          Sent to {ticket.assigned_to} on {new Date(ticket.created_at).toLocaleString()}. Ticket{" "}
          {ticket.ticket_id}
        </p>
      </header>

      <section className="ticket__part ticket__part--why" style={{ "--i": 0 } as CSSProperties}>
        <h3>Why it was sent to a person</h3>
        {reasons.length > 0 ? (
          <ul>
            {reasons.map((reason) => (
              <li key={reason.id}>
                <span className="trigger">{reason.id}</span>
                {reason.why} <span className="quiet">({reason.source})</span>
              </li>
            ))}
          </ul>
        ) : (
          <p>{ticket.triggers.join(", ")}</p>
        )}
        {(packet.missing ?? []).length > 0 && (
          <p className="ticket__missing">
            Could not be established: {(packet.missing ?? []).join("; ")}.
          </p>
        )}
      </section>

      <section className="ticket__part" style={{ "--i": 1 } as CSSProperties}>
        <h3>The conversation</h3>
        <ol className="ticket__turns">
          {(packet.conversation ?? []).map((turn, index) => (
            <li key={index} className={`ticket__turn ticket__turn--${turn.speaker === "user" ? "asked" : "replied"}`}>
              <span className="quiet">{turn.speaker === "user" ? "Asked" : "FRIIS replied"}</span>
              <Turn text={turn.text} />
            </li>
          ))}
        </ol>
      </section>

      <section className="ticket__part" style={{ "--i": 2 } as CSSProperties}>
        <h3>Policy clauses quoted</h3>
        {(packet.clauses ?? []).length === 0 ? (
          <p className="quiet">None.</p>
        ) : (
          <ul className="ticket__clauses">
            {(packet.clauses ?? []).map((clause, index) => (
              <li key={`${clause.citation}-${index}`}>
                <strong>{clause.citation}</strong>
                {clause.page != null && <span className="quiet">, page {clause.page}</span>}
                {clause.uploaded && (
                  <>
                    {" "}
                    <span className="chip chip--upload" title="From an uploaded document, not one that ships with FRIIS">
                      Uploaded
                    </span>
                    {clause.document && <span className="quiet"> {clause.document}</span>}
                  </>
                )}
                <p>{clause.text}</p>
              </li>
            ))}
          </ul>
        )}
        {(packet.clauses ?? []).some((clause) => clause.uploaded) && (
          // A reviewer decides from this ticket: an upload must not read as a reviewed policy.
          <p className="quiet" role="note">
            A clause marked Uploaded is from a document somebody added, not from the policies that ship with FRIIS.
            FRIIS takes no limit from it: check it before you rely on it.
          </p>
        )}
      </section>

      <section className="ticket__part" style={{ "--i": 3 } as CSSProperties}>
        <h3>Data read</h3>
        {(packet.sql_results ?? []).length === 0 ? (
          <p className="quiet">None.</p>
        ) : (
          (packet.sql_results ?? []).map((result) => <Rows key={result.template} result={result} />)
        )}
      </section>

      <section className="ticket__pair" style={{ "--i": 4 } as CSSProperties}>
        <div className="ticket__part">
          <h3>Risk tier</h3>
          <p>
            <span className="ticket__figure">{titled(packet.risk_tier?.level ?? "Not assessed")}</span>
            <span className="quiet"> ({packet.risk_tier?.basis ?? "no basis recorded"})</span>
          </p>
        </div>
        <div className="ticket__part">
          <h3>Confidence</h3>
          <p>
            <span className="ticket__figure">{packet.confidence?.toFixed(2) ?? "Not recorded"}</span> of 1.00
          </p>
          {packet.confidence != null && (
            <div
              className={`gauge${packet.confidence < FLOOR ? " gauge--below" : ""}`}
              aria-hidden="true"
              title={`A person decides below ${FLOOR.toFixed(2)}`}
            >
              <span style={{ width: `${Math.round(packet.confidence * 100)}%` }} />
              <i style={{ left: `${FLOOR * 100}%` }} />
            </div>
          )}
        </div>
      </section>

      <section className="ticket__part" style={{ "--i": 5 } as CSSProperties}>
        <h3>How FRIIS got here</h3>
        <ol className="ticket__steps">
          {(packet.reasoning_trace ?? []).map((step, index) => (
            <li key={index}>{stepText(step)}</li>
          ))}
        </ol>
      </section>

      {packet.draft && (
        <section className="ticket__part" style={{ "--i": 6 } as CSSProperties}>
          <h3>What FRIIS drafted</h3>
          {packet.draft.split("\n").map((line, index) => (
            <p key={index}>{line}</p>
          ))}
        </section>
      )}

      {ticket.status === "pending" && onDecide === null ? (
        <p className="ticket__next quiet" role="note">
          Protected view: you can read this ticket. Deciding it is for a reviewer with a full role.
        </p>
      ) : ticket.status === "pending" ? (
        <>
          {/* Where the ticket ends, the way to the decision: the box itself is closed, at the corner. */}
          <p className="ticket__next">
            <button type="button" className="link" onClick={() => setDeciding(true)}>
              <Icon name="question" size={18} />
              Give your decision
            </button>
          </p>
          {/* Drawn at the end of the document, like everything else that sits over the window. */}
          <Overlay>
            <div className="asker">
              <Presence>
                {deciding && (
                  <m.div
                    key="box"
                    id="decide-box"
                    className="asker__box"
                    role="dialog"
                    aria-label="Your decision"
                    initial={{ opacity: 0, y: 14, scale: 0.97 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, y: 8, scale: 0.98 }}
                    transition={{ duration: 0.24, ease: EASE_OUT }}
                    onKeyDown={(event) => {
                      if (event.key === "Escape") closeBox();
                    }}
                  >
                    <form className="decision decision--popup" onSubmit={decide}>
                      <h3>Your decision</h3>
                      <label htmlFor="note">Note for the record</label>
                      <textarea
                        ref={noteBox}
                        id="note"
                        rows={3}
                        maxLength={2000}
                        value={note}
                        onChange={(change) => setNote(change.target.value)}
                      />
                      {problem && (
                        <p className="problem" role="alert">
                          {problem}
                        </p>
                      )}
                      <div className="decision__actions">
                        <button type="submit" className="button" value="approved" disabled={saving || note.trim().length < 3}>
                          <Icon name="check" size={16} />
                          Approve
                        </button>
                        <button
                          type="submit"
                          className="button button--no"
                          value="rejected"
                          disabled={saving || note.trim().length < 3}
                        >
                          <Icon name="close" size={16} />
                          Reject
                        </button>
                        <span className="quiet">The decision is final and recorded once.</span>
                      </div>
                    </form>
                  </m.div>
                )}
              </Presence>
              <button
                ref={opener}
                id="decide-open"
                type="button"
                className={`asker__open${deciding ? " asker__open--on" : ""}`}
                aria-expanded={deciding}
                aria-controls={deciding ? "decide-box" : undefined}
                aria-label={deciding ? "Close the decision box" : "Decide this ticket"}
                title={deciding ? "Close" : "Your decision"}
                onClick={() => (deciding ? closeBox() : setDeciding(true))}
              >
                <Icon name={deciding ? "close" : "question"} size={26} />
              </button>
            </div>
          </Overlay>
        </>
      ) : (
        <section className="decision decision--made">
          <h3>Decision</h3>
          {/* The stamp repeats the sentence beside it, for the eye only. */}
          <span className={`stamp stamp--${ticket.status}`} aria-hidden="true">
            {ticket.status === "approved" ? "Approved" : "Rejected"}
          </span>
          <p>
            {ticket.status === "approved" ? "Approved" : "Rejected"} by {ticket.decision?.decided_by.replaceAll("_", " ")}
            {ticket.decision && <> on {new Date(ticket.decision.decided_at).toLocaleString()}</>}.
          </p>
          <p className="decision__note">{ticket.decision?.note}</p>
        </section>
      )}
    </article>
  );
}

const LINES_SHOWN = 2;

/** One turn of the conversation. A long reply (a list of clauses or rows) opens on its
    first lines, so the reviewer sees the whole conversation before any one answer. */
function Turn({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const lines = text.split("\n").filter((line) => line.trim() !== "");
  const shown = open ? lines : lines.slice(0, LINES_SHOWN);
  return (
    <>
      {shown.map((line, index) => (
        <p key={index}>{line}</p>
      ))}
      {lines.length > LINES_SHOWN && (
        <button type="button" className="link" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Show less" : `Show all ${lines.length} lines`}
        </button>
      )}
    </>
  );
}

function Rows({ result }: { result: NonNullable<Packet["sql_results"]>[number] }) {
  const columns = Object.keys(result.rows[0] ?? {});
  return (
    <div className="ticket__rows">
      <p className="quiet">
        <span className="mono">{result.table}</span>: {result.rows.length} of {result.row_count} rows
      </p>
      <div className="rows__scroll">
        <table>
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column} scope="col">
                  {column.replaceAll("_", " ")}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {result.rows.map((row, index) => (
              <tr key={index}>
                {columns.map((column) => (
                  <td key={column}>{String(row[column] ?? "")}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
