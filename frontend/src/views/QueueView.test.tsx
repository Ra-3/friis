import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { EscalationTicket } from "../api/types";
import { pendingTicket } from "../test/contract";
import { QueueView } from "./QueueView";

function fakeApi(tickets: EscalationTicket[], overrides: Partial<Api> = {}): Api {
  return {
    ask: vi.fn(),
    listTickets: vi.fn(async () => tickets),
    decide: vi.fn(async (_role, _id, decision) => ({
      ...tickets[0]!,
      status: decision.outcome,
      decision: { ...decision, decided_by: "risk_manager", decided_at: "2026-11-14T10:05:00Z" },
    })),
    triggers: vi.fn(async () => []),
    readiness: vi.fn(),
    version: vi.fn(),
    ...overrides,
  } as Api;
}

describe("QueueView", () => {
  it("keeps the queue closed to a portfolio manager and asks for nothing", () => {
    const api = fakeApi([pendingTicket()]);
    render(<QueueView api={api} role="portfolio_manager" />);
    expect(screen.getByText(/Only a risk manager, a compliance officer/)).toBeInTheDocument();
    expect(api.listTickets).not.toHaveBeenCalled();
  });

  it("shows a reviewer the ticket's packet and records the decision once", async () => {
    const ticket = pendingTicket(); // the contract's example ticket
    const api = fakeApi([ticket]);
    const user = userEvent.setup();
    render(<QueueView api={api} role="risk_manager" />);

    const question = (ticket.context as { question: string }).question;
    await user.click(await screen.findByRole("button", { name: new RegExp(question.slice(0, 30)) }));

    const packet = within(screen.getByRole("article", { name: `Ticket ${ticket.ticket_id}` }));
    for (const part of [
      "Why it was sent to a person",
      "The conversation",
      "Policy clauses quoted",
      "Data read",
      "Risk tier",
      "Confidence",
      "How FRIIS got here",
    ]) {
      expect(packet.getByRole("heading", { name: part })).toBeInTheDocument();
    }
    expect(packet.getByText(/the sources give different rules/)).toBeInTheDocument();
    expect(packet.getByText(/required data is missing/)).toBeInTheDocument();
    expect(packet.getByText(/Could not be established: the policy documents are not indexed/)).toBeInTheDocument();

    const approve = packet.getByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled(); // a decision needs a note for the record
    await user.type(packet.getByLabelText("Note for the record"), "Needs a current risk assessment first.");
    await user.click(packet.getByRole("button", { name: "Reject" }));

    expect(api.decide).toHaveBeenCalledWith("risk_manager", ticket.ticket_id, {
      outcome: "rejected",
      note: "Needs a current risk assessment first.",
    });
    expect(await screen.findByText(/Rejected by risk manager/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("says so when someone else decided the ticket first", async () => {
    const ticket = pendingTicket();
    const api = fakeApi([ticket], {
      decide: vi.fn(async () => {
        throw new ApiProblem("Conflict", 409, "This ticket was already decided.");
      }),
    });
    const user = userEvent.setup();
    render(<QueueView api={api} role="cio" />);
    await user.click(await screen.findByRole("button", { name: /Global Growth Fund/ }));
    await user.type(screen.getByLabelText("Note for the record"), "Approved after review.");
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Conflict: This ticket was already decided.");
  });

  it("tells a reviewer when nothing is waiting", async () => {
    render(<QueueView api={fakeApi([])} role="compliance_officer" />);
    expect(await screen.findByText("No tickets. Nothing is waiting for a decision.")).toBeInTheDocument();
  });
});
