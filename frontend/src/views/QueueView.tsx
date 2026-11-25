import { useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { DecisionRequest, EscalationTicket, Role } from "../api/types";
import { TicketDetail } from "../components/TicketDetail";
import { REVIEWERS, ROLES } from "../roles";

/** The tickets waiting for a person, and one ticket's packet with the decision form. */
export function QueueView({ api, role }: { api: Api; role: Role }) {
  const reviewer = REVIEWERS.has(role);
  const [tickets, setTickets] = useState<EscalationTicket[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);

  useEffect(() => {
    if (!reviewer) return;
    let current = true; // a reply for an earlier role is dropped
    api.listTickets(role).then(
      (found) => {
        if (!current) return;
        setTickets(found);
        setProblem(null);
      },
      (caught: unknown) => {
        if (!current) return;
        setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("The queue did not load", null));
      },
    );
    return () => {
      current = false;
    };
  }, [api, role, reviewer]);

  if (!reviewer) {
    return (
      <div className="view">
        <h1>Sign-off queue</h1>
        <p className="lede">
          Only a risk manager, a compliance officer or the chief investment officer can open and
          decide tickets. You are asking as a {ROLES.find((r) => r.value === role)?.label.toLowerCase() ?? role}, so
          the queue stays closed; the API refuses it too.
        </p>
      </div>
    );
  }

  const open = tickets?.find((ticket) => ticket.ticket_id === selected) ?? null;

  async function decide(ticket: EscalationTicket, decision: DecisionRequest) {
    const decided = await api.decide(role, ticket.ticket_id, decision);
    setTickets((current) => current?.map((t) => (t.ticket_id === decided.ticket_id ? decided : t)) ?? null);
  }

  return (
    <div className="view">
      <h1>Sign-off queue</h1>
      <p className="lede">
        Questions FRIIS would not answer alone. Each ticket holds what a reviewer needs to decide.
      </p>
      {problem && (
        <div className="problem" role="alert">
          <strong>{problem.title}.</strong> {problem.detail}
        </div>
      )}
      {tickets === null && !problem && <p className="quiet">Loading the queue…</p>}
      {tickets?.length === 0 && <p>No tickets. Nothing is waiting for a decision.</p>}

      {tickets && tickets.length > 0 && (
        <div className="queue">
          <ul className="queue__list" aria-label="Tickets">
            {tickets.map((ticket) => (
              <li key={ticket.ticket_id}>
                <button
                  type="button"
                  className={`queue__item queue__item--${ticket.status}`}
                  aria-current={ticket.ticket_id === selected}
                  onClick={() => setSelected(ticket.ticket_id)}
                >
                  <span className="queue__question">
                    {(ticket.context as { question?: string }).question ?? ticket.ticket_id}
                  </span>
                  <span className="quiet">
                    {ticket.status === "pending" ? "Waiting" : ticket.status === "approved" ? "Approved" : "Rejected"}
                    , {ticket.triggers.join(" ")}, {ticket.assigned_to}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <div className="queue__detail">
            {open ? (
              <TicketDetail key={open.ticket_id} ticket={open} onDecide={(decision) => decide(open, decision)} />
            ) : (
              <p className="quiet">Choose a ticket to read its packet.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
