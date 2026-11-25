import { useEffect, useState } from "react";

import { type Api, ApiProblem, LIST_LIMIT } from "../api/client";
import type { DecisionRequest, EscalationTicket, Role } from "../api/types";
import { Icon } from "../components/Icon";
import { TicketDetail } from "../components/TicketDetail";
import { REVIEWERS, ROLES } from "../roles";

type Filter = "pending" | "decided" | "all";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "pending", label: "Waiting" },
  { id: "decided", label: "Decided" },
  { id: "all", label: "All" },
];

function questionOf(ticket: EscalationTicket): string {
  return (ticket.context as { question?: string }).question ?? ticket.ticket_id;
}

/** The tickets waiting for a person, and one ticket's packet with the decision form. */
export function QueueView({ api, role }: { api: Api; role: Role }) {
  const reviewer = REVIEWERS.has(role);
  const [tickets, setTickets] = useState<EscalationTicket[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [filter, setFilter] = useState<Filter>("pending");
  const [search, setSearch] = useState("");
  const [reload, setReload] = useState(0);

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
  }, [api, role, reviewer, reload]);

  if (!reviewer) {
    return (
      <div className="view">
        <header className="view__head">
          <div>
            <h1>Sign-off queue</h1>
            <p className="lede">
              Only a risk manager, a compliance officer or the chief investment officer can open and
              decide tickets. You are asking as a{" "}
              {ROLES.find((r) => r.value === role)?.label.toLowerCase() ?? role}, so the queue stays
              closed; the API refuses it too.
            </p>
          </div>
        </header>
      </div>
    );
  }

  const open = tickets?.find((ticket) => ticket.ticket_id === selected) ?? null;
  const count = (id: Filter) =>
    (tickets ?? []).filter(
      (t) => id === "all" || (id === "pending" ? t.status === "pending" : t.status !== "pending"),
    ).length;
  const words = search.trim().toLowerCase();
  const shown = (tickets ?? []).filter(
    (ticket) =>
      (filter === "all" || (filter === "pending" ? ticket.status === "pending" : ticket.status !== "pending")) &&
      (!words ||
        questionOf(ticket).toLowerCase().includes(words) ||
        ticket.ticket_id.includes(words) ||
        ticket.triggers.join(" ").toLowerCase().includes(words)),
  );

  async function decide(ticket: EscalationTicket, decision: DecisionRequest) {
    const decided = await api.decide(role, ticket.ticket_id, decision);
    setTickets((current) => current?.map((t) => (t.ticket_id === decided.ticket_id ? decided : t)) ?? null);
  }

  return (
    <div className="view">
      <header className="view__head">
        <div>
          <h1>Sign-off queue</h1>
          <p className="lede">
            Questions FRIIS would not answer alone. Each ticket holds what a reviewer needs to decide.
          </p>
        </div>
        <button type="button" className="button button--plain" onClick={() => setReload((n) => n + 1)}>
          <Icon name="refresh" size={16} />
          Refresh
        </button>
      </header>
      {problem && (
        <div className="problem" role="alert">
          <strong>{problem.title}.</strong> {problem.detail}
        </div>
      )}
      {tickets === null && !problem && <p className="quiet">Loading the queue…</p>}
      {tickets?.length === 0 && <p>No tickets. Nothing is waiting for a decision.</p>}

      {tickets && tickets.length > 0 && (
        <div className="queue">
          <div className="queue__side">
            <div className="segmented" role="group" aria-label="Show tickets">
              {FILTERS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={filter === item.id}
                  onClick={() => setFilter(item.id)}
                >
                  {item.label} <span className="tabs__count">{count(item.id)}</span>
                </button>
              ))}
            </div>
            <label htmlFor="ticket-search" className="visually-hidden">
              Search tickets
            </label>
            <input
              id="ticket-search"
              type="search"
              placeholder="Search by question, trigger or ticket ID"
              value={search}
              onChange={(change) => setSearch(change.target.value)}
            />
            {shown.length === 0 && <p className="quiet">No ticket matches.</p>}
            {(tickets?.length ?? 0) >= LIST_LIMIT && (
              <p className="quiet">The newest {LIST_LIMIT} tickets are listed; older ones are not shown.</p>
            )}
            <ul className="queue__list" aria-label="Tickets">
              {shown.map((ticket) => (
                <li key={ticket.ticket_id}>
                  <button
                    type="button"
                    className={`queue__item queue__item--${ticket.status}`}
                    aria-current={ticket.ticket_id === selected}
                    onClick={() => setSelected(ticket.ticket_id)}
                  >
                    <span className="queue__question">{questionOf(ticket)}</span>
                    <span className="queue__meta">
                      {ticket.triggers.map((trigger) => (
                        <span key={trigger} className="trigger">
                          {trigger}
                        </span>
                      ))}
                      <span>
                        {ticket.status === "pending" ? "Waiting" : ticket.status === "approved" ? "Approved" : "Rejected"}
                        {", "}
                        {ticket.assigned_to}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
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
